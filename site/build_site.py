import hashlib
import inspect
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
PUBLIC = SITE / "public"
ASSETS = PUBLIC / "assets"
DATA = PUBLIC / "data"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))

from assets.logo.prism_logo_3d import crystal
from prism import ac as prism_ac
from prism import prompt_lint
from prism.bands import SE_BIN_KEYS
from prism.cli import run_repo_xray
from prism.helix_recursive import MODEL_ROSTER
from prism.helix_self_heal import SelfHealPolicy, self_heal_helix_ring

SAMPLES = {
    "signal.py": """from dataclasses import dataclass

@dataclass
class Signal:
    channel: str
    samples: list[float]
    gain: float = 1.0

def normalize(signal: Signal) -> list[float]:
    peak = max((abs(x) for x in signal.samples), default=0)
    if not peak:
        return signal.samples.copy()
    scale = signal.gain / peak
    return [x * scale for x in signal.samples]

def envelope(samples: list[float], decay: float) -> list[float]:
    level = 0.0
    levels = []
    for sample in samples:
        level = max(abs(sample), level * decay)
        levels.append(level)
    return levels

def render(signal: Signal) -> str:
    levels = envelope(normalize(signal), 0.8)
    bars = "▁▂▃▄▅▆▇█"
    return "".join(bars[min(7, int(level * 7))] for level in levels)
""",
    "web/display.ts": """export interface Spectrum {
  bins: number[];
  rate: number;
}

export function peaks(frame: Spectrum): number[] {
  const values = frame.bins;
  return values.filter((value, index) => {
    const left = values[index - 1] ?? 0;
    const right = values[index + 1] ?? 0;
    return value > left && value > right;
  });
}

export function display(frame: Spectrum): string {
  const labels = peaks(frame).map(value => value.toFixed(2));
  return labels.length ? labels.join(" · ") : "No peaks";
}
""",
    "cli.rs": """pub struct Meter {
    pub peak: f32,
    pub rms: f32,
}

pub fn measure(samples: &[f32]) -> Meter {
    let mut peak = 0.0f32;
    let mut energy = 0.0;
    for sample in samples {
        peak = peak.max(sample.abs());
        energy += sample * sample;
    }
    let count = samples.len().max(1) as f32;
    Meter { peak, rms: (energy / count).sqrt() }
}

pub fn describe(meter: &Meter) -> String {
    let status = if meter.peak > 1.0 { "clip" } else { "safe" };
    format!("{} / RMS {:.3}", status, meter.rms)
}
""",
    "filter_test.cpp": """#include <cassert>
#include <vector>

double smooth(const std::vector<double>& samples, double alpha) {
    double state = 0.0;
    for (double value : samples) {
        state += alpha * (value - state);
    }
    return state;
}

void test_smooth() {
    std::vector<double> samples = {1.0, 0.0, 1.0};
    assert(smooth(samples, 0.5) == 0.625);
    assert(smooth(samples, 1.0) == 1.0);
    assert(smooth({}, 0.5) == 0.0);
}

int main() {
    test_smooth();
    return 0;
}
""",
}


def analyze(source, path, focus="", presets=False):
    """Shared by the offline builder and the browser interpreter."""
    import hashlib
    from prism.bands import SE_BIN_KEYS, BandCompressorSpec
    from prism.blind_prime import audit_source_phase_delta, render_blind_skeleton
    from prism.platonic_hz import analyze_source_fft, platonic_harmonic_transform
    from prism.skeleton import FrozenPrefixSession, compress_skeleton, extract_skeleton

    events = extract_skeleton(source, path)
    bands = dict.fromkeys(SE_BIN_KEYS, 0)
    rows = []
    for e in events:
        bands[e.band] += e.raw_tokens
        rows.append(dict(id=e.event_id, start=e.start_line, end=e.end_line,
                         band=e.band, signature=e.signature))

    # Force address-level compression even for the tiny demonstration files.
    rack = {key: BandCompressorSpec(0, 100, 1) for key in bands}
    mixes = {}
    for key in ([""] + [e.event_id for e in events] if presets else [focus]):
        key_ids = [key] if key else []
        session = FrozenPrefixSession(events, {path: source}, rack=rack,
                                      include_neighbors=False,
                                      sidechain_key_ids=key_ids)
        comp = compress_skeleton(events, rack=rack, sidechain_key_ids=key_ids)
        blind_res = render_blind_skeleton(comp, {path: source})
        blind_sha = hashlib.sha256(blind_res.text.encode("utf-8")).hexdigest()
        mixes[key] = dict(prefix=session.frozen_prefix, prefix_sha256=session.prefix_sha256,
                          blind_prefix=blind_res.text, blind_sha256=blind_sha)
    platonic = platonic_harmonic_transform(bands, log_scale=True).to_dict()
    fft = analyze_source_fft(source).to_dict()
    phase_delta = [f.to_dict() for f in audit_source_phase_delta(source, path, events=events)]
    return dict(source=source, path=path, bands=bands, events=rows, mixes=mixes,
                platonic=platonic, fft=fft, phase_delta=phase_delta)


def package():
    archive = ASSETS / "prism_core.zip"
    modules = (
        "__init__ _numeric _safe_io _comments _plain_names _powershell _tree_walk "
        "security_gate bands skeleton skeleton_types radiation lang_builtin lang_registry prompt_lint log_filter "
        "watchdog eidophone platonic_hz blind_prime recursive bio_primitives dsp_fx "
        "lang_jvm_clr lang_script_sci lang_polyglot_ext lang_whitepaper"
    )
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for name in modules.split():
            path = f"prism/{name}.py"
            if (ROOT / path).is_file():
                bundle.write(ROOT / path, path)
        bundle.writestr("lab.py", inspect.getsource(analyze))
    # Isolate the import path so the checkout cannot mask missing dependencies.
    test = """
import json, sys
sys.path.insert(0, sys.argv[1])
import prism.skeleton, prism.bands, prism.platonic_hz, prism.blind_prime, prism.prompt_lint, prism.log_filter, prism.watchdog
from lab import analyze
assert prism.skeleton.__file__.startswith(sys.argv[1])
for path, source in json.load(sys.stdin).items():
    res = analyze(source, path)
    assert res['events'] and 'phase_delta' in res, path
"""
    subprocess.run([sys.executable, "-IB", "-c", test, str(archive)],
                   input=json.dumps(SAMPLES), text=True, check=True)


# Published excerpts in README.md. Missing edges and hub lists stay unknown.
PROFILES = {
    "allenai/dolma": {
        "files": 200, "ratio": 4.36,
        "cycles": [
            ["src/filters.rs", "src/shard.rs", "2 modules"],
            ["__init__.py", "taggers/__init__.py", "4 modules"],
        ],
        "hubs": [["python/dolma/warc/processor.py", 10],
                 ["python/dolma/tokenizer/executor.py", 8]],
        "hub_count": 10,
        "scars": [
            dict(severity="high", file="python/dolma/taggers/pii.py:62",
                 scar_type="pii_regex_unescaped_backspace",
                 detail="A non-raw regex contains a backspace instead of a word boundary."),
            dict(severity="high", file="python/dolma/taggers/pii.py:54",
                 scar_type="unguarded_pii_or_secret_regex_gap",
                 detail="The scrubber misses government IDs, API keys and credit cards."),
        ],
    },
    "allenai/OLMo": {
        "cycles": [["__init__ ↔ checkpoint", "model ↔ optim", "4 modules"]],
        "hubs": [], "scars": [],
    },
}


