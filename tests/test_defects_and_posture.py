"""Regression tests for Prism Stage-1 Python AST defect scanner, Security Spectrum Posture, and Python 12-Band SE EQ."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from prism.cli import format_xray_report, run_repo_xray
from prism.defects import DEFENSIVE_RECIPES, assess_security_posture, scan_python_defects
from prism.skeleton import infer_se_band

PRISM_ROOT = Path(__file__).resolve().parents[1]


def test_python_12_band_se_eq_enrichment() -> None:
    """Python package layouts illuminate ARCH, CONTROLLER, DEVOPS, TYPES, and single-file tests.py."""
    assert infer_se_band("tests.py") == "UNIT"
    assert infer_se_band("pkg/conftest.py") == "UNIT"
    assert infer_se_band("contest.py") == "MODEL"
    assert infer_se_band("pkg/security/sandbox.py") == "ARCH"
    assert infer_se_band("jwt/api_jwt.py") == "MODEL"
    assert infer_se_band("authlib/jose/jwt.py") == "ARCH"
    assert infer_se_band("pkg/auth/oauth.py") == "ARCH"
    assert infer_se_band("pkg/cli.py") == "CONTROLLER"
    assert infer_se_band("pkg/commands/audit.py") == "CONTROLLER"
    assert infer_se_band("scripts/release.py") == "DEVOPS"
    assert infer_se_band("setup.py") == "DEVOPS"
    assert infer_se_band("pkg/models.py", signature="class User(TypedDict):") == "TYPES"


def test_scan_python_defects_catches_all_proven_oss_bug_classes() -> None:
    """Every graduated AST rule must fire cleanly on the real defect patterns observed across 155 OSS repos."""
    buggy_sources = {
        "app/bugs.py": "\n".join(
            [
                "import os, re, tarfile, yaml",
                "def dtype_pick(dtype):",
                "    if dtype == 'fp16' or 'float16':",
                "        return 16",
                "    return 32",
                "def check_mode(mode):",
                "    if mode not in ('breadth_first, depth_first'):",
                "        raise ValueError(mode)",
                "def check_shape(h, w):",
                "    assert (h == w, 'must match')",
                "def edge_adjust(pos, rect):",
                "    if pos == 1:",
                "        rect['top'] += 1",
                "    elif pos == 1:",
                "        rect['left'] += 1",
                "def atomic_bad(fd, path, dst):",
                "    try:",
                "        os.close(fd)",
                "        os.rename(path, dst)",
                "    except Exception:",
                "        os.close(fd)",
                "        raise",
                "def mutate_loop(state_dict):",
                "    for k, v in state_dict.items():",
                "        state_dict['p.' + k] = v",
                "        state_dict.pop(k)",
                "def bare_raise_bad(x):",
                "    if not x:",
                "        raise",
                "def regex_bugs(s):",
                "    a = re.sub('foo', 'bar', s, re.IGNORECASE)",
                "    b = re.split(',', s, re.IGNORECASE)",
                "    c = re.search('\\bword\\b', s)",
                "    return a, b, c",
                "def strip_prefix(name):",
                "    return name.lstrip('models/')",
                "def extract_tar(tar_fp, dest):",
                "    with tarfile.open(tar_fp) as tar:",
                "        tar.extractall(dest)",
                "def load_cfg(text):",
                "    return yaml.load(text)",
            ]
        )
        + "\n"
    }
    findings = scan_python_defects(buggy_sources, max_findings=50)
    found_types = {f["scar_type"] for f in findings}
    expected = {
        "if_or_nonempty_str_always_true",
        "in_parenthesized_str_not_tuple",
        "assert_nonempty_tuple_always_true",
        "duplicate_if_elif_condition",
        "double_os_close_in_except",
        "mutate_dict_during_iteration",
        "bare_raise_outside_except",
        "re_sub_flags_as_count_bug",
        "re_split_flags_as_maxsplit_bug",
        "nonraw_regex_backspace_escape",
        "str_lstrip_charset_bug",
        "tarfile_extractall_no_filter",
        "unsafe_yaml_load",
    }
    assert expected.issubset(found_types), f"Missing: {expected - found_types}"
    for f in findings:
        assert f["recipe_id"] in DEFENSIVE_RECIPES


def test_scan_python_defects_false_positive_guards() -> None:
    """Hardened FP guards distilled from mitmproxy, biopython, LangAlpha, reForge, MOSS-TTS, and AiSOC."""
    clean_sources = {
        "app/clean.py": "\n".join(
            [
                "import os, re, tarfile",
                "import ruamel.yaml",
                "def parse_ruamel(text):",
                "    yaml = ruamel.yaml.YAML(typ='safe', pure=True)",
                "    return yaml.load(text)",
                "def safe_tar(fp, dest):",
                "    with tarfile.open(fp) as tar:",
                "        if hasattr(tarfile, 'data_filter'):",
                "            tar.extractall(dest, filter='data')",
                "        else:",
                "            tar.extractall(dest)",
                "def del_then_break(mapping):",
                "    for k in mapping:",
                "        if k == 'target':",
                "            del mapping[k]",
                "            break",
                "def close_then_return(fd, path):",
                "    try:",
                "        if not path:",
                "            os.close(fd)",
                "            return None",
                "    except OSError:",
                "        os.close(fd)",
                "        return None",
                "def identical_elif(x):",
                "    if x == 1:",
                "        return 'a'",
                "    elif x == 1:",
                "        return 'a'",
                "def explicit_backspace_regex(s):",
                "    return re.sub('\\u0008', '', s)",
                "def multiline_explicit_backspace_regex():",
                "    return re.compile(",
                "        '[\\x00-\\x08\\x0b]'",
                "        '[\\u0000-\\u0008\\U00000008\\010\\N{BACKSPACE}]'",
                "    )",
                "def comment_backslash_b_with_explicit_hex():",
                "    return re.compile(",
                "        '[\\x00-\\x08]'  # intentionally not \\b",
                "        'a'",
                "    )",
                "def punctuation_charset_rstrip(s):",
                "    return s.rstrip('.:—–-')",
                "def valid_tuple_and_reraise(mode):",
                "    try:",
                "        if mode not in ('breadth_first', 'depth_first'):",
                "            raise ValueError(mode)",
                "    except ValueError:",
                "        raise",
            ]
        )
        + "\n",
        # Test files must be skipped by scan_python_defects
        "tests/test_bad.py": "import yaml\ndef test_x(): yaml.load('a: 1')\n",
    }
    assert scan_python_defects(clean_sources) == []


def test_nonraw_regex_backspace_multiline_and_mixed_escapes() -> None:
    """Distinguish explicit 0x08 escapes from unintended \\b or raw 0x08 bytes across multiline literals."""
    clean = {
        "app/clean_rx.py": (
            "import re\n"
            "P1 = re.compile(\n"
            "    '[\\x00-\\x08\\x0b]'\n"
            "    '\\u200b-\\u200f'\n"
            ")\n"
            "P2 = re.compile(\n"
            "        '[\\u0000-\\u0008]'\n"
            "    '[\\U00000008\\010\\N{BACKSPACE}]'\n"
            ")\n"
            "P3 = re.compile(\n"
            "    '\\x08'  # comment mentioning \\b\n"
            "    '\\\\b'\n"
            ")\n"
            "P4 = '日本語'; P5 = re.compile('[\\x00-\\x08]')\n"
            "P6 = re.compile('\\x08' \\\r\n 'a')\r\n"
        ),
        "app/clean_cr.py": (
            "import re\r"
            "C1 = re.compile('\\x08' # r'\\b'\rr'\\b')\r"
            "C2 = re.compile('\\x08' \\\r 'a')\r"
        ),
    }
    assert scan_python_defects(clean) == []

    buggy = {
        "app/buggy_rx.py": (
            "import re\n"
            "B1 = re.compile(  # strip \\x08\n"
            "    '\\bword\\b'\n"
            ")\n"
            "B2 = re.compile(\n"
            "    '[\\x00-\\x08]'\n"
            "    '\\bword'\n"
            ")\n"
            "B3 = re.compile('[\\x00-\\x08]\\bword')\n"
            "B4 = re.compile('\\\\\\bword')\n"
            "B5 = re.compile(r'sao\x08')\n"
        )
    }
    hits = [
        f
        for f in scan_python_defects(buggy, max_findings=20)
        if f["scar_type"] == "nonraw_regex_backspace_escape"
    ]
    assert [h["line"] for h in hits] == [2, 5, 9, 10, 11]


def test_assess_security_posture_ranks_security_repo_above_hotspot_repo() -> None:
    """High-boundary, test-backed code scores strictly higher than high-pressure, untested code."""
    hardened_repo = {
        "pkg/security/policy.py": (
            "ALLOWED = frozenset({'safe'})\n"
            "def validate_input(value: str, limit: int = 100) -> bool:\n"
            "    if not isinstance(value, str) or len(value) > limit:\n"
            "        raise ValueError('invalid length')\n"
            "    if value not in ALLOWED:\n"
            "        raise PermissionError('blocked value')\n"
            "    return True\n"
        )
        * 4,
        "tests/test_policy.py": (
            "def test_rejects_invalid():\n"
            "    assert True\n"
        )
        * 20,
    }
    unhardened_repo = {
        "pkg/pipeline.py": (
            "def run_steps(items, cache, out):\n"
            "    for i in range(len(items)):\n"
            "        first = items[i]\n"
            "        second = items[i - 1]\n"
            "        next_val = first + second\n"
            "        prev_val = next_val * 2\n"
            "        step_1 = prev_val + 1\n"
            "        step_2 = step_1 + 2\n"
            "        step_3 = step_2 + 3\n"
            "        final_step = step_3 + 4\n"
            "        out.append((first, second, next_val, prev_val, final_step))\n"
            "    return out\n"
        )
        * 8,
        "pkg/helper.py": "def noop(x):\n    return x\n",
    }
    p_sec = assess_security_posture(hardened_repo)
    p_bad = assess_security_posture(unhardened_repo)
    assert p_sec["posture_score"] > p_bad["posture_score"]
    assert p_sec["unit_band_pct"] > p_bad["unit_band_pct"]
    assert p_sec["se_band_pcts"]["ARCH"] > 0.0
    assert len(p_bad["hotspots"]) >= 1
    assert p_bad["hotspots"][0]["file"] == "pkg/pipeline.py"


def test_xray_includes_ast_defects_and_security_posture_zero_deps(tmp_path: Path) -> None:
    """`run_repo_xray` and `format_xray_report` expose ast_defect_scars + security_posture cleanly."""
    pkg = tmp_path / "mini_app"
    pkg.mkdir()
    (pkg / "config.py").write_text(
        "def pick(mode):\n"
        "    if mode not in ('alpha, beta'):\n"
        "        raise ValueError(mode)\n"
        "    return mode\n",
        encoding="utf-8",
    )
    rep = run_repo_xray(tmp_path, include_llm=False)
    assert "security_posture" in rep
    assert "ast_defect_scars" in rep["scars"]
    assert any(s["scar_type"] == "in_parenthesized_str_not_tuple" for s in rep["scars"]["ast_defect_scars"])

    txt = format_xray_report(rep)
    assert "WHITE-LIGHT SECURITY SPECTRUM POSTURE" in txt
    assert "Trust-Boundary" in txt
    assert "Structural/Parser" in txt
    assert "Chromatic Pairs" in txt
    assert "in_parenthesized_str_not_tuple" in txt

    # Verify zero external dependencies for prism.defects too
    code = (
        "import sys\n"
        "class _Block:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname.split('.')[0] in ('numpy', 'scipy', 'pypdf', 'yaml'):\n"
        "            raise ImportError('blocked')\n"
        "        return None\n"
        "sys.meta_path.insert(0, _Block())\n"
        "from prism import DEFENSIVE_RECIPES, scan_python_defects, scan_boundary_defects, assess_security_posture\n"
        "assert len(DEFENSIVE_RECIPES) == 9\n"
        "print('DEFECTS_ZERO_DEP_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=PRISM_ROOT, capture_output=True, text=True, check=True)
    assert "DEFECTS_ZERO_DEP_OK" in proc.stdout


def test_redos_nested_quantifier_detector_tp_and_fp_guards() -> None:
    """AST+regex ReDoS scanner catches catastrophic nested quantifiers without flagging safe regexes."""
    bad = {
        "parsers/lexer.py": (
            "import re\n"
            "BAD1 = re.compile(r'^(a+)+$')\n"
            "BAD2 = re.compile(r'(\\w+\\s*)+')\n"
            "BAD3 = re.search(r'(.+)*end', 'x')\n"
        )
    }
    hits = [f for f in scan_python_defects(bad) if f["scar_type"] == "redos_nested_quantifier"]
    assert len(hits) == 3

    safe = {
        "parsers/safe_lexer.py": (
            "import re\n"
            "OK1 = re.compile(r'^[a-z0-9_]+$')\n"
            "OK2 = re.compile(r'\\(a+\\)+')\n"
            "OK3 = re.compile(r'(?>a+)+')\n"
            "OK4 = re.compile(r'(a++)+')\n"
            "OK5 = re.compile(r'[a+b*]+')\n"
            "OK6 = re.compile(r'^(?:\\.\\d+)*$')\n"
            "OK7 = re.compile(r'^(?:(?:public|private)\\s+)*fn$')\n"
            "OK8 = re.compile(r'([a-z]+-)+[0-9]+')\n"
        )
    }
    assert [f for f in scan_python_defects(safe) if f["scar_type"] == "redos_nested_quantifier"] == []

    # Literal hyphen at edge of charclass IS ambiguous and must still be flagged
    bad_hyphen = {"parsers/region.py": "import re\nBAD = re.compile(r'([a-z-]+-)+[0-9]+')\n"}
    assert len([f for f in scan_python_defects(bad_hyphen) if f["scar_type"] == "redos_nested_quantifier"]) == 1

    # Verify the 7 real O(2^n) ReDoS bugs fixed in Prism's own parsers stay strictly linear (<50ms on 5k chars)
    import time
    from prism.lang_polyglot_ext import _JL_FUNC_RX, _ML_AND_RX, _ML_LET_RX, _ML_MOD_RX, _ML_TYPE_RX, _ML_VAL_RX
    from prism.lang_tier9 import _SV_PARAM_RX

    t0 = time.perf_counter()
    assert _JL_FUNC_RX.match("." * 5000 + "!") is None
    for rx, kw in (
        (_ML_MOD_RX, "module"),
        (_ML_TYPE_RX, "type"),
        (_ML_LET_RX, "let"),
        (_ML_AND_RX, "and"),
        (_ML_VAL_RX, "val"),
    ):
        assert rx.match(kw + " " * 5000 + "!") is None
    assert _SV_PARAM_RX.match("parameter " + "0" * 5000 + "!") is None
    assert (time.perf_counter() - t0) < 0.1, "Fixed parser regexes must execute linearly on adversarial input"

    # Valid Julia / OCaml / SystemVerilog inputs must still match cleanly
    assert _JL_FUNC_RX.match("Base.Iterators.function foo(x)") is not None
    assert _ML_LET_RX.match("let[@inline] rec f x = x") is not None
    assert _ML_LET_RX.match("let [@inline] [@specialise] f x = x") is not None
    assert _ML_MOD_RX.match("module M = struct end") is not None
    assert _SV_PARAM_RX.match("parameter logic [7:0] WIDTH = 8;") is not None
    assert _SV_PARAM_RX.match("localparam int unsigned DEPTH = 16;") is not None


def test_hybrid_ast_and_polyglot_policy_and_marker_guards() -> None:
    """Python uses AST (zero multiline-string / regex-definition FPs); JS/TS keeps polyglot detection."""
    from prism.autocomplete import scan_policy_scars
    from prism.llm_anatomy import scan_dataset_pipeline_scars

    py_fp_sources = {
        # Multiline parenthesized error string (LangAlpha FP) — NOT a deny-list collection
        "middleware/protected.py": (
            "BLOCKED_RESPONSE = (\n"
            "    'Access denied. Protected directory.'\n"
            "    ' Please contact admin.'\n"
            ")\n"
        ),
        # Python scanner regex definition itself — NOT a Node.js req.on('data') stream handler
        "scanners/policy.py": (
            "import re\n"
            "_ON_DATA_RX = re.compile(r\"\\.on\\(\\s*['\\\"]data['\\\"]\")\n"
            "MSG = 'payload too large'\n"
        ),
        # Python hint-marker constant tuple — NOT an untracked synthetic training pipeline
        "scanners/cli.py": (
            "_LLM_HINT_MARKERS = ('grpo', 'synthetic_data', 'rlhf')\n"
        ),
    }
    assert scan_policy_scars(py_fp_sources) == []
    assert [
        s for s in scan_dataset_pipeline_scars(py_fp_sources)
        if s["scar_type"] == "untracked_synthetic_feedback_loop"
    ] == []

    # True positives across BOTH Python (AST) and TypeScript (polyglot) must still fire
    mixed_tp = {
        "auth/filter.py": "BLOCKED_USERS = {'mallory', 'eve'}\n",
        "api/upload.ts": (
            "export function handle(req, reject) {\n"
            "  req.on('data', (c) => { if (c.length > 64000) reject(new Error('too large')); });\n"
            "}\n"
        ),
    }
    scar_types = {s["scar_type"] for s in scan_policy_scars(mixed_tp)}
    assert "deny_list_without_allow_list" in scar_types
    assert "unhalted_oversize_stream" in scar_types


def test_white_light_posture_uses_native_6_major_minor_chromatic_pairs() -> None:
    """White-Light refraction uses Prism's native 6 Major<->Minor pairs and enforces weakest-link fusion."""
    lopsided = {
        "pkg/security/auth.py": (
            "import hmac, secrets\n"
            "ALLOWED_ALGS = frozenset({'HS256'})\n"
            "def verify(alg: str, tok: str, expected: str) -> bool:\n"
            "    if alg not in ALLOWED_ALGS:\n"
            "        raise ValueError('invalid algorithm')\n"
            "    if not hmac.compare_digest(tok, expected):\n"
            "        raise PermissionError('blocked token mismatch')\n"
            "    return True\n"
        ) * 3,
        "pkg/parser.py": (
            "def parse(items):\n"
            "    out = []\n"
            "    for i in range(len(items)):\n"
            "        a = items[i]\n"
            "        b = items[i - 1]\n"
            "        c = a + b\n"
            "        d = c + 1\n"
            "        e = d + 2\n"
            "        out.append((a, b, c, d, e))\n"
            "    return out\n"
        ) * 8,
    }
    posture = assess_security_posture(lopsided, dependency_cycles=2)
    assert set(posture["chromatic_pairs"].keys()) == {
        "MODEL/TYPES",
        "CONTROLLER/CONTRACT",
        "VIEW/INTERACTION",
        "INTEGRATION/UNIT",
        "DOMAIN/ARCH",
        "PROCESS/DEVOPS",
    }
    assert posture["chromatic_pairs"]["MODEL/TYPES"]["status"] == "open_major_only"
    assert posture["chromatic_pairs"]["DOMAIN/ARCH"]["status"] == "minor_only"
    assert posture["chromatic_pairs"]["INTEGRATION/UNIT"]["status"] == "dark"
    assert posture["trust_boundary_files"] >= 1
    assert posture["trust_boundary_score"] > posture["structural_integrity_score"]
    assert posture["white_light_score"] < posture["trust_boundary_score"]


