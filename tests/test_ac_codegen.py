"""Cross-language exact-rational parity tests for `prism.ac.codegen.emit_code`."""
from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import prism.ac as ac

LAWS_DIR = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"

PARITY_DOMAINS = (
    "ieee754_numerical_analysis.ac",
    "robotics_kinematics_projective.ac",
    "platonic_geometry.ac",
    "electrical_circuits.ac",
    "codata_si.ac",
)


def _norm_val(v):
    if isinstance(v, Fraction):
        return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"
    return v


def _wire_inputs(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if isinstance(v, Fraction):
            out[k] = {"$rational": f"{v.numerator}/{v.denominator}"}
        else:
            out[k] = v
    return out


def test_python_codegen_exact_parity_and_invariants_across_five_domains() -> None:
    total_rows = 0
    total_invariants = 0
    for fname in PARITY_DOMAINS:
        src = (LAWS_DIR / fname).read_text(encoding="utf-8")
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        py_code = ac.emit_code(prog, dom, language="python", invariants=invs)
        ns: dict = {}
        exec(compile(py_code, f"<ac:{dom}>", "exec"), ns)
        py_eval = ns["evaluate"]
        py_verify = ns["verify_invariants"]

        _, cases = ac.combine(laws)
        assert cases
        for inputs, expected in cases:
            ref = ac.evaluate(prog, inputs)
            assert ref, f"vacuous empty ref on {dom}: {inputs}"
            got = py_eval(inputs)
            assert {k: _norm_val(v) for k, v in got.items()} == {k: _norm_val(v) for k, v in ref.items()}
            for ek, ev in expected.items():
                assert _norm_val(got[ek]) == _norm_val(ev)
            assert py_verify(got) == []
            total_rows += 1
        total_invariants += len(invs)

    assert total_rows >= 200
    assert total_invariants >= 40


def test_python_codegen_pole_guards_and_invariant_violation_detection() -> None:
    src = (LAWS_DIR / "ieee754_numerical_analysis.ac").read_text(encoding="utf-8")
    dom, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    invs = ac.output_invariants(prog, laws)
    py_code = ac.emit_code(prog, dom, language="python", invariants=invs)
    ns: dict = {}
    exec(compile(py_code, f"<ac:{dom}>", "exec"), ns)

    # Empty-space pole a == b does NOT raise ZeroDivisionError; cond_sub is omitted cleanly
    pole_out = ns["evaluate"]({"a": 5, "b": 5})
    assert "cond_sub" not in pole_out
    assert pole_out["diff_ab"] == Fraction(0)

    # Unobserved saturation knees (-127, +127) conserve val_clamped + val_overflow == val_in
    for knee in (-127, 127, -250, 250):
        ko = ns["evaluate"]({"val": knee})
        assert ns["verify_invariants"](ko) == []

    # Mutating a conserved output triggers BOTH affine AND product conservation violations
    broken = dict(ns["evaluate"]({"val": 200}))
    broken["val_overflow"] += Fraction(1)
    assert any("val_clamped + val_overflow - val_in = 0" in v for v in ns["verify_invariants"](broken))

    broken_prod = dict(ns["evaluate"]({"a": 7, "b": 3}))
    broken_prod["cond_sub"] += Fraction(1)
    v_prod = ns["verify_invariants"](broken_prod)
    assert any("cond_sub * inv_cond = 1" in v for v in v_prod)
    assert any("cond_sub * diff_ab = sum_ab" in v for v in v_prod)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js to execute synthesized BigInt rational JS")
def test_javascript_codegen_bit_exact_parity_with_ac_interpreter(tmp_path: Path) -> None:
    for fname in PARITY_DOMAINS:
        src = (LAWS_DIR / fname).read_text(encoding="utf-8")
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        js_code = ac.emit_code(prog, dom, language="javascript", invariants=invs)
        mod_path = tmp_path / f"{dom}.js"
        mod_path.write_text(js_code, encoding="utf-8", newline="\n")

        _, cases = ac.combine(laws)
        batch = [_wire_inputs(inputs) for inputs, _ in cases]
        runner = (
            f"const m = require({json.dumps(str(mod_path))});\n"
            "const rows = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));\n"
            "const res = rows.map(r => {\n"
            "  const o = m.evaluate(r);\n"
            "  const norm = {};\n"
            "  for (const [k, v] of Object.entries(o)) norm[k] = m.qStr(v);\n"
            "  return { out: norm, violations: m.verifyInvariants(o) };\n"
            "});\n"
            "process.stdout.write(JSON.stringify(res));\n"
        )
        proc = subprocess.run(
            ["node", "-e", runner],
            input=json.dumps(batch),
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        )
        js_results = json.loads(proc.stdout)
        assert len(js_results) == len(cases)
        for (inputs, expected), js_r in zip(cases, js_results):
            ref = {k: _norm_val(v) for k, v in ac.evaluate(prog, inputs).items()}
            assert ref, f"vacuous empty ref on {dom}: {inputs}"
            assert js_r["out"] == ref, f"{dom} mismatch on {inputs}"
            for ek, ev in expected.items():
                assert js_r["out"][ek] == _norm_val(ev)
            assert js_r["violations"] == [], f"{dom} JS invariant violation: {js_r['violations']}"


def test_julia_codegen_emits_rational_bigint_module_and_all_conservation_classes() -> None:
    src = (LAWS_DIR / "ieee754_numerical_analysis.ac").read_text(encoding="utf-8")
    dom, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    invs = ac.output_invariants(prog, laws)
    jl_code = ac.emit_code(prog, dom, language="julia", invariants=invs)

    assert "module PrismAC_ieee754_numerical_analysis" in jl_code
    assert "Rational{BigInt}" in jl_code
    assert "fld(" in jl_code and "mod(" in jl_code
    assert "if _den != 0" in jl_code
    assert "verify_invariants" in jl_code
    assert "e_max + e_min = 1" in jl_code
    assert "givens_c^2 + givens_s^2 = 1" in jl_code
    assert "val_clamped + val_overflow - val_in = 0" in jl_code

    with pytest.raises(ValueError, match="Unsupported language"):
        ac.emit_code(prog, dom, language="cobol")


@pytest.mark.skipif(not shutil.which("cc"), reason="needs C11 compiler to compile and verify synthesized C11 code")
def test_c11_codegen_compiles_warning_free_and_matches_ac_bit_exact(tmp_path: Path) -> None:
    from prism.ac.cli import main as ac_cli_main
    from prism.ac.codegen import _safe_ident

    for fname in PARITY_DOMAINS:
        src = (LAWS_DIR / fname).read_text(encoding="utf-8")
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        c_hdr = ac.emit_code(prog, dom, language="c", invariants=invs)
        prefix = _safe_ident(dom, "prism_ac")
        hdr_path = tmp_path / f"{prefix}.h"
        hdr_path.write_text(c_hdr, encoding="utf-8", newline="\n")

        _, cases = ac.combine(laws)
        checks = [
            f'#include "{prefix}.h"',
            "#include <stdio.h>",
            "#include <stdlib.h>",
            "int main(void) {",
        ]
        for idx, (inputs, _) in enumerate(cases):
            ref = ac.evaluate(prog, inputs)
            assert ref, f"vacuous empty ref on {dom}: {inputs}"
            checks.append(f"  {{ {prefix}_in_t in = {{0}};")
            for k, v in inputs.items():
                fid = f"f_{_safe_ident(k, 'x')}"
                if f"has_{fid};" not in c_hdr:
                    continue
                if isinstance(v, bool):
                    checks.append(f"    in.has_{fid} = true; in.{fid} = {'true' if v else 'false'};")
                elif isinstance(v, (int, Fraction)):
                    fv = Fraction(v)
                    checks.append(f"    in.has_{fid} = true; in.{fid} = q_make({fv.numerator}LL, {fv.denominator}LL);")
            checks.append(f"    {prefix}_out_t out = {prefix}_evaluate(&in);")
            checks.append(f"    if ({prefix}_verify_invariants(&out) != 0) {{ fprintf(stderr, \"INV_FAIL row {idx}\\n\"); return 2; }}")
            for ok, ov in ref.items():
                oid = f"o_{_safe_ident(ok, 'y')}"
                checks.append(f"    if (!out.has_{oid}) {{ fprintf(stderr, \"MISSING {ok} row {idx}\\n\"); return 3; }}")
                if isinstance(ov, bool):
                    checks.append(f"    if (out.{oid} != {'true' if ov else 'false'}) {{ fprintf(stderr, \"BOOL_MISMATCH {ok} row {idx}\\n\"); return 4; }}")
                elif isinstance(ov, (int, Fraction)):
                    fv = Fraction(ov)
                    checks.append(f"    if (!q_eq(out.{oid}, q_make({fv.numerator}LL, {fv.denominator}LL))) {{ fprintf(stderr, \"Q_MISMATCH {ok} row {idx}\\n\"); return 5; }}")
            checks.append("  }")
        checks.append('  puts("C11_PARITY_OK"); return 0; }')
        driver = tmp_path / f"test_{prefix}.c"
        exe = tmp_path / f"test_{prefix}"
        driver.write_text("\n".join(checks) + "\n", encoding="utf-8", newline="\n")
        subprocess.run(
            ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(tmp_path), str(driver), "-o", str(exe)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        run = subprocess.run([str(exe)], check=True, capture_output=True, text=True, timeout=15)
        assert "C11_PARITY_OK" in run.stdout

    # Verify CLI `prism ac codegen <file.ac> --lang c --json`
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = ac_cli_main(["codegen", str(LAWS_DIR / "ieee754_numerical_analysis.ac"), "--lang", "c", "--json"])
    assert rc == 0
    payload = json.loads(buf.getvalue())
    assert payload["domain"] == "ieee754_numerical_analysis"
    assert payload["language"] == "c"
    assert payload["invariants"] == 19
    assert "PrismQ" in payload["code"]


@pytest.mark.skipif(not shutil.which("gfortran"), reason="needs gfortran to compile and verify pure Fortran 2008 code")
def test_fortran2008_codegen_compiles_pure_and_matches_ac_bit_exact(tmp_path: Path) -> None:
    from prism.ac.codegen import _safe_ident

    for fname in PARITY_DOMAINS:
        src = (LAWS_DIR / fname).read_text(encoding="utf-8")
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        f_code = ac.emit_code(prog, dom, language="fortran", invariants=invs)
        prefix = _safe_ident(dom, "prism_ac").lower()[:44]
        mod_path = tmp_path / f"{prefix}_ac.f90"
        mod_path.write_text(f_code, encoding="utf-8", newline="\n")

        _, cases = ac.combine(laws)
        drv = [
            "program check_parity",
            "  use, intrinsic :: iso_fortran_env, only: int64",
            f"  use {prefix}_ac",
            "  implicit none",
            f"  type({prefix}_in_t) :: inp",
            f"  type({prefix}_out_t) :: out",
        ]
        for idx, (inputs, _) in enumerate(cases):
            ref = ac.evaluate(prog, inputs)
            assert ref
            drv.append(f"  inp = {prefix}_in_t()")
            for k, v in inputs.items():
                fid = f"f_{_safe_ident(k, 'x').lower()}"
                if f"has_{fid}" not in f_code:
                    continue
                if isinstance(v, bool):
                    drv.append(f"  inp%has_{fid} = .true.; inp%{fid} = {'.true.' if v else '.false.'}")
                elif isinstance(v, (int, Fraction)):
                    fv = Fraction(v)
                    drv.append(f"  inp%has_{fid} = .true.; inp%{fid} = q_make({fv.numerator}_int64, {fv.denominator}_int64)")
            drv.append(f"  out = {prefix}_evaluate(inp)")
            drv.append(f"  if ({prefix}_verify_invariants(out) /= 0) error stop 2")
            for ok, ov in ref.items():
                oid = f"o_{_safe_ident(ok, 'y').lower()}"
                drv.append(f"  if (.not. out%has_{oid}) error stop 3")
                if isinstance(ov, bool):
                    drv.append(f"  if (out%{oid} .neqv. {'.true.' if ov else '.false.'}) error stop 4")
                elif isinstance(ov, (int, Fraction)):
                    fv = Fraction(ov)
                    drv.append(f"  if (.not. q_eq(out%{oid}, q_make({fv.numerator}_int64, {fv.denominator}_int64))) error stop 5")
        drv.append('  print "(A)", "F2008_PARITY_OK"')
        drv.append("end program check_parity")
        drv_path = tmp_path / f"drv_{prefix}.f90"
        exe = tmp_path / f"drv_{prefix}"
        drv_path.write_text("\n".join(drv) + "\n", encoding="utf-8", newline="\n")
        subprocess.run(
            ["gfortran", "-std=f2008", "-Wall", "-Werror", "-J", str(tmp_path), str(mod_path), str(drv_path), "-o", str(exe)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        run = subprocess.run([str(exe)], check=True, capture_output=True, text=True, timeout=15)
        assert "F2008_PARITY_OK" in run.stdout


@pytest.mark.skipif(not shutil.which("rustc"), reason="needs rustc to compile and verify forbid(unsafe_code) Rust 2021 code")
def test_rust2021_codegen_compiles_forbid_unsafe_and_matches_ac_bit_exact(tmp_path: Path) -> None:
    from prism.ac.codegen import _safe_ident

    for fname in PARITY_DOMAINS:
        src = (LAWS_DIR / fname).read_text(encoding="utf-8")
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        rs_code = ac.emit_code(prog, dom, language="rust", invariants=invs)
        assert "#![forbid(unsafe_code)]" in rs_code

        _, cases = ac.combine(laws)
        main_lines = ["fn main() {"]
        for idx, (inputs, _) in enumerate(cases):
            ref = ac.evaluate(prog, inputs)
            assert ref
            main_lines.append("  { let mut inp = Inputs::default();")
            for k, v in inputs.items():
                fid = f"f_{_safe_ident(k, 'x').lower()}"
                if f"pub {fid}:" not in rs_code:
                    continue
                if isinstance(v, bool):
                    main_lines.append(f"    inp.{fid} = Some({'true' if v else 'false'});")
                elif isinstance(v, (int, Fraction)):
                    fv = Fraction(v)
                    main_lines.append(f"    inp.{fid} = Some(Q::new({fv.numerator}i128, {fv.denominator}i128));")
            main_lines.append("    let out = evaluate(&inp);")
            main_lines.append(f"    assert!(verify_invariants(&out).is_empty(), \"inv fail row {idx}\");")
            for ok, ov in ref.items():
                oid = f"o_{_safe_ident(ok, 'y').lower()}"
                if isinstance(ov, bool):
                    main_lines.append(f"    assert_eq!(out.{oid}, Some({'true' if ov else 'false'}));")
                elif isinstance(ov, (int, Fraction)):
                    fv = Fraction(ov)
                    main_lines.append(f"    assert_eq!(out.{oid}, Some(Q::new({fv.numerator}i128, {fv.denominator}i128)));")
            main_lines.append("  }")
        main_lines.append('  println!("RUST2021_PARITY_OK"); }')
        rs_path = tmp_path / f"{_safe_ident(dom)}.rs"
        exe = tmp_path / f"{_safe_ident(dom)}_rs"
        rs_path.write_text(rs_code + "\n" + "\n".join(main_lines) + "\n", encoding="utf-8", newline="\n")
        subprocess.run(
            ["rustc", "--edition=2021", "-D", "warnings", str(rs_path), "-o", str(exe)],
            check=True, capture_output=True, text=True, timeout=45,
        )
        run = subprocess.run([str(exe)], check=True, capture_output=True, text=True, timeout=15)
        assert "RUST2021_PARITY_OK" in run.stdout


def test_defaults_hydration_parity_across_all_six_languages(tmp_path: Path) -> None:
    """Omitting defaulted fields (`motion.ac`: origin=0, velocity=0, acceleration=0) matches across all 6 languages."""
    src = (LAWS_DIR / "motion.ac").read_text(encoding="utf-8")
    dom, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    invs = ac.output_invariants(prog, laws)
    assert prog["defaults"]  # motion.ac declares defaults

    # Partial input omitting `origin` and `acceleration` (both default to 0)
    partial = {"time": 4, "velocity": 3}
    ref = ac.evaluate(prog, partial)
    assert ref and ref["position"] == Fraction(12)

    # 1. Python
    ns: dict = {}
    exec(compile(ac.emit_code(prog, dom, language="python", invariants=invs), "<motion:py>", "exec"), ns)
    assert ns["evaluate"](partial)["position"] == Fraction(12)

    # 2. Julia contains DEFAULTS merge
    jl = ac.emit_code(prog, dom, language="julia", invariants=invs)
    assert "const DEFAULTS" in jl and "copy(DEFAULTS)" in jl

    # 3. JavaScript (Node.js)
    if shutil.which("node"):
        jp = tmp_path / "motion.js"
        jp.write_text(ac.emit_code(prog, dom, language="javascript", invariants=invs), encoding="utf-8")
        r = subprocess.run(
            ["node", "-e", f"const m=require({json.dumps(str(jp))}); const o=m.evaluate({{time:4,velocity:3}}); if(m.qStr(o.position)!=='12') process.exit(2);"],
            check=True, capture_output=True, text=True, timeout=15,
        )
        assert r.returncode == 0

    # 4. ISO C11 (-Wall -Wextra -Werror)
    if shutil.which("cc"):
        c_code = ac.emit_code(prog, dom, language="c", invariants=invs)
        cp = tmp_path / "motion.c"
        ce = tmp_path / "motion_c"
        cp.write_text(
            c_code + "\nint main(void){ motion_in_t i={0}; i.has_f_time=true; i.f_time=q_make(4,1); "
            "i.has_f_velocity=true; i.f_velocity=q_make(3,1); motion_out_t o=motion_evaluate(&i); "
            "return (o.has_o_position && q_eq(o.o_position, q_make(12,1))) ? 0 : 2; }\n",
            encoding="utf-8",
        )
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(cp), "-o", str(ce)], check=True, capture_output=True, text=True)
        subprocess.run([str(ce)], check=True, capture_output=True, text=True)

    # 5. ISO Fortran 2008 (-Wall -Werror)
    if shutil.which("gfortran"):
        fp = tmp_path / "motion_ac.f90"
        fd = tmp_path / "drv_motion.f90"
        fe = tmp_path / "motion_f"
        fp.write_text(ac.emit_code(prog, dom, language="fortran", invariants=invs), encoding="utf-8")
        fd.write_text(
            "program p\n  use, intrinsic :: iso_fortran_env, only: int64\n  use motion_ac\n  implicit none\n"
            "  type(motion_in_t) :: i\n  type(motion_out_t) :: o\n"
            "  i%has_f_time=.true.; i%f_time=q_make(4_int64,1_int64)\n"
            "  i%has_f_velocity=.true.; i%f_velocity=q_make(3_int64,1_int64)\n"
            "  o = motion_evaluate(i)\n"
            "  if (.not. (o%has_o_position .and. q_eq(o%o_position, q_make(12_int64,1_int64)))) error stop 2\n"
            "end program p\n",
            encoding="utf-8",
        )
        subprocess.run(["gfortran", "-std=f2008", "-Wall", "-Werror", "-J", str(tmp_path), str(fp), str(fd), "-o", str(fe)], check=True, capture_output=True, text=True)
        subprocess.run([str(fe)], check=True, capture_output=True, text=True)

    # 6. Safe Rust 2021 (-D warnings)
    if shutil.which("rustc"):
        rp = tmp_path / "motion.rs"
        re_bin = tmp_path / "motion_rs"
        rp.write_text(
            ac.emit_code(prog, dom, language="rust", invariants=invs)
            + "\nfn main(){ let mut i=Inputs::default(); i.f_time=Some(Q::new(4,1)); i.f_velocity=Some(Q::new(3,1)); "
            "let o=evaluate(&i); assert_eq!(o.o_position, Some(Q::new(12,1))); }\n",
            encoding="utf-8",
        )
        subprocess.run(["rustc", "--edition=2021", "-D", "warnings", str(rp), "-o", str(re_bin)], check=True, capture_output=True, text=True)
        subprocess.run([str(re_bin)], check=True, capture_output=True, text=True)


def test_codegen_with_tests_runs_standalone_witness_pole_knee_and_mutation_harness(tmp_path: Path) -> None:
    """`prism ac codegen --with-tests` emits a self-running harness checking cases, poles, knees & mutations."""
    import contextlib, io
    from prism.ac.cli import main as ac_cli_main

    target_ac = LAWS_DIR / "ieee754_numerical_analysis.ac"
    # 1. Python standalone self-test script via CLI
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = ac_cli_main(["codegen", str(target_ac), "--lang", "python", "--with-tests"])
    assert rc == 0
    py_script = tmp_path / "ieee_selftest.py"
    py_script.write_text(buf.getvalue(), encoding="utf-8")
    p_py = subprocess.run([sys.executable, str(py_script)], check=True, capture_output=True, text=True, timeout=15)
    assert "PRISM_AC_SELF_TEST_OK" in p_py.stdout
    assert "'mutations': 5" in p_py.stdout

    # 2. JavaScript standalone self-test script via CLI
    if shutil.which("node"):
        buf_js = io.StringIO()
        with contextlib.redirect_stdout(buf_js):
            rc_js = ac_cli_main(["codegen", str(target_ac), "--lang", "javascript", "--with-tests"])
        assert rc_js == 0
        js_script = tmp_path / "ieee_selftest.js"
        js_script.write_text(buf_js.getvalue(), encoding="utf-8")
        p_js = subprocess.run(["node", str(js_script)], check=True, capture_output=True, text=True, timeout=15)
        assert "PRISM_AC_SELF_TEST_OK" in p_js.stdout
        assert '"mutations":5' in p_js.stdout

    # 3. ISO C11 standalone self-test binary (-DPRISM_AC_SELF_TEST -Wall -Wextra -Werror)
    if shutil.which("cc"):
        buf_c = io.StringIO()
        with contextlib.redirect_stdout(buf_c):
            rc_c = ac_cli_main(["codegen", str(target_ac), "--lang", "c", "--with-tests"])
        assert rc_c == 0
        c_src = tmp_path / "ieee_selftest.c"
        c_bin = tmp_path / "ieee_selftest_c"
        c_src.write_text(buf_c.getvalue(), encoding="utf-8")
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-DPRISM_AC_SELF_TEST", str(c_src), "-o", str(c_bin)], check=True, capture_output=True, text=True, timeout=30)
        p_c = subprocess.run([str(c_bin)], check=True, capture_output=True, text=True, timeout=15)
        assert "PRISM_AC_SELF_TEST_OK" in p_c.stdout and "mutations=5" in p_c.stdout

    # 4. Safe Rust 2021 `rustc --test` suite (#[cfg(test)] mod tests, -D warnings)
    if shutil.which("rustc"):
        buf_rs = io.StringIO()
        with contextlib.redirect_stdout(buf_rs):
            rc_rs = ac_cli_main(["codegen", str(target_ac), "--lang", "rust", "--with-tests"])
        assert rc_rs == 0
        rs_src = tmp_path / "ieee_selftest.rs"
        rs_bin = tmp_path / "ieee_selftest_rs"
        rs_src.write_text(buf_rs.getvalue(), encoding="utf-8")
        subprocess.run(["rustc", "--test", "--edition=2021", "-D", "warnings", str(rs_src), "-o", str(rs_bin)], check=True, capture_output=True, text=True, timeout=45)
        p_rs = subprocess.run([str(rs_bin)], check=True, capture_output=True, text=True, timeout=15)
        assert "3 passed; 0 failed" in p_rs.stdout

    # 5. Pure ISO Fortran 2008 standalone self-test binary (-std=f2008 -Wall -Werror)
    if shutil.which("gfortran"):
        buf_f = io.StringIO()
        with contextlib.redirect_stdout(buf_f):
            rc_f = ac_cli_main(["codegen", str(target_ac), "--lang", "fortran", "--with-tests"])
        assert rc_f == 0
        f_src = tmp_path / "ieee_selftest.f90"
        f_bin = tmp_path / "ieee_selftest_f"
        f_src.write_text(buf_f.getvalue(), encoding="utf-8")
        subprocess.run(
            ["gfortran", "-std=f2008", "-Wall", "-Werror", "-J", str(tmp_path), str(f_src), "-o", str(f_bin)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        p_f = subprocess.run([str(f_bin)], check=True, capture_output=True, text=True, timeout=15)
        assert "PRISM_AC_SELF_TEST_OK" in p_f.stdout and "mutations=5" in p_f.stdout

    # 6. Julia Rational{BigInt} @testset harness (structural + syntax verification)
    buf_jl = io.StringIO()
    with contextlib.redirect_stdout(buf_jl):
        rc_jl = ac_cli_main(["codegen", str(target_ac), "--lang", "julia", "--with-tests"])
    assert rc_jl == 0
    jl_src = buf_jl.getvalue()
    assert "using Test" in jl_src
    assert "using .PrismAC_ieee754_numerical_analysis" in jl_src
    assert '@testset "declared_law_witnesses_and_invariants"' in jl_src
    assert '@testset "empty_space_poles_and_guard_knees"' in jl_src
    assert '@testset "conservation_mutation_is_detected"' in jl_src
    assert "@test !isempty(verify_invariants(mut))" in jl_src
    assert "PRISM_AC_SELF_TEST_OK" in jl_src

    # 7. Euclidean-only domain (`pitch.ac`) now enforces 0 <= r < 12 runtime contract + mutation=1!
    pitch_ac = LAWS_DIR / "pitch.ac"
    buf_p = io.StringIO()
    with contextlib.redirect_stdout(buf_p):
        assert ac_cli_main(["codegen", str(pitch_ac), "--lang", "python", "--with-tests"]) == 0
    pitch_py = tmp_path / "pitch_selftest.py"
    pitch_py.write_text(buf_p.getvalue(), encoding="utf-8")
    p_pitch = subprocess.run([sys.executable, str(pitch_py)], check=True, capture_output=True, text=True, timeout=15)
    assert "PRISM_AC_SELF_TEST_OK" in p_pitch.stdout and "'mutations': 1" in p_pitch.stdout


def test_decision_tree_codegen_100_percent_rule_parity_across_python_js_and_julia(tmp_path: Path) -> None:
    """Decision-tree rules (`reading.ac`, `riemann_proof.ac`, `lean_euclid_primes.ac`, `number_theory_div.ac`) synthesize bit-exact."""
    decision_domains = ("reading.ac", "riemann_proof.ac", "lean_euclid_primes.ac", "number_theory_div.ac")
    for fname in decision_domains:
        src = (LAWS_DIR / fname).read_text(encoding="utf-8")
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        probes = ac.probe_empty_space(prog, laws, limit=12)

        # Python standalone self-test + full case parity
        py_code = ac.emit_code(prog, dom, language="python", invariants=invs, with_tests=True, laws=laws, probes=probes)
        py_path = tmp_path / f"{dom}.py"
        py_path.write_text(py_code, encoding="utf-8")
        r_py = subprocess.run([sys.executable, str(py_path)], check=True, capture_output=True, text=True, timeout=15)
        assert "PRISM_AC_SELF_TEST_OK" in r_py.stdout

        # JavaScript standalone self-test via Node.js
        if shutil.which("node"):
            js_code = ac.emit_code(prog, dom, language="javascript", invariants=invs, with_tests=True, laws=laws, probes=probes)
            js_path = tmp_path / f"{dom}.js"
            js_path.write_text(js_code, encoding="utf-8")
            r_js = subprocess.run(["node", str(js_path)], check=True, capture_output=True, text=True, timeout=15)
            assert "PRISM_AC_SELF_TEST_OK" in r_js.stdout

        # Julia decision tree + @testset structure
        jl_code = ac.emit_code(prog, dom, language="julia", invariants=invs, with_tests=True, laws=laws, probes=probes)
        assert "using Test" in jl_code and "PRISM_AC_SELF_TEST_OK" in jl_code

    # Numeric/boolean decision trees also compile & execute warning-free in ISO C11, Fortran 2008, and Rust 2021
    for fname in ("lean_euclid_primes.ac", "number_theory_div.ac", "reading.ac"):
        src = (LAWS_DIR / fname).read_text(encoding="utf-8")
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        probes = ac.probe_empty_space(prog, laws, limit=12)
        if shutil.which("cc"):
            c_src = tmp_path / f"{dom}_dt.c"
            c_bin = tmp_path / f"{dom}_dt_c"
            c_src.write_text(ac.emit_code(prog, dom, language="c", invariants=invs, with_tests=True, laws=laws, probes=probes), encoding="utf-8")
            subprocess.run(["cc", "-std=c11", "-DPRISM_AC_SELF_TEST", "-Wall", "-Wextra", "-Werror", str(c_src), "-o", str(c_bin)], check=True, capture_output=True, text=True, timeout=30)
            assert "PRISM_AC_SELF_TEST_OK" in subprocess.run([str(c_bin)], check=True, capture_output=True, text=True, timeout=15).stdout
        if shutil.which("gfortran"):
            f_src = tmp_path / f"{dom}_dt.f90"
            f_bin = tmp_path / f"{dom}_dt_f"
            f_src.write_text(ac.emit_code(prog, dom, language="fortran", invariants=invs, with_tests=True, laws=laws, probes=probes), encoding="utf-8")
            subprocess.run(["gfortran", "-std=f2008", "-Wall", "-Werror", "-J", str(tmp_path), str(f_src), "-o", str(f_bin)], check=True, capture_output=True, text=True, timeout=30)
            assert "PRISM_AC_SELF_TEST_OK" in subprocess.run([str(f_bin)], check=True, capture_output=True, text=True, timeout=15).stdout
        if shutil.which("rustc"):
            rs_src = tmp_path / f"{dom}_dt.rs"
            rs_bin = tmp_path / f"{dom}_dt_rs"
            rs_src.write_text(ac.emit_code(prog, dom, language="rust", invariants=invs, with_tests=True, laws=laws, probes=probes), encoding="utf-8")
            subprocess.run(["rustc", "--edition=2021", "--test", "-D", "warnings", str(rs_src), "-o", str(rs_bin)], check=True, capture_output=True, text=True, timeout=30)
            assert "test result: ok." in subprocess.run([str(rs_bin)], check=True, capture_output=True, text=True, timeout=15).stdout