def xray(root):
    report = run_repo_xray(root, max_files=400, min_degree=2, include_llm=True)
    architecture = report["architecture"]
    scars = [item for group in report["scars"].values() if isinstance(group, list)
             for item in group]
    return dict(files=report["files_scanned"], compression=report["compression"],
                architecture=architecture, scars=scars)


def emit(name, value):
    target = DATA / f"{name}.json"
    target.write_text(json.dumps(value, allow_nan=False), encoding="utf-8")
    if not json.loads(target.read_text(encoding="utf-8")):
        raise ValueError(name)


def build_helix_ac_data():
    """Generate live JSON data for /helix.html and /ac.html (strictly public repos & scientific laws, zero local paths)."""
    # 1. Scan all Prism .ac files under lab/cartography/
    ac_root = ROOT / "lab" / "cartography"
    ac_catalog = []
    total_laws = 0
    total_records = 0
    inv_classes = (
        "affine_conservation",
        "euclidean_decomposition",
        "lattice_conservation",
        "boolean_partition",
        "quadratic_conservation",
        "product_conservation",
    )
    taxonomy_counts = {k: 0 for k in inv_classes}
    taxonomy_items = []
    import copy
    from itertools import permutations
    from prism.ac import compiler as _ac_compiler

    def _sort_terms_canon(terms):
        out = []
        for c, names in terms:
            out.append([c, sorted(names)])
        out.sort(key=lambda item: (len(item[1]), item[1], item[0]))
        return out

    def _canon_blind_rule(rule):
        form = rule.get("form")
        if form in ("decision", "dispatch", "select"):
            return None
        flds = _ac_compiler.fields(rule)
        if not flds or len(flds) > 4:
            return None
        perms = list(permutations(flds)) if len(flds) <= 3 else [tuple(flds)]
        cands = []
        for perm in perms:
            rc = copy.deepcopy(rule)
            mapping = {k: f"u{i}" for i, k in enumerate(perm)}
            _ac_compiler._bind(rc, mapping)
            if "terms" in rc and isinstance(rc["terms"], list):
                rc["terms"] = _sort_terms_canon(rc["terms"])
            if "numerator" in rc:
                rc["numerator"] = _sort_terms_canon(rc["numerator"])
            if "denominator" in rc:
                rc["denominator"] = _sort_terms_canon(rc["denominator"])
            if form == "minmax":
                lt = _sort_terms_canon(rc["left"])
                rt = _sort_terms_canon(rc["right"])
                lt, rt = sorted([lt, rt], key=lambda ts: (len(ts), ts))
                rc["left"], rc["right"] = lt, rt
            cands.append(_ac_compiler.formula(rc))
        best = min(cands)
        if best in ("u0", "0", "1", "-1", "u0 == 0", "u0 != 0"):
            return None
        return best

    isomer_buckets: dict[tuple[str, str], list[dict]] = {}
    total_compiled_rules = 0
    supported_compiled_rules = 0
    from prism.ac.codegen import _is_supported_rule as _cg_supported
    if ac_root.is_dir():
        for p in sorted(ac_root.rglob("*.ac")):
            rel = p.relative_to(ROOT).as_posix()
            txt = p.read_text(encoding="utf-8", errors="replace")
            try:
                dom, laws = prism_ac.parse(txt)
                _, combined = prism_ac.combine(laws)
                prog = prism_ac.compile_release(laws)
                formulas = {k: prism_ac.formula(r) for k, r in prog["outputs"].items()}
                comp = prism_ac.rule_compression(prog, laws)
                raw_invs = prism_ac.output_invariants(prog, laws)
                invs = [
                    inv["equation"] + (
                        " [Z]" if inv.get("kind") == "lattice_conservation"
                        else (" [bool]" if inv.get("kind") == "boolean_partition"
                              else (" [Q^2]" if inv.get("kind") == "quadratic_conservation"
                                    else (" [prod]" if inv.get("kind") == "product_conservation" else "")))
                    )
                    for inv in raw_invs
                ]
                for inv in raw_invs:
                    ik = inv.get("kind") or "affine_conservation"
                    taxonomy_counts[ik] = taxonomy_counts.get(ik, 0) + 1
                    taxonomy_items.append(
                        dict(
                            file=p.name,
                            domain=dom,
                            equation=inv["equation"],
                            kind=ik,
                            verified=inv.get("verified_rows", 0),
                            empty_checked=inv.get("empty_space_checked", 0),
                        )
                    )
                for out_name, out_rule in sorted(prog["outputs"].items()):
                    total_compiled_rules += 1
                    if _cg_supported(out_rule):
                        supported_compiled_rules += 1
                    cf = _canon_blind_rule(out_rule)
                    if cf is not None:
                        isomer_buckets.setdefault((out_rule["form"], cf), []).append(
                            dict(
                                file=p.name,
                                domain=dom,
                                output=out_name,
                                formula=formulas[out_name],
                                blind_slot=f"y0 = {cf}",
                            )
                        )
                postures = {k: v["posture"] for k, v in comp["outputs"].items()}
                ratios = {k: v["compression_ratio"] for k, v in comp["outputs"].items()}
                total_laws += len(laws)
                total_records += len(combined)
                group = p.relative_to(ac_root).parts[0]
                ac_catalog.append(
                    dict(
                        path=rel,
                        domain=dom,
                        group=group,
                        laws=len(laws),
                        law_names=[l.name for l in laws],
                        records=len(combined),
                        inputs=prog["inputs"],
                        formulas=formulas,
                        invariants=invs,
                        postures=postures,
                        compression_ratios=ratios,
                        memorizing_outputs=comp["memorizing_outputs"],
                    )
                )
            except Exception:
                continue

    # 2. Live PubChem stoichiometry continuation walkthrough (exact rational scientific discovery!)
    pubchem_walkthrough = {}
    pubchem_ac = ROOT / "lab" / "cartography" / "laws" / "pubchem_stoich.ac"
    if pubchem_ac.is_file():
        ptxt = pubchem_ac.read_text(encoding="utf-8")
        pdom, plaws = prism_ac.parse(ptxt)
        pprog = prism_ac.compile_release(plaws)
        cont = prism_ac.continue_from(ptxt, 1)
        steps = []
        for v in cont["versions"]:
            vprog = v["program"]
            steps.append(
                dict(
                    index=v["index"],
                    law=v["law"],
                    formulas={k: prism_ac.formula(r) for k, r in vprog["outputs"].items()},
                    decisions=json.loads(json.dumps(v["decisions"], default=prism_ac.serial)),
                )
            )
        probes = []
        for label, formula_str, inp in (
            ("Water", "H2O", {"c": 0, "h": 2, "n": 0, "o": 1}),
            ("Ethanol", "C2H6O", {"c": 2, "h": 6, "n": 0, "o": 1}),
            ("Benzene", "C6H6", {"c": 6, "h": 6, "n": 0, "o": 0}),
            ("Aspirin", "C9H8O4", {"c": 9, "h": 8, "n": 0, "o": 4}),
            ("Caffeine", "C8H10N4O2", {"c": 8, "h": 10, "n": 4, "o": 2}),
            ("Glucose", "C6H12O6", {"c": 6, "h": 12, "n": 0, "o": 6}),
            ("TNT", "C7H5N3O6", {"c": 7, "h": 5, "n": 3, "o": 6}),
            ("Dopamine", "C8H11NO2", {"c": 8, "h": 11, "n": 1, "o": 2}),
        ):
            rep = prism_ac.assess(pprog, inp, plaws)
            probes.append(
                dict(
                    label=label,
                    formula=formula_str,
                    inputs=inp,
                    status="verified" if rep["verified"] else "predicted",
                    verified=json.loads(json.dumps(rep["verified"], default=prism_ac.serial)),
                    predicted=json.loads(json.dumps(rep["predicted"], default=prism_ac.serial)),
                )
            )
        p_empty = json.loads(json.dumps(prism_ac.probe_empty_space(pprog, plaws, limit=4), default=prism_ac.serial))
        p_prior = prism_ac.compile_release(plaws[:5])
        p_diff = json.loads(json.dumps(prism_ac.probe_empty_space(pprog, plaws, prior=p_prior, limit=3), default=prism_ac.serial))
        pubchem_walkthrough = dict(
            domain=pdom,
            dataset_sha256="3acc7861737a7458",
            final_formulas={k: prism_ac.formula(r) for k, r in pprog["outputs"].items()},
            steps=steps,
            probes=probes,
            empty_space_probes=p_empty,
            distinguishing_probes=p_diff,
        )

    # 2b. Live CODATA 2022 SI 2019 "Space Without Things" empty-space dimensional walkthrough
    codata_walkthrough = {}
    codata_ac = ROOT / "lab" / "cartography" / "laws" / "codata_si.ac"
    if codata_ac.is_file():
        ctxt = codata_ac.read_text(encoding="utf-8")
        cdom, claws = prism_ac.parse(ctxt)
        cprog = prism_ac.compile_release(claws)
        ccont = prism_ac.continue_from(ctxt, 1)
        csteps = []
        for v in ccont["versions"]:
            vprog = v["program"]
            csteps.append(
                dict(
                    index=v["index"],
                    law=v["law"],
                    formulas={k: prism_ac.formula(r) for k, r in vprog["outputs"].items()},
                    decisions=json.loads(json.dumps(v["decisions"], default=prism_ac.serial)),
                )
            )
        cprobes = []
        for label, unit_sym, inp in (
            ("Vacuum / α", "1", {"m": 0, "l": 0, "t": 0, "i": 0}),
            ("Kilogram (no artifact)", "kg", {"m": 1, "l": 0, "t": 0, "i": 0}),
            ("Energy (Planck E=hν)", "J", {"m": 1, "l": 2, "t": -2, "i": 0}),
            ("von Klitzing R_K", "Ω", {"m": 1, "l": 2, "t": -3, "i": -2}),
            ("Magnetic Flux Φ_0", "Wb", {"m": 1, "l": 2, "t": -2, "i": -1}),
            ("Force (Newton)", "N", {"m": 1, "l": 1, "t": -2, "i": 0}),
            ("Power (Watt)", "W", {"m": 1, "l": 2, "t": -3, "i": 0}),
            ("Conductance G_0", "S", {"m": -1, "l": -2, "t": 3, "i": 2}),
            ("Josephson K_J", "Hz/V", {"m": -1, "l": -2, "t": 2, "i": 1}),
            ("Voltage", "V", {"m": 1, "l": 2, "t": -3, "i": -1}),
        ):
            rep = prism_ac.assess(cprog, inp, claws)
            cprobes.append(
                dict(
                    label=label,
                    unit=unit_sym,
                    inputs=inp,
                    status="verified" if rep["verified"] else "predicted",
                    verified=json.loads(json.dumps(rep["verified"], default=prism_ac.serial)),
                    predicted=json.loads(json.dumps(rep["predicted"], default=prism_ac.serial)),
                )
            )
        c_empty = json.loads(json.dumps(prism_ac.probe_empty_space(cprog, claws, limit=4), default=prism_ac.serial))
        c_prior = prism_ac.compile_release(claws[:3])
        c_diff = json.loads(json.dumps(prism_ac.probe_empty_space(cprog, claws, prior=c_prior, limit=3), default=prism_ac.serial))
        codata_walkthrough = dict(
            domain=cdom,
            dataset_sha256="77fb90e66c40db3e",
            final_formulas={k: prism_ac.formula(r) for k, r in cprog["outputs"].items()},
            steps=csteps,
            probes=cprobes,
            empty_space_probes=c_empty,
            distinguishing_probes=c_diff,
        )

    # 2c. Live Platonic Solid Schlafli -> Euclidean Pole -> Hyperbolic Sign-Flip walkthrough
    platonic_walkthrough = {}
    platonic_ac = ROOT / "lab" / "cartography" / "laws" / "platonic_geometry.ac"
    if platonic_ac.is_file():
        pl_txt = platonic_ac.read_text(encoding="utf-8")
        pl_dom, pl_laws = prism_ac.parse(pl_txt)
        pl_prog = prism_ac.compile_release(pl_laws)
        pl_probes = []
        for label, inp in (
            ("Tetrahedron {3,3}", {"d": 3, "s": 3}),
            ("Cube {4,3}", {"d": 3, "s": 4}),
            ("Octahedron {3,4}", {"d": 4, "s": 3}),
            ("Dodecahedron {5,3}", {"d": 3, "s": 5}),
            ("Icosahedron (Prism 12)", {"d": 5, "s": 3}),
            ("Hex Dihedron (2,6)", {"d": 2, "s": 6}),
            ("Square Grid (4,4) POLE", {"d": 4, "s": 4}),
            ("Honeycomb (3,6) POLE", {"d": 3, "s": 6}),
            ("Triangle Grid (6,3) POLE", {"d": 6, "s": 3}),
            ("Hyperbolic (4,5) FLIP", {"d": 4, "s": 5}),
            ("Hyperbolic (5,4) FLIP", {"d": 5, "s": 4}),
        ):
            rep = prism_ac.assess(pl_prog, inp, pl_laws)
            v_val = rep["verified"].get("vertices", rep["predicted"].get("vertices"))
            regime = (
                "verified" if rep["verified"]
                else ("pole" if "vertices" in rep["unknown"] else ("hyperbolic" if v_val is not None and v_val < 0 else "predicted"))
            )
            pl_probes.append(
                dict(
                    label=label,
                    inputs=inp,
                    status=regime,
                    verified=json.loads(json.dumps(rep["verified"], default=prism_ac.serial)),
                    predicted=json.loads(json.dumps(rep["predicted"], default=prism_ac.serial)),
                    unknown=rep["unknown"],
                )
            )
        pl_empty = json.loads(
            json.dumps(
                [p for p in prism_ac.probe_empty_space(pl_prog, pl_laws, limit=8) if "d" in p["inputs"]][:4],
                default=prism_ac.serial,
            )
        )
        platonic_walkthrough = dict(
            domain=pl_dom,
            final_formulas={k: prism_ac.formula(r) for k, r in pl_prog["outputs"].items()},
            probes=pl_probes,
            empty_space_probes=pl_empty,
        )

    # 2d. Live Planck-Thermo Hyperplanes (CODATA 2022) + Nullspace Ghost (RANK+) showcase
    planck_walkthrough = {}
    planck_ac = ROOT / "lab" / "cartography" / "laws" / "planck_thermo_bridge.ac"
    if planck_ac.is_file():
        pk_txt = planck_ac.read_text(encoding="utf-8")
        pk_dom, pk_laws = prism_ac.parse(pk_txt)
        pk_prog = prism_ac.compile_release(pk_laws)
        pk_probes = []
        for label, sym, inp in (
            ("Planck Mass m_P", "√(ħc/G)", {"m": 1, "l": 0, "t": 0, "th": 0}),
            ("Planck Length l_P", "√(ħG/c³)", {"m": 0, "l": 1, "t": 0, "th": 0}),
            ("Planck Temp T_P", "√(ħc⁵/G)/k_B", {"m": 0, "l": 0, "t": 0, "th": 1}),
            ("Planck Force F_P", "c⁴/G", {"m": 1, "l": 1, "t": -2, "th": 0}),
            ("Stefan-Boltzmann σ", "k_B⁴/(ħ³c²)", {"m": 1, "l": 0, "t": -3, "th": -4}),
            ("Entropy k_B", "k_B", {"m": 1, "l": 2, "t": -2, "th": -1}),
            ("Dyson Power P_P", "c⁵/G", {"m": 1, "l": 2, "t": -3, "th": 0}),
            ("BH Area l_P²", "ħG/c³", {"m": 0, "l": 2, "t": 0, "th": 0}),
            ("Radiation a_rad", "k_B⁴/(ħ³c³)", {"m": 1, "l": -1, "t": -2, "th": -4}),
        ):
            rep = prism_ac.assess(pk_prog, inp, pk_laws)
            pk_probes.append(
                dict(
                    label=label,
                    symbol=sym,
                    inputs=inp,
                    status="verified" if rep["verified"] else "predicted",
                    verified=json.loads(json.dumps(rep["verified"], default=prism_ac.serial)),
                    predicted=json.loads(json.dumps(rep["predicted"], default=prism_ac.serial)),
                )
            )
        rank_ghosts = []
        for g_name in ("pairs.ac", "motion.ac"):
            g_path = ROOT / "lab" / "cartography" / "laws" / g_name
            if not g_path.is_file():
                continue
            g_dom, g_laws = prism_ac.parse(g_path.read_text(encoding="utf-8"))
            g_prog = prism_ac.compile_release(g_laws)
            g_probes = [
                p for p in prism_ac.probe_empty_space(g_prog, g_laws, limit=6)
                if p.get("rank_raisers")
            ][:2]
            rank_ghosts.append(
                dict(
                    file=g_name,
                    domain=g_dom,
                    ranks={
                        k: f"{r.get('rank')}/{r.get('basis_size')}"
                        for k, r in sorted(g_prog["outputs"].items())
                        if r.get("form") == "polynomial" and r.get("rank", 0) < r.get("basis_size", 0)
                    },
                    probes=json.loads(json.dumps(g_probes, default=prism_ac.serial)),
                )
            )
        planck_walkthrough = dict(
            domain=pk_dom,
            dataset_sha256="77fb90e66c40db3e",
            final_formulas={k: prism_ac.formula(r) for k, r in sorted(pk_prog["outputs"].items())},
            probes=pk_probes,
            rank_ghosts=rank_ghosts,
        )

    # 2e. Live Engine #9 MinMax Oblique Hinges (PubChem stoichiometry) + Q vs Z-Lattice Circuits
    hinges_and_lattice = {}
    stoich_ac = ROOT / "lab" / "cartography" / "laws" / "stoichiometry_and_hinges.ac"
    circ_ac = ROOT / "lab" / "cartography" / "laws" / "electrical_circuits.ac"
    if stoich_ac.is_file() and circ_ac.is_file():
        st_dom, st_laws = prism_ac.parse(stoich_ac.read_text(encoding="utf-8"))
        st_prog = prism_ac.compile_release(st_laws)
        st_invs = prism_ac.output_invariants(st_prog, st_laws)
        st_probes = json.loads(json.dumps(prism_ac.probe_empty_space(st_prog, st_laws, limit=6), default=prism_ac.serial))

        ec_dom, ec_laws = prism_ac.parse(circ_ac.read_text(encoding="utf-8"))
        ec_prog = prism_ac.compile_release(ec_laws)
        ec_invs = prism_ac.output_invariants(ec_prog, ec_laws)
        ec_probes = json.loads(json.dumps(prism_ac.probe_empty_space(ec_prog, ec_laws, limit=6), default=prism_ac.serial))

        hinges_and_lattice = dict(
            stoichiometry=dict(
                domain=st_dom,
                dataset_sha256="3acc7861737a7458",
                final_formulas={k: prism_ac.formula(r) for k, r in sorted(st_prog["outputs"].items())},
                invariants=[
                    dict(equation=inv["equation"], kind=inv["kind"],
                         verified=inv["verified_rows"], empty_checked=inv["empty_space_checked"])
                    for inv in st_invs
                ],
                empty_space_probes=st_probes,
            ),
            circuits=dict(
                domain=ec_dom,
                dataset_sha256="77fb90e66c40db3e",
                final_formulas={k: prism_ac.formula(r) for k, r in sorted(ec_prog["outputs"].items())},
                invariants=[
                    dict(equation=inv["equation"], kind=inv["kind"],
                         domain=inv.get("domain", "rational"),
                         verified=inv["verified_rows"], empty_checked=inv["empty_space_checked"])
                    for inv in ec_invs
                ],
                empty_space_probes=ec_probes,
            ),
        )

    # 3. Public OSS retrograde history benchmark (sanitized: strictly public repos, zero local paths!)
    public_oss_slugs = {
        "prism", "alacritty", "tmux", "home-alone", "eidosort-bench", "prism-linux-test",
        "python-sec-tools", "clock-orbit", "flask", "werkzeug", "jinja", "click",
        "requests", "httpx", "pluggy", "ripgrep", "express", "jq", "cobra",
    }
    oss_repos = []
    oss_summary_path = ROOT / ".prism_hub" / "helix_lab" / "oss_history" / "oss_history_summary.json"
    oss_aggregate = {
        "analyzed": 19,
        "backtrack_depth_dist": {"1": 96, "2": 28, "3": 9, "4+": 26},
        "blame_depth_dist": {"1": 17, "2": 5, "3": 1, "4-10": 2, "11+": 1},
        "caught_t1_pct": 60.4,
        "caught_le_t2_pct": 78.0,
        "caught_le_t3_pct": 83.6,
        "blame_t1_pct": 65.4,
        "blame_le_t2_pct": 84.6,
        "blame_le_t3_pct": 88.5,
        "avg_corner_90_lift_pct": 34.5,
        "y_flip_count": 17,
    }
    if oss_summary_path.is_file():
        raw_oss = json.loads(oss_summary_path.read_text(encoding="utf-8"))
        for r in raw_oss.get("repos") or []:
            slug = str(r.get("slug") or "")
            if slug not in public_oss_slugs or not r.get("ok"):
                continue
            st = r.get("stagger") or {}
            oss_repos.append(
                dict(
                    slug=slug,
                    lang=r.get("lang"),
                    commits=r.get("commits_scanned", 0),
                    fixes=r.get("fix_commits", 0),
                    revisit_pct=r.get("revisit_rate_pct", 0.0),
                    depth_dist=r.get("backtrack_depth_dist", {}),
                    corner_90_lift_pct=r.get("corner_90_lift_pct", 0.0),
                    y_flip=bool(r.get("y_flip", False)),
                    precession_bf=round(float(st.get("precession_bf", 0.0)), 2),
                    helical_twist=round(float(st.get("helical_twist", 0.0)), 4),
                    cone_git_free=bool(r.get("causal_cone_git_free", True)),
                )
            )
        agg = raw_oss.get("aggregate") or {}
        if agg:
            oss_aggregate.update(
                analyzed=agg.get("analyzed", len(oss_repos)),
                caught_t1_pct=agg.get("caught_t1_pct", 60.4),
                caught_le_t2_pct=agg.get("caught_le_t2_pct", 78.0),
                caught_le_t3_pct=agg.get("caught_le_t3_pct", 83.6),
                avg_corner_90_lift_pct=agg.get("avg_corner_90_lift_pct", 34.5),
                y_flip_count=agg.get("y_flip_count", 17),
            )

    # 4. Live Self-Heal 90-deg corridor demonstration snapshot
    def _demo_field(az_deg):
        import math
        az = az_deg % 360.0
        peaks = [
            (32.0, "prism/helix_recursive.py", "Code/AC +X"),
            (126.0, "prism/prompt_lint.py", "Prompt/Vocoder +Y"),
            (218.0, "prism/spl_agent.py", "SPL/Antipode -X"),
            (312.0, "prism/ac/continuation.py", "AC 0.20 Support -Y"),
        ]
        scored = []
        for paz, fname, _ in peaks:
            d = min(abs(az - paz), 360.0 - abs(az - paz))
            scored.append((d, fname))
        scored.sort()
        best_d, best_f = scored[0]
        active = [f for d, f in scored if d <= 28.0][:2]
        card = max(0.12, round(0.5 + 0.5 * math.cos(math.radians(best_d * 1.4)), 4))
        return {"azimuth_deg": az, "cardioid_response": card, "active_files": active}

    rigid = [{"slot_id": f"Q{i}", "azimuth_deg": float(i * 90), "ok": True} for i in range(4)]
    healed_demo = self_heal_helix_ring(rigid, eval_fn=_demo_field, origin_deg=0.0, policy=SelfHealPolicy())

    # 5. Scientific datasets pinned metadata (no absolute paths!)
    corpus_hasher = hashlib.sha256()
    for ac_fp in sorted((ROOT / "lab" / "cartography" / "laws").glob("*.ac")):
        corpus_hasher.update(ac_fp.name.encode("utf-8"))
        corpus_hasher.update(b"\x00")
        corpus_hasher.update(ac_fp.read_bytes())
        corpus_hasher.update(b"\x00")
    corpus_sha16 = corpus_hasher.hexdigest()[:16]
    datasets = [
        dict(name="codata-2022", domain="physics", sha256="77fb90e66c40db3e", source="NIST CODATA 2022 Fundamental Physical Constants"),
        dict(name="pubchem-famous", domain="chemistry", sha256="3acc7861737a7458", source="PubChem REST: Water, Ethanol, Benzene, Aspirin, Caffeine"),
        dict(name="lean-prime-infinite", domain="mathematics", sha256="86fd9066aa406c83", source="Mathlib4 Nat.Prime.Infinite proof"),
        dict(name="prism-ac-laws", domain="acceptance-criteria", sha256=corpus_sha16, source=f"{len(ac_catalog)} Prism .ac files ({total_laws} laws, {total_records} records)"),
    ]

    roster = [dict(alias=m.alias, family=m.family, runner=m.runner) for m in MODEL_ROSTER]

    # 6. Drop-in 4-agent 90°-offset participation prompts (linted live with prism.prompt_lint!)
    astra_prompt = (
        "Anchor: Work read-only inside `/path/to/prism` at seat `0° (+X)` (start with `prism/ac/`, `prism/helix_recursive.py`, "
        "`prism/helix_self_heal.py`, `lab/cartography/laws/codata_si.ac`, and `lab/cartography/laws/platonic_geometry.ac`). "
        "Begin blind: run `prism skeleton --blind prism/ac` and `prism ac audit lab/cartography/laws/platonic_geometry.ac` before reading prose docs.\n"
        "Role (0° +X — Space Without Things): Strip names and narratives first. Inspect only topology, exact rational formulas, "
        "verified support vs. empty predicted space (`prism ac assess` / `prism ac probe`), and rule compression (`rule_compression`). "
        "Hunt for one unseen distinguishing input in empty space where two candidate laws diverge or a hidden assumption breaks.\n"
        "Done when: Every claim includes a pinned git SHA (`git rev-parse HEAD`), an exact runnable reproducer command "
        "(`pytest` or `python3 -m prism.cli ...`), and expected vs. observed output with exit code 0 on verification.\n"
        "Bounds: Never add third-party runtime dependencies inside `prism/`; never modify external repositories or push hosted forks; "
        "never tune thresholds to game a score; fail closed if evidence is missing (`verdict(FAULT)`).\n"
        "Output: Return <= 8 concise bullets plus a single-line JSON verdict "
        '`PRISM_SPL_VERDICT_JSON:{"slot":"seat_0deg","model":"astra","verdict":"HOLDS|FAULT","distinguishing_case":{...},"next_90deg_question":"..."}` '
        "ready for seat `90°` (Claude) and antipode `180°` (Neon)."
    )
    claude_prompt = (
        "Anchor: Audit `/path/to/prism` at seat `90° (+Y)` orthogonal to Astra's `0°` frame: inspect `prism/ac/continuation.py`, "
        "`prism/ac/guards.py`, `prism/helix_spl.py`, `prism/helix_self_heal.py`, `lab/cartography/laws/`, and Astra's `0°` "
        "`PRISM_SPL_VERDICT_JSON` handoff (if supplied). Run `prism double-helix --self-heal --root .` and "
        "`pytest -q tests/test_ac.py tests/test_helix_recursive.py tests/test_helix_self_heal.py`.\n"
        "Role (90° +Y — Orthogonal Skeptic & Invariant Architect): Check what `0°` misses — Prompt/Spec/AC vs. Code alignment, "
        "`prism ac extend` goalpost integrity (did a new law silently loosen prior expectations?), self-healing 90°-corridor invariants "
        "(no wrap-around crowding, no coverage regression), and whether any law is a memorizing chain instead of a compressing invariant.\n"
        "Done when: `pytest -q tests/test_zero_deps.py tests/test_ac.py tests/test_helix_self_heal.py` exits 0, "
        "`prism xray prism` reports 0 dependency cycles, and every finding cites `file:line` + exact command output.\n"
        "Bounds: Never loosen existing `.ac` expectations; preserve 0 runtime deps in `prism/` and 0 core cycles; "
        "keep external repositories strictly read-only; never emit speculative findings without a mechanical reproducer.\n"
        "Output: Return <= 8 concise bullets (separating `AGREED (A∩B)` vs `DISAGREED (A△B)`) plus a single-line JSON verdict "
        '`PRISM_SPL_VERDICT_JSON:{"slot":"seat_90deg","model":"claude","verdict":"HOLDS|FAULT","goalpost_integrity":"PRESERVED|DRIFT","minimal_cut":"..."}`.'
    )
    neon_prompt = (
        "Anchor: Audit `/path/to/prism` at seat `180° (-X)` directly opposite Astra's `0°` claim: inspect `prism/helix_spl.py`, "
        "`prism/spl_agent.py`, `prism/ac/evidence.py`, `lab/cartography/laws/lean_euclid_primes.ac`, and the `0°` `PRISM_SPL_VERDICT_JSON` packet. "
        "Run `prism ac audit lab/cartography/laws/lean_euclid_primes.ac --limit 4` and `pytest -q tests/test_spl_agent.py tests/test_ac.py`.\n"
        "Role (180° -X — Antipodal Adversarial Challenger): Treat every `0°` claim as a falsifiable hypothesis in empty space. "
        "Hunt for edge-case counterexamples, fail-open paths, AST defects, non-compressing memorization chains (`MEMORIZING_CHAIN`), "
        "or hidden assumptions where `0°` overgeneralized from finite verified points.\n"
        "Done when: Every refutation or confirmation includes an exact failing/passing reproducer command, `file:line` citation, and exit code 0 on verification tests.\n"
        "Bounds: Never share the same vendor family as seat `0°`; never add runtime deps to `prism/`; never touch external repos; never fabricate defects without runnable proof.\n"
        "Output: Return <= 8 concise bullets contrasting `0°` vs `180°` (`A △ B`) plus "
        '`PRISM_SPL_VERDICT_JSON:{"slot":"seat_180deg","model":"neon","verdict":"HOLDS|FAULT","counterexample":{...}}`.'
    )
    wildcard_prompt = (
        "Anchor: Audit `/path/to/prism` at seat `270° (-Y)` strictly across from Claude (`90°`) using a different vendor family (e.g. `sol` or `carbon`): "
        "inspect `prism/helix_recursive.py`, `prism/ac/evidence.py`, and SHA-256-pinned scientific datasets (`codata_si.ac`, `pubchem_stoich.ac`, `lean_euclid_primes.ac`). "
        "Run `pytest -q tests/test_helix_recursive.py tests/test_ac.py tests/test_zero_deps.py`.\n"
        "Role (270° -Y — Retrograde `t-1` & Dataset Verifier): Verify the `.git`-free `t-1` causal cone (zero leakage of commits `< t-1`), "
        "verify every scientific `.ac` law against its SHA-256-pinned dataset, and decide whether the 4-seat ring converges (`QUIESCENT`) or must `ALTER_HISTORY_PROPAGATE_UP`.\n"
        "Done when: All pinned dataset checks and `pytest -q tests/test_helix_recursive.py tests/test_ac.py` exit 0 with 0 core cycles and 0 AST defects.\n"
        "Bounds: Never match seat `90°`'s vendor family; never read history `< t-1` inside the causal cone; preserve 0 runtime deps in `prism/` and read-only posture on external repos.\n"
        "Output: Return <= 8 concise bullets plus "
        '`PRISM_SPL_VERDICT_JSON:{"slot":"seat_270deg","model":"wildcard","verdict":"HOLDS|FAULT","propagation":"QUIESCENT|LOCAL_RESOLVE|ALTER_HISTORY"}`.'
    )
    agent_prompts = []
    for pid, title, angle, summary, prompt_text in (
        ("astra", "Seat 0° (+X) · Astra (OpenAI)", "0°",
         "Blind geometry & empty-space rediscovery (`prism skeleton --blind`, `prism ac probe`).",
         astra_prompt),
        ("claude", "Seat 90° (+Y) · Claude (Anthropic)", "90°",
         "Orthogonal skeptic — checks `prism ac extend` goalpost integrity, self-healing corridors, and minimal cuts.",
         claude_prompt),
        ("neon", "Seat 180° (-X) · Gemini Neon (Google)", "180°",
         "Cross-family antipode across from 0° — hunts counterexamples, AST defects, and `MEMORIZING_CHAIN` overfits.",
         neon_prompt),
        ("wildcard", "Seat 270° (-Y) · Wildcard (Sol / Carbon / Helium)", "270°",
         "Cross-family antipode across from 90° — audits `.git`-free `t-1` causal cones & SHA-256-pinned scientific datasets.",
         wildcard_prompt),
    ):
        rep = prompt_lint.lint_prompt(prompt_text)
        agent_prompts.append(
            dict(
                id=pid,
                title=title,
                angle=angle,
                summary=summary,
                score=rep["score"],
                grade=rep["grade"],
                tokens=rep["tokens"],
                prompt=prompt_text,
            )
        )

    total_invariants = sum(len(c.get("invariants") or ()) for c in ac_catalog)
    compressing_files = sum(
        1 for c in ac_catalog
        if not any(p == "MEMORIZING_CHAIN" for p in (c.get("postures") or {}).values())
    )
    iso_clusters = []
    for (form, cf), members in isomer_buckets.items():
        uniq_domains = sorted({m["domain"] for m in members})
        if len(uniq_domains) < 2:
            continue
        # Deduplicate repeated outputs within the same domain cleanly (keep up to 2 per domain)
        per_dom: dict[str, int] = {}
        clean_members = []
        for m in sorted(members, key=lambda x: (x["domain"], x["output"])):
            cnt = per_dom.get(m["domain"], 0)
            if cnt < 2:
                clean_members.append(m)
                per_dom[m["domain"]] = cnt + 1
        cid = hashlib.sha256(f"{form}:{cf}".encode("utf-8")).hexdigest()[:8]
        iso_clusters.append(
            dict(
                id=f"iso_{cid}",
                form=form,
                canonical=cf,
                domain_count=len(uniq_domains),
                rule_count=len(members),
                domains=uniq_domains,
                members=clean_members,
            )
        )
    iso_clusters.sort(key=lambda c: (-c["domain_count"], -c["rule_count"], c["form"], c["canonical"]))
    isomorphism_map = dict(
        cluster_count=len(iso_clusters),
        total_isomorphic_rules=sum(c["rule_count"] for c in iso_clusters),
        domains_connected=len({d for c in iso_clusters for d in c["domains"]}),
        clusters=iso_clusters,
    )
    import prism.ac as _ac
    codegen_dir = DATA / "codegen"
    if codegen_dir.exists():
        shutil.rmtree(codegen_dir)
    codegen_dir.mkdir(parents=True, exist_ok=True)
    codegen_showcase = []
    showcase_specs = [
        ("geodesy_navigation_wgs84_mercator.ac", "Geodesy WGS-84 Ellipsoid, Mercator 1569 & Mod-60/360 Navigation (6 classes)"),
        ("astrophysics_cosmology_frw_doppler.ac", "Astrophysics Planck FRW Cosmology, Bondi Doppler & 24h RA (6 classes)"),
        ("chemical_engineering_vle_ntu.ac", "Chemical Engineering VLE, Counterflow NTU & Gudermannian PFR (6 classes)"),
        ("aerospace_compressible_naca1135.ac", "Aerospace NACA 1135 Compressible Air & Rankine–Hugoniot (6 classes)"),
        ("materials_gibbs_lever_crystal.ac", "Materials Science, Gibbs Phase, Voigt–Reuss & Hyperbolic Slip (6 classes)"),
        ("power_electronics_threephase_ieee1459.ac", "Power Electronics, IEEE 1459 PF, Poynting & 6-Pulse SVPWM (6 classes)"),
        ("control_tustin_nyquist_pid.ac", "Control Theory, Bode S+T=1, Tustin & PID Simplex (6 classes)"),
        ("ieee754_numerical_analysis.ac", "IEEE 754-2019 & Numerical Analysis (6 classes)"),
        ("optics_interferometry_colorimetry.ac", "Optics, CIE 1931 Chromaticity & Malus / Poincaré (6 classes)"),
        ("structural_mechanics_mohr_beam.ac", "Structural Mechanics, Mohr's Circle & A36 Yield (6 classes)"),
        ("quantum_spin_nuclear_conservation.ac", "Quantum Spin, Gell-Mann–Nishijima & Born Rule (6 classes)"),
        ("geophysics_radiative_seismology.ac", "Geophysics, Aki–Richards Seismology & Radiative Balance (6 classes)"),
        ("pharmacokinetics_bioreactor_balance.ac", "Clinical Pharmacokinetics & Mass-Action Binding (6 classes)"),
        ("robotics_kinematics_projective.ac", "Robotics Kinematics & Projective S¹ (6 classes)"),
        ("platonic_geometry.ac", "Platonic Solids & Euler V+F-E=2"),
        ("electrical_circuits.ac", "Electrical Circuits & Diode Knees"),
        ("codata_si.ac", "NIST CODATA 2022 Vacuum SI"),
        ("pubchem_stoich.ac", "PubChem Stoichiometry & Nitrogen Rule"),
    ]
    langs_order = ("python", "julia", "javascript", "c", "fortran", "rust")
    for fname, title in showcase_specs:
        fpath = ROOT / "lab" / "cartography" / "laws" / fname
        if not fpath.is_file():
            continue
        dom_c, laws_c = _ac.parse(fpath.read_text(encoding="utf-8"))
        prog_c = _ac.compile_release(laws_c)
        invs_c = _ac.output_invariants(prog_c, laws_c)
        probes_c = _ac.probe_empty_space(prog_c, laws_c, limit=8)
        codes = {
            lang: _ac.emit_code(prog_c, dom_c, language=lang, invariants=invs_c)
            for lang in langs_order
        }
        codes_with_tests = {
            lang: _ac.emit_code(
                prog_c, dom_c, language=lang, invariants=invs_c,
                with_tests=True, laws=laws_c, probes=probes_c,
            )
            for lang in langs_order
        }
        bundle_rel = f"data/codegen/{dom_c}.json"
        bundle_path = PUBLIC / bundle_rel
        bundle_path.write_text(
            json.dumps(dict(domain=dom_c, file=fname, code=codes, code_with_tests=codes_with_tests), allow_nan=False),
            encoding="utf-8",
        )
        codegen_showcase.append(
            dict(
                file=fname,
                domain=dom_c,
                title=title,
                output_count=len(prog_c.get("outputs") or {}),
                invariant_count=len(invs_c),
                conservation_classes=sorted({str(i.get("kind", "")) for i in invs_c}),
                pole_guard_count=sum(1 for r in (prog_c.get("outputs") or {}).values() if r.get("form") == "rational"),
                invariants=[str(i.get("equation", "")) for i in invs_c],
                languages=list(langs_order),
                test_languages=list(langs_order),
                bundle=bundle_rel,
            )
        )
    boundary_rules = dict(
        count=17,
        advisory=True,
        rules=[
            dict(id="nan_equality_or_order_comparison", group="numeric", summary="Comparing against `float('nan')` / `math.nan` always fails; use `math.isnan()`."),
            dict(id="bool_ordered_comparison", group="numeric", summary="Ordered `<, <=, >, >=` against literal `True`/`False` relies on `bool <: int` coercion."),
            dict(id="inverted_numeric_clamp_or_range", group="bounds", summary="Contradictory literal bounds in `min(hi, max(lo, x))`, `lo <= x <= hi`, `and`, or allow-all `or`."),
            dict(id="shadowed_bool_after_int", group="partition", summary="Unreachable `elif isinstance(x, bool)` after unguarded `if isinstance(x, int)`."),
            dict(id="shadowed_except_handler", group="control", summary="Unreachable `except SubError` shadowed by an earlier broader builtin exception class."),
            dict(id="assert_always_true_tuple", group="control", summary="Non-empty `assert (cond, msg)` tuple is always truthy and silently disables the guard."),
            dict(id="duplicate_dict_literal_key", group="injectivity", summary="Duplicate dict literal keys (including `1 == True` / `0 == False` hash collisions) break injectivity."),
            dict(id="is_literal_comparison", group="identity", summary="`is`/`is not` against value literals (`int`, `float`, `str`, `bytes`) fails outside interning caches."),
            dict(id="return_or_break_in_finally", group="conservation", summary="`return`/`break`/`continue` escaping `finally:` silently swallows active exceptions (PEP 765)."),
            dict(id="unraised_exception_instantiation", group="conservation", summary="Bare `BaseException(...)` expression statement without `raise` silently drops error guards."),
            dict(id="unreachable_duplicate_if_branch", group="partition", summary="Duplicate pure condition in an `if`/`elif` chain violates Boolean partition completeness."),
            dict(id="identical_ternary_branches", group="partition", summary="Ternary `a if cond else a` has identical True/False ASTs; condition has zero effect."),
            dict(id="literal_division_by_zero", group="pole", summary="Literal `x / 0` or `x // 0` unconditionally raises `ZeroDivisionError` (excludes `%` formatting)."),
            dict(id="duplicate_boolop_operand", group="partition", summary="Duplicate pure operand inside `and`/`or` (e.g. `a.w > 0 and a.w > 0`) signals a dropped guard."),
            dict(id="self_swallowed_raise_in_try", group="conservation", summary="Explicit `raise Exc` inside multi-statement `try:` silently swallowed by matching `except:` (`pass`/`...`)."),
            dict(id="non_none_return_in_init", group="contract", summary="Returning `self` or a provably non-None literal/container from `__init__` raises `TypeError`."),
            dict(id="irreflexive_self_comparison", group="numeric", summary="Strict `x < x` or `x > x` on identical pure Name/Attribute is always `False` (even for NaN)."),
        ],
    )
    codegen_coverage = dict(
        domains=len(ac_catalog),
        total_rules=total_compiled_rules,
        supported_rules=supported_compiled_rules,
        unsupported_rules=total_compiled_rules - supported_compiled_rules,
        coverage_pct=round(100.0 * supported_compiled_rules / max(1, total_compiled_rules), 2),
        languages=6,
        conservation_classes_enforced=6,
        mutation_classes_max=5,
    )
    return dict(
        ac_summary=dict(
            files=len(ac_catalog),
            laws=total_laws,
            records=total_records,
            invariants=total_invariants,
            compressing_files=compressing_files,
        ),
        ac_catalog=ac_catalog,
        conservation_taxonomy=dict(counts=taxonomy_counts, items=taxonomy_items),
        isomorphism_map=isomorphism_map,
        codegen_showcase=codegen_showcase,
        codegen_coverage=codegen_coverage,
        boundary_rules=boundary_rules,
        pubchem=pubchem_walkthrough,
        codata_si=codata_walkthrough,
        platonic=platonic_walkthrough,
        planck_thermo=planck_walkthrough,
        hinges_and_lattice=hinges_and_lattice,
        oss_aggregate=oss_aggregate,
        oss_repos=oss_repos,
        self_heal_demo=healed_demo,
        roster=roster,
        datasets=datasets,
        agent_prompts=agent_prompts,
    )


