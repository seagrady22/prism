"""Cross-domain longitudinal N -> P study & EN <-> Latin <-> Kanji Prism probe.

Runs Prism spectroscopy (lab/spectrum.py + lab/cpp_study.py) across:
  0. Assembly Evolution (1949 EDSAC -> 1955 IBM 704 -> 1970 PDP-11 -> x86-64 -> ARM64 -> WASM LEB128)
  1. Biology    (1971 80-col PDB vs modern mmCIF; UniProt txt vs json; GenBank flat vs FASTA)
  2. Astronomy  (1947 MPC 80-col NEA vs JPL SBDB JSON vs NASA Exoplanet Archive + chronological H-14 check)
  3. Physics    (CODATA 1998..2022 across the 2019 SI exact-constant wall; PDG mass_width vs pdgLive JSON)
  4. Chemistry  (240+ PubChem molecules across 6 notations: Title/IUPAC/InChI/InChIKey/SMILES/Formula + H-14 check)
  5. Mathematics (OEIS 1964 classic vs 2023+ modern N->P; arXiv LaTeX -> Metamath CC0 -> Lean 4 Mathlib)
  6. Cross-Cutting EN <-> Latin <-> Kanji Probe (PRISM-H13) on compiled C++20 (proving Space-3 0-byte
     invariance) AND across 50 aligned concepts spanning all 5 sciences.

Reads real public datasets cached in `.prism_hub/studies/` (gitignored).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from pathlib import Path

from lab.cpp_study import arm64_period4_peak, shannon_entropy
from lab.spectrum import assess_rework_risk, classify_bands, octave_spectrum, tokenize

ROOT = Path(__file__).resolve().parents[1]
STUDIES = ROOT / ".prism_hub" / "studies"


def zlib_ratio(raw: bytes) -> float:
    if not raw:
        return 1.0
    return round(len(raw) / max(1, len(zlib.compress(raw, level=9))), 3)


def text_metrics(text: str, *, path: str = "") -> dict:
    raw_b = text.encode("utf-8")
    toks = tokenize(text)
    rr = assess_rework_risk(text, path=path)
    oct4 = octave_spectrum(toks, resolution=4) if len(toks) >= 32 else {}
    v_2_4 = oct4.get("violet", {}).get("2-4")
    v_64 = oct4.get("violet", {}).get("64-128")
    v_512 = oct4.get("violet", {}).get("512+")
    # Character-level Shannon entropy (bits/char)
    c_counts = Counter(text)
    n_chars = len(text)
    h_char = (
        -sum((v / n_chars) * math.log2(v / n_chars) for v in c_counts.values())
        if n_chars > 0
        else 0.0
    )
    return {
        "chars": n_chars,
        "utf8_bytes": len(raw_b),
        "est_tok_b4": max(1, len(raw_b) // 4) if raw_b else 0,
        "prism_toks": len(toks),
        "bnd_pct": round(rr.bnd_share * 100.0, 2),
        "mag_tru_pct": round(rr.mag_tru_share * 100.0, 2),
        "r_rework": round(rr.rework_ratio, 3),
        "risk_tier": rr.risk_tier,
        "h_byte": round(shannon_entropy(raw_b), 3),
        "h_char": round(h_char, 3),
        "p4_byte": round(arm64_period4_peak(raw_b), 2) if len(raw_b) >= 64 else None,
        "zlib_x": zlib_ratio(raw_b),
        "v_2_4": v_2_4,
        "v_64_128": v_64,
        "v_512p": v_512,
    }


# ---------------------------------------------------------------------------
# 0. Assembly Evolution (1949 -> 2017+)
# ---------------------------------------------------------------------------

ASM_HISTORICAL: dict[str, tuple[int, str]] = {
    "1949_EDSAC_Initial_Orders": (
        1949,
        """T 64 K
P 56 F
A 100 F
S 101 F
E 14 F
T 102 F
A 100 F
T 101 F
A 102 F
T 100 F
E 2 F
A 100 F
T 103 F
Z F
""",
    ),
    "1955_IBM704_SAP": (
        1955,
        """GCD    CLA A
       STO T1
LOOP   CLA B
       TZE DONE
       CLA T1
       SUB B
       TMI SWAP
       STO T1
       TRA LOOP
SWAP   CLA B
       XCA
       CLA T1
       STO B
       STQ T1
       TRA LOOP
DONE   CLA T1
       STO RES
       TRA 1,4
""",
    ),
    "1970_PDP11_MACRO11": (
        1970,
        """GCD:    TST R1
        BEQ DONE
        CMP R0, R1
        BLO SWAP
        SUB R1, R0
        BR  GCD
SWAP:   MOV R0, R2
        MOV R1, R0
        MOV R2, R1
        BR  GCD
DONE:   RTS PC

SUMMAX: CLR R2
        CLR R3
SLOOP:  MOV (R0)+, R4
        ADD R4, R2
        CMP R4, R3
        BLE NEXT
        MOV R4, R3
NEXT:   SOB R1, SLOOP
        RTS PC
""",
    ),
}

KERNEL_CPP = r"""
#include <cstdint>
#include <cstddef>

