"""Start and stop the tools Prism runs as workers, on Windows as well as on POSIX.

Windows differs in five ways that matter here. It has no process group to signal. A tool installed
with npm is a batch file there, which ``subprocess`` does not find by name. ``cmd.exe`` reads a batch
file's arguments before the tool does. It cannot work in a network folder without a drive letter. And
a backslash separates folders instead of escaping.
"""
from __future__ import annotations

import ntpath
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import string
import struct
import subprocess
import threading
from typing import Any, Sequence

from prism._safe_io import _plain_form

__all__ = ["Workers", "find_program", "resolve_argv", "split_command", "stop_worker"]

_WINDOWS = os.name == "nt"
_STARTABLE = (".com", ".exe", ".bat", ".cmd")  # what CreateProcess can start, in the order cmd.exe tries them
_NPM_TARGET = re.compile(r'((?:-[^\s"]+[ \t]+)*)"%(?:~dp0|dp0%)\\*([^"%\r\n]+)"[ \t]+%\*', re.IGNORECASE)


def find_program(name: str) -> str | None:
    """Where ``name`` is installed, or None.

    On Windows this looks only in the folders on PATH. ``shutil.which`` and ``subprocess`` also look in
    the current folder, where a repository could keep a ``claude.exe`` of its own.
    """
    if not _WINDOWS or os.path.dirname(name):
        return shutil.which(name)
    names = [name] if name.lower().endswith(_STARTABLE) else [name + ext for ext in _STARTABLE]
    for folder in (entry.strip('"') for entry in os.get_exec_path()):
        if os.path.isabs(folder):
            for candidate in names:
                full = os.path.join(folder, candidate)
                if os.path.isfile(full):
                    return full
    return None


def _npm_target(launcher: str, depth: int = 0) -> list[str] | None:
    """What a batch file written by npm, pnpm or yarn starts: Node and a script, or an executable."""
    if depth > 2:
        return None
    try:
        text = Path(launcher).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    targets = set(_NPM_TARGET.findall(text))
    if len(targets) != 1:
        return None
    flags, relative = targets.pop()
    here = os.path.dirname(os.path.abspath(launcher))
    clean_rel = relative.replace("\\", "/").lstrip("/")
    if not clean_rel:
        return None
    target = os.path.normpath(os.path.join(here, clean_rel))
    if not os.path.isfile(target):
        return None
    kind = os.path.splitext(target)[1].lower()
    if kind == ".exe":
        return [target]
    if kind in (".cmd", ".bat"):
        return _npm_target(target, depth + 1)
    if kind not in (".js", ".cjs", ".mjs"):
        return None
    own_node = os.path.join(here, "node.exe")
    node = own_node if os.path.isfile(own_node) else find_program("node")
    if not node:
        return None
    if node.lower().endswith((".cmd", ".bat")):
        resolved_node = _npm_target(node, depth + 1)
        if not resolved_node or resolved_node[0].lower().endswith((".cmd", ".bat")):
            return None
        return [*resolved_node, *flags.split(), target]
    return [node, *flags.split(), target]


def _batch_command(program: str, args: Sequence[str]) -> str:
    """A command line for any other batch file. Inside quotes ``cmd.exe`` still acts on ``"``, ``%`` and line breaks."""
    for arg in (program, *args):
        if re.search(r'["%\r\n\0]', arg):
            raise ValueError(f"{program} is a batch file, and cmd.exe would change this argument: {arg[:80]!r}")
    return " ".join('"%s%s"' % (arg, "\\" * (len(arg) - len(arg.rstrip("\\")))) for arg in (program, *args))


def resolve_argv(argv: Sequence[str]) -> list[str] | str:
    """``argv`` in the form ``subprocess`` needs to start it. POSIX needs no change."""
    args = [str(arg) for arg in argv]
    if not args or not args[0]:
        raise ValueError("worker command is empty")
    if not _WINDOWS:
        return args
    program = find_program(args[0])
    if program is None:
        raise FileNotFoundError(f"not found on PATH: {args[0]}")
    if not program.lower().endswith((".cmd", ".bat")):
        return [program, *args[1:]]
    direct = _npm_target(program)
    return [*direct, *args[1:]] if direct else _batch_command(program, args[1:])