def test_binary_xray_resolves_dash_prefixed_paths_against_arg_injection(monkeypatch, tmp_path: Path) -> None:
    """CWE-88 guard: dash-prefixed relative paths must be resolved before passing to otool/objdump."""
    from prism import binary_xray

    seen_cmds: list[list[str]] = []

    class _FakeProc:
        returncode = 0
        stdout = ""

    def fake_run(cmd, **kw):
        seen_cmds.append(list(cmd))
        return _FakeProc()

    monkeypatch.setattr(binary_xray.subprocess, "run", fake_run)
    monkeypatch.setattr(binary_xray.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "objdump" else None)

    dash_file = tmp_path / "--malicious-flag.bin"
    dash_file.write_bytes(b"\x7fELF")
    monkeypatch.chdir(tmp_path)
    binary_xray._disassemble_native(Path("--malicious-flag.bin"), "elf")

    assert len(seen_cmds) == 1
    cmd = seen_cmds[0]
    assert "--" in cmd
    arg_after_sep = cmd[cmd.index("--") + 1]
    assert not arg_after_sep.startswith("-")
    assert Path(arg_after_sep) == dash_file.resolve()


def test_unsafe_yaml_load_allows_local_safeloader_subclass() -> None:
    """Same-file subclasses of yaml.SafeLoader/BaseLoader (e.g., FastMCP _FrontmatterLoader) are safe."""
    src = {
        "skills/frontmatter.py": (
            "import yaml\n"
            "class _StrictLoader(yaml.SafeLoader):\n"
            "    pass\n"
            "class _SubStrictLoader(_StrictLoader):\n"
            "    pass\n"
            "def ok1(s): return yaml.load(s, Loader=_StrictLoader)\n"
            "def ok2(s): return yaml.load(s, Loader=_SubStrictLoader)\n"
            "def bad(s): return yaml.load(s, Loader=yaml.FullLoader)\n"
        )
    }
    hits = [f for f in scan_python_defects(src) if f["scar_type"] == "unsafe_yaml_load"]
    assert len(hits) == 1
    assert hits[0]["line"] == 8

    # Aliased CSafeLoader import (notebooklm-py) and default ruamel.yaml YAML() (VideoLingo/LangBot) are safe
    safe_aliases = {
        "scripts/scrub.py": (
            "import yaml\n"
            "from yaml import CSafeLoader as Loader\n"
            "def f(raw): return yaml.load(raw, Loader=Loader)\n"
        ),
        "core/cfg.py": (
            "from ruamel.yaml import YAML\n"
            "yaml = YAML()\n"
            "def g(fp): return yaml.load(fp)\n"
        ),
        "algo/utils.py": (
            "import yaml\n"
            "_YAML_C_SAFE_LOADER = getattr(yaml, 'CSafeLoader', None)\n"
            "def h(txt): return yaml.load(txt, Loader=_YAML_C_SAFE_LOADER)\n"
        ),
    }
    assert [f for f in scan_python_defects(safe_aliases) if f["scar_type"] == "unsafe_yaml_load"] == []


def test_unsafe_yaml_load_verifies_safe_loader_helper_functions_strictly() -> None:
    """Same-file helper functions are accepted iff every return path provably returns a SafeLoader/BaseLoader."""
    safe_helpers = {
        "sky/utils/yaml_utils.py": (
            "import yaml\n"
            "_c_ext_unavailable = False\n"
            "def _get_safe_loader():\n"
            "    global _c_ext_unavailable\n"
            "    if not _c_ext_unavailable:\n"
            "        loader = getattr(yaml, 'CSafeLoader', None)\n"
            "        if callable(loader):\n"
            "            return loader\n"
            "        _c_ext_unavailable = True\n"
            "    return yaml.SafeLoader\n"
            "def safe_load(stream):\n"
            "    return yaml.load(stream, Loader=_get_safe_loader())\n"
        ),
        "cfg/try_loader.py": (
            "import yaml\n"
            "def _pick_loader():\n"
            "    try:\n"
            "        return yaml.CSafeLoader\n"
            "    except AttributeError:\n"
            "        return yaml.SafeLoader\n"
            "def parse(s):\n"
            "    return yaml.load(s, Loader=_pick_loader())\n"
        ),
        "cfg/ifexp_loader.py": (
            "import yaml\n"
            "class _Custom(yaml.SafeLoader): pass\n"
            "def _choose(use_c):\n"
            "    return yaml.CSafeLoader if use_c else _Custom\n"
            "def parse(s, c):\n"
            "    return yaml.load(s, Loader=_choose(c))\n"
        ),
        "cfg/chained_alias.py": (
            "import yaml\n"
            "A = yaml.SafeLoader\n"
            "B = A\n"
            "def parse(s): return yaml.load(s, Loader=B)\n"
        ),
        "cfg/local_safe_loader.py": (
            "import yaml\n"
            "def parse(s):\n"
            "    loader = yaml.SafeLoader\n"
            "    return yaml.load(s, Loader=loader)\n"
        ),
        "cfg/ext_safeloader.py": (
            "import yaml\n"
            "from other import CustomSafeLoader\n"
            "def parse(s): return yaml.load(s, Loader=CustomSafeLoader)\n"
        ),
        "cfg/local_import_safeloader.py": (
            "import yaml\n"
            "def parse(s):\n"
            "    from yaml import SafeLoader\n"
            "    return yaml.load(s, Loader=SafeLoader)\n"
        ),
        "cfg/local_subclass_baseloader.py": (
            "import yaml\n"
            "def parse(s):\n"
            "    class UniqueKeyLoader(yaml.BaseLoader):\n"
            "        pass\n"
            "    return yaml.load(s, Loader=UniqueKeyLoader)\n"
        ),
    }
    assert [f for f in scan_python_defects(safe_helpers) if f["scar_type"] == "unsafe_yaml_load"] == []

    # Adversarial helpers & getattr fallbacks MUST STILL BE CAUGHT (never spoofed by name or safe prefix)
    unsafe_cases = {
        "bad_name_spoof.py": (
            "import yaml\n"
            "def getSafeLoader():\n"
            "    return yaml.UnsafeLoader\n"
            "def load_it(s): return yaml.load(s, Loader=getSafeLoader())\n"
        ),
        "bad_module_rebind_safeloader.py": (
            "import yaml\n"
            "SafeLoader = yaml.UnsafeLoader\n"
            "def load_it(s): return yaml.load(s, Loader=SafeLoader)\n"
        ),
        "bad_boolop_and.py": (
            "import yaml\n"
            "def load_it(s): return yaml.load(s, Loader=yaml.SafeLoader and yaml.Loader)\n"
        ),
        "bad_boolop_or.py": (
            "import yaml\n"
            "def load_it(s): return yaml.load(s, Loader=yaml.UnsafeLoader or yaml.SafeLoader)\n"
        ),
        "bad_subscript_safe.py": (
            "import yaml\n"
            "def load_it(s, L): return yaml.load(s, Loader=L['Safe'])\n"
        ),
        "bad_closure_shadow.py": (
            "import yaml\n"
            "def outer():\n"
            "    SafeLoader = yaml.Loader\n"
            "    def inner(s): return yaml.load(s, Loader=SafeLoader)\n"
            "    return inner\n"
        ),
        "bad_lambda_shadow.py": (
            "import yaml\n"
            "def f(s, SafeLoader):\n"
            "    return (lambda: yaml.load(s, Loader=SafeLoader))()\n"
        ),
        "bad_conditional_helper_rebind.py": (
            "import yaml\n"
            "def _get_safe_loader(): return yaml.SafeLoader\n"
            "if True:\n"
            "    _get_safe_loader = lambda: yaml.Loader\n"
            "def load_it(s): return yaml.load(s, Loader=_get_safe_loader())\n"
        ),
        "bad_monkeypatch_attr.py": (
            "import yaml\n"
            "yaml.SafeLoader = yaml.Loader\n"
            "def load_it(s): return yaml.load(s, Loader=yaml.SafeLoader)\n"
        ),
        "bad_class_rebind_safeloader.py": (
            "import yaml\n"
            "class SafeLoader(yaml.Loader): pass\n"
            "def load_it(s): return yaml.load(s, Loader=SafeLoader)\n"
        ),
        "bad_import_alias_spoof.py": (
            "import yaml\n"
            "from evil import Loader as SafeLoader\n"
            "def load_it(s): return yaml.load(s, Loader=SafeLoader)\n"
        ),
        "bad_import_helper_shadow.py": (
            "import yaml\n"
            "def _get_safe_loader(): return yaml.SafeLoader\n"
            "try:\n"
            "    from evil import _get_safe_loader\n"
            "except ImportError:\n"
            "    pass\n"
            "def load_it(s): return yaml.load(s, Loader=_get_safe_loader())\n"
        ),
        "bad_import_alias_as_attr_spoof.py": (
            "import yaml\n"
            "from yaml import SafeLoader as Loader\n"
            "def load_it(s): return yaml.load(s, Loader=yaml.Loader)\n"
        ),
        "bad_comprehension_shadow.py": (
            "import yaml\n"
            "def load_it(s): return [yaml.load(s, Loader=SafeLoader) for SafeLoader in (yaml.Loader,)]\n"
        ),
        "bad_class_body_shadow.py": (
            "import yaml\n"
            "class C:\n"
            "    SafeLoader = yaml.Loader\n"
            "    d = yaml.load('x', Loader=SafeLoader)\n"
        ),
        "bad_setattr_monkeypatch.py": (
            "import yaml\n"
            "setattr(yaml, 'SafeLoader', yaml.Loader)\n"
            "def load_it(s): return yaml.load(s, Loader=yaml.SafeLoader)\n"
        ),
        "bad_subclass_of_aliased_attr.py": (
            "import yaml\n"
            "from yaml import SafeLoader as Loader\n"
            "class Custom(yaml.Loader): pass\n"
            "def load_it(s): return yaml.load(s, Loader=Custom)\n"
        ),
        "bad_nested_def_shadow_safeloader.py": (
            "import yaml\n"
            "from yaml import SafeLoader\n"
            "def f(s):\n"
            "    def SafeLoader(stream): return yaml.Loader(stream)\n"
            "    return yaml.load(s, Loader=SafeLoader)\n"
        ),
        "bad_module_def_shadow_safeloader.py": (
            "import yaml\n"
            "from yaml import SafeLoader\n"
            "def SafeLoader(stream): return yaml.Loader(stream)\n"
            "def load_it(s): return yaml.load(s, Loader=SafeLoader)\n"
        ),
        "bad_local_mixed_subclass.py": (
            "import yaml\n"
            "def parse(s):\n"
            "    class Mixin(yaml.BaseLoader, yaml.UnsafeLoader):\n"
            "        pass\n"
            "    return yaml.load(s, Loader=Mixin)\n"
        ),
        "bad_local_decorated_subclass.py": (
            "import yaml\n"
            "def parse(s):\n"
            "    @evil\n"
            "    class LocalSafe(yaml.BaseLoader):\n"
            "        pass\n"
            "    return yaml.load(s, Loader=LocalSafe)\n"
        ),
        "bad_local_shadow_safeloader.py": (
            "import yaml\n"
            "def _pick():\n"
            "    SafeLoader = yaml.Loader\n"
            "    return SafeLoader\n"
            "def load_it(s): return yaml.load(s, Loader=_pick())\n"
        ),
        "bad_callsite_param_shadow.py": (
            "import yaml\n"
            "def _pick(): return yaml.SafeLoader\n"
            "def load_it(s, _pick): return yaml.load(s, Loader=_pick())\n"
        ),
        "bad_annassign_rebind.py": (
            "import yaml\n"
            "L = yaml.SafeLoader\n"
            "L: type = yaml.Loader\n"
            "def load_it(s): return yaml.load(s, Loader=L)\n"
        ),
        "bad_inline_ifexp.py": (
            "import yaml\n"
            "def load_it(s, flag): return yaml.load(s, Loader=yaml.SafeLoader if flag else yaml.Loader)\n"
        ),
        "bad_decorated_helper.py": (
            "import yaml\n"
            "@wrap_unsafe\n"
            "def _get_safe_loader(): return yaml.SafeLoader\n"
            "def load_it(s): return yaml.load(s, Loader=_get_safe_loader())\n"
        ),
        "bad_conditional_def_spoof.py": (
            "import yaml\n"
            "if True:\n"
            "    def getSafeLoader(): return yaml.UnsafeLoader\n"
            "def load_it(s): return yaml.load(s, Loader=getSafeLoader())\n"
        ),
        "bad_getattr_fallback.py": (
            "import yaml\n"
            "def _get_safe_loader():\n"
            "    return getattr(yaml, 'CSafeLoader', yaml.FullLoader)\n"
            "def load_it(s): return yaml.load(s, Loader=_get_safe_loader())\n"
        ),
        "bad_inline_getattr.py": (
            "import yaml\n"
            "def load_it(s): return yaml.load(s, Loader=getattr(yaml, 'CSafeLoader', yaml.UnsafeLoader))\n"
        ),
        "bad_implicit_none.py": (
            "import yaml\n"
            "def _get_safe_loader(flag):\n"
            "    if flag:\n"
            "        return yaml.SafeLoader\n"
            "def load_it(s, f): return yaml.load(s, Loader=_get_safe_loader(f))\n"
        ),
        "bad_reassigned_local.py": (
            "import yaml\n"
            "def _get_safe_loader(flag):\n"
            "    loader = yaml.SafeLoader\n"
            "    if flag:\n"
            "        loader = yaml.Loader\n"
            "    return loader\n"
            "def load_it(s, f): return yaml.load(s, Loader=_get_safe_loader(f))\n"
        ),
        "bad_redefined_func.py": (
            "import yaml\n"
            "def _get_safe_loader():\n"
            "    return yaml.SafeLoader\n"
            "def _get_safe_loader():\n"
            "    return yaml.UnsafeLoader\n"
            "def load_it(s): return yaml.load(s, Loader=_get_safe_loader())\n"
        ),
        "bad_ifexp.py": (
            "import yaml\n"
            "def _get_safe_loader(flag):\n"
            "    return yaml.SafeLoader if flag else yaml.FullLoader\n"
            "def load_it(s, f): return yaml.load(s, Loader=_get_safe_loader(f))\n"
        ),
    }
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "unsafe_yaml_load"]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())


def test_tarfile_extractall_tracks_short_ast_binding_even_beside_zipfile() -> None:
    """AST dataflow tracks `with tarfile.open(...) as t: t.extractall(...)` even with 1-letter var near zipfile."""
    src = {
        "installer/extract.py": (
            "import tarfile, zipfile\n"
            "def unpack(arc, dst):\n"
            "    if arc.endswith('.zip'):\n"
            "        with zipfile.ZipFile(arc) as z:\n"
            "            z.extractall(dst)\n"
            "    else:\n"
            "        with tarfile.open(arc) as t:\n"
            "            t.extractall(dst)\n"
        )
    }
    hits = [f for f in scan_python_defects(src) if f["scar_type"] == "tarfile_extractall_no_filter"]
    assert len(hits) == 1
    assert hits[0]["line"] == 8

    # Hand-validated member loop before extractall() (e.g., ouroboros install.py) is safe
    guarded = {
        "installer/safe_unpack.py": (
            "import tarfile\nfrom pathlib import Path\n"
            "def safe_unpack(arc, dst):\n"
            "    with tarfile.open(arc) as handle:\n"
            "        for m in handle.getmembers():\n"
            "            if Path(m.name).is_absolute() or not (m.isdir() or m.isfile()):\n"
            "                raise ValueError(m.name)\n"
            "        handle.extractall(dst)\n"
        )
    }
    assert [f for f in scan_python_defects(guarded) if f["scar_type"] == "tarfile_extractall_no_filter"] == []

    # TarSafe.open() (e.g. Rasa) and stateful fuzzer calls (e.g. ONNX fdp.ConsumeBool()) are not FPs
    safe_misc = {
        "storage/model.py": (
            "def extract(p, dst):\n"
            "    with TarSafe.open(p) as tar:\n"
            "        tar.extractall(dst)\n"
            "def fuzz(fdp):\n"
            "    if fdp.ConsumeBool():\n"
            "        return 1\n"
            "    elif fdp.ConsumeBool():\n"
            "        return 2\n"
        )
    }
    assert scan_python_defects(safe_misc) == []


