"""Local refactor commits built from exact blobs, independent of the user's index."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile


def git(*args: str, data: bytes = b"", index: Path | None = None) -> bytes:
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS="1")
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    return subprocess.run(["git", *args], input=data, stdout=subprocess.PIPE,
                          check=True, env=env).stdout


def revision(ref: str) -> str:
    return git("rev-parse", "--verify", ref).decode().strip()


def _lookup(ref: str) -> str:
    # for-each-ref can match descendants too.
    for line in git("for-each-ref", "--format=%(objectname) %(refname)", ref).splitlines():
        oid, name = line.split(b" ", 1)
        if name == ref.encode():
            return oid.decode()
    return ""


def entries(commit: str) -> dict[str, tuple[str, str]]:
    result = {}
    for row in git("ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
        if row:
            meta, path = row.split(b"\t", 1)
            mode, _, oid = meta.decode().split()
            result[os.fsdecode(path)] = (mode, oid)
    return result


def read_files(tree: dict, names: set[str]) -> dict[str, bytes]:
    files = {}
    for name in sorted(names):
        if name not in tree or tree[name][0] not in ("100644", "100755"):
            raise ValueError(f"Expected a tracked regular file at {name}")
        files[name] = git("cat-file", "blob", tree[name][1])
    return files


class Refactor:
    """Two private, compare-and-swap refs. No checkout, reset, rebase or push."""

    def __init__(self, branch: str, resume: bool):
        if git("check-ref-format", "--branch", branch).decode().strip() != branch:
            raise ValueError("Use a literal result branch name")
        self.result = f"refs/heads/{branch}"
        self.tests = f"refs/prism/refactor/{branch}"
        self.candidate = f"refs/prism/candidate/{branch}"
        self.base = revision("HEAD")
        self.tree = entries(self.base)
        self.pin = _lookup(self.tests)
        self.tip = _lookup(self.candidate)
        if _lookup(self.result):
            raise ValueError(f"Result branch already exists: {branch}")
        if resume != bool(self.pin) or (self.tip and not self.pin):
            raise ValueError("Use --resume with a saved test ref, or select a fresh branch name")

    def _commit(self, files: dict[str, bytes], message: str) -> str:
        with tempfile.TemporaryDirectory(prefix="prism-index-") as tmp:
            index = Path(tmp) / "index"
            git("read-tree", self.base, index=index)
            rows = bytearray()
            for name, data in files.items():
                mode = self.tree.get(name, ("100644", ""))[0]
                oid = git("hash-object", "-w", "--stdin", data=data).decode().strip()
                rows.extend(f"{mode} {oid}\t".encode("ascii") + os.fsencode(name) + b"\0")
            git("update-index", "-z", "--index-info", data=bytes(rows), index=index)
            tree = git("write-tree", index=index).decode().strip()
            return git("commit-tree", tree, "-p", self.base, "-m", message).decode().strip()

    def freeze(self, tests: dict[str, bytes], key: str) -> None:
        self.pin = self._commit(tests, f"test: CURRENT REFACTOR TEST SET\n\n{key}")
        git("update-ref", "--no-deref", self.tests, self.pin, "")

    def save_edit(self, files: dict[str, bytes], key: str, attempt: int) -> None:
        tip = self._commit(files, f"refactor: Prism SPL candidate {attempt}\n\n{key}")
        # A concurrent resume must not resurrect a candidate after publication.
        old = self.tip or "0" * len(self.base)
        changes = f"verify {self.tests} {self.pin}\nupdate {self.candidate} {tip} {old}\n"
        git("update-ref", "--no-deref", "--stdin", data=changes.encode())
        self.tip = tip

    def saved_attempt(self) -> int:
        parts = git("log", "-1", "--format=%s", self.tip).decode("utf-8", errors="replace").rsplit(None, 1)
        if not parts:
            raise ValueError("Saved candidate commit has invalid attempt metadata")
        return int(parts[-1])

    def restore(self, oid: str, names: set[str], key: str) -> dict[str, bytes]:
        lines = git("log", "-1", "--format=%B", oid).decode("utf-8", errors="replace").strip().splitlines()
        if revision(f"{oid}^") != self.base or not lines or lines[-1] != key:
            raise ValueError("Saved operation does not match HEAD and plan")
        tree = entries(oid)
        if not names.issubset(tree):
            raise ValueError("Saved commit is missing expected files")
        expected = {**self.tree, **{name: tree[name] for name in names}}
        if tree != expected:
            raise ValueError("Saved commit changes unrelated files")
        if any(tree[n][0] != self.tree.get(n, ("100644", ""))[0] for n in names):
            raise ValueError("Saved file modes have changed")
        return read_files(tree, names)

    def publish(self, files: dict[str, bytes], task: str) -> str:
        # Recreate just the verified product delta directly on the original parent.
        product = self._commit(files, f"refactor: {task}")
        if revision(f"{product}^{{tree}}") != revision(f"{self.tip}^{{tree}}"):
            raise ValueError("Product tree changed after verification")
        transaction = (f"create {self.result} {product}\n"
                       f"delete {self.tests} {self.pin}\n"
                       f"delete {self.candidate} {self.tip}\n")
        git("update-ref", "--no-deref", "--stdin", data=transaction.encode())
        return product