def _network_drives() -> list[tuple[str, str]]:
    r"""The drive letters of network folders, such as ``("Z:", r"\\server\share")``. Windows tells without asking the server."""
    drives: list[tuple[str, str]] = []
    try:
        import ctypes

        folder_of = ctypes.WinDLL("mpr").WNetGetConnectionW
        folder_of.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint32))
        folder_of.restype = ctypes.c_uint32
        for letter in string.ascii_uppercase:
            size = ctypes.c_uint32(1024)
            folder = ctypes.create_unicode_buffer(size.value)
            rc = folder_of(f"{letter}:", folder, ctypes.byref(size))
            if rc == 234 and size.value > 0:  # ERROR_MORE_DATA
                folder = ctypes.create_unicode_buffer(size.value)
                rc = folder_of(f"{letter}:", folder, ctypes.byref(size))
            if rc == 0:
                share = folder.value.rstrip("\\")
                if share:
                    drives.append((f"{letter}:", share))
    except (ImportError, AttributeError, OSError):
        pass
    return drives


def _folder_to_work_in(folder: str, *, batch_file: bool) -> str:
    r"""``folder`` the way ``cmd.exe`` can work in it: ``\\server\share\shop`` as ``Z:\shop``.

    Started in the first form, ``cmd.exe`` takes the Windows folder instead and runs a batch file there. Any other
    tool works in either form, but what it starts through ``cmd.exe`` in turn does not, such as ``npm test``.
    """
    folder = _plain_form(folder)
    if folder.startswith("//"):
        folder = folder.replace("/", "\\")
    if folder[:8].upper() == "\\\\?\\UNC\\":
        unc = "\\\\" + folder[8:]
    elif folder.startswith(("\\\\?\\", "\\\\.\\")):
        return folder  # local extended-length or device path, not a network share
    elif folder.startswith("\\\\"):
        unc = folder
    else:
        return folder
    matches: list[tuple[int, str]] = []
    for letter, raw_share in _network_drives():
        share = raw_share.rstrip("\\")
        if not share:
            continue
        rest = unc[len(share) :]
        if unc[: len(share)].lower() == share.lower() and rest[:1] in ("", "\\"):
            matches.append((len(share), letter + (rest or "\\")))
    if matches:
        return max(matches, key=lambda item: item[0])[1]
    if batch_file:
        share = ntpath.splitdrive(unc)[0]
        raise OSError(f'cmd.exe cannot work in a network folder without a drive letter. This gives it one: net use * "{share}"')
    return folder


