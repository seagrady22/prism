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
from prism import prompt_lint
from prism.bands import SE_BIN_KEYS
from prism.cli import run_repo_xray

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
        "__init__ bands skeleton skeleton_types prompt_lint log_filter watchdog "
        "eidophone platonic_hz blind_prime recursive bio_primitives dsp_fx "
        "lang_jvm_clr lang_script_sci lang_polyglot_ext lang_whitepaper"
    )
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for name in modules.split():
            path = f"prism/{name}.py"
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
    print(f"Verified {len(presets)} presets and {repo['files']} repository files")


if __name__ == "__main__":
    main()
