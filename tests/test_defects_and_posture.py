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
    assert "SECURITY SPECTRUM POSTURE" in txt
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
        "from prism import DEFENSIVE_RECIPES, scan_python_defects, assess_security_posture\n"
        "assert len(DEFENSIVE_RECIPES) == 7\n"
        "print('DEFECTS_ZERO_DEP_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=PRISM_ROOT, capture_output=True, text=True, check=True)
    assert "DEFECTS_ZERO_DEP_OK" in proc.stdout