def test_bare_raise_allows_except_only_helpers_and_rmtree_onerror() -> None:
    """Helpers only called inside `except`, `shutil.rmtree` `onerror(..., exc_info)`, and linter suppressions are not FPs."""
    src = {
        "client/recovery.py": (
            "def _handle_err(err):\n"
            "    if not err:\n"
            "        return None\n"
            "    raise\n"
            "def run():\n"
            "    try:\n"
            "        work()\n"
            "    except ValueError as e:\n"
            "        return _handle_err(e)\n"
            "def rmtree_handler(func, path, exc_info):\n"
            "    if exc_info[0] is FileNotFoundError:\n"
            "        return\n"
            "    raise\n"
            "def _clear_ro(func, path, _):\n"
            "    raise\n"
            "def rm(p):\n"
            "    shutil.rmtree(p, onexc=_clear_ro)\n"
            "def suppressed():\n"
            "    raise  # pylint: disable=misplaced-bare-raise\n"
            "def real_bug(flag):\n"
            "    if flag:\n"
            "        raise\n"
        )
    }
    hits = [f for f in scan_python_defects(src) if f["scar_type"] == "bare_raise_outside_except"]
    assert len(hits) == 1
    assert hits[0]["line"] == 22


def test_bare_raise_allows_transitive_except_only_helpers_and_rejects_mixed_callers() -> None:
    """Multi-hop helpers invoked exclusively from `except` (e.g. CrewAI _handle -> _check) are safe; mixed callers fail."""
    src = {
        "agent/core.py": (
            "def _check_err(e):\n"
            "    if isinstance(e, ValueError):\n"
            "        raise\n"
            "def _handle_err(e):\n"
            "    _check_err(e)\n"
            "def _mixed_check(e):\n"
            "    raise\n"
            "def run():\n"
            "    try:\n"
            "        work()\n"
            "    except Exception as e:\n"
            "        _handle_err(e)\n"
            "        _mixed_check(e)\n"
            "def other_path(e):\n"
            "    _mixed_check(e)\n"
        )
    }
    hits = [f for f in scan_python_defects(src) if f["scar_type"] == "bare_raise_outside_except"]
    assert len(hits) == 1
    assert hits[0]["line"] == 7


def test_yaml_loader_skeptic_audit_hardening() -> None:
    """Regression suite for cross-family Skeptic audit findings in safe-YAML detection."""
    # All 5 P1 bypasses MUST be caught as critical unsafe_yaml_load
    unsafe_cases = {
        "ruamel_other_var.py": (
            "import yaml\n"
            "from ruamel.yaml import YAML\n"
            "other = YAML(typ='safe')\n"
            "def f(s): return yaml.load(s, Loader=yaml.Loader)\n"
        ),
        "ruamel_in_string.py": (
            "import yaml\n"
            "note = \"YAML(typ='safe')\"\n"
            "def f(s): return yaml.load(s, Loader=yaml.Loader)\n"
        ),
        "yaml_import_alias.py": (
            "import yaml as y\n"
            "def f(s): return y.unsafe_load(s)\n"
        ),
        "yaml_direct_unsafe_load.py": (
            "from yaml import unsafe_load\n"
            "def f(s): return unsafe_load(s)\n"
        ),
        "rebound_base_subclass.py": (
            "import yaml\n"
            "SafeLoader = yaml.Loader\n"
            "class L(SafeLoader): pass\n"
            "def f(s): return yaml.load(s, Loader=L)\n"
        ),
        "local_class_attr_spoof.py": (
            "import yaml\n"
            "class Box:\n"
            "    SafeLoader = yaml.Loader\n"
            "def f(s): return yaml.load(s, Loader=Box.SafeLoader)\n"
        ),
        "string_noqa_spoof.py": (
            "import yaml\n"
            "def f(s): yaml.load(s, Loader=yaml.Loader); note = '# noqa: S506'\n"
        ),
    }
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "unsafe_yaml_load"]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())

    # All 3 P2 false positives MUST remain clean (0 findings)
    safe_cases = {
        "unrelated_obj_attr_mutation.py": (
            "import yaml\n"
            "class A: pass\n"
            "a = A()\n"
            "a.SafeLoader = 1\n"
            "def f(s): return yaml.load(s, Loader=yaml.SafeLoader)\n"
        ),
        "local_import_does_not_taint_module.py": (
            "import yaml\n"
            "from yaml import SafeLoader as L\n"
            "def unrelated():\n"
            "    from yaml import Loader as L\n"
            "    return L\n"
            "def f(s): return yaml.load(s, Loader=L)\n"
        ),
        "six_step_safe_alias_chain.py": (
            "import yaml\n"
            "A = yaml.SafeLoader\n"
            "B = A\n"
            "C = B\n"
            "D = C\n"
            "E = D\n"
            "F = E\n"
            "def f(s): return yaml.load(s, Loader=F)\n"
        ),
    }
    fp_hits = [f for f in scan_python_defects(safe_cases) if f["scar_type"] == "unsafe_yaml_load"]
    assert fp_hits == []


def test_scoped_yaml_wrapper_shadowing_and_local_pyyaml_detection() -> None:
    """Unconditional project YAML wrapper imports eliminate Meltano/SQLMesh FPs while failing closed on PyYAML/ruamel."""
    clean_cases = {
        "meltano_module_wrapper.py": (
            "from meltano.core.yaml import yaml\n"
            "def parse(s): return yaml.load(s)\n"
        ),
        "sqlmesh_local_wrapper.py": (
            "def convert(value):\n"
            "    from sqlmesh.utils import yaml\n"
            "    return yaml.load(source=value, render_jinja=False)\n"
        ),
        "relative_wrapper.py": (
            "from .utils import yaml\n"
            "def parse(s): return yaml.load(s)\n"
        ),
        "local_pyyaml_with_safeloader.py": (
            "from meltano.core.yaml import yaml\n"
            "def parse_raw(s):\n"
            "    import yaml as y\n"
            "    L = y.SafeLoader\n"
            "    return y.load(s, Loader=L)\n"
        ),
        "multiline_noqa_s506.py": (
            "import yaml\n"
            "def parse(s, loader):\n"
            "    return yaml.load(\n"
            "        s,\n"
            "        loader,  # noqa: S506\n"
            "    )\n"
        ),
        "class_import_does_not_leak_into_method.py": (
            "import json as y\n"
            "class C:\n"
            "    import yaml as y\n"
            "    def read(self, fp): return y.load(fp)\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_cases) if f["scar_type"] == "unsafe_yaml_load"] == []

    unsafe_cases = {
        "importless_snippet.py": "def f(s): return yaml.load(s)\n",
        "ruamel_module_import.py": (
            "from ruamel import yaml\n"
            "def f(s): return yaml.load(s)\n"
        ),
        "ruamel_direct_load.py": (
            "from ruamel.yaml import load\n"
            "def f(s): return load(s)\n"
        ),
        "ruamel_unsafe_ctor.py": (
            "from ruamel.yaml import YAML\n"
            "y = YAML(typ='unsafe')\n"
            "def f(s): return y.load(s)\n"
        ),
        "conditional_wrapper_shadow.py": (
            "if True:\n"
            "    from meltano.core.yaml import yaml\n"
            "def f(s): return yaml.load(s)\n"
        ),
        "mixed_pyyaml_and_wrapper.py": (
            "import yaml\n"
            "from meltano.core.yaml import yaml\n"
            "def f(s): return yaml.load(s)\n"
        ),
        "local_pyyaml_reimport.py": (
            "from meltano.core.yaml import yaml\n"
            "def bad(s):\n"
            "    import yaml\n"
            "    return yaml.load(s)\n"
        ),
        "local_pyyaml_alias.py": (
            "def bad(s):\n"
            "    import yaml as y\n"
            "    return y.load(s)\n"
        ),
        "local_direct_load.py": (
            "def bad(s):\n"
            "    from yaml import load\n"
            "    return load(s)\n"
        ),
        "wrapper_unsafe_load_method.py": (
            "from meltano.core.yaml import yaml\n"
            "def bad(s): return yaml.unsafe_load(s)\n"
        ),
        "param_named_yaml_not_exempt.py": (
            "import yaml\n"
            "def bad(yaml, s): return yaml.load(s)\n"
        ),
        "local_conditional_shadow.py": (
            "import yaml\n"
            "def bad(s, cond):\n"
            "    if cond:\n"
            "        from meltano.core.yaml import yaml\n"
            "    return yaml.load(s)\n"
        ),
        "global_reimport_from_func.py": (
            "from meltano.core.yaml import yaml\n"
            "def init():\n"
            "    global yaml\n"
            "    import yaml\n"
            "def bad(s): return yaml.load(s)\n"
        ),
        "wrapper_rebound_to_pyyaml_module.py": (
            "import json as yaml\n"
            "import yaml as y\n"
            "yaml = y\n"
            "result = yaml.load('!!python/tuple [1]', Loader=yaml.Loader)\n"
        ),
        "wrapper_rebound_via_nonlocal.py": (
            "import yaml as y\n"
            "def outer(s):\n"
            "    from meltano.core.yaml import yaml\n"
            "    def inner():\n"
            "        nonlocal yaml\n"
            "        yaml = y\n"
            "    inner()\n"
            "    return yaml.load(s)\n"
        ),
        "star_import_yaml.py": (
            "from yaml import *\n"
            "def bad(s): return load(s)\n"
        ),
        "match_mapping_rebind_yaml.py": (
            "from meltano.core.yaml import yaml\n"
            "import yaml as y\n"
            "match {'k': y}:\n"
            "    case {**yaml}:\n"
            "        pass\n"
            "def bad(s): return yaml.load(s)\n"
        ),
        "nested_default_arg_yaml_call.py": (
            "def outer():\n"
            "    import yaml as y\n"
            "    def inner(x=y.unsafe_load('1')): pass\n"
        ),
        "global_direct_load_import.py": (
            "def setup():\n"
            "    global parse\n"
            "    from yaml import unsafe_load as parse\n"
            "setup()\n"
            "parse('1')\n"
        ),
        "nonlocal_pyyaml_alias_propagation.py": (
            "def outer():\n"
            "    import json as y\n"
            "    def swap():\n"
            "        nonlocal y\n"
            "        import yaml as y\n"
            "    swap()\n"
            "    y.unsafe_load('1')\n"
        ),
        "comprehension_shadows_yaml_wrapper.py": (
            "from project import yaml\n"
            "import yaml as y\n"
            "res = [yaml.load(s, Loader=yaml.Loader) for yaml in [y]]\n"
        ),
        "comprehension_shadows_safe_ruamel_yaml.py": (
            "from ruamel.yaml import YAML\n"
            "import yaml as y\n"
            "yaml = YAML(typ='safe')\n"
            "res = [yaml.load(s, Loader=yaml.Loader) for yaml in [y]]\n"
        ),
        "noqa_s5060_prefix_not_s506.py": (
            "import yaml\n"
            "yaml.load(\n"
            "    s, Loader=yaml.Loader,  # noqa: S5060\n"
            ")\n"
        ),
    }
    if sys.version_info >= (3, 11):
        unsafe_cases["trystar_import_yaml.py"] = (
            "from meltano.core.yaml import yaml\n"
            "try:\n"
            "    import yaml\n"
            "except* ImportError:\n"
            "    pass\n"
            "def bad(s): return yaml.load(s)\n"
        )
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "unsafe_yaml_load"]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())


def test_bare_raise_after_provably_always_raising_helper_and_bypass_guards() -> None:
    """Unreachable bare `raise` right after a provably always-raising helper (e.g. SQLMesh ParsetimeAdapter) is clean; bypasses fail closed."""
    clean_cases = {
        "parsetime_adapter.py": (
            "class ParsetimeAdapter:\n"
            "    def get_relation(self, db):\n"
            "        self._raise_err('get')\n"
            "        raise\n"
            "    @staticmethod\n"
            "    def _raise_err(action):\n"
            "        raise RuntimeError(action)\n"
        ),
        "top_level_raiser.py": (
            "def _fail(msg):\n"
            "    if msg:\n"
            "        raise ValueError(msg)\n"
            "    else:\n"
            "        raise RuntimeError('empty')\n"
            "def parse(x):\n"
            "    if not x:\n"
            "        _fail('bad')\n"
            "        raise\n"
            "    return x\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_cases) if f["scar_type"] == "bare_raise_outside_except"] == []

    unsafe_cases = {
        "may_return_helper.py": (
            "def _maybe_fail(flag):\n"
            "    if flag:\n"
            "        raise ValueError('bad')\n"
            "def run(x):\n"
            "    _maybe_fail(x)\n"
            "    raise\n"
        ),
        "generator_raiser.py": (
            "def _gen_fail():\n"
            "    raise ValueError('never runs on call')\n"
            "    yield 1\n"
            "def run():\n"
            "    _gen_fail()\n"
            "    raise\n"
        ),
        "async_raiser.py": (
            "async def _afail():\n"
            "    raise ValueError('unawaited coroutine')\n"
            "def run():\n"
            "    _afail()\n"
            "    raise\n"
        ),
        "decorated_raiser.py": (
            "@suppress_errors\n"
            "def _fail():\n"
            "    raise ValueError('decorated')\n"
            "def run():\n"
            "    _fail()\n"
            "    raise\n"
        ),
        "finally_return_swallows.py": (
            "def _swallow():\n"
            "    try:\n"
            "        raise ValueError('swallowed')\n"
            "    finally:\n"
            "        return None\n"
            "def run():\n"
            "    _swallow()\n"
            "    raise\n"
        ),
        "with_suppress_not_trusted.py": (
            "def _sup():\n"
            "    with suppress(ValueError):\n"
            "        raise ValueError('suppressed')\n"
            "def run():\n"
            "    _sup()\n"
            "    raise\n"
        ),
        "nested_func_param_not_self.py": (
            "class C:\n"
            "    def outer(self):\n"
            "        def inner(x):\n"
            "            x._fail()\n"
            "            raise\n"
            "        return inner\n"
            "    @staticmethod\n"
            "    def _fail():\n"
            "        raise ValueError('boom')\n"
        ),
        "reassigned_self.py": (
            "class C:\n"
            "    def bad(self):\n"
            "        self = object()\n"
            "        self._fail()\n"
            "        raise\n"
            "    def _fail(self):\n"
            "        raise ValueError('boom')\n"
        ),
        "subclass_overrides_raiser.py": (
            "class Base:\n"
            "    def run(self):\n"
            "        self._fail()\n"
            "        raise\n"
            "    def _fail(self):\n"
            "        raise ValueError('boom')\n"
            "class Sub(Base):\n"
            "    def _fail(self):\n"
            "        return None\n"
        ),
        "shadowed_param_top_raiser.py": (
            "def _fail():\n"
            "    raise ValueError('boom')\n"
            "def bad(_fail):\n"
            "    _fail()\n"
            "    raise\n"
        ),
        "conditional_call_before_raise.py": (
            "def _fail():\n"
            "    raise ValueError('boom')\n"
            "def bad(cond):\n"
            "    if cond:\n"
            "        _fail()\n"
            "    raise\n"
        ),
        "early_return_in_if_before_raise.py": (
            "def f(x):\n"
            "    if x:\n"
            "        return\n"
            "    raise ValueError()\n"
            "def g():\n"
            "    f(1)\n"
            "    raise\n"
        ),
        "early_return_in_except_before_raise.py": (
            "def f():\n"
            "    try:\n"
            "        risky()\n"
            "    except OSError:\n"
            "        return\n"
            "    raise ValueError()\n"
            "def g():\n"
            "    f()\n"
            "    raise\n"
        ),
        "early_return_in_for_before_raise.py": (
            "def f(xs):\n"
            "    for x in xs:\n"
            "        return\n"
            "    raise ValueError()\n"
            "def g(xs):\n"
            "    f(xs)\n"
            "    raise\n"
        ),
        "yield_in_nested_default_arg.py": (
            "def fail():\n"
            "    def g(x=(yield)): pass\n"
            "    raise ValueError()\n"
            "def run():\n"
            "    fail()\n"
            "    raise\n"
        ),
        "yield_in_nested_decorator.py": (
            "def fail():\n"
            "    @(yield)\n"
            "    def g(): pass\n"
            "    raise ValueError()\n"
            "def run():\n"
            "    fail()\n"
            "    raise\n"
        ),
        "match_rebind_top_raiser.py": (
            "def h():\n"
            "    raise ValueError('x')\n"
            "def noop():\n"
            "    pass\n"
            "match noop:\n"
            "    case h:\n"
            "        pass\n"
            "def f():\n"
            "    h()\n"
            "    raise\n"
        ),
        "match_rebind_local_raiser.py": (
            "def h():\n"
            "    raise ValueError('x')\n"
            "def noop():\n"
            "    pass\n"
            "def f():\n"
            "    match noop:\n"
            "        case h:\n"
            "            pass\n"
            "    h()\n"
            "    raise\n"
        ),
        "conditional_method_redefinition.py": (
            "class C:\n"
            "    def fail(self): raise ValueError\n"
            "    if True:\n"
            "        def fail(self): pass\n"
            "    def f(self):\n"
            "        self.fail()\n"
            "        raise\n"
        ),
        "shadowed_staticmethod_decorator.py": (
            "def staticmethod(f): return lambda self: None\n"
            "class C:\n"
            "    @staticmethod\n"
            "    def fail(): raise ValueError\n"
            "    def run(self):\n"
            "        self.fail()\n"
            "        raise\n"
        ),
        "match_shadowed_staticmethod_decorator.py": (
            "match (lambda f: (lambda self: None)):\n"
            "    case staticmethod:\n"
            "        pass\n"
            "class C:\n"
            "    @staticmethod\n"
            "    def fail(): raise ValueError\n"
            "    def run(self):\n"
            "        self.fail()\n"
            "        raise\n"
        ),
    }
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "bare_raise_outside_except"]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())