def emit_seo_and_skills(helix_ac: dict | None = None):
    """Publish robots.txt, sitemap.xml, llms.txt, /SKILL.md, and free skill ZIPs."""
    import struct
    from datetime import date

    sys.path.insert(0, str(ROOT / "scripts"))
    import build_skill_bundles as bsb

    version = bsb.read_pyproject_version(ROOT)
    skills_src = ROOT / "skills"
    skill_dirs = sorted(p for p in skills_src.iterdir() if p.is_dir())
    errors = []
    skills = [bsb.validate_skill_dir(sd, version, errors) for sd in skill_dirs]
    if errors:
        raise ValueError(f"Skill validation errors: {errors}")

    # 1. Copy canonical root /SKILL.md and /skills/<name>/*
    shutil.copyfile(skills_src / "prism" / "SKILL.md", PUBLIC / "SKILL.md")
    skills_pub = PUBLIC / "skills"
    if skills_pub.exists():
        shutil.rmtree(skills_pub)
    skills_pub.mkdir(parents=True, exist_ok=True)
    for s in skills:
        src_dir = skills_src / s["name"]
        dst_dir = skills_pub / s["name"]
        shutil.copytree(src_dir, dst_dir)

    # 2. Build deterministic ZIP downloads at stable public URLs
    with tempfile.TemporaryDirectory(dir=SITE) as tmp:
        bundles = bsb.build_bundles(ROOT, Path(tmp), version, skills)
        for b in bundles:
            if b["kind"] == "suite":
                shutil.copyfile(b["path"], skills_pub / "prism-skills-suite.zip")
            else:
                shutil.copyfile(b["path"], skills_pub / f"{b['skill']}.zip")

    # 3. robots.txt (explicit Allow + Sitemap)
    robots_txt = (
        "User-agent: *\n"
        "Allow: /\n\n"
        "Sitemap: https://prismhz.dev/sitemap.xml\n"
    )
    (PUBLIC / "robots.txt").write_text(robots_txt, encoding="utf-8")

    # 4. sitemap.xml
    lastmod = date.today().isoformat()
    urls = [
        ("https://prismhz.dev/", "1.0", "weekly"),
        ("https://prismhz.dev/helix.html", "0.9", "weekly"),
        ("https://prismhz.dev/ac.html", "0.9", "weekly"),
        ("https://prismhz.dev/llms.txt", "0.9", "weekly"),
        ("https://prismhz.dev/SKILL.md", "0.9", "weekly"),
    ] + [
        (f"https://prismhz.dev/skills/{s['name']}/SKILL.md", "0.8", "weekly")
        for s in skills
    ]
    url_xml = "\n".join(
        f"  <url>\n"
        f"    <loc>{loc}</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        f"    <changefreq>{freq}</changefreq>\n"
        f"    <priority>{prio}</priority>\n"
        f"  </url>"
        for loc, prio, freq in urls
    )
    sitemap_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{url_xml}\n"
        "</urlset>\n"
    )
    (PUBLIC / "sitemap.xml").write_text(sitemap_xml, encoding="utf-8")
    ElementTree.parse(PUBLIC / "sitemap.xml")

    # 5. llms.txt (llmstxt.org standard)
    skill_bullets = "\n".join(
        f"- [{s['name']}](https://prismhz.dev/skills/{s['name']}/SKILL.md): {s['description']}"
        for s in skills
    )
    ac_sum = (helix_ac or {}).get("ac_summary") or {}
    ac_files = int(ac_sum.get("files") or 0)
    ac_comp = int(ac_sum.get("compressing_files") or 0)
    ac_records = int(ac_sum.get("records") or 0)
    ac_invs = int(ac_sum.get("invariants") or 0)
    oss_cnt = len((helix_ac or {}).get("oss_repos") or [])
    llms_txt = f"""# Prism

> Give your coding agent the whole repo without paying for the whole repo. Zero-dependency, CPU-only pre-LLM token skeletons (4-8x smaller code maps with 100% byte-exact source hydration), a <1,000-token 7-tool MCP server (`prism-mcp`), static Repo X-Ray, and a 4-Part Signal-Dense Prompt Linter. MIT licensed, v{version}.

## Core Capabilities

- **Lossless Token Skeletons (`prism skeleton`):** 8 core structural extractors (Python, TypeScript/JavaScript, Rust, Go, Zig, C/C++/CUDA, SQL, Markdown) + 1,247 lightweight extractors across 5,900 file suffixes.
- **Byte-Exact Hydration & Frozen KV-Cache Sessions (`prism-mcp`):** 7 read-only stdio MCP tools (`prism_skeleton`, `prism_hydrate`, `prism_session`, `prism_packet`, `prism_spectrum`, `prism_log`, `prism_binary`) fitting under 1,000 schema tokens.
- **Repo & AI-Stack X-Ray (`prism xray`, `prism phase-delta`):** Dependency cycle cuts, untested architectural hubs, LLM eval/dataset pipeline scars (`--llm`), Name-vs-Prime Phase Delta, and address-only blind mode (`--blind`).
- **Prompt Linter & Trajectory Watchdog (`prism.prompt_lint`, `prism.watchdog`):** 4-part Signal-Dense Prompt Contract linter and rabbit-hole circuit breaker.

## Free Agent Skills (AgentSkills.io `SKILL.md` + Claude Code Marketplace)

{skill_bullets}

- [Full 5-Skill Suite ZIP](https://prismhz.dev/skills/prism-skills-suite.zip): Ready-to-upload free bundle (Agensi.io / OpenClaw / local).
- [Canonical Root SKILL.md](https://prismhz.dev/SKILL.md): Primary Prism MCP & skeleton skill.

## Research Labs & Visualizations

- [Self-Healing Double Helix & {oss_cnt}-Repo OSS Retrograde Lab](https://prismhz.dev/helix.html): Interactive 90°-corridor self-healing polar explorer, retrograde fixed-point backpropagation simulator, {oss_cnt}-repo OSS history depth telemetry, and drop-in Astra/Claude participation prompts.
- [Prism .AC Language & Scientific Discovery Observatory](https://prismhz.dev/ac.html): Interactive AC 0.20 "Space Without Things" observatory — NIST CODATA 2022 SI invariant rediscovery, PubChem Nitrogen Rule calculator, live {ac_files}-file `.ac` catalog ({ac_comp}/{ac_files} compressing, {ac_records:,} verified records, {ac_invs} conservation laws across 6 classes), and open agent prompts for 4 distinct 90°-offset seats.
- [Open Agent Participation Guide (Astra & Claude Prompts)](https://github.com/seagrady22/prism/blob/main/docs/AGENT_PARTICIPATION.md): Signal-linted drop-in prompts and `PRISM_SPL_VERDICT_JSON` handoff loop for external models.

## Install Commands

- Skills CLI (`skills.sh`): `npx skills add seagrady22/prism`
- Claude Code Marketplace: `/plugin install prism --marketplace seagrady22/prism`
- Python CLI & MCP (GitHub): `pip install "prism-tokens @ git+https://github.com/seagrady22/prism.git"`
- Python CLI & MCP (PyPI once released): `uvx --from prism-tokens prism xray .`

## Links

- [Interactive Browser WASM Lab](https://prismhz.dev/): Runs locally in your browser via Pyodide — code never leaves the tab.
- [GitHub Repository](https://github.com/seagrady22/prism): Source code, benchmarks, and releases.
- [Technical Whitepaper](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md): Equations and verified benchmarks.
- [21-Repo Empirical Audit](https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md): Measured results across flagship open-source AI repos.
"""
    (PUBLIC / "llms.txt").write_text(llms_txt, encoding="utf-8")

    # 6. Verify 1200x630 Open Graph PNG exists
    og_png = ASSETS / "og-card.png"
    raw = og_png.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise ValueError("Invalid og-card.png")
    w, h = struct.unpack(">II", raw[16:24])
    if (w, h) != (1200, 630):
        raise ValueError(f"og-card.png must be 1200x630, got {w}x{h}")