extern "C" {
uint32_t prism_study_gcd(uint32_t a, uint32_t b) noexcept {
    while (b != 0u) {
        uint32_t t = a % b;
        a = b;
        b = t;
    }
    return a;
}

uint64_t prism_study_sum_max(const uint32_t* xs, size_t n, uint32_t* out_max) noexcept {
    uint64_t total = 0;
    uint32_t mx = 0;
    for (size_t i = 0; i < n; ++i) {
        const uint32_t v = xs[i];
        total += v;
        if (v > mx) mx = v;
    }
    if (out_max) *out_max = mx;
    return total;
}
}
"""


def run_assembly_evolution() -> dict:
    rows = []
    for name, (yr, src) in ASM_HISTORICAL.items():
        m = text_metrics(src, path=f"{name}.s")
        rows.append({"era": name, "year": yr, "kind": "historical_asm", **m})

    with tempfile.TemporaryDirectory(prefix="prism_asm_evo_") as td:
        tmp = Path(td)
        cpp = tmp / "kernel.cpp"
        cpp.write_text(KERNEL_CPP, encoding="utf-8")

        # 2003 x86-64 assembly via clang++ cross-target
        x86_s = tmp / "kernel_x86.s"
        r = subprocess.run(
            ["clang++", "-std=c++20", "-O2", "-target", "x86_64-apple-macos13", "-S", str(cpp), "-o", str(x86_s)],
            capture_output=True,
            text=True,
        )
        if r.returncode == 0 and x86_s.exists():
            txt = "\n".join(ln for ln in x86_s.read_text().splitlines() if not ln.strip().startswith("."))
            rows.append({"era": "2003_x86_64_clang_O2", "year": 2003, "kind": "compiled_asm", **text_metrics(txt, path="kernel_x86.s")})

        # 2011 ARM64 assembly + object binary
        arm_s = tmp / "kernel_arm64.s"
        arm_o = tmp / "kernel_arm64.o"
        r1 = subprocess.run(["clang++", "-std=c++20", "-O2", "-S", str(cpp), "-o", str(arm_s)], capture_output=True, text=True)
        r2 = subprocess.run(["clang++", "-std=c++20", "-O2", "-c", str(cpp), "-o", str(arm_o)], capture_output=True, text=True)
        if r1.returncode == 0 and arm_s.exists():
            txt = "\n".join(ln for ln in arm_s.read_text().splitlines() if not ln.strip().startswith("."))
            m = text_metrics(txt, path="kernel_arm64.s")
            if r2.returncode == 0:
                # Extract raw .text bytes using objdump -d or otool -t
                ot = subprocess.run(["otool", "-t", str(arm_o)], capture_output=True, text=True)
                hex_words = re.findall(r"\b[0-9a-f]{8}\b", ot.stdout)
                bin_bytes = b"".join(bytes.fromhex(w)[::-1] for w in hex_words)
                m["bin_text_bytes"] = len(bin_bytes)
                m["bin_h"] = round(shannon_entropy(bin_bytes), 3) if bin_bytes else None
                m["bin_p4"] = round(arm64_period4_peak(bin_bytes), 2) if len(bin_bytes) >= 32 else None
            rows.append({"era": "2011_ARM64_clang_O2", "year": 2011, "kind": "compiled_asm+bin", **m})

        # 2017+ WebAssembly standalone binary + WAT (if emcc present)
        if shutil.which("emcc"):
            wasm_out = tmp / "kernel.wasm"
            rw = subprocess.run(
                [
                    "emcc", "-std=c++20", "-O2", "-fno-exceptions", "-fno-rtti",
                    "-sSTANDALONE_WASM=1", "--no-entry",
                    "-Wl,--export=prism_study_gcd", "-Wl,--export=prism_study_sum_max",
                    str(cpp), "-o", str(wasm_out),
                ],
                capture_output=True,
                text=True,
            )
            if rw.returncode == 0 and wasm_out.exists():
                wb = wasm_out.read_bytes()
                rows.append({
                    "era": "2017_WASM_LEB128_O2",
                    "year": 2017,
                    "kind": "wasm_binary",
                    "bin_text_bytes": len(wb),
                    "bin_h": round(shannon_entropy(wb), 3),
                    "bin_p4": round(arm64_period4_peak(wb), 2),
                    "zlib_x": zlib_ratio(wb),
                })

        # Reference C++20 source itself
        rows.append({"era": "2020_CPP20_Source", "year": 2020, "kind": "source", **text_metrics(KERNEL_CPP, path="kernel.cpp")})

    return {"domain": "0_Assembly_Evolution_1949_2020", "rows": rows}


# ---------------------------------------------------------------------------
# 1. Biology (1971 PDB vs mmCIF, UniProt txt vs json, GenBank gb vs fasta)
# ---------------------------------------------------------------------------

def run_biology() -> dict:
    bio = STUDIES / "biology"
    pairs = []
    for pid in ("1MBN", "4HHB", "1INS", "1CYC", "2LYZ"):
        pdb_t = (bio / f"{pid}.pdb").read_text(encoding="utf-8", errors="replace")
        cif_t = (bio / f"{pid}.cif").read_text(encoding="utf-8", errors="replace")
        # Compare header/metadata slice (first 250 lines) AND full file metrics
        pdb_hdr = "\n".join(pdb_t.splitlines()[:250])
        cif_hdr = "\n".join(cif_t.splitlines()[:250])
        # Extract residue set for H-14 boundary test
        pdb_res = {ln[17:20].strip() for ln in pdb_t.splitlines() if ln.startswith(("ATOM  ", "HETATM"))}
        pairs.append({
            "id": pid,
            "pdb_full_bytes": len(pdb_t.encode()),
            "cif_full_bytes": len(cif_t.encode()),
            "pdb_hdr_250": text_metrics(pdb_hdr, path=f"{pid}.pdb"),
            "cif_hdr_250": text_metrics(cif_hdr, path=f"{pid}.cif"),
            "pdb_full_zlib_x": zlib_ratio(pdb_t.encode()),
            "cif_full_zlib_x": zlib_ratio(cif_t.encode()),
            "pdb_full_p4": round(arm64_period4_peak(pdb_t.encode()[:65536]), 2),
            "cif_full_p4": round(arm64_period4_peak(cif_t.encode()[:65536]), 2),
            "residues": sorted(pdb_res),
        })

    # H-14 reality check: ratchet residue/ligand vocabulary on first 2 proteins (1MBN, 4HHB) -> test held-out 3 (1INS, 1CYC, 2LYZ)
    train_res = set(pairs[0]["residues"]) | set(pairs[1]["residues"])
    held_breaches = {p["id"]: sorted(set(p["residues"]) - train_res) for p in pairs[2:]}

    up_txt = (bio / "P02185_myoglobin.txt").read_text(encoding="utf-8", errors="replace")
    up_json = (bio / "P02185_myoglobin.json").read_text(encoding="utf-8", errors="replace")
    gb_txt = (bio / "genbank_classic_3.gb").read_text(encoding="utf-8", errors="replace")
    gb_fa = (bio / "genbank_classic_3.fasta").read_text(encoding="utf-8", errors="replace")

    return {
        "domain": "1_Biology_1971_2026",
        "pdb_vs_cif": pairs,
        "h14_residue_ratchet": {"train_vocab_size": len(train_res), "held_out_new_tokens": held_breaches},
        "uniprot_txt": text_metrics(up_txt, path="P02185.txt"),
        "uniprot_json": text_metrics(up_json, path="P02185.json"),
        "genbank_flat": text_metrics(gb_txt, path="classic.gb"),
        "genbank_fasta": text_metrics(gb_fa, path="classic.fasta"),
    }


# ---------------------------------------------------------------------------
# 2. Astronomy (1947 MPC 80-col vs JPL SBDB JSON vs NASA Exoplanet Archive)
# ---------------------------------------------------------------------------

def run_astronomy() -> dict:
    ast = STUDIES / "astronomy"
    mpc_txt = (ast / "mpc_nea_80col.txt").read_text(encoding="utf-8", errors="replace")
    jpl_txt = (ast / "jpl_mpc_500_asteroids.json").read_text(encoding="utf-8", errors="replace")
    exo_txt = (ast / "nasa_exoplanets_500.json").read_text(encoding="utf-8", errors="replace")

    # H-14 Chronological Reality Check on NASA Exoplanets (Pass 1: train <= 2015, Pass 2: held-out >= 2016)
    exo = json.loads(exo_txt)
    train_m, train_sp = set(), set()
    n_train = n_held = 0
    for row in exo:
        yr = row.get("disc_year") or 0
        if yr <= 2015:
            n_train += 1
            if row.get("discoverymethod"):
                train_m.add(row["discoverymethod"])
            if row.get("st_spectype"):
                train_sp.add(row["st_spectype"][:1])
    held_m_new, held_sp_new = Counter(), Counter()
    for row in exo:
        yr = row.get("disc_year") or 0
        if yr >= 2016:
            n_held += 1
            dm = row.get("discoverymethod") or ""
            sp = (row.get("st_spectype") or "")[:1]
            if dm and dm not in train_m:
                held_m_new[dm] += 1
            if sp and sp not in train_sp:
                held_sp_new[sp] += 1

    # JPL asteroid orbital class ratchet (first 250 vs held-out 250)
    jpl = json.loads(jpl_txt)
    flds = jpl.get("fields", [])
    cls_i = flds.index("class") if "class" in flds else 3
    jdata = jpl.get("data", [])
    j_train = {r[cls_i] for r in jdata[:250] if r[cls_i]}
    j_breach = Counter(r[cls_i] for r in jdata[250:] if r[cls_i] and r[cls_i] not in j_train)

    return {
        "domain": "2_Astronomy_1947_2026",
        "mpc_80col_sample": text_metrics("\n".join(mpc_txt.splitlines()[:300]), path="mpc_nea.txt"),
        "jpl_sbdb_json": text_metrics(jpl_txt[:45000], path="jpl_sbdb.json"),
        "nasa_exo_json": text_metrics(exo_txt[:45000], path="exoplanets.json"),
        "h14_exo_chronological": {
            "train_le_2015": n_train,
            "held_ge_2016": n_held,
            "train_methods": sorted(train_m),
            "held_unseen_methods": dict(held_m_new),
            "train_spec_classes": sorted(train_sp),
            "held_unseen_spec_classes": dict(held_sp_new),
        },
        "h14_jpl_orbit_classes": {
            "train_250_classes": sorted(j_train),
            "held_250_unseen": dict(j_breach),
        },
    }


# ---------------------------------------------------------------------------
# 3. Physics (CODATA 1998..2022 across 2019 SI Wall + PDG 2024)
# ---------------------------------------------------------------------------

def run_physics() -> dict:
    phy = STUDIES / "physics"
    codata_rows = []
    for yr in ("1998", "2006", "2014", "2018", "2022"):
        txt = (phy / f"codata_{yr}.txt").read_text(encoding="utf-8", errors="replace")
        # 1998/2006 encode uncertainty inline as `6.626 068 76(52)` and mark exact implicitly by NO `(\d+)`!
        # 2014+ split uncertainty into its own column and tag exact explicitly as `(exact)`.
        data_lines = [ln for ln in txt.splitlines() if re.search(r"\s\d[\d\s.]*(?:\(\d+\)|e[+-]?\d+)?", ln) and not ln.strip().startswith(("Fundamental", "From:", "Source:", "Quantity", "---", "The "))]
        if int(yr) <= 2006:
            exact_n = sum(1 for ln in data_lines if not re.search(r"\(\d+\)", ln))
            exact_mode = "implicit_no_parens"
        else:
            exact_n = sum(1 for ln in data_lines if "(exact)" in ln)
            exact_mode = "explicit_(exact)"
        m = text_metrics(txt, path=f"codata_{yr}.txt")
        codata_rows.append({
            "year": int(yr),
            "data_rows": len(data_lines),
            "exact_rows": exact_n,
            "exact_pct": round(100.0 * exact_n / max(1, len(data_lines)), 1),
            "exact_encoding": exact_mode,
            **m,
        })

    pdg_mw = (phy / "pdg_mass_width_2024.txt").read_text(encoding="utf-8", errors="replace")
    pdg_json_all = "\n".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in sorted(phy.glob("pdg_*_2024.json"))
    )
    return {
        "domain": "3_Physics_1957_2026",
        "codata_longitudinal": codata_rows,
        "pdg_fixed_width": text_metrics(pdg_mw, path="pdg_mass_width.txt"),
        "pdg_live_json_10": text_metrics(pdg_json_all[:60000], path="pdg_live.json"),
    }


# ---------------------------------------------------------------------------
# 4. Chemistry (PubChem 240+ Molecules: 6-Notation Compression Ladder + H-14)
# ---------------------------------------------------------------------------

def run_chemistry() -> dict:
    ch = STUDIES / "chemistry"
    props = []
    seen = set()
    for fname in ("pubchem_50_famous.json", "pubchem_200.json"):
        obj = json.loads((ch / fname).read_text(encoding="utf-8"))
        for row in obj.get("PropertyTable", {}).get("Properties", []):
            cid = row.get("CID")
            if cid in seen:
                continue
            if all(row.get(k) for k in ("Title", "IUPACName", "MolecularFormula", "InChI", "InChIKey")):
                sm = row.get("ConnectivitySMILES") or row.get("CanonicalSMILES") or row.get("IsomericSMILES") or ""
                if sm:
                    row["_SMILES"] = sm
                    seen.add(cid)
                    props.append(row)

    ladder = {}
    for col, label in [
        ("IUPACName", "1_IUPAC_Systematic_Prose"),
        ("InChI", "2_InChI_2000s_Canonical"),
        ("InChIKey", "3_InChIKey_27char_Hash"),
        ("_SMILES", "4_SMILES_1988_Graph_Grammar"),
        ("Title", "5_Common_Trivial_Name"),
        ("MolecularFormula", "6_Molecular_Formula"),
    ]:
        corpus = "\n".join(str(r[col]) for r in props)
        m = text_metrics(corpus, path=f"{label}.txt")
        m["mean_chars_per_mol"] = round(sum(len(str(r[col])) for r in props) / len(props), 2)
        ladder[label] = m

    # H-14 reality check: ratchet chemical elements from first 50% of molecules, test held-out 50%
    elem_rx = re.compile(r"[A-Z][a-z]?")
    mid = len(props) // 2
    train_elems = {e for r in props[:mid] for e in elem_rx.findall(r["MolecularFormula"])}
    held_elems = Counter(e for r in props[mid:] for e in elem_rx.findall(r["MolecularFormula"]) if e not in train_elems)
    held_mols_ok = sum(1 for r in props[mid:] if set(elem_rx.findall(r["MolecularFormula"])) <= train_elems)

    return {
        "domain": "4_Chemistry_1960_2026",
        "n_molecules": len(props),
        "notation_ladder": ladder,
        "h14_element_ratchet": {
            "train_mols": mid,
            "held_mols": len(props) - mid,
            "train_elements": sorted(train_elems),
            "held_mols_covered_pct": round(100.0 * held_mols_ok / max(1, len(props) - mid), 1),
            "held_unseen_elements": dict(held_elems),
        },
    }


# ---------------------------------------------------------------------------
# 5. Mathematics (OEIS 1964 vs Modern N->P; arXiv -> Metamath CC0 -> Lean 4)
# ---------------------------------------------------------------------------

def run_mathematics() -> dict:
    ma = STUDIES / "mathematics"

    def analyze_oeis(path: Path) -> dict:
        seqs = json.loads(path.read_text(encoding="utf-8"))
        n_total = len(seqs)
        has_formula = sum(1 for s in seqs if s.get("formula"))
        has_prog = sum(1 for s in seqs if any(s.get(k) for k in ("program", "maple", "mathematica")))
        raw_data_chars = sum(len(s.get("data", "")) for s in seqs)
        formula_chars = sum(len("\n".join(s.get("formula", []))) for s in seqs)
        comment_chars = sum(len("\n".join(s.get("comment", []))) for s in seqs)
        data_corpus = "\n".join(s.get("data", "") for s in seqs)
        form_corpus = "\n".join("\n".join(s.get("formula", [])) for s in seqs)
        return {
            "n_seqs": n_total,
            "has_formula_pct": round(100.0 * has_formula / max(1, n_total), 1),
            "has_prog_pct": round(100.0 * has_prog / max(1, n_total), 1),
            "mean_data_chars": round(raw_data_chars / max(1, n_total), 1),
            "mean_formula_chars": round(formula_chars / max(1, n_total), 1),
            "mean_comment_chars": round(comment_chars / max(1, n_total), 1),
            "data_metrics": text_metrics(data_corpus, path="oeis_data.txt"),
            "formula_metrics": text_metrics(form_corpus[:45000], path="oeis_formula.tex"),
        }

    # arXiv math.NT LaTeX abstracts
    ax_root = ET.fromstring((ma / "arxiv_math_nt_50.xml").read_text(encoding="utf-8"))
    ns = {"a": "http://www.w3.org/2005/Atom"}
    abstracts = [el.text.strip() for el in ax_root.findall(".//a:entry/a:summary", ns) if el.text]
    arxiv_corpus = "\n\n".join(abstracts)

    mm_txt = (ma / "metamath_set_head.mm").read_text(encoding="utf-8", errors="replace")[:45000]
    lean_txt = (
        (ma / "lean_prime_infinite.lean").read_text(encoding="utf-8")
        + "\n"
        + (ma / "lean_divisors.lean").read_text(encoding="utf-8")
    )

    return {
        "domain": "5_Mathematics_1964_2026",
        "oeis_1964_classic": analyze_oeis(ma / "oeis_classic_30.json"),
        "oeis_2023_modern": analyze_oeis(ma / "oeis_modern_20.json"),
        "proof_formalism_ladder": {
            "1_arXiv_LaTeX_Abstracts_1991": text_metrics(arxiv_corpus, path="arxiv.tex"),
            "2_Metamath_ZFC_1992_CC0": text_metrics(mm_txt, path="set.mm"),
            "3_Lean4_Mathlib_2017p": text_metrics(lean_txt, path="mathlib.lean"),
        },
    }


# ---------------------------------------------------------------------------
# 6. Cross-Cutting EN <-> Latin <-> Kanji Probe (PRISM-H13)
# ---------------------------------------------------------------------------

CPP_EN = r"""
#include <cstdint>
#include <cstddef>
extern "C" uint32_t greatest_common_divisor(uint32_t first_value, uint32_t second_value) noexcept {
    while (second_value != 0u) {
        const uint32_t remainder = first_value % second_value;
        first_value = second_value;
        second_value = remainder;
    }
    return first_value;
}
extern "C" uint64_t array_sum_and_maximum(const uint32_t* values, size_t count, uint32_t* maximum_out) noexcept {
    uint64_t total_sum = 0;
    uint32_t current_max = 0;
    for (size_t index = 0; index < count; ++index) {
        const uint32_t item = values[index];
        total_sum += item;
        if (item > current_max) { current_max = item; }
    }
    if (maximum_out != nullptr) { *maximum_out = current_max; }
    return total_sum;
}
"""

CPP_LA = r"""
#include <cstdint>
#include <cstddef>
#define DUM while
#define SI if
#define PER for
#define REDDE return
#define CONSTANS const
#define NUMERUS32 uint32_t
#define NUMERUS64 uint64_t
#define MENSURA size_t
#define NIHIL nullptr
extern "C" NUMERUS32 divisor_communis_maximus(NUMERUS32 primus, NUMERUS32 secundus) noexcept {
    DUM (secundus != 0u) {
        CONSTANS NUMERUS32 residuum = primus % secundus;
        primus = secundus;
        secundus = residuum;
    }
    REDDE primus;
}
extern "C" NUMERUS64 summa_et_maximum_tabulae(CONSTANS NUMERUS32* tabula, MENSURA numerus, NUMERUS32* maximum_exitus) noexcept {
    NUMERUS64 summa_tota = 0;
    NUMERUS32 maximum_nunc = 0;
    PER (MENSURA index = 0; index < numerus; ++index) {
        CONSTANS NUMERUS32 elementum = tabula[index];
        summa_tota += elementum;
        SI (elementum > maximum_nunc) { maximum_nunc = elementum; }
    }
    SI (maximum_exitus != NIHIL) { *maximum_exitus = maximum_nunc; }
    REDDE summa_tota;
}
"""

CPP_JA = r"""
#include <cstdint>
#include <cstddef>
#define 間 while
#define 若 if
#define 繰 for
#define 戻 return
#define 定 const
#define 整32 uint32_t
#define 整64 uint64_t
#define 長 size_t
#define 空 nullptr
extern "C" 整32 最大公約数(整32 甲, 整32 乙) noexcept {
    間 (乙 != 0u) {
        定 整32 余 = 甲 % 乙;
        甲 = 乙;
        乙 = 余;
    }
    戻 甲;
}
extern "C" 整64 配列合計最大(定 整32* 配列, 長 個数, 整32* 最大出力) noexcept {
    整64 合計 = 0;
    整32 現在最大 = 0;
    繰 (長 番 = 0; 番 < 個数; ++番) {
        定 整32 値 = 配列[番];
        合計 += 値;
        若 (値 > 現在最大) { 現在最大 = 値; }
    }
    若 (最大出力 != 空) { *最大出力 = 現在最大; }
    戻 合計;
}
"""

# Strip preprocessor mapping lines when measuring pure language surface body
def body_only(src: str) -> str:
    return "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))


# Symmetric 9-keyword language-aware 12-pole maps across EN / Latin / Japanese-Kanji
EN_POLE = {
    "while": "ORD", "for": "ORD", "if": "CND", "return": "END",
    "const": "BND", "uint32_t": "BND", "uint64_t": "BND", "size_t": "BND", "nullptr": "BND",
}
LA_POLE = {
    "DUM": "ORD", "PER": "ORD", "SI": "CND", "REDDE": "END",
    "CONSTANS": "BND", "NUMERUS32": "BND", "NUMERUS64": "BND", "MENSURA": "BND", "NIHIL": "BND",
}
JA_POLE = {
    "間": "ORD", "繰": "ORD", "若": "CND", "戻": "END",
    "定": "BND", "整32": "BND", "整64": "BND", "長": "BND", "空": "BND",
    # Japanese explicit syntactic role particles (topic/subject/object/target/genitive/conjunction/locative)
    "は": "BND", "が": "BND", "を": "TRN", "に": "LOC", "へ": "LOC", "の": "BND", "と": "SEP", "で": "LOC",
}

# 6 parallel domain rule sentences (with Japanese explicit particles は/が/を/に/で/の vs Latin case inflections vs English)
PROSE_RULES_6 = [
    (
        "The compiler removes an unused overflow check when signed integer addition exceeds its bound.",
        "Compilator probationem superfluitatis inutilem removet cum additio integri signati limitem excedit.",
        "符号付き整数加算が上限を超える場合、コンパイラは未使用の溢れ検査を除去する。",
    ),
    (
        "Each protein structure stores atomic coordinates and chain identifiers inside a typed table.",
        "Quaeque structura proteini coordinatas atomicas et signa catenae in tabula typata servat.",
        "各蛋白質構造は原子座標と鎖識別子を型付き表に保存する。",
    ),
    (
        "Every asteroid orbit updates its eccentricity and inclination when new observations arrive.",
        "Omnis orbita asteroidis eccentricitatem et inclinationem renovat cum novae observationes adveniunt.",
        "新しい観測が到着すると、各小惑星軌道は離心率と軌道傾斜角を更新する。",
    ),
    (
        "The exact speed of light defines the meter from the cesium transition frequency.",
        "Celeritas lucis exacta metrum ex frequentia transitionis caesii definit.",
        "厳密な真空光速度はセシウム遷移周波数からメートルを定義する。",
    ),
    (
        "A canonical molecular string encodes every covalent bond and aromatic ring without ambiguity.",
        "Catena molecularis canonica omne vinculum covalens et anulum aromaticum sine ambiguitate inscribit.",
        "正規分子文字列は曖昧さなく各共有結合と芳香環を符号化する。",
    ),
    (
        "If an integer sequence admits a finite recurrence, then a closed program verifies every term.",
        "Si sequentia integrorum recurrentiam finitam admittit, programma clausum omnem terminum probat.",
        "整数列が有限漸化式を許すなら、閉じた計算手順が各項を検証する。",
    ),
]
CJK_TOK_RX = re.compile(
    r"==|!=|<=|>=|->|\+=|[A-Za-z_][A-Za-z0-9_]*|[\u4e00-\u9fff]+[0-9]*|[\u3040-\u30ff]+|\d+(?:\.\d+)?|[^\s]"
)


def lang_aware_bnd_share(text: str, extra_map: dict[str, str]) -> dict:
    toks = CJK_TOK_RX.findall(text)
    base_bands, _ = classify_bands(toks, resolution=12)
    remapped = [extra_map.get(t, b) for t, b in zip(toks, base_bands)]
    n = max(1, len(remapped))
    bnd = sum(1 for b in remapped if b == "BND")
    glue = sum(1 for b in remapped if b in ("SEP", "ORD", "END"))
    return {
        "morpheme_toks": len(toks),
        "aware_bnd_pct": round(100.0 * bnd / n, 2),
        "aware_r_rework": round((glue / n) / (bnd / n + 0.01), 3),
    }


# 30 aligned concepts across all 5 science domains: (domain, EN, LA, JA_Kanji, Symbolic_P)
SCIENCE_PARALLEL_30 = [
    # Biology (6)
    ("Biology", "sperm whale", "Physeter macrocephalus", "抹香鯨", "txid:9755"),
    ("Biology", "myoglobin oxygen protein", "myoglobinum proteina oxygenii", "心筋酸素結合蛋白質", "PDB:1MBN"),
    ("Biology", "hemoglobin red blood", "haemoglobinum sanguinis rubri", "血色素赤血球", "PDB:4HHB"),
    ("Biology", "deoxyribonucleic acid", "acidum deoxyribonucleicum", "脱酸素リボ核酸", "DNA"),
    ("Biology", "mitochondrial cell membrane", "membrana cellulae mitochondrii", "糸粒体細胞膜", "GO:0005740"),
    ("Biology", "enzyme catalytic site", "situs catalyticus enzymi", "酵素触媒部位", "EC:3.2.1.17"),
    # Astronomy (6)
    ("Astronomy", "near earth asteroid", "asteroides prope terram", "地球近傍小惑星", "NEA:APO"),
    ("Astronomy", "supernova explosion star", "stella nova maxima", "超新星爆発", "otype:SN*"),
    ("Astronomy", "extrasolar planet orbit", "orbita planetae extrasolaris", "太陽系外惑星軌道", "pl_orbper"),
    ("Astronomy", "interstellar dust nebula", "nebula pulveris interstellaris", "星間塵星雲", "otype:ISM"),
    ("Astronomy", "radial velocity redshift", "celeritas radialis rubra", "視線速度赤方偏移", "rvz_radvel"),
    ("Astronomy", "binary pulsar neutron star", "stella neutronica binaria", "連星中性子星", "otype:Psr"),
    # Physics (6)
    ("Physics", "speed of light vacuum", "celeritas lucis in vacuo", "真空光速度", "c=299792458"),
    ("Physics", "Planck constant quantum", "constans Planckiana quanta", "量子定数", "h=6.62607015e-34"),
    ("Physics", "elementary electric charge", "onus electricum elementare", "電気素量", "e=1.602176634e-19"),
    ("Physics", "kinetic energy momentum", "energia cinetica momentum", "運動エネルギー運動量", "E=p^2/2m"),
    ("Physics", "omega minus baryon", "baryon omega minus", "負オメガ重粒子", "PDG:3334"),
    ("Physics", "weak gauge boson", "boson mensurae debilis", "弱相互作用媒介粒子", "PDG:24"),
    # Chemistry (6)
    ("Chemistry", "acetylsalicylic acid aspirin", "acidum acetylsalicylicum", "アセチルサリチル酸", "CC(=O)OC1=CC=CC=C1C(=O)O"),
    ("Chemistry", "sulfuric acid hydrogen sulfate", "acidum sulfuricum", "硫酸", "OS(=O)(=O)O"),
    ("Chemistry", "sodium chloride table salt", "natrii chloridum sal", "塩化ナトリウム食塩", "[Na+].[Cl-]"),
    ("Chemistry", "ethanol ethyl alcohol", "aethanolum spiritus vini", "エタノール酒精", "CCO"),
    ("Chemistry", "caffeine stimulant alkaloid", "coffeinum alcaloidum", "珈琲因塩基", "CN1C=NC2=C1C(=O)N(C(=O)N2C)C"),
    ("Chemistry", "benzene aromatic carbon ring", "benzenum anulus aromaticus", "芳香族炭素環", "c1ccccc1"),
    # Mathematics (6)
    ("Mathematics", "infinitude of prime numbers", "infinitas numerorum primorum", "素数無限性", "∀n∃p>n,Prime(p)"),
    ("Mathematics", "greatest common divisor", "divisor communis maximus", "最大公約数", "gcd(a,b)"),
    ("Mathematics", "quadratic reciprocity theorem", "theorema reciprocitatis quadraticae", "平方剰余相互法則", "(p/q)(q/p)=(-1)^..."),
    ("Mathematics", "Fibonacci recurrence sequence", "sequentia recurrentiae Fibonacii", "漸化数列", "A000045:F(n)=F(n-1)+F(n-2)"),
    ("Mathematics", "continuous differentiable function", "functio continua differentiabilis", "連続微分可能関数", "f∈C^1(ℝ)"),
    ("Mathematics", "closed bounded compact set", "copia clausa finita compacta", "有界閉集合緊密", "K⊂ℝ^n compact"),
]


def run_language_probe() -> dict:
    # Part 6A: Compile EN / LA / JA C++20 and verify Space-3 binary SHA-256 invariance!
    code_rows = []
    text_hashes = {}
    with tempfile.TemporaryDirectory(prefix="prism_lang_probe_") as td:
        tmp = Path(td)
        for lang, src, extra in [
            ("English", CPP_EN, EN_POLE),
            ("Latin", CPP_LA, LA_POLE),
            ("Japanese_Kanji", CPP_JA, JA_POLE),
        ]:
            cpp = tmp / f"k_{lang}.cpp"
            obj = tmp / f"k_{lang}.o"
            cpp.write_text(src, encoding="utf-8")
            rc = subprocess.run(["clang++", "-std=c++20", "-O2", "-c", str(cpp), "-o", str(obj)], capture_output=True, text=True)
            bin_bytes = b""
            if rc.returncode == 0:
                ot = subprocess.run(["otool", "-t", str(obj)], capture_output=True, text=True)
                hex_words = re.findall(r"\b[0-9a-f]{8}\b", ot.stdout)
                bin_bytes = b"".join(bytes.fromhex(w)[::-1] for w in hex_words)
            sha = hashlib.sha256(bin_bytes).hexdigest()[:16] if bin_bytes else "COMPILE_ERR"
            text_hashes[lang] = sha
            bsrc = body_only(src)
            default_m = text_metrics(bsrc, path=f"k_{lang}.cpp")
            aware_m = lang_aware_bnd_share(bsrc, extra)
            code_rows.append({
                "lang": lang,
                "compile_ok": rc.returncode == 0,
                "space3_text_bytes": len(bin_bytes),
                "space3_sha256_16": sha,
                "chars": default_m["chars"],
                "utf8_bytes": default_m["utf8_bytes"],
                "bpe_proxy_b4": default_m["est_tok_b4"],
                "default_prism_toks": default_m["prism_toks"],
                "default_bnd_pct": default_m["bnd_pct"],
                "aware_morpheme_toks": aware_m["morpheme_toks"],
                "aware_bnd_pct": aware_m["aware_bnd_pct"],
                "h_char": default_m["h_char"],
                "zlib_x": default_m["zlib_x"],
            })

    # Part 6B: 30 aligned concepts across all 5 sciences
    sci_cols = {"English": [], "Latin": [], "Japanese_Kanji": [], "Symbolic_P": []}
    for _dom, en, la, ja, sym in SCIENCE_PARALLEL_30:
        sci_cols["English"].append(en)
        sci_cols["Latin"].append(la)
        sci_cols["Japanese_Kanji"].append(ja)
        sci_cols["Symbolic_P"].append(sym)

    sci_summary = {}
    for col, items in sci_cols.items():
        corpus = "\n".join(items)
        raw_b = corpus.encode("utf-8")
        # Character entropy & morpheme/word stats
        n_chars = sum(len(x) for x in items)
        n_bytes = sum(len(x.encode("utf-8")) for x in items)
        n_spaces = sum(x.count(" ") for x in items)
        c_counts = Counter(corpus)
        h_char = -sum((v / len(corpus)) * math.log2(v / len(corpus)) for v in c_counts.values())
        toks = CJK_TOK_RX.findall(corpus)
        sci_summary[col] = {
            "mean_chars": round(n_chars / len(items), 2),
            "mean_utf8_bytes": round(n_bytes / len(items), 2),
            "bytes_per_char": round(n_bytes / max(1, n_chars), 2),
            "mean_word_spaces": round(n_spaces / len(items), 2),
            "morpheme_toks": len(toks),
            "h_char_bits": round(h_char, 3),
            "total_bits_info_proxy": round(n_chars * h_char, 1),
            "zlib_bytes": len(zlib.compress(raw_b, level=9)),
            "default_prism_bnd_pct": text_metrics(corpus, path=f"sci_{col}.txt")["bnd_pct"],
        }

    # Part 6C: 6 parallel scientific/spec sentences (testing explicit Japanese particles vs Latin inflections vs English)
    prose_summary = {}
    for idx, (col, extra) in enumerate([("English", EN_POLE), ("Latin", LA_POLE), ("Japanese_Kanji", JA_POLE)]):
        corpus = "\n".join(row[idx] for row in PROSE_RULES_6)
        raw_b = corpus.encode("utf-8")
        c_counts = Counter(corpus)
        h_ch = -sum((v / len(corpus)) * math.log2(v / len(corpus)) for v in c_counts.values())
        aw = lang_aware_bnd_share(corpus, extra)
        dm = text_metrics(corpus, path=f"rules_{col}.txt")
        # Count explicit Japanese grammatical particles
        particles = sum(corpus.count(p) for p in ("は", "が", "を", "に", "の", "と", "で", "へ")) if col == "Japanese_Kanji" else 0
        prose_summary[col] = {
            "chars": len(corpus),
            "utf8_bytes": len(raw_b),
            "bpe_proxy_b4": len(raw_b) // 4,
            "default_prism_toks": dm["prism_toks"],
            "default_bnd_pct": dm["bnd_pct"],
            "aware_morpheme_toks": aw["morpheme_toks"],
            "aware_bnd_pct": aw["aware_bnd_pct"],
            "explicit_particles": particles,
            "h_char": round(h_ch, 3),
            "zlib_bytes": len(zlib.compress(raw_b, level=9)),
        }

    all_compiled = bool(code_rows) and all(
        r["compile_ok"] and r["space3_text_bytes"] > 0 and r["space3_sha256_16"] != "COMPILE_ERR"
        for r in code_rows
    )
    return {
        "domain": "6_Cross_Cutting_EN_Latin_Kanji_Probe_PRISM_H13",
        "code_space3_invariant": all_compiled and len(set(text_hashes.values())) == 1,
        "code_hashes": text_hashes,
        "code_comparison": code_rows,
        "science_30_concepts": sci_summary,
        "science_6_rule_sentences": prose_summary,
    }


def main() -> None:
    report = {
        "assembly": run_assembly_evolution(),
        "biology": run_biology(),
        "astronomy": run_astronomy(),
        "physics": run_physics(),
        "chemistry": run_chemistry(),
        "mathematics": run_mathematics(),
        "language_probe": run_language_probe(),
    }
    out = STUDIES / "cross_domain_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"WROTE {out}\n")

    # Print crisp tables
    print("=== 0. ASSEMBLY EVOLUTION (1949 -> 2020) ===")
    for r in report["assembly"]["rows"]:
        print(
            f"  {r['era']:28s} | chars={str(r.get('chars','-')):>4} | tok={str(r.get('prism_toks','-')):>3} "
            f"| BND={str(r.get('bnd_pct','-')):>5}% | H_b={str(r.get('h_byte', r.get('bin_h'))):>5} "
            f"| bin={str(r.get('bin_text_bytes','-')):>5} B | bin_P4={str(r.get('bin_p4','-')):>6}"
        )

    print("\n=== 1. BIOLOGY: 1971 PDB (80-col) vs MODERN mmCIF (5 Classic Proteins) ===")
    for p in report["biology"]["pdb_vs_cif"]:
        a, b = p["pdb_hdr_250"], p["cif_hdr_250"]
        print(
            f"  {p['id']}: PDB {p['pdb_full_bytes']:>7,} B (hdr BND={a['bnd_pct']:>4.1f}% R={a['r_rework']:>4.2f} P4={p['pdb_full_p4']:>5.1f}x) "
            f"-> mmCIF {p['cif_full_bytes']:>7,} B (hdr BND={b['bnd_pct']:>4.1f}% R={b['r_rework']:>4.2f} P4={p['cif_full_p4']:>5.1f}x)"
        )
    print("  H-14 Residue Ratchet (train 1MBN+4HHB -> held 1INS/1CYC/2LYZ):", report["biology"]["h14_residue_ratchet"])

    print("\n=== 2. ASTRONOMY: 1947 MPC 80-col vs JPL SBDB vs NASA Exoplanets ===")
    for k in ("mpc_80col_sample", "jpl_sbdb_json", "nasa_exo_json"):
        m = report["astronomy"][k]
        print(f"  {k:20s} | BND={m['bnd_pct']:>5.2f}% | R={m['r_rework']:>5.2f} | H_b={m['h_byte']} | P4={m['p4_byte']}x | zlib={m['zlib_x']}x")
    print("  H-14 Exoplanet Chronological Ratchet (<=2015 -> >=2016):", report["astronomy"]["h14_exo_chronological"])
    print("  H-14 JPL Asteroid Classes (first 250 -> held 250):", report["astronomy"]["h14_jpl_orbit_classes"])

    print("\n=== 3. PHYSICS: CODATA 1998 -> 2022 (2019 SI Exact Wall) + PDG 2024 ===")
    for r in report["physics"]["codata_longitudinal"]:
        print(
            f"  CODATA {r['year']}: rows={r['data_rows']:>3} | exact={r['exact_rows']:>3} ({r['exact_pct']:>4.1f}%) "
            f"| BND={r['bnd_pct']:>4.1f}% | R={r['r_rework']:>4.2f} | H_b={r['h_byte']} | zlib={r['zlib_x']}x"
        )
    for k in ("pdg_fixed_width", "pdg_live_json_10"):
        m = report["physics"][k]
        print(f"  {k:20s} | BND={m['bnd_pct']:>5.2f}% | R={m['r_rework']:>5.2f} | H_b={m['h_byte']} | zlib={m['zlib_x']}x")

    print(f"\n=== 4. CHEMISTRY: 6-Notation Compression Ladder ({report['chemistry']['n_molecules']} PubChem Molecules) ===")
    for lbl, m in report["chemistry"]["notation_ladder"].items():
        print(
            f"  {lbl:30s} | mean_ch={m['mean_chars_per_mol']:>5.1f} | BND={m['bnd_pct']:>5.2f}% "
            f"| R={m['r_rework']:>5.2f} | H_ch={m['h_char']} | zlib={m['zlib_x']}x"
        )
    print("  H-14 Element Ratchet (first 50% -> held 50%):", report["chemistry"]["h14_element_ratchet"])

    print("\n=== 5. MATHEMATICS: OEIS 1964 vs 2023 + Proof Formalism Ladder ===")
    for k in ("oeis_1964_classic", "oeis_2023_modern"):
        o = report["mathematics"][k]
        print(
            f"  {k:18s}: n={o['n_seqs']} | has_formula={o['has_formula_pct']:>5.1f}% | has_prog={o['has_prog_pct']:>5.1f}% "
            f"| mean_data={o['mean_data_chars']:>5.1f} ch | mean_formula={o['mean_formula_chars']:>6.1f} ch | formula_BND={o['formula_metrics']['bnd_pct']:>4.1f}%"
        )
    for lbl, m in report["mathematics"]["proof_formalism_ladder"].items():
        print(f"  {lbl:32s} | BND={m['bnd_pct']:>5.2f}% | R={m['r_rework']:>5.2f} | H_b={m['h_byte']} | zlib={m['zlib_x']}x")

    print("\n=== 6. CROSS-CUTTING EN <-> LATIN <-> KANJI PROBE (PRISM-H13) ===")
    lp = report["language_probe"]
    print(f"  Compiled C++20 Space-3 Binary Invariant? {lp['code_space3_invariant']}  hashes={lp['code_hashes']}")
    for r in lp["code_comparison"]:
        print(
            f"  {r['lang']:15s} | ch={r['chars']:>3} | utf8={r['utf8_bytes']:>3} B (BPE~{r['bpe_proxy_b4']:>3}) "
            f"| def_BND={r['default_bnd_pct']:>5.2f}% -> aware_BND={r['aware_bnd_pct']:>5.2f}% (morph={r['aware_morpheme_toks']:>3}) "
            f"| H_ch={r['h_char']} | space3={r['space3_text_bytes']} B"
        )
    print("  30 Aligned Science Concepts (Biology/Astro/Physics/Chem/Math):")
    for col, s in lp["science_30_concepts"].items():
        print(
            f"    {col:16s} | mean_ch={s['mean_chars']:>5.2f} | mean_B={s['mean_utf8_bytes']:>5.2f} ({s['bytes_per_char']} B/ch) "
            f"| spaces={s['mean_word_spaces']:>4.2f} | H_ch={s['h_char_bits']} | zlib={s['zlib_bytes']:>3} B"
        )


    print("  6 Parallel Science/Spec Rule Sentences (Particles vs Inflections vs English):")
    for col, s in lp["science_6_rule_sentences"].items():
        print(
            f"    {col:16s} | ch={s['chars']:>3} | utf8={s['utf8_bytes']:>3} B (BPE~{s['bpe_proxy_b4']:>3}) "
            f"| def_BND={s['default_bnd_pct']:>5.2f}% -> aware_BND={s['aware_bnd_pct']:>5.2f}% (morph={s['aware_morpheme_toks']:>3}, particles={s['explicit_particles']:>2}) "
            f"| H_ch={s['h_char']} | zlib={s['zlib_bytes']:>3} B"
        )


if __name__ == "__main__":
    main()