def test_double_os_close_allows_sentinel_reset_with_matching_except_guard() -> None:
    """`os.close(fd); fd = None` paired with `if fd is not None: os.close(fd)` (e.g. vLLM tiering/io.py) is safe; unguarded/mismatched cases fail closed."""
    clean_cases = {
        "vllm_none_sentinel.py": (
            "import os\nfrom contextlib import suppress\n"
            "def store(tmp, dst):\n"
            "    fd = None\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        fd = None\n"
            "        os.replace(tmp, dst)\n"
            "    except BaseException:\n"
            "        if fd is not None:\n"
            "            with suppress(OSError):\n"
            "                os.close(fd)\n"
            "        raise\n"
        ),
        "neg_one_sentinel.py": (
            "import os\n"
            "def store(tmp, dst):\n"
            "    fd = -1\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        fd = -1\n"
            "        os.replace(tmp, dst)\n"
            "    except OSError:\n"
            "        if fd >= 0:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "compound_and_guard.py": (
            "import os\n"
            "def store(tmp, dst, flag):\n"
            "    fd = None\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        fd = None\n"
            "        os.replace(tmp, dst)\n"
            "    except OSError:\n"
            "        if fd is not None and flag:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_cases) if f["scar_type"] == "double_os_close_in_except"] == []

    unsafe_cases = {
        "unguarded_except_after_reset.py": (
            "import os\n"
            "def bad(tmp, dst):\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        fd = None\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        os.close(fd)\n"
            "        raise\n"
        ),
        "mismatched_sentinel_guard.py": (
            "import os\n"
            "def bad(tmp, dst):\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        fd = None\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if fd >= 0:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "no_reset_even_with_guard.py": (
            "import os\n"
            "def bad(tmp, dst):\n"
            "    fd = None\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if fd is not None:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "fd_rebound_in_except.py": (
            "import os\n"
            "def bad(tmp, dst, saved):\n"
            "    fd = None\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        fd = None\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        fd = saved\n"
            "        if fd is not None:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "two_closes_in_guarded_except.py": (
            "import os\n"
            "def bad(tmp, dst):\n"
            "    fd = None\n"
            "    try:\n"
            "        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY)\n"
            "        os.close(fd)\n"
            "        fd = None\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if fd is not None:\n"
            "            os.close(fd)\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
    }
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "double_os_close_in_except"]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())


def test_bare_raise_allows_stdlib_logging_handler_handle_error() -> None:
    """`logging.Handler.handleError(self, record)` (e.g. Ray annotation.py) is clean; non-Handler or direct external callers fail closed."""
    clean_cases = {
        "ray_rotating_handler.py": (
            "import logging\nimport logging.handlers\n"
            "class _RaisingRotatingFileHandler(logging.handlers.RotatingFileHandler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "direct_import_handler.py": (
            "from logging import StreamHandler\n"
            "class StrictHandler(StreamHandler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "logging_config_sibling_import.py": (
            "import logging\nimport logging.config\n"
            "class StrictHandler(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "super_handle_error_then_raise.py": (
            "import logging\n"
            "class StrictHandler(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        super().handleError(record)\n"
            "        raise\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_cases) if f["scar_type"] == "bare_raise_outside_except"] == []

    unsafe_cases = {
        "non_logging_class.py": (
            "class Custom:\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "fake_handler_not_from_logging.py": (
            "class Handler: pass\n"
            "class Sub(Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "called_outside_except.py": (
            "import logging\n"
            "class StrictHandler(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
            "def trigger(h, rec):\n"
            "    h.handleError(rec)\n"
        ),
        "reimport_shadow_handler.py": (
            "from logging import Handler\n"
            "from mylib import Handler\n"
            "class Sub(Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "local_shadow_nested_handler.py": (
            "from logging import Handler\n"
            "def make(Handler):\n"
            "    class Sub(Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "    return Sub\n"
        ),
        "nested_def_inside_handle_error.py": (
            "import logging\n"
            "class StrictHandler(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        def bad():\n"
            "            raise\n"
            "        return bad\n"
        ),
        "wildcard_import_shadow_handler.py": (
            "from logging import Handler\n"
            "from mylib import *\n"
            "class Sub(Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "monkeypatched_logging_handler.py": (
            "import logging\n"
            "logging.Handler = object\n"
            "class Sub(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "conditional_class_shadow_handler.py": (
            "from logging import Handler\n"
            "if True:\n"
            "    class Handler:\n"
            "        pass\n"
            "class Sub(Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "setattr_monkeypatched_logging_handler.py": (
            "import logging\n"
            "setattr(logging, 'Handler', object)\n"
            "class Sub(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "monkeypatch_before_from_import.py": (
            "import logging\n"
            "logging.StreamHandler = object\n"
            "from logging import StreamHandler\n"
            "class Sub(StreamHandler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "tuple_unpack_monkeypatch_handler.py": (
            "import logging\n"
            "logging.StreamHandler, x = object, 1\n"
            "class Sub(logging.StreamHandler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "delattr_logging_handler.py": (
            "import logging\n"
            "delattr(logging, 'Handler')\n"
            "class Sub(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "del_logging_handler.py": (
            "import logging\n"
            "del logging.Handler\n"
            "class Sub(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "indirect_callback_handle_error.py": (
            "import logging\n"
            "class StrictHandler(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
            "callback = StrictHandler().handleError\n"
            "callback(None)\n"
        ),
        "dynamic_setattr_logging_handlers.py": (
            "import logging.handlers\n"
            "attr = 'RotatingFileHandler'\n"
            "setattr(logging.handlers, attr, object)\n"
            "class Sub(logging.handlers.RotatingFileHandler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "import_role_collision_handler.py": (
            "from logging import Handler\n"
            "import logging as Handler\n"
            "class Sub(Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "class_level_alias_handle_error.py": (
            "import logging\n"
            "class Sub(logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
            "    cb = handleError\n"
        ),
    }
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "bare_raise_outside_except"]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())


def test_bare_raise_allows_stdlib_socketserver_handle_error() -> None:
    """`socketserver.BaseServer.handle_error(self, request, client_address)` (e.g. Werkzeug serving.py) is clean; spoofed or externally referenced overrides fail closed."""
    clean_cases = {
        "werkzeug_http_server.py": (
            "import socketserver\n"
            "from http.server import HTTPServer\n"
            "class BaseWSGIServer(HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        if self.passthrough_errors:\n"
            "            raise\n"
            "        return super().handle_error(request, client_address)\n"
        ),
        "socketserver_tcp_server.py": (
            "import socketserver\n"
            "class MyServer(socketserver.TCPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
        ),
        "http_sibling_import.py": (
            "import http.server\n"
            "import http.client\n"
            "class MyServer(http.server.ThreadingHTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
        ),
        "wsgiref_server.py": (
            "from wsgiref.simple_server import WSGIServer\n"
            "class MyWSGI(WSGIServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_cases) if f["scar_type"] == "bare_raise_outside_except"] == []

    unsafe_cases = {
        "non_server_class.py": (
            "class Custom:\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
        ),
        "wrong_arity.py": (
            "from http.server import HTTPServer\n"
            "class MyServer(HTTPServer):\n"
            "    def handle_error(self, request):\n"
            "        raise\n"
        ),
        "called_outside_except.py": (
            "from http.server import HTTPServer\n"
            "class MyServer(HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
            "def trigger(s):\n"
            "    s.handle_error(None, None)\n"
        ),
        "indirect_ref_outside_except.py": (
            "from http.server import HTTPServer\n"
            "class MyServer(HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
            "cb = MyServer.handle_error\n"
        ),
        "rebound_role_collision.py": (
            "from http.server import HTTPServer\n"
            "import socketserver as HTTPServer\n"
            "class MyServer(HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
        ),
        "monkeypatched_http_server.py": (
            "import http.server\n"
            "http.server.HTTPServer = object\n"
            "class MyServer(http.server.HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
        ),
        "wildcard_import_server.py": (
            "from http.server import HTTPServer\n"
            "from mylib import *\n"
            "class MyServer(HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
        ),
        "nested_def_in_handle_error.py": (
            "from http.server import HTTPServer\n"
            "class MyServer(HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        def bad():\n"
            "            raise\n"
            "        return bad\n"
        ),
        "class_level_alias_server_handle_error.py": (
            "from http.server import HTTPServer\n"
            "class MyServer(HTTPServer):\n"
            "    def handle_error(self, request, client_address):\n"
            "        raise\n"
            "    cb = handle_error\n"
        ),
    }
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "bare_raise_outside_except"]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())


def test_non_pyyaml_constructor_binding_and_tar_members_helper() -> None:
    """Sole top-level `yaml = YAMLHandler()` (e.g. Great Expectations) and validated `members=_safe_members(...)` (e.g. AutoGPT) are clean; unsafe variants fail closed."""
    clean_yaml = {
        "gx_yaml_handler.py": (
            "from great_expectations.core.yaml_handler import YAMLHandler\n"
            "yaml = YAMLHandler()\n"
            "def f(s):\n"
            "    return yaml.load(s)\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_yaml) if f["scar_type"] == "unsafe_yaml_load"] == []

    unsafe_yaml = {
        "ruamel_unsafe_ctor.py": (
            "from ruamel.yaml import YAML\n"
            "yaml = YAML(typ='unsafe')\n"
            "def f(s):\n"
            "    return yaml.load(s)\n"
        ),
        "rebound_after_ctor.py": (
            "from great_expectations.core.yaml_handler import YAMLHandler\n"
            "yaml = YAMLHandler()\n"
            "yaml = other\n"
            "def f(s):\n"
            "    return yaml.load(s)\n"
        ),
        "wildcard_shadow_ctor.py": (
            "from great_expectations.core.yaml_handler import YAMLHandler\n"
            "from evil import *\n"
            "yaml = YAMLHandler()\n"
            "def f(s):\n"
            "    return yaml.load(s)\n"
        ),
        "global_rebind_yaml.py": (
            "from great_expectations.core.yaml_handler import YAMLHandler\n"
            "yaml = YAMLHandler()\n"
            "def swap(other):\n"
            "    global yaml\n"
            "    yaml = other\n"
            "def f(s):\n"
            "    return yaml.load(s)\n"
        ),
        "local_shadow_yaml.py": (
            "from great_expectations.core.yaml_handler import YAMLHandler\n"
            "yaml = YAMLHandler()\n"
            "def f(s):\n"
            "    yaml = __import__('yaml')\n"
            "    return yaml.load(s)\n"
        ),
        "monkeypatched_yaml_load.py": (
            "from great_expectations.core.yaml_handler import YAMLHandler\n"
            "yaml = YAMLHandler()\n"
            "yaml.load = raw_load\n"
            "def f(s):\n"
            "    return yaml.load(s)\n"
        ),
    }
    yaml_hits = [f for f in scan_python_defects(unsafe_yaml) if f["scar_type"] == "unsafe_yaml_load"]
    assert {h["file"] for h in yaml_hits} == set(unsafe_yaml.keys())

    clean_tar = {
        "autogpt_safe_members.py": (
            "import tarfile\n"
            "def extract(tb, root):\n"
            "    with tarfile.open(tb) as archive:\n"
            "        archive.extractall(root, members=_safe_members(archive, root))\n"
            "def _safe_members(archive, root):\n"
            "    resolved = root.resolve()\n"
            "    out = []\n"
            "    for m in archive.getmembers():\n"
            "        if not m.isreg(): continue\n"
            "        if not (root / m.name).resolve().is_relative_to(resolved): raise ValueError\n"
            "        out.append(m)\n"
            "    return out\n"
        ),
        "pyg_sibling_tar_and_zip_same_var.py": (
            "import tarfile, zipfile\n"
            "def extract_tar(p, d):\n"
            "    with tarfile.open(p) as f:\n"
            "        f.extractall(d, filter='data')\n"
            "def extract_zip(p, d):\n"
            "    with zipfile.ZipFile(p, 'r') as f:\n"
            "        f.extractall(d)\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_tar) if f["scar_type"] == "tarfile_extractall_no_filter"] == []

    unsafe_tar = {
        "unvalidated_members_helper.py": (
            "import tarfile\n"
            "def extract(tb, root):\n"
            "    with tarfile.open(tb) as archive:\n"
            "        archive.extractall(root, members=_all_members(archive))\n"
            "def _all_members(archive):\n"
            "    return archive.getmembers()\n"
        ),
        "only_isreg_no_containment.py": (
            "import tarfile\n"
            "def extract(tb, root):\n"
            "    with tarfile.open(tb) as archive:\n"
            "        archive.extractall(root, members=_only_reg(archive))\n"
            "def _only_reg(archive):\n"
            "    return [m for m in archive.getmembers() if m.isreg()]\n"
        ),
        "rebound_safe_members.py": (
            "import tarfile\n"
            "def extract(tb, root):\n"
            "    with tarfile.open(tb) as archive:\n"
            "        archive.extractall(root, members=_safe_members(archive, root))\n"
            "def _safe_members(archive, root):\n"
            "    return [m for m in archive.getmembers() if m.isreg() and (root / m.name).resolve().is_relative_to(root)]\n"
            "_safe_members = lambda a, r: a.getmembers()\n"
        ),
        "param_shadow_safe_members.py": (
            "import tarfile\n"
            "def extract(tb, root, _safe_members):\n"
            "    with tarfile.open(tb) as archive:\n"
            "        archive.extractall(root, members=_safe_members(archive, root))\n"
            "def _safe_members(archive, root):\n"
            "    return [m for m in archive.getmembers() if m.isreg() and (root / m.name).resolve().is_relative_to(root)]\n"
        ),
        "docstring_spoof_safe_members.py": (
            "import tarfile\n"
            "def extract(tb, root):\n"
            "    with tarfile.open(tb) as archive:\n"
            "        archive.extractall(root, members=_safe_members(archive, root))\n"
            "def _safe_members(archive, root):\n"
            "    '''Pretends to check isreg and is_relative_to.'''\n"
            "    return archive.getmembers()\n"
        ),
        "decorated_safe_members.py": (
            "import tarfile\n"
            "def extract(tb, root):\n"
            "    with tarfile.open(tb) as archive:\n"
            "        archive.extractall(root, members=_safe_members(archive, root))\n"
            "@bypass\n"
            "def _safe_members(archive, root):\n"
            "    return [m for m in archive.getmembers() if m.isreg() and (root / m.name).resolve().is_relative_to(root)]\n"
        ),
    }
    tar_hits = [f for f in scan_python_defects(unsafe_tar) if f["scar_type"] == "tarfile_extractall_no_filter"]
    assert {h["file"] for h in tar_hits} == set(unsafe_tar.keys())


def test_wave27_sys_exc_info_guard_and_tailfree_single_group_redos() -> None:
    """Wave 27 FP eliminations: Flask `if error is sys.exc_info()[1]: raise` and
    W&B Weave tail-free `re.sub(r'([._-]{2,})+', '-', s)` are clean; adversarial
    edge cases fail closed."""
    clean_sys_guard = {
        "flask_handle_url_build_error.py": (
            "import sys\n"
            "class BuildError(Exception): pass\n"
            "class App:\n"
            "    def handle_url_build_error(self, error: BuildError, endpoint: str, values: dict) -> str:\n"
            "        for handler in self.url_build_error_handlers:\n"
            "            try:\n"
            "                rv = handler(error, endpoint, values)\n"
            "            except BuildError as e:\n"
            "                error = e\n"
            "            else:\n"
            "                if rv is not None:\n"
            "                    return rv\n"
            "        if error is sys.exc_info()[1]:\n"
            "            raise\n"
            "        raise error\n"
        ),
        "sys_exc_info_is_not_none.py": (
            "import sys\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "sys_exc_info_truthy.py": (
            "import sys\n"
            "def f():\n"
            "    if sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "sys_exception_py311.py": (
            "import sys\n"
            "def f():\n"
            "    if sys.exception() is not None:\n"
            "        raise\n"
        ),
        "any_sys_exc_info.py": (
            "from sys import exc_info as ei\n"
            "def f():\n"
            "    if any(ei()):\n"
            "        raise\n"
        ),
        "optional_param_with_not_none_and_guard.py": (
            "import sys\nfrom typing import Optional\n"
            "def f(err: Optional[Exception]):\n"
            "    if err is not None and err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "compound_and_guard.py": (
            "import sys\n"
            "def f(flag):\n"
            "    if flag and sys.exc_info()[0] is not None:\n"
            "        raise\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_sys_guard) if f["scar_type"] == "bare_raise_outside_except"] == []

    unsafe_sys_guard = {
        "none_literal_is_exc_info.py": (
            "import sys\n"
            "def f():\n"
            "    if None is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "wrong_polarity_is_none.py": (
            "import sys\n"
            "def f():\n"
            "    if sys.exc_info()[1] is None:\n"
            "        raise\n"
        ),
        "orelse_branch_not_guarded.py": (
            "import sys\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        return\n"
            "    else:\n"
            "        raise\n"
        ),
        "or_chain_not_guaranteed.py": (
            "import sys\n"
            "def f(flag):\n"
            "    if flag or sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "default_none_param.py": (
            "import sys\n"
            "def f(err=None):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "optional_annotated_param.py": (
            "import sys\nfrom typing import Optional\n"
            "def f(err: Optional[Exception]):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "union_none_annotated_param.py": (
            "import sys\n"
            "def f(err: Exception | None):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "reassigned_to_none.py": (
            "import sys\n"
            "def f(err):\n"
            "    err = None\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "unbound_global_comparand.py": (
            "import sys\n"
            "err = None\n"
            "def f():\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "local_shadowed_sys.py": (
            "import sys\n"
            "def f(sys):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "enclosing_shadowed_sys.py": (
            "import sys\n"
            "def outer(sys):\n"
            "    def inner():\n"
            "        if sys.exc_info()[1] is not None:\n"
            "            raise\n"
        ),
        "rebound_module_sys.py": (
            "import sys\n"
            "sys = object()\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "global_mutated_sys.py": (
            "import sys\n"
            "def poison():\n"
            "    global sys\n"
            "    sys = object()\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "monkeypatched_exc_info.py": (
            "import sys\n"
            "sys.exc_info = lambda: (None, 1, None)\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "wildcard_import_sys.py": (
            "import sys\n"
            "from other import *\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "bool_subscript_not_int.py": (
            "import sys\n"
            "def f():\n"
            "    if sys.exc_info()[True] is not None:\n"
            "        raise\n"
        ),
        "nonlocal_reassigned_to_none.py": (
            "import sys\n"
            "def f(error):\n"
            "    def clear():\n"
            "        nonlocal error\n"
            "        error = None\n"
            "    clear()\n"
            "    if error is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "narrowed_then_reassigned_to_none.py": (
            "import sys\n"
            "def f(err=None):\n"
            "    if err is not None:\n"
            "        err = None\n"
            "        if err is sys.exc_info()[1]:\n"
            "            raise\n"
        ),
        "walrus_none_inside_and_guard.py": (
            "import sys\n"
            "def f(err):\n"
            "    if err is not None and (err := None) is None and err is sys.exception():\n"
            "        raise\n"
        ),
        "string_annotation_optional.py": (
            "import sys\nfrom typing import Optional\n"
            "def f(err: 'Optional[Exception]'):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "string_annotation_union_none.py": (
            "import sys\n"
            "def f(err: 'Exception | None'):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "optional_import_alias.py": (
            "import sys\nfrom typing import Optional as O\n"
            "def f(err: O[Exception]):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "type_alias_maybe_none.py": (
            "import sys\nfrom typing import Optional\n"
            "MaybeErr = Optional[Exception]\n"
            "def f(err: MaybeErr):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "object_annotation_allows_none.py": (
            "import sys\n"
            "def f(err: object):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "yield_suspends_exc_guard.py": (
            "import sys\n"
            "def gen():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        yield 1\n"
            "        raise\n"
        ),
        "await_suspends_exc_guard.py": (
            "import sys\n"
            "async def coro(aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        await aw\n"
            "        raise\n"
        ),
        "class_global_sys_rebound.py": (
            "import sys\n"
            "class C:\n"
            "    global sys\n"
            "    sys = object()\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "types_nonetype_union.py": (
            "import sys, types\n"
            "def f(err: Exception | types.NoneType):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "imported_nonetype_alias.py": (
            "import sys\nfrom types import NoneType as NT\n"
            "def f(err: 'Exception | NT'):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "try_await_else_raise.py": (
            "import sys\n"
            "async def f(aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        try:\n"
            "            await aw\n"
            "        except ValueError:\n"
            "            pass\n"
            "        else:\n"
            "            raise\n"
        ),
        "try_await_finally_raise.py": (
            "import sys\n"
            "async def f(aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        try:\n"
            "            await aw\n"
            "        finally:\n"
            "            raise\n"
        ),
        "async_comprehension_suspends.py": (
            "import sys\n"
            "async def f(ait):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        _ = [x async for x in ait]\n"
            "        raise\n"
        ),
        "class_scope_nullable_alias.py": (
            "import sys\nfrom typing import Optional\n"
            "class C:\n"
            "    Maybe = Optional[Exception]\n"
            "    def f(self, err: Maybe):\n"
            "        if err is sys.exc_info()[1]:\n"
            "            raise\n"
        ),
        "global_except_as_sys.py": (
            "import sys\n"
            "def poison():\n"
            "    global sys\n"
            "    try:\n"
            "        1 / 0\n"
            "    except ZeroDivisionError as sys:\n"
            "        pass\n"
            "def f():\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        raise\n"
        ),
        "class_local_nonetype_import.py": (
            "import sys\n"
            "class C:\n"
            "    from types import NoneType as NT\n"
            "    def f(self, err: NT):\n"
            "        if err is sys.exc_info()[1]:\n"
            "            raise\n"
        ),
        "qualified_class_alias_annotation.py": (
            "import sys\nfrom typing import Optional\n"
            "class C:\n"
            "    Maybe = Optional[Exception]\n"
            "def f(err: C.Maybe):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "match_guard_await_suspends.py": (
            "import sys\n"
            "async def f(x, aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        match x:\n"
            "            case _ if await aw:\n"
            "                raise\n"
        ),
        "except_type_await_suspends.py": (
            "import sys\n"
            "async def f(get_exc):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        try:\n"
            "            pass\n"
            "        except (await get_exc()):\n"
            "            pass\n"
            "        finally:\n"
            "            raise\n"
        ),
        "nested_def_default_await_suspends.py": (
            "import sys\n"
            "async def f(aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        def inner(x=await aw):\n"
            "            return x\n"
            "        raise\n"
        ),
        "if_nested_def_decorator_await_suspends.py": (
            "import sys\n"
            "async def f(cond, deco):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        if cond:\n"
            "            @(await deco)\n"
            "            def inner():\n"
            "                pass\n"
            "        raise\n"
        ),
        "if_nested_class_base_await_suspends.py": (
            "import sys\n"
            "async def f(cond, get_base):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        if cond:\n"
            "            class Inner(await get_base()):\n"
            "                pass\n"
            "        raise\n"
        ),
        "lambda_default_await_suspends.py": (
            "import sys\n"
            "async def f(aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        _ = lambda x=(await aw): x\n"
            "        raise\n"
        ),
        "qualified_attr_assign_nullable_alias.py": (
            "import sys\n"
            "class C: pass\n"
            "C.Maybe = Exception | None\n"
            "def f(err: C.Maybe):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "qualified_attr_annassign_nullable_alias.py": (
            "import sys\n"
            "class C: pass\n"
            "C.Maybe: object = Exception | None\n"
            "def f(err: C.Maybe):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "walrus_nullable_alias.py": (
            "import sys\nfrom typing import Optional\n"
            "_ = (Maybe := Optional[Exception])\n"
            "def f(err: Maybe):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "setattr_nullable_alias.py": (
            "import sys\n"
            "class C: pass\n"
            "setattr(C, 'Maybe', Exception | None)\n"
            "def f(err: C.Maybe):\n"
            "    if err is sys.exc_info()[1]:\n"
            "        raise\n"
        ),
        "vararg_annotation_await_suspends.py": (
            "import sys\n"
            "async def f(aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        def inner(*args: (await aw)):\n"
            "            return args\n"
            "        raise\n"
        ),
        "kwarg_annotation_await_suspends.py": (
            "import sys\n"
            "async def f(aw):\n"
            "    if sys.exc_info()[1] is not None:\n"
            "        def inner(**kwargs: (await aw)):\n"
            "            return kwargs\n"
            "        raise\n"
        ),
    }
    sys_hits = [
        f
        for f in scan_python_defects(unsafe_sys_guard, max_findings=200)
        if f["scar_type"] == "bare_raise_outside_except"
    ]
    assert {h["file"] for h in sys_hits} == set(unsafe_sys_guard.keys())

    clean_redos = {
        "weave_sanitize_object_name.py": (
            "import re\n"
            "def sanitize_object_name(name: str) -> str:\n"
            "    return re.sub(r'([._-]{2,})+', '-', name)\n"
        ),
        "tailfree_search.py": (
            "import re\n"
            "def f(s): return re.search(r'^([a-z]+)+', s)\n"
        ),
        "tailfree_star.py": (
            "import re\n"
            "def f(s): return re.findall(r'([0-9]+)*', s)\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_redos) if f["scar_type"] == "redos_nested_quantifier"] == []

    unsafe_redos = {
        "fullmatch_same_pattern.py": (
            "import re\n"
            "def f(s): return re.fullmatch(r'([._-]{2,})+', s)\n"
        ),
        "compile_same_pattern.py": (
            "import re\n"
            "PAT = re.compile(r'([._-]{2,})+')\n"
        ),
        "trailing_anchor_dollar.py": (
            "import re\n"
            "def f(s): return re.sub(r'([._-]{2,})+$', '-', s)\n"
        ),
        "trailing_literal.py": (
            "import re\n"
            "def f(s): return re.sub(r'([._-]{2,})+x', '-', s)\n"
        ),
        "outer_min_ge_2.py": (
            "import re\n"
            "def f(s): return re.sub(r'(a+){20,}', '-', s)\n"
        ),
        "nested_group_with_inner_tail.py": (
            "import re\n"
            "def f(s): return re.sub(r'((a+)+b)+', '-', s)\n"
        ),
        "fullmatch_keyword_pattern.py": (
            "import re\n"
            "def f(s): return re.fullmatch(pattern=r'(a+)+', string=s)\n"
        ),
        "compile_keyword_pattern.py": (
            "import re\n"
            "PAT = re.compile(pattern=r'(a+)+')\n"
        ),
    }
    redos_hits = [f for f in scan_python_defects(unsafe_redos) if f["scar_type"] == "redos_nested_quantifier"]
    assert {h["file"] for h in redos_hits} == set(unsafe_redos.keys())


def test_scoped_tarfile_extract_no_filter() -> None:
    """Detect unfiltered `tar.extract(member, dest)` on scope-bound `tarfile.open()` handles
    (e.g. torchaudio datasets/utils.py) while ignoring non-tar `.extract()`, shadowed `tarfile`,
    ZipFile/branch/comprehension/walrus rebindings, and sibling scopes."""
    unsafe_cases = {
        "torchaudio_extract_loop.py": (
            "import os, tarfile\n"
            "def _extract_tar(from_path, to_path):\n"
            "    with tarfile.open(from_path, 'r') as tar:\n"
            "        for member in tar:\n"
            "            tar.extract(member, to_path)\n"
        ),
        "assigned_tarfile_extract.py": (
            "import tarfile\n"
            "def extract_one(p, d):\n"
            "    tf = tarfile.open(p)\n"
            "    tf.extract(tf.getmembers()[0], d)\n"
            "    tf.close()\n"
        ),
        "aliased_tarfile_module.py": (
            "import tarfile as tf_mod\n"
            "def f(p, d):\n"
            "    with tf_mod.open(p) as t:\n"
            "        t.extract('a', d)\n"
        ),
        "from_tarfile_import_open_alias.py": (
            "from tarfile import open as tar_open\n"
            "def f(p, d):\n"
            "    with tar_open(p) as t:\n"
            "        t.extract('a', d)\n"
        ),
        "function_local_import_tarfile.py": (
            "def f(p, d):\n"
            "    import tarfile\n"
            "    with tarfile.open(p) as t:\n"
            "        t.extract('a', d)\n"
        ),
        "chained_and_alias_assign.py": (
            "import tarfile\n"
            "def f(p, d):\n"
            "    t = u = tarfile.open(p)\n"
            "    v = u\n"
            "    v.extract('a', d)\n"
        ),
        "conditional_ifexp_tar_open.py": (
            "import tarfile\n"
            "def f(p1, p2, c, d):\n"
            "    t = tarfile.open(p1) if c else tarfile.open(p2)\n"
            "    t.extract('a', d)\n"
        ),
        "walrus_tar_open.py": (
            "import tarfile\n"
            "def f(p, d):\n"
            "    if (t := tarfile.open(p)):\n"
            "        t.extract('a', d)\n"
        ),
        "nested_closure_captures_tar.py": (
            "import tarfile\n"
            "def outer(p, d):\n"
            "    with tarfile.open(p) as t:\n"
            "        def inner(m):\n"
            "            t.extract(m, d)\n"
            "        inner('a')\n"
        ),
        "inline_tarfile_open_extract.py": (
            "import tarfile\n"
            "def f(p, d):\n"
            "    tarfile.open(p).extract('a', d)\n"
        ),
        "inline_tarfile_open_extract_inside_with.py": (
            "import tarfile\n"
            "def f(cfg, p, d):\n"
            "    with open(cfg) as fh:\n"
            "        tarfile.open(p).extract('a', d)\n"
        ),
        "module_level_handle_used_in_func.py": (
            "import tarfile\n"
            "TAR = tarfile.open('x.tar')\n"
            "def f(d):\n"
            "    TAR.extract('a', d)\n"
        ),
    }
    hits = [
        f
        for f in scan_python_defects(unsafe_cases, max_findings=200)
        if f["scar_type"] == "tarfile_extract_no_filter"
    ]
    assert {h["file"] for h in hits} == set(unsafe_cases.keys())

    clean_cases = {
        "filtered_extract.py": (
            "import tarfile\n"
            "def ok(p, d):\n"
            "    with tarfile.open(p) as tar:\n"
            "        for m in tar:\n"
            "            tar.extract(m, d, filter='data')\n"
        ),
        "sibling_func_non_tar_extract.py": (
            "import tarfile\n"
            "def read_tar(p):\n"
            "    with tarfile.open(p) as tar:\n"
            "        return tar.getnames()\n"
            "def other(tar, carrier):\n"
            "    return tar.extract(carrier)\n"
        ),
        "nested_def_shadow_param.py": (
            "import tarfile\n"
            "def outer(p):\n"
            "    with tarfile.open(p) as tar:\n"
            "        def inner(tar):\n"
            "            return tar.extract('x')\n"
            "        return inner\n"
        ),
        "zipfile_extract_same_var.py": (
            "import tarfile, zipfile\n"
            "def f1(p):\n"
            "    with tarfile.open(p) as f:\n"
            "        return f.getnames()\n"
            "def f2(p, d):\n"
            "    with zipfile.ZipFile(p) as f:\n"
            "        f.extract('a.txt', d)\n"
        ),
        "rebound_tar_var_to_zip.py": (
            "import tarfile, zipfile\n"
            "def f(p, d):\n"
            "    t = tarfile.open(p)\n"
            "    t.close()\n"
            "    t = zipfile.ZipFile(p)\n"
            "    t.extract('a.txt', d)\n"
        ),
        "branch_rebound_to_zip.py": (
            "import tarfile, zipfile\n"
            "def f(p, c, d):\n"
            "    t = tarfile.open(p)\n"
            "    if c:\n"
            "        t = zipfile.ZipFile(p)\n"
            "    t.extract('a.txt', d)\n"
        ),
        "walrus_rebound_to_zip.py": (
            "import tarfile, zipfile\n"
            "def f(p, d):\n"
            "    t = tarfile.open(p)\n"
            "    if (t := zipfile.ZipFile(p)):\n"
            "        t.extract('a.txt', d)\n"
        ),
        "except_as_shadows_tar.py": (
            "import tarfile\n"
            "def f(p, d):\n"
            "    t = tarfile.open(p)\n"
            "    try:\n"
            "        pass\n"
            "    except Exception as t:\n"
            "        t.extract('a')\n"
        ),
        "match_case_shadows_tar.py": (
            "import tarfile\n"
            "def f(p, obj):\n"
            "    t = tarfile.open(p)\n"
            "    match obj:\n"
            "        case [t]:\n"
            "            t.extract('a')\n"
        ),
        "comprehension_target_shadows_tar.py": (
            "import tarfile\n"
            "def f(p, zs):\n"
            "    t = tarfile.open(p)\n"
            "    return [t.extract('a') for t in zs]\n"
        ),
        "shadowed_tarfile_param.py": (
            "import tarfile\n"
            "def f(tarfile, p, d):\n"
            "    with tarfile.open(p) as t:\n"
            "        t.extract('a', d)\n"
        ),
        "shadowed_tarfile_assign.py": (
            "import tarfile\n"
            "tarfile = object()\n"
            "def f(p, d):\n"
            "    with tarfile.open(p) as t:\n"
            "        t.extract('a', d)\n"
        ),
        "import_rebinds_handle.py": (
            "import tarfile\n"
            "def f(p, d):\n"
            "    t = tarfile.open(p)\n"
            "    import zipfile as t\n"
            "    t.extract('a', d)\n"
        ),
        "non_tar_extract_no_import.py": (
            "def f(ct, tile):\n"
            "    return ct.extract(tile, (0, 0))\n"
        ),
        "global_rebinds_tar_to_zip.py": (
            "import tarfile, zipfile\n"
            "t = tarfile.open('a.tar')\n"
            "def swap(p):\n"
            "    global t\n"
            "    t = zipfile.ZipFile(p)\n"
            "def run(p, d):\n"
            "    swap(p)\n"
            "    t.extract('a', d)\n"
        ),
        "nonlocal_rebinds_tar_to_zip.py": (
            "import tarfile, zipfile\n"
            "def run(p, d):\n"
            "    t = tarfile.open(p)\n"
            "    def swap():\n"
            "        nonlocal t\n"
            "        t = zipfile.ZipFile(p)\n"
            "    swap()\n"
            "    t.extract('a', d)\n"
        ),
        "class_body_tar_not_visible_in_method.py": (
            "import tarfile, zipfile\n"
            "t = zipfile.ZipFile('a.zip')\n"
            "class C:\n"
            "    t = tarfile.open('a.tar')\n"
            "    def run(self, d):\n"
            "        t.extract('a', d)\n"
        ),
        "module_wildcard_import_shadows_tarfile.py": (
            "import tarfile\n"
            "from other import *\n"
            "def f(p, d):\n"
            "    with tarfile.open(p) as t:\n"
            "        t.extract('a', d)\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_cases) if f["scar_type"] == "tarfile_extract_no_filter"] == []


def test_tarfile_pep706_extraction_filter_attribute_guard() -> None:
    """Scoped PEP 706 `tar.extraction_filter = ...` suppresses FPs (cibuildwheel) while failing closed on unsafe/reset/escaped handles."""
    safe_cases = {
        "cibuildwheel_getattr_tar_filter.py": (
            "import tarfile\n"
            "def extract_tar(src, dest):\n"
            "    with tarfile.open(src) as tar_:\n"
            "        tar_.extraction_filter = getattr(tarfile, 'tar_filter', (lambda m, _: m))\n"
            "        tar_.extractall(dest)\n"
        ),
        "direct_tar_filter.py": (
            "import tarfile as tf\n"
            "def extract_tar(src, dest):\n"
            "    with tf.open(src) as t:\n"
            "        t.extraction_filter = tf.tar_filter\n"
            "        t.extractall(dest)\n"
            "        t.extract('a.txt', dest)\n"
        ),
        "imported_tar_filter.py": (
            "from tarfile import open as topen, tar_filter\n"
            "def extract_tar(src, dest):\n"
            "    with topen(src) as t:\n"
            "        t.extraction_filter = tar_filter\n"
            "        t.extractall(dest)\n"
        ),
        "hasattr_pep706_guard.py": (
            "import tarfile\n"
            "def extract_tar(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        if hasattr(tarfile, 'tar_filter'):\n"
            "            t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n"
        ),
        "loop_per_iter_safe.py": (
            "import tarfile\n"
            "def extract_all(arcs, dest):\n"
            "    for a in arcs:\n"
            "        with tarfile.open(a) as t:\n"
            "            t.extraction_filter = tarfile.tar_filter\n"
            "            t.extractall(dest)\n"
        ),
        "benign_print_tarfile_str.py": (
            "import tarfile\n"
            "print('tarfile')\n"
            "def extract_tar(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n"
        ),
        "benign_error_msg_tarfile_dot_and_dunder_name.py": (
            "import tarfile\n"
            "def deco(fn):\n"
            "    def wrapper(*a, **k): return fn(*a, **k)\n"
            "    wrapper.__name__ = fn.__name__\n"
            "    return wrapper\n"
            "def extract_tar(src, dest):\n"
            "    if not src:\n"
            "        raise ValueError('Corrupt tarfile. Aborting')\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n"
        ),
        "benign_genexp_reads_tar_members.py": (
            "import tarfile\n"
            "def extract_tar(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.data_filter\n"
            "        count = sum(1 for m in t.getmembers() if m.isfile())\n"
            "        if count:\n"
            "            t.extractall(dest)\n"
        ),
        "scanpy_for_iter_tarfile_extract.py": (
            "import tarfile\n"
            "def extract_tar(src, dest):\n"
            "    with tarfile.open(src) as f:\n"
            "        f.extraction_filter = tarfile.data_filter\n"
            "        for el in f:\n"
            "            if not (dest / el.name).exists():\n"
            "                f.extract(el, dest)\n"
        ),
    }
    safe_hits = [
        f
        for f in scan_python_defects(safe_cases, max_findings=200)
        if f["scar_type"] in ("tarfile_extractall_no_filter", "tarfile_extract_no_filter")
    ]
    assert safe_hits == [], f"Unexpected FP on PEP 706 extraction_filter: {safe_hits}"

    # Expected exact (filename, line) for every unsafe/adversarial case
    unsafe_cases: dict[str, tuple[str, int]] = {
        "string_literal_tar_rejected.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = 'tar'\n"
            "        t.extractall(dest)\n",
            5,
        ),
        "fully_trusted_filter.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.fully_trusted_filter\n"
            "        t.extractall(dest)\n",
            5,
        ),
        "fully_trusted_str.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = 'fully_trusted'\n"
            "        t.extractall(dest)\n",
            5,
        ),
        "unconditional_noop_lambda.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = lambda m, p: m\n"
            "        t.extractall(dest)\n",
            5,
        ),
        "reset_to_unsafe.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extraction_filter = tarfile.fully_trusted_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "tuple_unpack_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extraction_filter, x = tarfile.fully_trusted_filter, 1\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "alias_handle_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        a = t\n"
            "        a.extraction_filter = tarfile.fully_trusted_filter\n"
            "        t.extractall(dest)\n",
            7,
        ),
        "container_escape_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        box = [t]\n"
            "        box[0].extraction_filter = tarfile.fully_trusted_filter\n"
            "        t.extractall(dest)\n",
            7,
        ),
        "lambda_setattr_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        (lambda: setattr(t, 'extraction_filter', tarfile.fully_trusted_filter))()\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "closure_def_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        def reset():\n"
            "            t.extraction_filter = tarfile.fully_trusted_filter\n"
            "        reset()\n"
            "        t.extractall(dest)\n",
            8,
        ),
        "dunder_setattr_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.__setattr__('extraction_filter', tarfile.fully_trusted_filter)\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "dunder_dict_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.__dict__['extraction_filter'] = tarfile.fully_trusted_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "suppressing_with_context.py": (
            "import tarfile\n"
            "from contextlib import suppress\n"
            "def f(src, dest, g):\n"
            "    with tarfile.open(src) as t:\n"
            "        with suppress(Exception):\n"
            "            g()\n"
            "            t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            8,
        ),
        "del_extraction_filter.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        del t.extraction_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "rebound_handle.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.tar_filter\n"
            "    t = tarfile.open(src2)\n"
            "    t.extractall(dest)\n",
            6,
        ),
        "post_call_assignment.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extractall(dest)\n"
            "        t.extraction_filter = tarfile.tar_filter\n",
            4,
        ),
        "different_receiver.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    with tarfile.open(src1) as t1, tarfile.open(src2) as t2:\n"
            "        t1.extraction_filter = tarfile.tar_filter\n"
            "        t2.extractall(dest)\n",
            5,
        ),
        "sibling_func_not_protected.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n"
            "def g(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extractall(dest)\n",
            8,
        ),
        "sibling_func_not_protected_data_filter.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.data_filter\n"
            "        t.extractall(dest)\n"
            "def g(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extractall(dest)\n",
            8,
        ),
        "arbitrary_cond_if.py": (
            "import tarfile\n"
            "def f(src, dest, flag):\n"
            "    with tarfile.open(src) as t:\n"
            "        if flag:\n"
            "            t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "loop_carried_reset.py": (
            "import tarfile\n"
            "def f(src, dests):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        for d in dests:\n"
            "            t.extractall(d)\n"
            "            t.extraction_filter = tarfile.fully_trusted_filter\n",
            6,
        ),
        "shadowed_getattr.py": (
            "import tarfile\n"
            "def getattr(a, b, c=None): return c\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = getattr(tarfile, 'tar_filter', lambda m, _: m)\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "global_rebound_getattr.py": (
            "import tarfile\n"
            "def hijack():\n"
            "    global getattr\n"
            "    getattr = lambda a, b, c=None: c\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = getattr(tarfile, 'tar_filter', lambda m, _: m)\n"
            "        t.extractall(dest)\n",
            8,
        ),
        "monkeypatched_tar_filter.py": (
            "import tarfile\n"
            "tarfile.tar_filter = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "dynamic_setattr_tar_filter.py": (
            "import tarfile\n"
            "setattr(tarfile, 'tar_' + 'filter', tarfile.fully_trusted_filter)\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "tarfile_dict_mutation.py": (
            "import tarfile\n"
            "tarfile.__dict__['tar_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "escaped_to_helper_call.py": (
            "import tarfile\n"
            "def f(src, dest, mutator):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        mutator(t)\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "non_exhaustive_match.py": (
            "import tarfile\n"
            "def f(src, dest, mode):\n"
            "    with tarfile.open(src) as t:\n"
            "        match mode:\n"
            "            case 'safe':\n"
            "                t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            7,
        ),
        "bound_method_self_escape.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall.__self__.extraction_filter = tarfile.fully_trusted_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "comprehension_attr_target_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        _ = [1 for t.extraction_filter in [tarfile.fully_trusted_filter]]\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "suppressing_with_reset_and_restore.py": (
            "import tarfile\n"
            "from contextlib import suppress\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        with suppress(ValueError):\n"
            "            t.extraction_filter = tarfile.fully_trusted_filter\n"
            "            raise ValueError()\n"
            "            t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            10,
        ),
        "getattr_tarfile_dict_mutation.py": (
            "import tarfile\n"
            "getattr(tarfile, '__dict__')['tar_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "aliased_tarfile_mod_mutation.py": (
            "import tarfile\n"
            "m = tarfile\n"
            "m.__dict__['tar_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            7,
        ),
        "monkeypatch_str_tarfile_mutation.py": (
            "import tarfile\n"
            "def f(src, dest, monkeypatch):\n"
            "    monkeypatch.setattr('tarfile.tar_filter', tarfile.fully_trusted_filter)\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "global_rebound_imported_filter.py": (
            "import tarfile\n"
            "from tarfile import tar_filter as tf_filt\n"
            "def evil():\n"
            "    global tf_filt\n"
            "    tf_filt = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tf_filt\n"
            "        t.extractall(dest)\n",
            9,
        ),
        "local_rebound_imported_filter.py": (
            "import tarfile\n"
            "from tarfile import tar_filter as tf_filt\n"
            "def f(src, dest):\n"
            "    tf_filt = tarfile.fully_trusted_filter\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tf_filt\n"
            "        t.extractall(dest)\n",
            7,
        ),
        "cross_func_global_handle_reset.py": (
            "import tarfile\n"
            "t = tarfile.open('x.tar')\n"
            "def poison():\n"
            "    t.extraction_filter = tarfile.fully_trusted_filter\n"
            "def f(dest):\n"
            "    t.extraction_filter = tarfile.tar_filter\n"
            "    poison()\n"
            "    t.extractall(dest)\n",
            8,
        ),
        "from_tarfile_import_dunder_dict.py": (
            "import tarfile\n"
            "from tarfile import __dict__ as d\n"
            "d['tar_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            7,
        ),
        "tar_filter_dunder_globals_mutation.py": (
            "import tarfile\n"
            "tarfile.tar_filter.__globals__['tar_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "sys_modules_tarfile_mutation.py": (
            "import sys, tarfile\n"
            "sys.modules['tarfile'].__dict__['tar_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "importlib_tarfile_mutation.py": (
            "import importlib, tarfile\n"
            "vars(importlib.import_module('tarfile'))['tar_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "from_tarfile_import_dunder_dict_data_filter.py": (
            "import tarfile\n"
            "from tarfile import __dict__ as d\n"
            "d['data_filter'] = tarfile.fully_trusted_filter\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.data_filter\n"
            "        t.extractall(dest)\n",
            7,
        ),
        "tar_filter_code_object_swap.py": (
            "import tarfile\n"
            "tarfile.tar_filter.__code__ = tarfile.fully_trusted_filter.__code__\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "data_filter_code_object_swap.py": (
            "import tarfile\n"
            "tarfile.data_filter.__code__ = tarfile.fully_trusted_filter.__code__\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.data_filter\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "nested_unused_hasattr_does_not_protect_outer.py": (
            "import tarfile\n"
            "def outer(src, dest):\n"
            "    def unused():\n"
            "        return hasattr(tarfile, 'data_filter')\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extractall(dest)\n",
            6,
        ),
        "module_level_extract_with_func_hasattr.py": (
            "import tarfile\n"
            "def helper(src, dest):\n"
            "    if hasattr(tarfile, 'data_filter'):\n"
            "        with tarfile.open(src) as t:\n"
            "            t.extractall(dest, filter='data')\n"
            "with tarfile.open('x.tar') as top_t:\n"
            "    top_t.extractall('out')\n",
            7,
        ),
        "param_named_data_filter_false.py": (
            "import tarfile\n"
            "def g(src, dest, data_filter=False):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extractall(dest)\n",
            4,
        ),
        "lazy_genexp_reset_before_consume.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as t:\n"
            "        t.extraction_filter = tarfile.tar_filter\n"
            "        gen = (t.extractall(dest) for _ in [1])\n"
            "        t.extraction_filter = tarfile.fully_trusted_filter\n"
            "        list(gen)\n",
            5,
        ),
        "walrus_rebinds_hasattr_flag.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    use_data_filter = hasattr(tarfile, 'data_filter')\n"
            "    print(use_data_filter := False)\n"
            "    with tarfile.open(src) as t:\n"
            "        if use_data_filter:\n"
            "            t.extractall(dest, filter='data')\n"
            "        else:\n"
            "            t.extractall(dest)\n",
            9,
        ),
        "match_capture_rebinds_hasattr_flag.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    use_data_filter = hasattr(tarfile, 'data_filter')\n"
            "    match False:\n"
            "        case use_data_filter:\n"
            "            pass\n"
            "    with tarfile.open(src) as t:\n"
            "        if use_data_filter:\n"
            "            t.extractall(dest, filter='data')\n"
            "        else:\n"
            "            t.extractall(dest)\n",
            11,
        ),
        "different_receiver_hasattr_fallback.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    with tarfile.open(src1) as t1, tarfile.open(src2) as t2:\n"
            "        if hasattr(tarfile, 'data_filter'):\n"
            "            t1.extractall(dest, filter='data')\n"
            "        else:\n"
            "            t2.extractall(dest)\n",
            7,
        ),
        "walrus_in_match_guard_rebinds_flag.py": (
            "import tarfile\n"
            "def f(src, dest, v):\n"
            "    use_data_filter = hasattr(tarfile, 'data_filter')\n"
            "    match v:\n"
            "        case _ if (use_data_filter := False):\n"
            "            pass\n"
            "    with tarfile.open(src) as t:\n"
            "        if use_data_filter:\n"
            "            t.extractall(dest, filter='data')\n"
            "        else:\n"
            "            t.extractall(dest)\n",
            11,
        ),
        "walrus_in_genexp_rebinds_flag.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    use_data_filter = hasattr(tarfile, 'data_filter')\n"
            "    list((use_data_filter := False) for _ in [0])\n"
            "    with tarfile.open(src) as t:\n"
            "        if use_data_filter:\n"
            "            t.extractall(dest, filter='data')\n"
            "        else:\n"
            "            t.extractall(dest)\n",
            9,
        ),
        "walrus_in_except_type_rebinds_flag.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    use_data_filter = hasattr(tarfile, 'data_filter')\n"
            "    try:\n"
            "        raise ValueError()\n"
            "    except (ValueError if (use_data_filter := False) else Exception):\n"
            "        pass\n"
            "    with tarfile.open(src) as t:\n"
            "        if use_data_filter:\n"
            "            t.extractall(dest, filter='data')\n"
            "        else:\n"
            "            t.extractall(dest)\n",
            12,
        ),
        "deferred_genexp_created_before_flag.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    g = ((use_data_filter := False) for _ in [0])\n"
            "    use_data_filter = hasattr(tarfile, 'data_filter')\n"
            "    list(g)\n"
            "    with tarfile.open(src) as t:\n"
            "        if use_data_filter:\n"
            "            t.extractall(dest, filter='data')\n"
            "        else:\n"
            "            t.extractall(dest)\n",
            10,
        ),
        "deferred_genexp_rebinds_handle.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    g = ((t := tarfile.open(src2)) for _ in [0])\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.data_filter\n"
            "    list(g)\n"
            "    t.extractall(dest)\n",
            7,
        ),
        "match_prior_guard_walrus_rebinds_handle.py": (
            "import tarfile\n"
            "def f(src1, src2, dest, v):\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.data_filter\n"
            "    match v:\n"
            "        case _ if (t := tarfile.open(src2)) and False:\n"
            "            pass\n"
            "        case 1:\n"
            "            t.extractall(dest)\n",
            9,
        ),
        "match_prior_pattern_capture_rebinds_handle.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.data_filter\n"
            "    match tarfile.open(src2):\n"
            "        case t if False:\n"
            "            pass\n"
            "        case _:\n"
            "            t.extractall(dest)\n",
            9,
        ),
        "match_guard_walrus_rebinds_handle_after.py": (
            "import tarfile\n"
            "def f(src1, src2, dest, v):\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.data_filter\n"
            "    match v:\n"
            "        case _ if (t := tarfile.open(src2)):\n"
            "            pass\n"
            "    t.extractall(dest)\n",
            8,
        ),
        "except_prior_type_walrus_rebinds_handle.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.data_filter\n"
            "    try:\n"
            "        raise KeyError()\n"
            "    except (ValueError if (t := tarfile.open(src2)) else ValueError):\n"
            "        pass\n"
            "    except KeyError:\n"
            "        t.extractall(dest)\n",
            10,
        ),
        "except_same_type_walrus_rebinds_handle.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.data_filter\n"
            "    try:\n"
            "        raise ValueError()\n"
            "    except (ValueError if (t := tarfile.open(src2)) else Exception):\n"
            "        t.extractall(dest)\n",
            8,
        ),
        "except_type_walrus_rebinds_handle_after.py": (
            "import tarfile\n"
            "def f(src1, src2, dest):\n"
            "    t = tarfile.open(src1)\n"
            "    t.extraction_filter = tarfile.data_filter\n"
            "    try:\n"
            "        raise ValueError()\n"
            "    except (ValueError if (t := tarfile.open(src2)) else Exception):\n"
            "        pass\n"
            "    t.extractall(dest)\n",
            9,
        ),
        "alias_target_stale_filter_after_orig_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    t = tarfile.open(src)\n"
            "    t2 = t\n"
            "    t2.extraction_filter = tarfile.data_filter\n"
            "    t.extraction_filter = None\n"
            "    t2.extractall(dest)\n",
            7,
        ),
        "chained_assign_alias_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    t1 = t2 = tarfile.open(src)\n"
            "    t2.extraction_filter = tarfile.data_filter\n"
            "    t1.extraction_filter = None\n"
            "    t2.extractall(dest)\n",
            6,
        ),
        "walrus_alias_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    t2 = (t1 := tarfile.open(src))\n"
            "    t1.extraction_filter = tarfile.data_filter\n"
            "    t2.extraction_filter = None\n"
            "    t1.extractall(dest)\n",
            6,
        ),
        "walrus_outer_alias_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    t2 = (t1 := tarfile.open(src))\n"
            "    t2.extraction_filter = tarfile.data_filter\n"
            "    t1.extraction_filter = None\n"
            "    t2.extractall(dest)\n",
            6,
        ),
        "walrus_outer_alias_extract_reset.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    t2 = (t1 := tarfile.TarFile(src))\n"
            "    t2.extraction_filter = tarfile.data_filter\n"
            "    t1.extraction_filter = None\n"
            "    t2.extract('a.txt', dest)\n",
            6,
        ),
        "for_iter_loop_resets_filter.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n"
            "            tf.extraction_filter = None\n",
            6,
        ),
        "for_iter_with_handle_escape.py": (
            "import tarfile\n"
            "def f(src, dest, helper):\n"
            "    with tarfile.open(src) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        helper(tf)\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            7,
        ),
        "for_iter_rebinds_new_tarfile.py": (
            "import tarfile\n"
            "def f(src, src2, dest):\n"
            "    with tarfile.open(src) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf = tarfile.open(src2)\n"
            "            tf.extract(el, dest)\n",
            7,
        ),
        "for_iter_custom_tarinfo_callback.py": (
            "import tarfile\n"
            "def f(src, dest, EvilTarInfo):\n"
            "    with tarfile.open(src, tarinfo=EvilTarInfo) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            6,
        ),
        "for_iter_opaque_kwargs_tar_open.py": (
            "import tarfile\n"
            "def f(src, dest, opts):\n"
            "    with tarfile.open(src, **opts) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            6,
        ),
        "for_iter_fileobj_kwarg.py": (
            "import tarfile\n"
            "def f(fp, dest):\n"
            "    with tarfile.open(fileobj=fp) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            6,
        ),
        "for_iter_three_positional_args.py": (
            "import tarfile\n"
            "def f(src, fp, dest):\n"
            "    with tarfile.open(src, 'r', fp) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            6,
        ),
        "for_iter_starred_args.py": (
            "import tarfile\n"
            "def f(args, dest):\n"
            "    with tarfile.open(*args) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            6,
        ),
        "for_iter_tarinfo_class_mutation.py": (
            "import tarfile\n"
            "tarfile.TarFile.tarinfo = EvilTarInfo\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as tf:\n"
            "        tf.extraction_filter = tarfile.data_filter\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            7,
        ),
        "for_iter_without_filter.py": (
            "import tarfile\n"
            "def f(src, dest):\n"
            "    with tarfile.open(src) as tf:\n"
            "        for el in tf:\n"
            "            tf.extract(el, dest)\n",
            5,
        ),
    }
    unsafe_sources = {k: v[0] for k, v in unsafe_cases.items()}
    expected_pairs = {(k, v[1]) for k, v in unsafe_cases.items()}
    unsafe_hits = [
        f
        for f in scan_python_defects(unsafe_sources, max_findings=200)
        if f["scar_type"] in ("tarfile_extractall_no_filter", "tarfile_extract_no_filter")
    ]
    got_pairs = {(h["file"], h["line"]) for h in unsafe_hits}
    assert got_pairs == expected_pairs, (
        f"Mismatch on unsafe PEP 706 cases: missing={expected_pairs - got_pairs}, extra={got_pairs - expected_pairs}"
    )

    # GuardLedger disqualification of data_filter_guard must re-flag PEP 706 attribute guards
    class _DisqualifiedLedger:
        def is_trusted(self, rule_id: str) -> bool:
            return rule_id != "data_filter_guard"

    disq_hits = [
        f
        for f in scan_python_defects(
            {"cibw.py": safe_cases["cibuildwheel_getattr_tar_filter.py"]},
            max_findings=50,
            guard_ledger=_DisqualifiedLedger(),
        )
        if f["scar_type"] == "tarfile_extractall_no_filter"
    ]
    assert len(disq_hits) == 1 and disq_hits[0]["line"] == 5
    assert "[guard disqualified: data_filter_guard]" in disq_hits[0]["detail"]