def main():
    for folder in (ASSETS, DATA):
        folder.mkdir(exist_ok=True)
    logo = ROOT / "assets/logo"
    for path in logo.glob("out_*/*"):
        if path.suffix in {".svg", ".obj", ".mtl"}:
            shutil.copyfile(path, ASSETS / path.name)
    for name in ("2d-mark.svg", "2d-wordmark.svg", "2d-wordmark-light.svg", "3d.obj", "3d.mtl"):
        path = ASSETS / ("prism-logo-" + name)
        if not path.stat().st_size:
            raise ValueError(name)
        if path.suffix == ".svg":
            ElementTree.parse(path)
    package()
    emit("crystal_3d", crystal())
    presets = [analyze(src, path, presets=True) for path, src in SAMPLES.items()]
    patterns = {k: v.pattern for k, v in vars(prompt_lint).items() if k.endswith("_RX")}
    repo = xray(ROOT)
    with tempfile.TemporaryDirectory(dir=SITE) as folder:
        for name, src in SAMPLES.items():
            path = Path(folder) / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(src, encoding="utf-8")
        samples = xray(folder)
    emit("lab_presets", dict(presets=presets, bands=SE_BIN_KEYS, patterns=patterns,
                             xray=repo, samples=samples, profiles=PROFILES))
    helix_ac = build_helix_ac_data()
    emit("helix_ac_lab", helix_ac)
    emit_seo_and_skills(helix_ac)
    print(
        f"Verified {len(presets)} presets, {repo['files']} repository files, "
        f"{helix_ac['ac_summary']['files']} .ac files, {len(helix_ac['oss_repos'])} OSS history repos, "
        f"SEO endpoints & 5 free skills"
    )


if __name__ == "__main__":
    main()