def _split_windows(text: str) -> list[str]:
    words: list[str] = []
    buf: list[str] | None = None
    in_double = False
    in_single = False
    last_quote = text.rfind('"')
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if in_single:
            if ch == "'":
                in_single = False
            else:
                assert buf is not None
                buf.append(ch)
            i += 1
            continue
        if ch == "\\":
            j = i
            while j < n and text[j] == "\\":
                j += 1
            count = j - i
            if j < n and text[j] == '"':
                if buf is None:
                    buf = []
                if in_double and count == 1 and j == last_quote:
                    buf.append("\\")
                    in_double = False
                else:
                    buf.append("\\" * (count // 2))
                    if count % 2:
                        buf.append('"')
                    else:
                        in_double = not in_double
                i = j + 1
            else:
                if buf is None:
                    buf = []
                buf.append(text[i:j])
                i = j
            continue
        if in_double:
            if ch == '"':
                in_double = False
            else:
                assert buf is not None
                buf.append(ch)
            i += 1
            continue
        if ch == '"':
            if buf is None:
                buf = []
            in_double = True
            i += 1
        elif ch == "'":
            if buf is None:
                buf = []
            in_single = True
            i += 1
        elif ch.isspace():
            if buf is not None:
                words.append("".join(buf))
                buf = None
            i += 1
        else:
            if buf is None:
                buf = []
            buf.append(ch)
            i += 1
    if in_double or in_single:
        raise ValueError("No closing quotation")
    if buf is not None:
        words.append("".join(buf))
    return words


def split_command(text: str) -> list[str]:
    """Split a command into its words. On Windows ``C:\\tools\\run.exe`` keeps its backslashes."""
    return _split_windows(text) if _WINDOWS else shlex.split(text)


def stop_worker(proc: subprocess.Popen[Any]) -> None:
    """Kill a worker and everything it started. Start it with ``start_new_session=True`` so POSIX can."""
    if proc.returncode is not None:
        return  # already collected, so its id may belong to another process by now
    try:
        if _WINDOWS:
            taskkill = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "taskkill.exe")
            subprocess.run(
                [taskkill, "/F", "/T", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    if proc.poll() is None:
        proc.kill()


class _Job:
    """A Windows job. Windows ends what is in it as soon as Prism's process is gone, even if Prism was killed.

    What a worker starts is in it too, unless the worker is a Python from the Microsoft Store.
    """

    def __init__(self) -> None:
        self._handle = None
        try:
            import ctypes

            self._api, pointer = ctypes.WinDLL("kernel32"), ctypes.c_void_p
            self._api.CreateJobObjectW.restype = pointer
            self._api.CreateJobObjectW.argtypes = (pointer, pointer)
            self._api.SetInformationJobObject.argtypes = (pointer, ctypes.c_int, pointer, ctypes.c_uint32)
            self._api.AssignProcessToJobObject.argtypes = (pointer, pointer)
            self._api.CloseHandle.argtypes = (pointer,)
            handle = self._api.CreateJobObjectW(None, None)
            if handle:
                if self._limit(0x2800, handle):  # KILL_ON_JOB_CLOSE, and BREAKAWAY_OK: a program may ask to leave the job
                    self._handle = handle
                else:
                    self._api.CloseHandle(handle)
        except (ImportError, AttributeError, OSError):
            pass

    def _limit(self, flags: int, handle: Any = None) -> bool:
        target = self._handle if handle is None else handle
        if not target:
            return False
        info = struct.pack("@2qI2PIP2I6Q4P", 0, 0, flags, *[0] * 16)  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        return bool(self._api.SetInformationJobObject(target, 9, info, len(info)))

    def add(self, proc: subprocess.Popen[Any]) -> None:
        handle = getattr(proc, "_handle", None)
        if self._handle and handle:
            try:
                self._api.AssignProcessToJobObject(self._handle, int(handle))
            except (OSError, TypeError, ValueError):
                pass

    def let_go(self) -> None:
        """The run ended as planned, so what a worker left running goes on."""
        handle, self._handle = self._handle, None
        if handle and self._limit(0, handle):
            self._api.CloseHandle(handle)


class Workers:
    """The workers of one run. Each costs money for as long as it runs, so whoever ends the run stops them all."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._job = _Job() if _WINDOWS else None
        self._started: list[subprocess.Popen[Any]] = []
        self.stopped = False

    def start(self, argv: Sequence[str] | str, **options: Any) -> subprocess.Popen[Any]:
        """``subprocess.Popen`` in a session of its own, so that ``stop_worker`` reaches everything it starts."""
        options = {**options, "start_new_session": True}
        if _WINDOWS and options.get("cwd"):
            options["cwd"] = _folder_to_work_in(str(options["cwd"]), batch_file=isinstance(argv, str))
        with self._lock:
            if self.stopped:
                raise OSError("the run was stopped before this worker started")
            proc = subprocess.Popen(argv, **options)
            self._started = [other for other in self._started if other.returncode is None] + [proc]
            if self._job:
                self._job.add(proc)
            return proc

    def stop(self) -> None:
        """Stop those that run, with everything they started, and let no other start."""
        with self._lock:
            self.stopped = True
            pending = [proc for proc in self._started if proc.returncode is None]
            self._started.clear()
            job, self._job = self._job, None
        try:
            stops = [threading.Thread(target=stop_worker, args=(proc,)) for proc in pending]
            for stop in stops:  # in threads, so that a second Ctrl+C does not cut this short
                stop.start()
            for stop in stops:
                stop.join()
        finally:
            if job:
                job.let_go()