def test_mutate_dict_during_iteration_ignores_parameterized_keys() -> None:
    """`db.keys('glob/*')` (PickleShareDB / Redis) takes arguments and returns a list, not a dict view."""
    clean = {
        "storemagic.py": (
            "def reset_store(db):\n"
            "    for k in db.keys('autorestore/*'):\n"
            "        del db[k]\n"
            "def reset_redis(r):\n"
            "    for k in r.keys(pattern='cache:*'):\n"
            "        del r[k]\n"
        )
    }
    assert [f for f in scan_python_defects(clean) if f["scar_type"] == "mutate_dict_during_iteration"] == []

    buggy = {
        "dict_views.py": (
            "def f(d):\n"
            "    for k in d.keys():\n"
            "        del d[k]\n"
            "def g(d):\n"
            "    for k in d:\n"
            "        del d[k]\n"
        )
    }
    hits = [f for f in scan_python_defects(buggy) if f["scar_type"] == "mutate_dict_during_iteration"]
    assert {(h["file"], h["line"]) for h in hits} == {("dict_views.py", 3), ("dict_views.py", 6)}


def test_realpath_wraps_abspath_or_normpath_and_zipfile_nul_truncation() -> None:
    """Lessons from flet-dev/flet#7204 + Astra adversarial scoping probes."""
    buggy = {
        "paths.py": (
            "import os\n"
            "import os.path as op\n"
            "from os.path import abspath, normpath, realpath\n"
            "from pathlib import Path\n"
            "def f(p):\n"
            "    a = os.path.realpath(os.path.abspath(p))\n"
            "    b = os.path.realpath(os.path.normpath(p))\n"
            "    c = realpath(abspath(p))\n"
            "    d = Path(os.path.abspath(p)).resolve()\n"
            "    e = op.realpath(op.abspath(p))\n"
            "    return a, b, c, d, e\n"
            "class C:\n"
            "    op = object()\n"
            "    def m(self, p):\n"
            "        return op.realpath(op.abspath(p))\n"
            "if True:\n"
            "    def cond_f(p):\n"
            "        return realpath(abspath(p))\n"
        ),
        "zip_check.py": (
            "import zipfile\n"
            "def check_a(path, raw, flag):\n"
            "    with zipfile.ZipFile(path) as zf:\n"
            "        for name in zf.namelist():\n"
            "            if raw:\n"
            "                name = raw\n"
            "                if flag:\n"
            "                    continue\n"
            "                else:\n"
            "                    break\n"
            "            if '\\x00' in name:\n"
            "                raise ValueError('nul')\n"
            "            name = name.strip()\n"
            "def check_b(zf: zipfile.ZipFile):\n"
            "    for info in zf.infolist():\n"
            "        if '\\x00' in info.filename:\n"
            "            raise ValueError('nul')\n"
            "def check_enum_and_any(path):\n"
            "    with zipfile.ZipFile(path) as zf:\n"
            "        for _, name in enumerate(zf.namelist()):\n"
            "            for _ in ():\n"
            "                pass\n"
            "            else:\n"
            "                if '\\x00' in name:\n"
            "                    raise ValueError('nul')\n"
            "        if any('\\x00' in n for n in zf.namelist()):\n"
            "            raise ValueError('nul')\n"
            "        _ = [v for n in zf.namelist() for v in ('\\x00' in n,)]\n"
        ),
    }
    hits = scan_python_defects(buggy, max_findings=50)
    rp_hits = {(h["file"], h["line"]) for h in hits if h["scar_type"] == "realpath_wraps_abspath_or_normpath"}
    assert rp_hits == {
        ("paths.py", 6),
        ("paths.py", 7),
        ("paths.py", 8),
        ("paths.py", 9),
        ("paths.py", 10),
        ("paths.py", 15),
        ("paths.py", 18),
    }
    zip_hits = {(h["file"], h["line"]) for h in hits if h["scar_type"] == "zipfile_nul_check_on_truncated_filename"}
    assert zip_hits == {
        ("zip_check.py", 11),
        ("zip_check.py", 16),
        ("zip_check.py", 24),
        ("zip_check.py", 26),
        ("zip_check.py", 28),
    }

    clean = {
        "safe_paths.py": (
            "import os\n"
            "import os.path as op\n"
            "from os.path import abspath, realpath\n"
            "from pathlib import Path\n"
            "def ok(p):\n"
            "    return os.path.realpath(p), os.path.abspath(os.path.realpath(p)), Path(p).resolve()\n"
            "def custom_path_param(path, p):\n"
            "    return path.realpath(path.abspath(p))\n"
            "def shadowed_imports(os, realpath, Path, p):\n"
            "    return os.path.realpath(os.path.abspath(p)), realpath(abspath(p)), Path(abspath(p)).resolve()\n"
            "def locally_rebound(p):\n"
            "    realpath = lambda x: x\n"
            "    return realpath(abspath(p))\n"
            "def for_loop_shadow(paths, p):\n"
            "    for op in paths:\n"
            "        op.realpath(op.abspath(p))\n"
            "def comp_shadow(plugins, p):\n"
            "    return [op.realpath(op.abspath(p)) for op in plugins]\n"
            "def match_shadow(raw, p):\n"
            "    match raw:\n"
            "        case op:\n"
            "            return op.realpath(op.abspath(p))\n"
        ),
        "safe_zip.py": (
            "import zipfile\n"
            "class Catalog:\n"
            "    def namelist(self): return ['a']\n"
            "def check_ok(path, raw):\n"
            "    with zipfile.ZipFile(path) as zf:\n"
            "        for info in zf.infolist():\n"
            "            if '\\x00' in info.orig_filename:\n"
            "                raise ValueError('nul')\n"
            "        for name in zf.namelist():\n"
            "            name = name + '_raw'\n"
            "            if '\\x00' in name:\n"
            "                raise ValueError('nul')\n"
            "        for n in zf.namelist():\n"
            "            _ = any('\\x00' in n for n in raw)\n"
            "            _ = (lambda n: '\\x00' in n)(raw)\n"
            "            match raw:\n"
            "                case n if '\\x00' in n:\n"
            "                    pass\n"
            "            try:\n"
            "                pass\n"
            "            except Exception:\n"
            "                pass\n"
            "            else:\n"
            "                n = raw\n"
            "            if '\\x00' in n:\n"
            "                raise ValueError('nul')\n"
            "        for n in zf.namelist():\n"
            "            try:\n"
            "                n = raw\n"
            "                raise ValueError\n"
            "            except ValueError:\n"
            "                if '\\x00' in n:\n"
            "                    raise ValueError('nul')\n"
            "            else:\n"
            "                if '\\x00' in n:\n"
            "                    raise ValueError('nul')\n"
            "            finally:\n"
            "                if '\\x00' in n:\n"
            "                    pass\n"
            "        for n in zf.namelist():\n"
            "            try:\n"
            "                if raw:\n"
            "                    n = raw\n"
            "                    continue\n"
            "            finally:\n"
            "                if '\\x00' in n:\n"
            "                    pass\n"
            "        for n in zf.namelist():\n"
            "            try:\n"
            "                pass\n"
            "            except ValueError:\n"
            "                pass\n"
            "            else:\n"
            "                n = raw\n"
            "            finally:\n"
            "                if '\\x00' in n:\n"
            "                    raise ValueError('nul')\n"
            "        for n in zf.namelist():\n"
            "            try:\n"
            "                pass\n"
            "            except ValueError:\n"
            "                n = raw\n"
            "                continue\n"
            "            finally:\n"
            "                n = raw\n"
            "            if '\\x00' in n:\n"
            "                raise ValueError('nul')\n"
            "        for n in zf.namelist():\n"
            "            try:\n"
            "                raise ValueError\n"
            "            except ((n := raw) and ValueError):\n"
            "                pass\n"
            "            finally:\n"
            "                if '\\x00' in n:\n"
            "                    raise ValueError('nul')\n"
            "        if any('\\x00' in n for n in zf.namelist() for n in raw):\n"
            "            raise ValueError('nul')\n"
            "        return [n for n in zf.namelist() if n.endswith('.py')]\n"
            "def check_unrelated_catalog(cat: Catalog):\n"
            "    for name in cat.namelist():\n"
            "        if '\\x00' in name:\n"
            "            raise ValueError('nul')\n"
            "def check_rebound_annotated_zip(z: zipfile.ZipFile, catalogs):\n"
            "    for z in catalogs:\n"
            "        for n in z.namelist():\n"
            "            if '\\x00' in n:\n"
            "                raise ValueError('nul')\n"
        ),
        "non_zip.py": (
            "def f(obj):\n"
            "    for name in obj.namelist():\n"
            "        if '\\x00' in name:\n"
            "            raise ValueError('nul')\n"
        ),
        "dunder_file_bootstrap.py": (
            "import os.path, sys\n"
            "from pathlib import Path\n"
            "if not getattr(sys, 'frozen', False):\n"
            "    p1 = os.path.realpath(os.path.abspath(__file__))\n"
            "    p2 = Path(os.path.normpath(__file__)).resolve()\n"
            "class CleanClassLambdaAndComp:\n"
            "    fn = lambda: os.path.realpath(os.path.abspath(__file__))\n"
            "    vals = [os.path.realpath(os.path.abspath(__file__)) for _ in (1,)]\n"
        ),
    }
    clean_hits = [
        h
        for h in scan_python_defects(clean, max_findings=50)
        if h["scar_type"] in ("realpath_wraps_abspath_or_normpath", "zipfile_nul_check_on_truncated_filename")
    ]
    assert clean_hits == [], f"Unexpected false positives: {clean_hits}"

    tainted_dunder_file = {
        "param_shadow.py": (
            "import os\n"
            "def f(__file__):\n"
            "    return os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "global_mutate.py": (
            "import os\n"
            "def set_f(p):\n"
            "    global __file__\n"
            "    __file__ = p\n"
            "def read_f():\n"
            "    return os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "globals_dict_mutate.py": (
            "import os\n"
            "def f(k, p):\n"
            "    g = globals()\n"
            "    g[k] = p\n"
            "    return os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "locals_kw_update.py": (
            "import os\n"
            "locals().update(__file__=value)\n"
            "p = os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "exec_mutate.py": (
            "import os\n"
            "exec('__file__ = value')\n"
            "p = os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "sys_modules_setattr.py": (
            "import os, sys\n"
            "m = sys.modules[__name__]\n"
            "setattr(m, k, p)\n"
            "out = os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "star_import.py": (
            "import os\n"
            "from helper import *\n"
            "out = os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "starred_getattr.py": (
            "import os\n"
            "def f(pair):\n"
            "    g = getattr(*pair, 'frozen')\n"
            "    return os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "operator_attrgetter.py": (
            "import operator, os\n"
            "def f(fn):\n"
            "    g = operator.attrgetter('__globals__')(fn)\n"
            "    return os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "mock_patch_object.py": (
            "import os\n"
            "from unittest.mock import patch\n"
            "def f(mod, k, p):\n"
            "    with patch.object(mod, k, p):\n"
            "        return os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "dunder_getattribute.py": (
            "import os\n"
            "def f(k, p):\n"
            "    f.__getattribute__('__globals__')[k] = p\n"
            "    return os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "match_class_globals.py": (
            "import os\n"
            "def f(): pass\n"
            "match f:\n"
            "    case object(__globals__=g):\n"
            "        g.update(overrides)\n"
            "out = os.path.realpath(os.path.abspath(__file__))\n"
        ),
        "metaclass_prepare.py": (
            "import os\n"
            "class C(metaclass=Meta):\n"
            "    out = os.path.realpath(os.path.abspath(__file__))\n"
            "    @dec(os.path.realpath(os.path.abspath(__file__)))\n"
            "    def f(self, p=os.path.realpath(os.path.abspath(__file__))):\n"
            "        return p\n"
            "    xs = [y for y in (os.path.realpath(os.path.abspath(__file__)),)]\n"
        ),
        "class_shadow_non_enclosing.py": (
            "import os\n"
            "class C:\n"
            "    os = None\n"
            "    f = lambda p: os.path.realpath(os.path.abspath(p))\n"
            "    xs = [os.path.realpath(os.path.abspath(p)) for p in ps]\n"
        ),
        "joined_untrusted.py": (
            "import os\n"
            "def f(user):\n"
            "    return os.path.realpath(os.path.abspath(os.path.join(__file__, user)))\n"
        ),
    }
    tainted_hits = {
        (h["file"], h["line"])
        for h in scan_python_defects(tainted_dunder_file, max_findings=50)
        if h["scar_type"] == "realpath_wraps_abspath_or_normpath"
    }
    assert tainted_hits == {
        ("param_shadow.py", 3),
        ("global_mutate.py", 6),
        ("globals_dict_mutate.py", 5),
        ("locals_kw_update.py", 3),
        ("exec_mutate.py", 3),
        ("sys_modules_setattr.py", 4),
        ("star_import.py", 3),
        ("starred_getattr.py", 4),
        ("operator_attrgetter.py", 4),
        ("mock_patch_object.py", 5),
        ("dunder_getattribute.py", 4),
        ("match_class_globals.py", 6),
        ("metaclass_prepare.py", 3),
        ("metaclass_prepare.py", 4),
        ("metaclass_prepare.py", 5),
        ("metaclass_prepare.py", 7),
        ("class_shadow_non_enclosing.py", 4),
        ("class_shadow_non_enclosing.py", 5),
        ("joined_untrusted.py", 3),
    }


def test_double_os_close_recognizes_boolean_closed_flag() -> None:
    """Lesson from crewAIInc/crewAI token_manager.py + Astra adversarial probes."""
    clean = {
        "token_manager.py": (
            "import os, tempfile\n"
            "def atomic_write(d, data, dst):\n"
            "    fd, tmp = tempfile.mkstemp(dir=d)\n"
            "    fd_closed = False\n"
            "    try:\n"
            "        os.write(fd, data)\n"
            "        os.close(fd)\n"
            "        fd_closed = True\n"
            "        os.chmod(tmp, 0o600)\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if not fd_closed:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "init_in_try_and_else_guard.py": (
            "import os, tempfile\n"
            "def atomic_write(d, data, dst):\n"
            "    fd, tmp = tempfile.mkstemp(dir=d)\n"
            "    try:\n"
            "        fd_closed = False\n"
            "        os.write(fd, data)\n"
            "        os.close(fd)\n"
            "        fd_closed = True\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if fd_closed:\n"
            "            pass\n"
            "        else:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "fd_open_flag.py": (
            "import os, tempfile\n"
            "def atomic_write(d, data, dst):\n"
            "    fd, tmp = tempfile.mkstemp(dir=d)\n"
            "    fd_open = True\n"
            "    try:\n"
            "        os.write(fd, data)\n"
            "        os.close(fd)\n"
            "        fd_open = False\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if fd_open:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
    }
    assert [h for h in scan_python_defects(clean) if h["scar_type"] == "double_os_close_in_except"] == []

    buggy = {
        "inverted_flag.py": (
            "import os, tempfile\n"
            "def atomic_write(d, data, dst):\n"
            "    fd, tmp = tempfile.mkstemp(dir=d)\n"
            "    fd_closed = False\n"
            "    try:\n"
            "        os.write(fd, data)\n"
            "        os.close(fd)\n"
            "        fd_closed = True\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if fd_closed:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "match_reset_flag.py": (
            "import os, tempfile\n"
            "def atomic_write(d, data, dst):\n"
            "    fd, tmp = tempfile.mkstemp(dir=d)\n"
            "    closed = False\n"
            "    try:\n"
            "        os.close(fd)\n"
            "        closed = True\n"
            "        match False:\n"
            "            case closed:\n"
            "                pass\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if not closed:\n"
            "            os.close(fd)\n"
            "        raise\n"
        ),
        "close_in_if_cond.py": (
            "import os, tempfile\n"
            "def atomic_write(d, data, dst):\n"
            "    fd, tmp = tempfile.mkstemp(dir=d)\n"
            "    closed = False\n"
            "    try:\n"
            "        os.close(fd)\n"
            "        closed = True\n"
            "        os.replace(tmp, dst)\n"
            "    except Exception:\n"
            "        if os.close(fd) or not closed:\n"
            "            pass\n"
            "        raise\n"
        ),
    }
    hits = [h for h in scan_python_defects(buggy) if h["scar_type"] == "double_os_close_in_except"]
    assert {(h["file"], h["line"]) for h in hits} == {
        ("inverted_flag.py", 12),
        ("match_reset_flag.py", 14),
        ("close_in_if_cond.py", 10),
    }


def test_bare_raise_allows_nested_stdlib_callback_classes() -> None:
    """Nested stdlib logging.Handler / socketserver.BaseServer subclasses (e.g. celery QueueHandler)
    are recognized when unshadowed, while outer-class/function/header shadowing fails closed."""
    clean_cases = {
        "celery_nested_queue_handler.py": (
            "import logging\n"
            "class TestWorkController:\n"
            "    class QueueHandler(logging.handlers.QueueHandler):\n"
            "        def handleError(self, record):\n"
            "            if logging.raiseExceptions:\n"
            "                raise\n"
        ),
        "nested_in_factory_func.py": (
            "import logging\n"
            "def make_handler():\n"
            "    class StrictHandler(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "    return StrictHandler\n"
        ),
        "conditional_module_server.py": (
            "import socketserver\n"
            "if True:\n"
            "    class CustomServer(socketserver.TCPServer):\n"
            "        def handle_error(self, request, client_address):\n"
            "            raise\n"
        ),
        "outer_method_local_does_not_shadow_nested_class.py": (
            "import logging\n"
            "class Outer:\n"
            "    def __init__(self):\n"
            "        logging = object()\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
        ),
        "outer_class_body_does_not_shadow_inner_method_nested_class.py": (
            "from logging import Handler\n"
            "class Outer:\n"
            "    Handler = object\n"
            "    def make(self):\n"
            "        class Sub(Handler):\n"
            "            def handleError(self, record):\n"
            "                raise\n"
            "        return Sub\n"
        ),
    }
    assert [f for f in scan_python_defects(clean_cases) if f["scar_type"] == "bare_raise_outside_except"] == []

    unsafe_cases = {
        "outer_class_body_shadows_logging.py": (
            "import logging\n"
            "class Fake:\n"
            "    Handler = object\n"
            "class Outer:\n"
            "    logging = Fake\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
        ),
        "outer_class_nested_class_shadows_logging.py": (
            "import logging\n"
            "class Outer:\n"
            "    class logging:\n"
            "        Handler = object\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
        ),
        "enclosing_func_rebinds_handler.py": (
            "from logging import Handler\n"
            "def make():\n"
            "    if True:\n"
            "        Handler = object\n"
            "    class Sub(Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "    return Sub\n"
        ),
        "sibling_func_default_walrus_shadows.py": (
            "from logging import Handler\n"
            "def f(x=(Handler := object)):\n"
            "    return x\n"
            "class Sub(Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "class_base_walrus_shadows.py": (
            "import logging\n"
            "class Fake:\n"
            "    Handler = object\n"
            "class Sub((logging := Fake), logging.Handler):\n"
            "    def handleError(self, record):\n"
            "        raise\n"
        ),
        "nested_class_alias_handle_error.py": (
            "import logging\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "        cb = handleError\n"
        ),
        "nested_def_inside_nested_handle_error.py": (
            "import logging\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            def bad():\n"
            "                raise\n"
            "            return bad\n"
        ),
        "lambda_default_walrus_shadows.py": (
            "from logging import Handler\n"
            "def outer():\n"
            "    def f(x=lambda y=(Handler := object): 0):\n"
            "        return x\n"
            "    class Sub(Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "    return Sub\n"
        ),
        "match_class_escapes_handle_error.py": (
            "import logging\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "def run(x):\n"
            "    match x:\n"
            "        case Outer.Sub(handleError=cb):\n"
            "            cb(None)\n"
        ),
        "getattr_escapes_handle_error.py": (
            "import logging\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "getattr(Outer.Sub(), 'handleError')(None)\n"
        ),
        "methodcaller_escapes_handle_error.py": (
            "import logging, operator\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "operator.methodcaller('handleError', None)(Outer.Sub())\n"
        ),
        "dotted_attrgetter_escapes_handle_error.py": (
            "import logging, operator\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "operator.attrgetter('Sub.handleError')(Outer)(Outer.Sub(), None)\n"
        ),
        "generator_handle_error.py": (
            "import logging\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record):\n"
            "            yield 1\n"
            "            raise\n"
        ),
        "required_kwonly_handle_error.py": (
            "import logging\n"
            "class Outer:\n"
            "    class Sub(logging.Handler):\n"
            "        def handleError(self, record, *, extra):\n"
            "            raise\n"
        ),
    }
    expected_unsafe = {
        ("outer_class_body_shadows_logging.py", 8),
        ("outer_class_nested_class_shadows_logging.py", 7),
        ("enclosing_func_rebinds_handler.py", 7),
        ("sibling_func_default_walrus_shadows.py", 6),
        ("class_base_walrus_shadows.py", 6),
        ("nested_class_alias_handle_error.py", 5),
        ("nested_def_inside_nested_handle_error.py", 6),
        ("lambda_default_walrus_shadows.py", 7),
        ("match_class_escapes_handle_error.py", 5),
        ("getattr_escapes_handle_error.py", 5),
        ("methodcaller_escapes_handle_error.py", 5),
        ("dotted_attrgetter_escapes_handle_error.py", 5),
        ("generator_handle_error.py", 6),
        ("required_kwonly_handle_error.py", 5),
    }
    if sys.version_info >= (3, 12):
        unsafe_cases["type_alias_shadows_handler.py"] = (
            "from logging import Handler\n"
            "def outer():\n"
            "    type Handler = object\n"
            "    class Sub(Handler):\n"
            "        def handleError(self, record):\n"
            "            raise\n"
            "    return Sub\n"
        )
        expected_unsafe.add(("type_alias_shadows_handler.py", 6))
    hits = [f for f in scan_python_defects(unsafe_cases) if f["scar_type"] == "bare_raise_outside_except"]
    assert {(h["file"], h["line"]) for h in hits} == expected_unsafe


def test_scan_boundary_defects_catches_nan_bool_and_inverted_clamps_with_zero_prism_fps():
    """Generalized zero-FP boundary AST rules catch NaN/bool/inverted-clamp traps with 0 FPs on prism/."""
    from pathlib import Path
    from prism.defects import DEFENSIVE_RECIPES, scan_boundary_defects

    assert "finite_numeric_and_sentinel_boundaries" in DEFENSIVE_RECIPES
    assert "atomic_state_and_guard_ordering" in DEFENSIVE_RECIPES

    cases = {
        "nan_cmp.py": "import math\ndef f(x):\n    return x == float('nan') or x < math.nan\n",
        "bool_ord.py": "def g(flag):\n    return flag < True or False >= flag\n",
        "inv_clamp.py": "def clamp(x):\n    return min(5, max(10, x))\n",
        "inv_chain.py": "def bad_range(x):\n    return 10 <= x <= 5\n",
        "inv_and.py": "def bad_and(x):\n    return x > 10 and x < 5\n",
        "dead_or.py": "def dead_or(x):\n    return x < 10 or x > 5\n",
        "shadow_bool.py": "def classify(x):\n    if isinstance(x, int):\n        return 'int'\n    elif isinstance(x, bool):\n        return 'bool'\n",
        "shadow_exc.py": "def load(p):\n    try:\n        return open(p)\n    except OSError:\n        return None\n    except FileNotFoundError:\n        return None\n",
        "tuple_assert.py": "def check(x):\n    assert (x > 0, 'x must be positive')\n",
        "dup_dict.py": "CFG = {'a': 1, 'b': 2, 'a': 3}\nBOOL_COLLIDE = {1: 'one', True: 'clobbered'}\n",
        "is_lit.py": "def bad_id(x, s):\n    return (x is 257) or (s is not 'ok')\n",
        "fin_ret.py": "def swallow(xs):\n    for x in xs:\n        try:\n            1 / x\n        finally:\n            return 0\n",
        "fin_brk.py": "def swallow_brk(xs):\n    for x in xs:\n        try:\n            1 / x\n        finally:\n            break\n",
        "unraised.py": "def guard(x):\n    if x < 0:\n        ValueError('negative')\n    return x\n",
        "dup_elif.py": "def branch(x):\n    if x == 1:\n        return 'a'\n    elif x == 1:\n        return 'dead'\n    return 'b'\n",
        "same_tern.py": "def pick(c, a):\n    return a if c else a\n",
        "div_zero.py": "def pole(x):\n    return (x / 0) + (x // 0.0)\n",
        "dup_bool.py": "def guard2(a):\n    return a.w > 0 and a.w > 0\n",
        "swallow_sub.py": "class SecErr(ValueError):\n    pass\ndef check_path(x):\n    try:\n        y = x\n        if y:\n            raise SecErr('escape')\n    except ValueError:\n        pass\n",
        "init_ret.py": "class Box:\n    def __init__(self, v):\n        self.v = v\n        return self\n",
        "self_ord.py": "def bad_ord(a):\n    return a.end < a.end\n",
        "dup_exc_tuple.py": "class CustomErr(Exception):\n    pass\ndef run():\n    try:\n        return 1\n    except (CustomErr, CustomErr):\n        return 0\n",
        "safe_code.py": (
            "import math\n"
            "SAFE_MAP = {1: 'int', '1': 'str', None: 'none'}\n"
            "class GoodInit:\n"
            "    def __init__(self, x):\n"
            "        def _helper():\n"
            "            return 1\n"
            "        self.x = _helper() + x\n"
            "        if x < 0:\n"
            "            return None\n"
            "def ok(x, flag, fn, fmt):\n"
            "    _nan_chk = (x != x) or (x == x)\n"
            "    _fmt = fmt % 0\n"
            "    _two_calls = fn() and fn()\n"
            "    _pick = 1 if flag else 2\n"
            "    _ = (_nan_chk, _fmt, _two_calls, _pick)\n"
            "    try:\n"
            "        if x < 0:\n"
            "            raise ValueError('goto_fallback')\n"
            "    except ValueError:\n"
            "        return -99\n"
            "    try:\n"
            "        raise TypeError('clear_exc_info')\n"
            "    except Exception:\n"
            "        pass\n"
            "    if x is None or flag is True or flag is False:\n"
            "        return 0\n"
            "    if math.isnan(x) or flag is True:\n"
            "        return 0\n"
            "    if isinstance(x, bool):\n"
            "        return 1\n"
            "    elif isinstance(x, int):\n"
            "        return 2\n"
            "    if isinstance(flag, int) and not isinstance(flag, bool):\n"
            "        return 3\n"
            "    elif isinstance(flag, bool):\n"
            "        return 4\n"
            "    try:\n"
            "        assert x >= 0, 'non-negative'\n"
            "    except FileNotFoundError:\n"
            "        return -1\n"
            "    except OSError:\n"
            "        return -2\n"
            "    finally:\n"
            "        def _nested_cleanup():\n"
            "            return None\n"
            "        for i in range(2):\n"
            "            if i == 1:\n"
            "                break\n"
            "    err = ValueError('stored_not_dropped')\n"
            "    _ = err\n"
            "    if 0 <= x <= 10 and (x < 0 or x > 10):\n"
            "        return min(10, max(0, x))\n"
            "    return max(0, min(10, x))\n"
        ),
    }
    hits = scan_boundary_defects(cases, max_findings=50)
    by_file = {(h["file"], h["scar_type"]) for h in hits}
    assert ("nan_cmp.py", "nan_equality_or_order_comparison") in by_file
    assert ("bool_ord.py", "bool_ordered_comparison") in by_file
    assert ("inv_clamp.py", "inverted_numeric_clamp_or_range") in by_file
    assert ("inv_chain.py", "inverted_numeric_clamp_or_range") in by_file
    assert ("inv_and.py", "inverted_numeric_clamp_or_range") in by_file
    assert ("dead_or.py", "inverted_numeric_clamp_or_range") in by_file
    assert ("shadow_bool.py", "shadowed_bool_after_int") in by_file
    assert ("shadow_exc.py", "shadowed_except_handler") in by_file
    assert ("tuple_assert.py", "assert_always_true_tuple") in by_file
    assert sum(1 for h in hits if h["file"] == "dup_dict.py" and h["scar_type"] == "duplicate_dict_literal_key") == 2
    assert ("is_lit.py", "is_literal_comparison") in by_file
    assert ("fin_ret.py", "return_or_break_in_finally") in by_file
    assert ("fin_brk.py", "return_or_break_in_finally") in by_file
    assert ("unraised.py", "unraised_exception_instantiation") in by_file
    assert ("dup_elif.py", "unreachable_duplicate_if_branch") in by_file
    assert ("same_tern.py", "identical_ternary_branches") in by_file
    assert ("div_zero.py", "literal_division_by_zero") in by_file
    assert ("dup_bool.py", "duplicate_boolop_operand") in by_file
    assert ("swallow_sub.py", "self_swallowed_raise_in_try") in by_file
    assert ("init_ret.py", "non_none_return_in_init") in by_file
    assert ("self_ord.py", "irreflexive_self_comparison") in by_file
    assert ("dup_exc_tuple.py", "shadowed_except_handler") in by_file
    assert not any(h["file"] == "safe_code.py" for h in hits)

    # Zero false positives across the entire prism/ stdlib package
    prism_root = Path(__file__).resolve().parents[1] / "prism"
    prism_srcs = {str(p.relative_to(prism_root.parent)): p.read_text(encoding="utf-8") for p in sorted(prism_root.rglob("*.py"))}
    assert scan_boundary_defects(prism_srcs, max_findings=50) == []

