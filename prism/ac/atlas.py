"""Top-down root-first `.ac` atlas, plain-English glossary, and spotlight formatters.

Implements Sean's visual-cortex top-down framing (`<= 4` choices per level, `1` spotlight
colour, fast root-to-root travel, tactful unpacking on arrival, `0` unexplained words):
  - `map_ac` / `build_ac_map` / `format_map_report`: Level 0 root map (`<= 350` tokens even
    across 195+ contracts), Level 1 `--bin` unpack, Level 2 `--expand` domain unpack.
  - `explain_term` / `explain_ac_concept` / `list_concepts` / `format_explain`: 4-category
    plain-English CONVEY glossary covering 100% of `VALID_DOCTOR_CODES`, `TOPOLOGIES`,
    postures, and 4-color full-spectrum concepts (`Blue/Science`, `Amber/Craft`,
    `Violet/Law`, `Magenta/Art`) with mechanically verified `bad_ac`/`good_ac` examples.
  - `format_doctor_spotlight` (`<= 120` tok) and `format_advise_spotlight` (`<= 150` tok).

Layer L7: imports ONLY Python 3.10+ stdlib + `prism._safe_io` + `prism.ac.{blueprint,
doctor, hindsight, syntax}`. Strictly acyclic — NEVER imports `prism.spectrum_mod`!
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import difflib
from fractions import Fraction
import math
from pathlib import Path
import re
from typing import Any

from prism._safe_io import safe_read_regular_file

from .blueprint import TOPOLOGIES
from .doctor import _NUMERIC_LAW_FORMS, diagnose_ac
from .hindsight import (
    MAX_AC_FILE_BYTES,
    MAX_HARVEST_FILES,
    VALID_DOCTOR_CODES,
    _collect_harvest_candidates,
    _infer_domain_topology,
)
from .syntax import parse, parse_domains

MAP_SCHEMA = "prism-ac-map-1"
EXPLAIN_SCHEMA = "prism-ac-explain-1"

HEALTH_BINS: tuple[str, ...] = ("broken", "needs-fix", "open-numeric", "clean-rules")
SHAPE_BINS: tuple[str, ...] = ("gates", "tables", "formulas", "multi")
EXPLAIN_CATEGORIES: tuple[str, ...] = ("basics", "shapes", "checks", "workflow")

# Pure-data 4-Color lens metadata (NEVER imports prism.spectrum_mod -> 0 Tarjan SCCs!)
LENS_GUIDE: dict[str, dict[str, str]] = {
    "science": {
        "color": "Blue",
        "nm": "475 nm",
        "discipline": "Science / Empiricist",
        "focus": "Measure real edge cases, test inert axes, and probe open space.",
    },
    "craft": {
        "color": "Amber",
        "nm": "590 nm",
        "discipline": "Craft / Builder",
        "focus": "Keep rules thin, readable, and within headroom limits.",
    },
    "law": {
        "color": "Violet",
        "nm": "420 nm",
        "discipline": "Law / Formalist",
        "focus": "Close conflicts, pin explicit defaults, and fail closed on missing cases.",
    },
    "art": {
        "color": "Magenta",
        "nm": "650 nm",
        "discipline": "Art / Synthesizer",
        "focus": "Split grab-bag domains and lift flat 1D checklists into clean 2D+ tables.",
    },
}

_HEALTH_DESCRIPTIONS: dict[str, str] = {
    "broken": "Parse or law conflict errors (fix first)",
    "needs-fix": "Structural or modeling smells (inert axis, 1D checklist, discrete holes)",
    "open-numeric": "Numeric threshold/formula rules with expected open number line",
    "clean-rules": "Clean contracts (0 fail, 0 warn)",
}

_SHAPE_DESCRIPTIONS: dict[str, str] = {
    "gates": "Pass/fail guards, Boolean cubes, and threshold gates",
    "tables": "Finite categorical lookup and dispatch tables",
    "formulas": "Exact algebraic, rational, or conservation formulas",
    "multi": "Hybrid domains mixing algebraic formulas with decision branches",
}

_CATEGORY_DESCRIPTIONS: dict[str, str] = {
    "basics": "Core building blocks of a rule table (.ac)",
    "shapes": "The rule shapes a contract can take",
    "checks": "What every doctor warning, error, and posture means",
    "workflow": "Top-down reading, hindsight, and 4-color spectrum tools",
}

_FINDING_PRIORITY: dict[str, int] = {
    "SYNTAX_FIX": 0,
    "LAW_CONFLICT": 1,
    "DEFAULT_CONFLICT": 2,
    "UNKNOWN_DOMAIN": 3,
    "INERT_AXIS": 4,
    "DISJOINT_GRAB_BAG_DOMAIN": 5,
    "PER_LAW_1D_CHECKLIST": 6,
    "CONSTANT_LAW": 7,
    "DISCRETE_INT_TRAP": 8,
    "COMPOUND_AXIS_NAME": 9,
    "EMPTY_SPACE_HOLES": 10,
    "HEADROOM_WARNING": 11,
    "TRIVIAL_CONJUNCTION_THEATER": 12,
    "POSTURE_CALIBRATION": 13,
}

_CODE_TO_LENS: dict[str, str] = {
    "SYNTAX_FIX": "law",
    "LAW_CONFLICT": "law",
    "DEFAULT_CONFLICT": "law",
    "UNKNOWN_DOMAIN": "law",
    "INERT_AXIS": "science",
    "DISJOINT_GRAB_BAG_DOMAIN": "art",
    "PER_LAW_1D_CHECKLIST": "art",
    "CONSTANT_LAW": "science",
    "COMPOUND_AXIS_NAME": "art",
    "DISCRETE_INT_TRAP": "science",
    "EMPTY_SPACE_HOLES": "science",
    "HEADROOM_WARNING": "craft",
    "TRIVIAL_CONJUNCTION_THEATER": "art",
    "POSTURE_CALIBRATION": "craft",
}


def _code_to_slug(code: str) -> str:
    return code.strip().lower().replace("_", "-")


def _est_tokens(text: str) -> int:
    if not text:
        return 0
    return math.ceil(len(text) / 4)


def _trim_to_token_budget(lines: list[str], max_tokens: int) -> str:
    """Keep as many leading lines as fit inside *max_tokens* without mid-word clipping."""
    max_chars = max(80, int(max_tokens) * 4)
    out: list[str] = []
    used = 0
    for ln in lines:
        add = len(ln) + 1
        if out and used + add > max_chars:
            break
        if not out and add > max_chars:
            out.append(ln[: max(1, max_chars - 4)].rstrip() + "...")
            used = max_chars
            break
        out.append(ln)
        used += add
    return "\n".join(out) + "\n"


def _concept(
    key: str,
    category: str,
    short: str,
    title: str,
    summary: str,
    detail: str,
    *,
    bad_ac: str | None = None,
    good_ac: str | None = None,
    try_cmd: str = "",
    see_also: tuple[str, ...] = (),
) -> dict[str, Any]:
    return {
        "key": key,
        "category": category,
        "short": short,
        "title": title,
        "summary": summary,
        "detail": detail,
        "bad_ac": bad_ac,
        "good_ac": good_ac,
        "try_cmd": try_cmd or f"prism ac explain {key}",
        "see_also": list(see_also),
    }


# ---------------------------------------------------------------------------
# 1. Plain-English CONVEY Glossary (`AC_CONCEPTS`)
# ---------------------------------------------------------------------------

_CONCEPT_LIST: tuple[dict[str, Any], ...] = (
    # --- Category 1: basics ---
    _concept(
        "rule-table",
        "basics",
        "A plain text file of exact input-to-output rules (.ac)",
        "Rule Table (.ac)",
        "An `.ac` file is a small, plain-text rule table that turns examples into verified formulas and checks for missing edge cases.",
        "Instead of hiding business logic in prose or scattered `if` statements, you list inputs (`for`/`given`), optional guards (`where`), and exact outputs (`expect`). Prism checks that no two rules contradict each other and probes gaps you did not test.",
        try_cmd="prism ac init --topology boundary",
        see_also=("domain", "law", "empty-space", "top-down"),
    ),
    _concept(
        "domain",
        "basics",
        "One self-contained decision space inside an .ac file",
        "Domain",
        "A `domain` groups laws that share the same inputs and decide one coherent question.",
        "Keep unrelated questions in separate `domain` blocks in the same file. Mixing unrelated axes into one domain creates a grab-bag where Prism cannot tell which inputs belong together.",
        try_cmd="prism ac map <file.ac>",
        see_also=("law", "disjoint-grab-bag-domain", "multi-domain", "rule-table"),
    ),
    _concept(
        "law",
        "basics",
        "One named rule block with inputs, guards, and expected outputs",
        "Law",
        "A `law` declares one named slice of a domain's behavior using `for`, `given`, `default`, `where`, and `expect`.",
        "Every law in a domain must agree wherever their input combinations overlap. Combining two laws that cover at least two varying inputs builds a real grid Prism can test and compress.",
        try_cmd="prism ac doctor <file.ac>",
        see_also=("domain", "law-conflict", "per-law-1d-checklist", "rule-table"),
    ),
    _concept(
        "empty-space",
        "basics",
        "Input combinations your examples did not spell out yet",
        "Empty Space",
        "Empty space is every valid input outside the examples you explicitly listed.",
        "For finite yes/no or enum tables, empty space means missing rows you usually want to close to 0 holes. For numeric contracts (like `visual_cortex.ac`), the number line is infinite, so open space is normal and expected (`open-numeric`) as long as each threshold is bracketed on both sides.",
        try_cmd="prism ac probe <file.ac>",
        see_also=("empty-space-holes", "closed-finite-table", "numeric-law", "visual-cortex"),
    ),
    _concept(
        "lenses",
        "basics",
        "Four perspective colors: Blue, Amber, Violet, and Magenta",
        "Four Perspective Lenses",
        "Prism groups reasoning into four coarse color lenses: Blue (Science), Amber (Craft), Violet (Law), and Magenta (Art).",
        "Blue checks measurements and hidden premises; Amber cuts straight to the thinnest reversible working slice; Violet enforces contracts, owners, and fail-closed guards; Magenta zooms out to unify competing tensions into one clearer shape.",
        try_cmd="prism stamp \"Measure latency logs before changing defaults.\"",
        see_also=("spectrum", "modulation", "stamp", "zero-ac"),
    ),
    # --- Category 2: shapes ---
    _concept(
        "rule-shape",
        "shapes",
        "The coarse structure of a contract: gates, tables, formulas, or multi",
        "Rule Shapes",
        "Every `.ac` domain falls into one of four coarse shapes: gates, tables, formulas, or multi.",
        "Seeing the coarse shape first lets you pick the right template and spot smells right away—for example, knowing whether empty space is a missing discrete row (`gates`/`tables`) or an expected open number line (`formulas`).",
        try_cmd="prism ac map <dir>",
        see_also=("boundary", "classification", "conservation", "top-down"),
    ),
    _concept(
        "boundary",
        "shapes",
        "Threshold or pass/fail guard separating safe from unsafe inputs",
        "Boundary Gate",
        "A boundary contract splits inputs across an explicit limit or safety condition (e.g., pass vs block).",
        "List test points right on both sides of each boundary (e.g., 45 and 46 words, 13 and 14 px) so the cutoff is pinned exactly instead of guessed.",
        try_cmd="prism ac init --topology boundary",
        see_also=("bool-cube", "precedence", "empty-space", "visual-cortex"),
    ),
    _concept(
        "classification",
        "shapes",
        "Routing inputs into named buckets or categories",
        "Classification Table",
        "A classification contract maps combinations of flags or enum values into clear named outcomes.",
        "Prefer string labels over raw integers (`0, 1, 2`) for categories so Prism treats them as finite choices instead of continuous numbers.",
        try_cmd="prism ac init --topology classification",
        see_also=("categorical-dispatch", "discrete-int-trap", "closed-finite-table", "rule-shape"),
    ),
    _concept(
        "equivalence",
        "shapes",
        "Checking when two conditions or representations agree",
        "Equivalence Cube",
        "An equivalence contract verifies that two paths, rules, or flags produce matching results across every combination.",
        "Cover the full finite grid so you get 0 empty-space holes and catch subtle disagreements between two definitions.",
        try_cmd="prism ac init --topology equivalence",
        see_also=("bool-cube", "boundary", "closed-finite-table", "rule-shape"),
    ),
    _concept(
        "state-machine",
        "shapes",
        "Allowed transitions from a current state given an event",
        "State Machine",
        "A state-machine contract pairs a current state with an incoming action or guard to decide the next state.",
        "Cover invalid transitions explicitly (failing closed) instead of leaving them unstated in empty space.",
        try_cmd="prism ac init --topology state_machine",
        see_also=("state-gate", "precedence", "empty-space-holes", "rule-shape"),
    ),
    _concept(
        "conservation",
        "shapes",
        "Exact arithmetic relation that must stay balanced across inputs",
        "Conservation Law",
        "A conservation contract encodes an exact equation (like `total == kept + dropped`) using integers or exact rationals (`9/2`).",
        "Never use floating-point decimals like `4.5` in `.ac`; write exact rationals like `9/2` so symbolic verification stays exact.",
        try_cmd="prism ac init --topology conservation",
        see_also=("numeric-law", "syntax-fix", "empty-space", "rule-shape"),
    ),
    _concept(
        "precedence",
        "shapes",
        "Ordered priority rules where earlier conditions beat later ones",
        "Precedence Gate",
        "A precedence contract resolves competing signals in a strict priority order (e.g., error beats warning beats ok).",
        "Make sure every higher-priority flag is tested both on and off against lower-priority flags so no axis becomes inert.",
        try_cmd="prism ac init --topology precedence",
        see_also=("state-gate", "inert-axis", "boundary", "rule-shape"),
    ),
    _concept(
        "paradox",
        "shapes",
        "Two plausible readings of a rule that must be separated cleanly",
        "Paradox / Knowledge Split",
        "A paradox contract pins down a tension between two perspectives (such as stated vs measured, or local vs global).",
        "Use distinct outputs or explicit epistemic status labels instead of collapsing the tension into one vague Boolean.",
        try_cmd="prism ac init --topology paradox",
        see_also=("knowledge-contract", "trivial-conjunction-theater", "rule-shape", "lenses"),
    ),
    _concept(
        "bool-cube",
        "shapes",
        "All-Boolean finite truth table (2^N combinations)",
        "Boolean Cube",
        "A Boolean cube tests every true/false combination of 2 to 5 independent yes/no axes.",
        "When every axis flips the output at least once and all 2^N rows are present, Prism certifies it as a clean closed table with 0 holes.",
        try_cmd="prism ac init --topology bool_cube",
        see_also=("equivalence", "closed-finite-table", "trivial-conjunction-theater", "inert-axis"),
    ),
    _concept(
        "numeric-law",
        "shapes",
        "Contract with integer or exact rational inputs and formulas",
        "Numeric Law",
        "A numeric law relates numbers using exact integer or rational (`p/q`) arithmetic and comparisons.",
        "Because numbers are unbounded, Prism reports open-space probes (`open-numeric`)—use them to check poles, sign flips, and threshold knees.",
        try_cmd="prism ac init --topology numeric_law",
        see_also=("conservation", "empty-space", "discrete-int-trap", "rule-shape"),
    ),
    _concept(
        "categorical-dispatch",
        "shapes",
        "Routing string categories and flags into structured outcomes",
        "Categorical Dispatch",
        "Categorical dispatch routes named string modes and guards to concrete actions or statuses.",
        "Keep every enum value as a quoted string (`\"fast\"`, `\"safe\"`) and verify the full Cartesian product to keep holes at 0.",
        try_cmd="prism ac init --topology categorical_dispatch",
        see_also=("classification", "closed-finite-table", "discrete-int-trap", "rule-shape"),
    ),
    _concept(
        "state-gate",
        "shapes",
        "State and guard combination controlling transitions or priority",
        "State Gate",
        "A state gate combines discrete states with safety/priority guards to approve, deny, or transition.",
        "Include both allowed and rejected transitions so no axis is dead and invalid jumps fail closed.",
        try_cmd="prism ac init --topology state_gate",
        see_also=("state-machine", "precedence", "inert-axis", "rule-shape"),
    ),
    _concept(
        "multi-domain",
        "shapes",
        "One .ac file holding several clean, independent domains",
        "Multi-Domain Contract",
        "A multi-domain file splits a larger system into several small `domain` blocks instead of one giant tangled grid.",
        "Splitting independent mechanisms keeps each domain small, avoids grab-bag warnings, and lets tools inspect or map one domain at a time.",
        try_cmd="prism ac init --topology multi_domain",
        see_also=("domain", "disjoint-grab-bag-domain", "top-down", "visual-cortex"),
    ),
    _concept(
        "knowledge-contract",
        "shapes",
        "Contract separating verified facts, assumptions, and unknowns",
        "Knowledge Contract",
        "A knowledge contract models provenance, uncertainty, and boundary conditions explicitly instead of guessing.",
        "Use explicit outcome labels when evidence is missing so callers fail closed rather than treating guesses as verified facts.",
        try_cmd="prism ac init --topology knowledge_contract",
        see_also=("paradox", "trivial-conjunction-theater", "lenses", "rule-shape"),
    ),
    # --- Category 3: checks (100% 1-to-1 coverage of VALID_DOCTOR_CODES + postures) ---
    _concept(
        "syntax-fix",
        "checks",
        "FAIL: Invalid .ac syntax, literal, or expression operator",
        "SYNTAX_FIX",
        "Your `.ac` file used syntax that Prism's exact grammar does not allow (such as floats like `0.5`, `True`, `in [...]`, or `for x = [...]`).",
        "Prism `.ac` uses lowercase `true`/`false`/`null`, exact rationals like `(1/2)`, `for x in [...]`, explicit `==`/`or` checks, and `a if cond else b` conditionals.",
        bad_ac="domain bad_lit\nlaw check\n    for ok in [True, False]\n    expect pass_ok = ok\n",
        good_ac="domain bad_lit\nlaw check\n    for ok in [false, true]\n    for ready in [false, true]\n    expect pass_ok = ok and ready\n",
        try_cmd="prism ac doctor <file.ac>",
        see_also=("law-conflict", "default-conflict", "conservation", "rule-table"),
    ),
    _concept(
        "law-conflict",
        "checks",
        "FAIL: Two laws give different answers for the same input",
        "LAW_CONFLICT",
        "Two laws in the same domain both match the exact same input row, but expect conflicting outputs.",
        "Tighten a `where` guard so the two laws cover disjoint inputs, or align their `expect` expressions so they agree on the overlap.",
        bad_ac="domain clash\nlaw a\n    for ok in [false, true]\n    for ready in [false, true]\n    expect out = true\nlaw b\n    given ok = true\n    given ready = true\n    expect out = false\n",
        good_ac="domain clash\nlaw a\n    for ok in [false, true]\n    for ready in [false, true]\n    where not (ok and ready)\n    expect out = true\nlaw b\n    given ok = true\n    given ready = true\n    expect out = false\n",
        try_cmd="prism ac doctor <file.ac>",
        see_also=("default-conflict", "law", "syntax-fix", "domain"),
    ),
    _concept(
        "default-conflict",
        "checks",
        "FAIL: Two laws set different default values for one field",
        "DEFAULT_CONFLICT",
        "Two laws inside the same domain declared conflicting `default` values for the exact same input field.",
        "Every law in a domain shares one default value per field. Align both `default` lines or remove the conflicting override.",
        bad_ac="domain def_clash\nlaw a\n    for ok in [false, true]\n    for ready in [false, true]\n    default ok = false\n    expect out = ok and ready\nlaw b\n    for ok in [false, true]\n    for ready in [false, true]\n    default ok = true\n    expect out = ok and ready\n",
        good_ac="domain def_clash\nlaw a\n    for ok in [false, true]\n    for ready in [false, true]\n    default ok = false\n    expect out = ok and ready\n",
        try_cmd="prism ac doctor <file.ac>",
        see_also=("law-conflict", "domain", "law", "syntax-fix"),
    ),
    _concept(
        "unknown-domain",
        "checks",
        "FAIL: Requested --domain name does not exist in this file",
        "UNKNOWN_DOMAIN",
        "You passed `--domain <name>`, but no `domain <name>` block with that spelling exists in the contract.",
        "Run `prism ac map <file.ac>` to see every domain name in the file, then pass one of those exact names.",
        try_cmd="prism ac map <file.ac>",
        see_also=("domain", "multi-domain", "top-down", "syntax-fix"),
    ),
    _concept(
        "inert-axis",
        "checks",
        "WARN: An input axis never changes any output across the table",
        "INERT_AXIS",
        "You varied an input axis in `for`, but flipping its value never changes a single output anywhere in the domain.",
        "Either wire that axis into an `expect` rule where it actually matters, or delete the dead axis so the contract does not pretend to check something it ignores.",
        bad_ac="domain dead_flag\nlaw gate\n    for ok in [false, true]\n    for unused_flag in [false, true]\n    expect allow = ok\n",
        good_ac="domain dead_flag\nlaw gate\n    for ok in [false, true]\n    for ready in [false, true]\n    expect allow = ok and ready\n",
        try_cmd="prism ac doctor --spotlight <file.ac>",
        see_also=("constant-law", "compound-axis-name", "bool-cube", "precedence"),
    ),
    _concept(
        "disjoint-grab-bag-domain",
        "checks",
        "WARN: One domain mixes laws that share zero inputs or outputs",
        "DISJOINT_GRAB_BAG_DOMAIN",
        "One `domain` block holds unrelated laws that do not share inputs or outputs with each other.",
        "Split each disconnected group of laws into its own named `domain` block in the same `.ac` file so each domain stays clean and focused.",
        bad_ac="domain bag\nlaw alpha\n    for a1 in [false, true]\n    for a2 in [false, true]\n    expect out_a = a1 and a2\nlaw beta\n    for b1 in [false, true]\n    for b2 in [false, true]\n    expect out_b = b1 or b2\n",
        good_ac="domain alpha_dom\nlaw alpha\n    for a1 in [false, true]\n    for a2 in [false, true]\n    expect out_a = a1 and a2\n\ndomain beta_dom\nlaw beta\n    for b1 in [false, true]\n    for b2 in [false, true]\n    expect out_b = b1 or b2\n",
        try_cmd="prism ac map <file.ac>",
        see_also=("domain", "multi-domain", "per-law-1d-checklist", "top-down"),
    ),
    _concept(
        "per-law-1d-checklist",
        "checks",
        "WARN: Every law varies only 1 input (flat list, no interactions)",
        "PER_LAW_1D_CHECKLIST",
        "Each law in the domain varies at most one input axis, turning the contract into a flat checklist that never tests how inputs interact.",
        "Combine interacting inputs in the same law (`for a in [...]` and `for b in [...]`) so Prism can check combinations and find real edge-case conflicts.",
        bad_ac="domain flat_list\nlaw check_mode\n    for mode in [\"a\", \"b\"]\n    expect status = \"ok\" if mode == \"a\" else \"wait\"\n",
        good_ac="domain flat_list\nlaw check_mode\n    for mode in [\"a\", \"b\"]\n    for armed in [false, true]\n    expect status = \"ok\" if (mode == \"a\" and armed) else \"wait\"\n",
        try_cmd="prism ac doctor --spotlight <file.ac>",
        see_also=("disjoint-grab-bag-domain", "classification", "bool-cube", "hindsight"),
    ),
    _concept(
        "constant-law",
        "checks",
        "WARN: An output or branch always produces the exact same value",
        "CONSTANT_LAW",
        "An output produces only one constant value across every row—or an `if/else` branch is never reached.",
        "Add failure/counterexample cases where the output flips to a different value, or delete the dead conditional branch.",
        bad_ac="domain tautology\nlaw always_yes\n    for a in [false, true]\n    for b in [false, true]\n    expect ok = true\n",
        good_ac="domain tautology\nlaw real_check\n    for a in [false, true]\n    for b in [false, true]\n    expect ok = a and b\n",
        try_cmd="prism ac doctor --spotlight <file.ac>",
        see_also=("inert-axis", "trivial-conjunction-theater", "boundary", "hindsight"),
    ),
    _concept(
        "compound-axis-name",
        "checks",
        "WARN: An axis name bundles two ideas with `_or_` or `_and_`",
        "COMPOUND_AXIS_NAME",
        "An input axis is named like `valid_and_signed`, which hides two separate conditions inside one flag.",
        "Split compound axes into two separate inputs (`valid` and `signed`) so combinations like `valid=true, signed=false` are tested explicitly.",
        bad_ac="domain bundled\nlaw gate\n    for valid_and_signed in [false, true]\n    for ready in [false, true]\n    expect allow = valid_and_signed and ready\n",
        good_ac="domain bundled\nlaw gate\n    for valid in [false, true]\n    for signed in [false, true]\n    for ready in [false, true]\n    expect allow = valid and signed and ready\n",
        try_cmd="prism ac doctor --spotlight <file.ac>",
        see_also=("inert-axis", "bool-cube", "boundary", "hindsight"),
    ),
    _concept(
        "discrete-int-trap",
        "checks",
        "WARN: Small integers like [0, 1] used as flags spawn rational midpoints",
        "DISCRETE_INT_TRAP",
        "Using `[0, 1]` or `[0, 1, 2]` as discrete flags tricks Prism into treating them as numbers and probing midpoints like `1/2` or `-1`.",
        "Replace `[0, 1]` flags with `[false, true]` and small mode codes with quoted string names like `[\"idle\", \"run\"]`.",
        bad_ac="domain flags\nlaw gate\n    for enabled in [0, 1]\n    for ready in [false, true]\n    expect allow = (enabled == 1) and ready\n",
        good_ac="domain flags\nlaw gate\n    for enabled in [false, true]\n    for ready in [false, true]\n    expect allow = enabled and ready\n",
        try_cmd="prism ac doctor --spotlight <file.ac>",
        see_also=("empty-space-holes", "numeric-law", "classification", "hindsight"),
    ),
    _concept(
        "trivial-conjunction-theater",
        "checks",
        "INFO: Single `a and b` gate hides distinct failure reasons",
        "TRIVIAL_CONJUNCTION_THEATER",
        "A single law with one `a and b` Boolean output bundles every failure mode into `false`, hiding *why* an input failed.",
        "Consider returning distinct failure-reason strings (like `visual_cortex.ac` does) so callers and tests distinguish every failure cause.",
        bad_ac="domain one_bool\nlaw gate\n    for has_key in [false, true]\n    for in_budget in [false, true]\n    expect ok = has_key and in_budget\n",
        good_ac="domain one_bool\nlaw gate\n    for has_key in [false, true]\n    for in_budget in [false, true]\n    expect status = \"missing_key\" if (not has_key) else (\"over_budget\" if (not in_budget) else \"ok\")\n",
        try_cmd="prism ac doctor <file.ac>",
        see_also=("bool-cube", "paradox", "visual-cortex", "classification"),
    ),
    _concept(
        "empty-space-holes",
        "checks",
        "WARN: Unobserved input combinations remain around your laws",
        "EMPTY_SPACE_HOLES",
        "Prism's empty-space prober found input combinations not explicitly covered by your examples.",
        "For finite discrete tables, run `prism ac doctor --emit-stubs` to fill missing rows. For numeric contracts, open space on the number line is expected (`open-numeric`)—just verify both sides of every threshold.",
        bad_ac="domain partial_cube\nlaw half\n    for a in [false, true]\n    for b in [false, true]\n    where a or b\n    expect out = a and b\n",
        good_ac="domain partial_cube\nlaw full\n    for a in [false, true]\n    for b in [false, true]\n    expect out = a and b\n",
        try_cmd="prism ac doctor --emit-stubs <file.ac>",
        see_also=("empty-space", "closed-finite-table", "discrete-int-trap", "numeric-law"),
    ),
    _concept(
        "posture-calibration",
        "checks",
        "INFO: Exhaustive finite table calibrated as CLOSED_FINITE_TABLE",
        "POSTURE_CALIBRATION",
        "Prism confirmed your finite categorical table has 0 holes and 0 inert axes, calibrating it from `MEMORIZING_CHAIN` to healthy `CLOSED_FINITE_TABLE`.",
        "No fix is required—this info note simply confirms that a decision tree over a complete finite table is healthy rather than overfit.",
        bad_ac="domain cal_demo\nlaw route\n    for tier in [\"free\", \"pro\", \"ent\"]\n    for region in [\"us\", \"eu\", \"ap\"]\n    expect code = \"f_us\" if (tier == \"free\" and region == \"us\") else (\"f_eu\" if (tier == \"free\" and region == \"eu\") else (\"f_ap\" if tier == \"free\" else (\"p_us\" if (tier == \"pro\" and region == \"us\") else (\"p_eu\" if (tier == \"pro\" and region == \"eu\") else (\"p_ap\" if tier == \"pro\" else (\"e_us\" if region == \"us\" else (\"e_eu\" if region == \"eu\" else \"e_ap\")))))))\n",
        good_ac="domain cal_demo\nlaw route\n    for tier in [\"free\", \"pro\"]\n    for region in [\"us\", \"eu\"]\n    expect fast = (tier == \"pro\" and region == \"us\")\n",
        try_cmd="prism ac doctor <file.ac>",
        see_also=("closed-finite-table", "memorizing-chain", "classification", "empty-space"),
    ),
    _concept(
        "headroom-warning",
        "checks",
        "WARN: Law approaches size, AST-node, or 10,000-case ceiling",
        "HEADROOM_WARNING",
        "A law's expression length, AST node count, or Cartesian case count is nearing Prism's safety ceiling (10,000 cases / 1,024 chars / 150 AST nodes).",
        "Split large nested conditionals into sibling laws with `where` guards or separate `domain` blocks so compilation stays fast and readable.",
        bad_ac=(
            "domain big_expr\nlaw wide\n"
            "    for a in [false, true]\n    for b in [false, true]\n"
            "    expect out = " + " or ".join(["(a and b)"] * 20) + "\n"
        ),
        good_ac="domain big_expr\nlaw wide\n    for a in [false, true]\n    for b in [false, true]\n    expect out = a and b\n",
        try_cmd="prism ac doctor --spotlight <file.ac>",
        see_also=("multi-domain", "domain", "syntax-fix", "rule-table"),
    ),
    _concept(
        "closed-finite-table",
        "checks",
        "Posture: Every finite combination is covered with 0 holes and 0 dead axes",
        "CLOSED_FINITE_TABLE",
        "A `CLOSED_FINITE_TABLE` posture means a finite yes/no or string table covers 100% of its grid with zero gaps and zero inert inputs.",
        "This is a healthy end state for lookup tables and routing rules that cannot shrink into a single arithmetic formula.",
        try_cmd="prism ac doctor <file.ac>",
        see_also=("posture-calibration", "memorizing-chain", "empty-space", "classification"),
    ),
    _concept(
        "memorizing-chain",
        "checks",
        "Posture: Compiled rule still looks like a case-by-case lookup list",
        "MEMORIZING_CHAIN",
        "A `MEMORIZING_CHAIN` posture means the compiler had to memorize rows one by one instead of finding a compact formula.",
        "For numeric domains this warns you may be missing a clean equation or mixing unrelated cases; for complete finite enum tables, doctor calibrates it to `CLOSED_FINITE_TABLE`.",
        try_cmd="prism ac audit <file.ac>",
        see_also=("closed-finite-table", "posture-calibration", "compressing-law", "underdetermined"),
    ),
    _concept(
        "compressing-law",
        "checks",
        "Posture: Examples collapsed into a compact general rule or formula",
        "COMPRESSING_LAW",
        "A `COMPRESSING_LAW` posture means Prism compressed your examples into a rule far smaller than the raw table.",
        "High compression (`records >> nodes`) is the ideal outcome: your examples express a crisp underlying law rather than an ad-hoc list.",
        try_cmd="prism ac audit <file.ac>",
        see_also=("boundary-rule", "closed-finite-table", "memorizing-chain", "conservation"),
    ),
    _concept(
        "boundary-rule",
        "checks",
        "Posture: Compact decision rule that splits inputs across thresholds or flags",
        "BOUNDARY_RULE",
        "A `BOUNDARY_RULE` posture means the compiled rule cleanly partitions inputs across explicit cutoffs or guards without memorizing rows.",
        "Check that each threshold has examples on both sides of the boundary so the cutoff stays pinned cleanly.",
        try_cmd="prism ac audit <file.ac>",
        see_also=("boundary", "compressing-law", "closed-finite-table", "empty-space"),
    ),
    _concept(
        "underdetermined",
        "checks",
        "Posture: Too few examples to pin down a unique algebraic formula yet",
        "UNDERDETERMINED",
        "An `UNDERDETERMINED` posture means multiple different formulas still fit your current numeric examples.",
        "Add a few more non-collinear numeric examples (run `prism ac probe` for rank-raising probes) until the formula is uniquely pinned.",
        try_cmd="prism ac probe <file.ac>",
        see_also=("compressing-law", "numeric-law", "empty-space", "memorizing-chain"),
    ),
    # --- Category 4: workflow (including full-spectrum concepts) ---
    _concept(
        "top-down",
        "workflow",
        "Show <= 4 coarse root bins first, then unpack only where you land",
        "Top-Down Orientation",
        "Start at the root with at most four coarse bins and one spotlight, then jump into a single bin or domain only when you need its details.",
        "Never dump 195 filenames or raw findings on screen at once. Use `prism ac map` at Level 0 (`<= 350` tok), `--bin` for Level 1, and `--expand` for Level 2.",
        try_cmd="prism ac map <dir>",
        see_also=("spotlight", "visual-cortex", "rule-shape", "hindsight"),
    ),
    _concept(
        "hindsight",
        "workflow",
        "Verified before-line-1 lessons harvested from past bugs and smells",
        "Hindsight Scars",
        "Hindsight turns past `.ac` mistakes into mechanically verified before-line-1 pre-flight rules (`prism ac advise`).",
        "Every built-in scar ships with a real `bad_ac` -> `good_ac` proof checked by `prism ac hindsight verify`, so advice stays grounded instead of turning into vague tips.",
        try_cmd="prism ac advise --spotlight",
        see_also=("spotlight", "top-down", "discrete-int-trap", "per-law-1d-checklist"),
    ),
    _concept(
        "spotlight",
        "workflow",
        "One single highest-leverage focus item (colours == 1)",
        "One-Colour Spotlight",
        "Spotlight mode highlights the single most important finding or rule first (`<= 120` tokens) instead of competing alerts.",
        "Follows `visual_cortex.ac`: one lone colour is spotted without hunting, while competing alerts force the reader to search.",
        try_cmd="prism ac doctor --spotlight <file.ac>",
        see_also=("visual-cortex", "top-down", "hindsight", "empty-space"),
    ),
    _concept(
        "visual-cortex",
        "workflow",
        "Measured limits for instant clarity: 1 spotlight, <= 4 choices, <= 45 words",
        "Visual Cortex Contract",
        "The visual-cortex contract sets measurable human-attention limits: 1 spotlight focus, <= 4 choices per level, <= 45 words on first look, and 0 unexplained words.",
        "Prism's `map`, `explain`, and `--spotlight` surfaces enforce these same limits directly so both humans and agents orient in seconds.",
        try_cmd="prism ac map <file.ac>",
        see_also=("top-down", "spotlight", "empty-space", "boundary"),
    ),
    _concept(
        "spectrum",
        "workflow",
        "Checking whether an answer spans all 4 perspective colors",
        "Full-Spectrum Check",
        "Spectrum analysis measures how much of an answer lives in Blue (Science), Amber (Craft), Violet (Law), and Magenta (Art).",
        "A single model reply usually lands in 1 or 2 colors and leaves blind spots. Checking the spread catches echo chambers before you ship a one-sided decision.",
        try_cmd="prism stamp \"Fail closed: check owner authority before changing defaults.\"",
        see_also=("lenses", "stamp", "modulation", "zero-ac"),
    ),
    _concept(
        "modulation",
        "workflow",
        "Turning 1 basis answer + 1 skeleton into all 4 perspective colors in O(1)",
        "O(1) Harmonic Modulation",
        "Modulation keeps your problem skeleton fixed and asks ONE model call to derive only the 3 missing perspective colors plus a White-Light synthesis.",
        "Instead of running 4 independent agents from scratch, modulation freezes the rules (or auto-lifted Valence-0 gaps) and pours strictly into the missing lenses, then mechanically audits whether each lens actually took hold.",
        try_cmd="prism reason \"Should we add a cache?\" --basis-text \"...\"",
        see_also=("lwr", "spectrum", "stamp", "zero-ac"),
    ),
    _concept(
        "stamp",
        "workflow",
        "Sub-millisecond, zero-LLM color fingerprint for any response text",
        "Passive O(1) Stamp",
        "`prism stamp` fingerprints any text into its dominant perspective color (Blue, Amber, Violet, or Magenta) in under a millisecond with zero LLM calls.",
        "It combines 12-pole prose spectroscopy with diminishing-returns lens cues and marks empty or signal-less text as `unmeasured` instead of guessing.",
        try_cmd="prism stamp \"Ship a thin reversible slice right now.\"",
        see_also=("lenses", "spectrum", "modulation", "lwr"),
    ),
    _concept(
        "zero-ac",
        "workflow",
        "Auto-lifting who/why/when/where/authority/reversibility when no .ac exists",
        "Zero-.ac Valence-0 Lifting",
        "When you do not have a formal `.ac` file yet, zero-`.ac` mode automatically lifts concrete constraints and unstated `who/why/when/where/authority/reversibility` axes from your bare question and basis answer.",
        "It also flags any axis that the basis answer silently assumed without the question stating it, giving O(1) modulation real rails before anyone writes a contract.",
        try_cmd="prism reason \"Walk 1-min or drive 10-min?\" --basis-text \"Drive.\"",
        see_also=("modulation", "lwr", "rule-table", "spectrum"),
    ),
    _concept(
        "lwr",
        "workflow",
        "Lost-Wax Reasoning: freeze the inverse mold, pour the 3 missing bands",
        "Lost-Wax Reasoning (LWR)",
        "Lost-Wax Reasoning (`prism reason` / `prism lwr`) freezes your `.ac` contract or zero-`.ac` gaps as an inverse mold, keeps 1 basis answer, and casts the 3 complementary colors in a single O(1) pass.",
        "After casting, Prism re-stamps every band to verify full-spectrum coverage, catch swapped voices, and reject cosmetic copies of the basis answer.",
        try_cmd="prism lwr --help",
        see_also=("modulation", "zero-ac", "stamp", "spectrum"),
    ),
)

AC_CONCEPTS: dict[str, dict[str, Any]] = {c["key"]: c for c in _CONCEPT_LIST}

_EXPLAIN_ALIASES: dict[str, str] = {
    "ac": "rule-table",
    ".ac": "rule-table",
    "contract": "rule-table",
    "holes": "empty-space-holes",
    "hole": "empty-space-holes",
    "1d": "per-law-1d-checklist",
    "checklist": "per-law-1d-checklist",
    "grab-bag": "disjoint-grab-bag-domain",
    "grabbag": "disjoint-grab-bag-domain",
    "inert": "inert-axis",
    "dead-axis": "inert-axis",
    "int-trap": "discrete-int-trap",
    "compound": "compound-axis-name",
    "headroom": "headroom-warning",
    "posture": "posture-calibration",
    "reason": "lwr",
    "lost-wax": "lwr",
    "lost-wax-reasoning": "lwr",
    "valence-0": "zero-ac",
    "valence0": "zero-ac",
    "without-ac": "zero-ac",
    "no-ac": "zero-ac",
    "color": "lenses",
    "colors": "lenses",
    "4-color": "lenses",
    "four-colors": "lenses",
    "blue": "lenses",
    "amber": "lenses",
    "violet": "lenses",
    "magenta": "lenses",
    "science": "lenses",
    "craft": "lenses",
    "art": "lenses",
    "shapes": "rule-shape",
    "topology": "rule-shape",
    "topologies": "rule-shape",
    "dispatch": "categorical-dispatch",
    "knowledge": "knowledge-contract",
    "open-numeric": "empty-space",
    "clean-rules": "closed-finite-table",
    "broken": "syntax-fix",
    "needs-fix": "inert-axis",
    "compressing": "compressing-law",
    "boundary-posture": "boundary-rule",
    "underdetermined-law": "underdetermined",
}


def _normalize_term(raw: str) -> str:
    s = raw.strip().lower().replace("_", "-").replace(" ", "-")
    s = re.sub(r"-+", "-", s).strip("-")
    return s


def list_concepts(category: str | None = None) -> dict[str, Any]:
    """List glossary concepts grouped into the 4 root categories (or unpacked for 1 category)."""
    if category is not None:
        cat = _normalize_term(category)
        if cat not in EXPLAIN_CATEGORIES:
            return {
                "schema": EXPLAIN_SCHEMA,
                "ok": False,
                "mode": "unknown_category",
                "query": category,
                "valid_categories": list(EXPLAIN_CATEGORIES),
                "suggestions": difflib.get_close_matches(cat, list(EXPLAIN_CATEGORIES), n=3, cutoff=0.4),
            }
        items = [
            {"key": c["key"], "title": c["title"], "short": c["short"]}
            for c in _CONCEPT_LIST
            if c["category"] == cat
        ]
        return {
            "schema": EXPLAIN_SCHEMA,
            "ok": True,
            "mode": "category",
            "category": cat,
            "description": _CATEGORY_DESCRIPTIONS[cat],
            "count": len(items),
            "items": items,
        }

    cats: dict[str, dict[str, Any]] = {}
    for cat in EXPLAIN_CATEGORIES:
        members = [c for c in _CONCEPT_LIST if c["category"] == cat]
        cats[cat] = {
            "description": _CATEGORY_DESCRIPTIONS[cat],
            "count": len(members),
            "starters": [c["key"] for c in members[:4]],
        }
    return {
        "schema": EXPLAIN_SCHEMA,
        "ok": True,
        "mode": "index",
        "total": len(_CONCEPT_LIST),
        "categories": cats,
    }


def explain_term(term: str | None = None) -> dict[str, Any]:
    """Look up a plain-English `.ac` / spectrum concept, category, or root index (`<= 4` categories)."""
    if term is None or not str(term).strip():
        return list_concepts(None)

    raw = str(term).strip()
    norm = _normalize_term(raw)
    if norm in EXPLAIN_CATEGORIES:
        return list_concepts(norm)

    resolved = _EXPLAIN_ALIASES.get(norm, norm)
    entry = AC_CONCEPTS.get(resolved)
    if entry is not None:
        return {
            "schema": EXPLAIN_SCHEMA,
            "ok": True,
            "mode": "term",
            "query": raw,
            "entry": dict(entry),
        }

    candidates = sorted(set(AC_CONCEPTS.keys()) | set(EXPLAIN_CATEGORIES) | set(_EXPLAIN_ALIASES.keys()))
    matches = difflib.get_close_matches(norm, candidates, n=4, cutoff=0.45)
    canonical_sugg: list[str] = []
    for m in matches:
        c = _EXPLAIN_ALIASES.get(m, m)
        if c not in canonical_sugg:
            canonical_sugg.append(c)
    return {
        "schema": EXPLAIN_SCHEMA,
        "ok": False,
        "mode": "unknown",
        "query": raw,
        "suggestions": canonical_sugg[:4],
        "categories": list(EXPLAIN_CATEGORIES),
    }


def format_explain(report: Mapping[str, Any]) -> str:
    """Render a top-down plain-English explanation (`<= 200` tok index, `<= 160` tok card)."""
    mode = report.get("mode")
    if mode == "index":
        lines = [
            f"PRISM AC EXPLAIN | 4 topic bins ({report.get('total', 0)} plain-English terms):",
        ]
        cats = report.get("categories") or {}
        for cat in EXPLAIN_CATEGORIES:
            info = cats.get(cat) or {}
            starters = ", ".join(info.get("starters") or ())
            lines.append(
                f"  - {cat:9s} ({info.get('count', 0):2d}): {info.get('description', '')} [{starters}]"
            )
        lines.append("Next: `prism ac explain <bin>` to unpack one bin, or `prism ac explain <term>` for a card.")
        return "\n".join(lines) + "\n"

    if mode == "category":
        cat = report.get("category", "")
        lines = [
            f"PRISM AC EXPLAIN | bin={cat} ({report.get('count', 0)} terms) — {report.get('description', '')}",
        ]
        for item in report.get("items") or ():
            lines.append(f"  - {item['key']:28s} {item['short']}")
        lines.append("Next: `prism ac explain <term>` for plain-English card + example.")
        return "\n".join(lines) + "\n"

    if mode == "term" and report.get("ok"):
        e = report["entry"]
        lines = [
            f"EXPLAIN [{e['category']}] {e['title']} (`{e['key']}`)",
            f"  Plain  : {e['summary']}",
            f"  Detail : {e['detail']}",
        ]
        if e.get("try_cmd"):
            lines.append(f"  Try    : `{e['try_cmd']}`")
        if e.get("see_also"):
            refs = ", ".join(f"`{k}`" for k in e["see_also"][:4])
            lines.append(f"  See    : {refs}  (`prism ac explain <term>`)")
        return "\n".join(lines) + "\n"

    query = report.get("query", "")
    sugg = report.get("suggestions") or []
    lines = [f"Unknown .ac concept: `{query}`."]
    if sugg:
        lines.append("Did you mean: " + ", ".join(f"`{s}`" for s in sugg))
    lines.append("Topic bins: " + ", ".join(EXPLAIN_CATEGORIES) + " (`prism ac explain`).")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 2. Domain Classification Helpers (Health Bin + Coarse Shape Bin)
# ---------------------------------------------------------------------------


_NUMERIC_OPEN_PROBE_KINDS: frozenset[str] = frozenset({
    "interior_gap",
    "interior_midpoint",
    "frontier_low",
    "frontier_high",
    "threshold_gap",
    "origin_gap",
    "hinge_knee",
    "guard_knee",
    "interval_wall",
    "rational_pole",
    "mod_pole",
    "hyperplane_witness",
    "tolerance_wall",
})


def _domain_has_numeric_axis(dsrc: str, drep: Mapping[str, Any]) -> bool:
    """True when the domain has numeric (Fraction) inputs or algebraic numeric outputs."""
    outs = drep.get("outputs") or {}
    if any(st.get("form") in _NUMERIC_LAW_FORMS for st in outs.values()):
        return True
    for pr in drep.get("probes") or ():
        for val in (pr.get("inputs") or {}).values():
            if isinstance(val, dict) and list(val.keys()) == ["$rational"]:
                return True
            if type(val) is Fraction:
                return True
    if dsrc:
        try:
            _, laws = parse(dsrc)
            for law in laws:
                for inp, _ in law.cases[:4]:
                    if any(type(v) is Fraction for v in inp.values()):
                        return True
        except ValueError:
            pass
    return False


def _is_purely_numeric_open_space(dsrc: str, drep: Mapping[str, Any]) -> bool:
    """True iff all empty-space probes (untruncated via ``probe_kinds_all``) are strictly numeric open-line probes."""
    if not _domain_has_numeric_axis(dsrc, drep):
        return False
    all_kinds = drep.get("probe_kinds_all")
    if isinstance(all_kinds, (list, tuple)) and all_kinds:
        return all(str(k) in _NUMERIC_OPEN_PROBE_KINDS for k in all_kinds)
    probes = drep.get("probes") or ()
    if not probes:
        return True
    return all(str(pr.get("kind") or "") in _NUMERIC_OPEN_PROBE_KINDS for pr in probes)


def classify_domain_health(
    dsrc: str,
    drep: Mapping[str, Any],
    dom_findings: Sequence[Mapping[str, Any]],
) -> str:
    """Classify one domain into one of the 4 coarse health bins."""
    if not drep.get("ok") or any(f.get("severity") == "FAIL" for f in dom_findings):
        return "broken"
    warn_codes = {str(f.get("code", "")) for f in dom_findings if f.get("severity") == "WARN"}
    if not warn_codes:
        return "clean-rules"
    if warn_codes == {"EMPTY_SPACE_HOLES"} and _is_purely_numeric_open_space(dsrc, drep):
        return "open-numeric"
    return "needs-fix"


def classify_domain_shape(
    dsrc: str,
    drep: Mapping[str, Any],
    dom_findings: Sequence[Mapping[str, Any]],
) -> tuple[str, str]:
    """Return ``(coarse_shape_bin, fine_topology)`` where coarse bin is in ``SHAPE_BINS``."""
    fine = _infer_domain_topology(dsrc, drep, dom_findings) if drep.get("ok") else "broken"
    if not drep.get("ok"):
        return "gates", fine

    outs = drep.get("outputs") or {}
    forms = {str(st.get("form", "")) for st in outs.values()}
    postures = {str(st.get("posture", "")) for st in outs.values()}
    has_numeric_form = bool(forms & _NUMERIC_LAW_FORMS)
    has_non_numeric_form = bool(forms - _NUMERIC_LAW_FORMS)

    if has_numeric_form and has_non_numeric_form:
        return "multi", fine
    if has_numeric_form or fine in ("numeric_law", "conservation"):
        return "formulas", fine
    if fine in ("bool_cube", "state_gate", "boundary", "precedence"):
        return "gates", fine
    if fine in ("categorical_dispatch", "classification", "equivalence", "knowledge_contract"):
        return "tables", fine
    if "CLOSED_FINITE_TABLE" in postures:
        return "tables", fine
    if _domain_has_numeric_axis(dsrc, drep):
        return "gates", fine
    return "tables", fine


def _top_finding_for(findings: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    if not findings:
        return None
    actionable = [f for f in findings if f.get("severity") in ("FAIL", "WARN")]
    pool = actionable if actionable else list(findings)
    return min(
        pool,
        key=lambda f: (
            0 if f.get("severity") == "FAIL" else (1 if f.get("severity") == "WARN" else 2),
            _FINDING_PRIORITY.get(str(f.get("code", "")), 99),
            int(f.get("line") or 0),
        ),
    )


def _spotlight_lens(health_bin: str, top_code: str | None) -> str:
    if top_code and top_code in _CODE_TO_LENS:
        return _CODE_TO_LENS[top_code]
    if health_bin == "broken":
        return "law"
    if health_bin == "needs-fix":
        return "science"
    if health_bin == "open-numeric":
        return "science"
    return "craft"


def _health_rank(health_bin: str) -> int:
    try:
        return HEALTH_BINS.index(health_bin)
    except ValueError:
        return len(HEALTH_BINS)


def _short_file_label(path_str: str) -> str:
    p = Path(path_str)
    if p.name == "contract.ac" and p.parent.name:
        return f"{p.parent.name}/{p.name}"
    return p.name or path_str


# ---------------------------------------------------------------------------
# 3. Top-Down Atlas (`map_ac` / `build_ac_map` / `format_map_report`)
# ---------------------------------------------------------------------------


def _index_findings_by_code(findings: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    by_code: dict[str, dict[str, Any]] = {}
    for f in findings:
        code = str(f.get("code") or "").upper()
        if code and code not in by_code:
            by_code[code] = dict(f)
    return by_code


def _analyze_ac_entry(
    file_label: str,
    text: str,
) -> tuple[list[dict[str, Any]], int, int]:
    """Analyze one `.ac` document into per-domain atlas records."""
    diag = diagnose_ac(text, probe_limit=6)
    try:
        dom_srcs = parse_domains(text)
    except ValueError:
        dom_srcs = {}

    records: list[dict[str, Any]] = []
    if not diag["domains"]:
        top_f = _top_finding_for(diag["findings"])
        top_code = str(top_f["code"]) if top_f else "SYNTAX_FIX"
        lens = _spotlight_lens("broken", top_code)
        f_by_code = _index_findings_by_code(diag["findings"])
        records.append({
            "file": file_label,
            "short_file": _short_file_label(file_label),
            "domain": Path(file_label).stem or "<contract>",
            "key": f"{_short_file_label(file_label)}::<parse_error>",
            "ok": False,
            "health_bin": "broken",
            "shape_bin": "gates",
            "topology": "broken",
            "laws": 0,
            "records": 0,
            "holes": 0,
            "fail_count": diag["summary"]["fail_count"],
            "warn_count": diag["summary"]["warn_count"],
            "live_axes": [],
            "inert_axes": [],
            "outputs": {},
            "top_code": top_code,
            "top_slug": _code_to_slug(top_code),
            "top_message": str(top_f["message"]) if top_f else "Contract failed to parse.",
            "top_fix": str(top_f["fix"]) if top_f else "Fix syntax errors before compiling.",
            "lens": lens,
            "finding_codes": sorted(f_by_code.keys()),
            "findings_by_code": f_by_code,
            "findings": list(diag["findings"][:6]),
        })
        return records, 0, 0

    for dname, drep in diag["domains"].items():
        dom_findings = [f for f in diag["findings"] if f.get("domain") == dname]
        dsrc = dom_srcs.get(dname, text)
        health = classify_domain_health(dsrc, drep, dom_findings)
        shape, fine_topo = classify_domain_shape(dsrc, drep, dom_findings)
        top_f = _top_finding_for(dom_findings)
        top_code = str(top_f["code"]) if top_f else None
        top_slug = _code_to_slug(top_code) if top_code else (
            "empty-space" if health == "open-numeric" else "closed-finite-table"
        )
        lens = _spotlight_lens(health, top_code)
        sens = drep.get("axis_sensitivity") or {}
        live_axes = sorted(k for k, st in sens.items() if not st.get("inert"))
        inert_axes = sorted(k for k, st in sens.items() if st.get("inert"))
        outs = {
            k: {
                "form": st.get("form"),
                "posture": st.get("posture"),
                "formula": st.get("formula"),
                "compression_ratio": st.get("compression_ratio"),
            }
            for k, st in sorted((drep.get("outputs") or {}).items())
        }
        fail_c = sum(1 for f in dom_findings if f.get("severity") == "FAIL")
        warn_c = sum(1 for f in dom_findings if f.get("severity") == "WARN")
        f_by_code = _index_findings_by_code(dom_findings)
        records.append({
            "file": file_label,
            "short_file": _short_file_label(file_label),
            "domain": dname,
            "key": f"{_short_file_label(file_label)}::{dname}",
            "ok": bool(drep.get("ok")),
            "health_bin": health,
            "shape_bin": shape,
            "topology": fine_topo,
            "laws": int(drep.get("laws", 0)),
            "records": int(drep.get("records", 0)),
            "holes": len(drep.get("probes") or ()),
            "fail_count": fail_c,
            "warn_count": warn_c,
            "live_axes": live_axes,
            "inert_axes": inert_axes,
            "outputs": outs,
            "top_code": top_code,
            "top_slug": top_slug,
            "top_message": str(top_f["message"]) if top_f else (
                f"Clean {shape} domain ({drep.get('laws', 0)} laws, {drep.get('records', 0)} records)."
            ),
            "top_fix": str(top_f["fix"]) if top_f else "No fixes needed.",
            "lens": lens,
            "finding_codes": sorted(f_by_code.keys()),
            "findings_by_code": f_by_code,
            "findings": list(dom_findings[:6]),
        })
    return records, int(diag["summary"]["laws"]), int(diag["summary"]["records"])


def _domain_sort_key(rec: Mapping[str, Any]) -> tuple[Any, ...]:
    return (
        _health_rank(str(rec["health_bin"])),
        -int(rec["fail_count"]),
        -int(rec["warn_count"]),
        -int(rec["holes"]),
        str(rec["short_file"]),
        str(rec["domain"]),
    )


def _select_spotlight(
    domains: Sequence[dict[str, Any]],
    spotlight: str | None = None,
) -> dict[str, Any] | None:
    if spotlight is None:
        return min(domains, key=_domain_sort_key) if domains else None
    needle = spotlight.strip()
    if not needle:
        raise ValueError("--spotlight target must be non-empty")
    if not domains:
        raise ValueError(f"spotlight target {spotlight!r} did not match any domain or finding code (0 domains loaded)")

    needle_low = needle.lower()
    needle_code = needle.upper().replace("-", "_")

    # 1. Exact `file::domain` or `short_file::domain`
    exact_key = [
        d for d in domains
        if d["key"].lower() == needle_low or f"{d['file']}::{d['domain']}".lower() == needle_low
    ]
    if len(exact_key) == 1:
        return exact_key[0]
    if len(exact_key) > 1:
        cands = ", ".join(d["key"] for d in exact_key[:8])
        raise ValueError(f"ambiguous --spotlight target {spotlight!r}; candidates: {cands}")

    # 2. Exact domain name (fail closed on ambiguity, matching --expand)
    exact_dom = [d for d in domains if d["domain"].lower() == needle_low]
    if len(exact_dom) == 1:
        return exact_dom[0]
    if len(exact_dom) > 1:
        cands = ", ".join(d["key"] for d in exact_dom[:8])
        raise ValueError(
            f"ambiguous --spotlight domain {spotlight!r} (found in {len(exact_dom)} files); pass one of: {cands}"
        )

    # 3. Doctor finding code (match against full non-truncated finding_codes and surface THAT finding!)
    code_hits = [
        d for d in domains
        if needle_code in (d.get("finding_codes") or ())
        or (d.get("top_code") or "").upper() == needle_code
    ]
    if code_hits:
        chosen = dict(min(code_hits, key=_domain_sort_key))
        matched_f = (chosen.get("findings_by_code") or {}).get(needle_code)
        if matched_f is not None:
            chosen["top_code"] = needle_code
            chosen["top_slug"] = _code_to_slug(needle_code)
            chosen["top_message"] = str(matched_f.get("message") or chosen["top_message"])
            chosen["top_fix"] = str(matched_f.get("fix") or chosen["top_fix"])
            chosen["lens"] = _spotlight_lens(str(chosen["health_bin"]), needle_code)
        return chosen

    # 4. Unique filename / short_file / file stem
    stem_hits = [
        d for d in domains
        if d["short_file"].lower() == needle_low
        or Path(d["file"]).name.lower() == needle_low
        or Path(d["file"]).stem.lower() == needle_low
    ]
    if len(stem_hits) == 1:
        return stem_hits[0]
    if len(stem_hits) > 1:
        cands = ", ".join(d["key"] for d in stem_hits[:8])
        raise ValueError(f"ambiguous --spotlight target {spotlight!r} ({len(stem_hits)} domains); pass one of: {cands}")

    avail = sorted({d["domain"] for d in domains} | {d["key"] for d in domains})
    close = difflib.get_close_matches(needle, avail, n=4, cutoff=0.45)
    hint = f" (did you mean: {', '.join(close)})" if close else f" (available domains: {', '.join(avail[:8])})"
    raise ValueError(f"spotlight target {spotlight!r} did not match any domain or finding code{hint}")


def _resolve_expand_target(domains: Sequence[dict[str, Any]], target: str) -> dict[str, Any]:
    needle = target.strip()
    if not needle:
        raise ValueError("--expand target must be non-empty")
    # 1. Exact `file::domain` or `short_file::domain`
    exact_key = [
        d for d in domains
        if d["key"] == needle or f"{d['file']}::{d['domain']}" == needle
    ]
    if len(exact_key) == 1:
        return exact_key[0]
    if len(exact_key) > 1:
        cands = ", ".join(d["key"] for d in exact_key[:8])
        raise ValueError(f"ambiguous --expand target {target!r}; candidates: {cands}")

    # 2. Exact domain name
    exact_dom = [d for d in domains if d["domain"] == needle]
    if len(exact_dom) == 1:
        return exact_dom[0]
    if len(exact_dom) > 1:
        cands = ", ".join(d["key"] for d in exact_dom[:8])
        raise ValueError(f"ambiguous domain {target!r} (found in {len(exact_dom)} files); pass one of: {cands}")

    # 3. Unique filename / short_file / file stem
    stem_hits = [
        d for d in domains
        if d["short_file"] == needle
        or Path(d["file"]).name == needle
        or Path(d["file"]).stem == needle
    ]
    if len(stem_hits) == 1:
        return stem_hits[0]
    if len(stem_hits) > 1:
        cands = ", ".join(d["key"] for d in stem_hits[:8])
        raise ValueError(f"ambiguous target {target!r} ({len(stem_hits)} domains); pass one of: {cands}")

    all_names = sorted({d["domain"] for d in domains} | {d["key"] for d in domains})
    close = difflib.get_close_matches(needle, all_names, n=4, cutoff=0.45)
    hint = f" (did you mean: {', '.join(close)})" if close else f" (available: {', '.join(all_names[:8])})"
    raise ValueError(f"unknown --expand target {target!r}{hint}")


def map_ac(
    paths: Sequence[str | Path] | None = None,
    *,
    text: str | None = None,
    entries: Sequence[tuple[str, str]] | None = None,
    source_label: str = "<inline>",
    bin_name: str | None = None,
    expand: str | None = None,
    spotlight: str | None = None,
    max_files: int = MAX_HARVEST_FILES,
    limit: int = 12,
    max_tokens: int = 350,
) -> dict[str, Any]:
    """Build a top-down root-first `.ac` atlas over files, directories, entries, or inline text."""
    modes_provided = sum(x is not None for x in (paths, text, entries))
    if modes_provided != 1:
        raise ValueError("Provide exactly one of 'paths', 'text', or 'entries'.")
    if bin_name is not None and expand is not None:
        raise ValueError("Specify at most one of 'bin_name' or 'expand'.")
    if type(max_files) is not int or not (1 <= max_files <= MAX_HARVEST_FILES):
        raise ValueError(f"max_files must be an integer between 1 and {MAX_HARVEST_FILES}")
    if type(limit) is not int or not (1 <= limit <= 64):
        raise ValueError("limit must be an integer between 1 and 64")
    if type(max_tokens) is not int or not (64 <= max_tokens <= 8192):
        raise ValueError("max_tokens must be an integer between 64 and 8192")

    valid_bins = set(HEALTH_BINS) | set(SHAPE_BINS)
    norm_bin: str | None = None
    if bin_name is not None:
        norm_bin = _normalize_term(bin_name)
        if norm_bin not in valid_bins:
            raise ValueError(
                f"unknown bin {bin_name!r}; choose a health bin ({', '.join(HEALTH_BINS)}) "
                f"or shape bin ({', '.join(SHAPE_BINS)})"
            )

    loaded_entries: list[tuple[str, str]] = []
    unreadable: list[str] = []
    truncated = False
    target_label = source_label

    if text is not None:
        if type(text) is not str:
            raise ValueError("text must be a string")
        loaded_entries.append((source_label, text))
    elif entries is not None:
        for lbl, body in entries:
            loaded_entries.append((str(lbl), str(body)))
    else:
        assert paths is not None
        if isinstance(paths, (str, bytes, bytearray, Path)):
            raise ValueError("paths must be a sequence of path strings/Path objects, not a bare str/bytes/Path")
        if not paths:
            raise ValueError("paths must not be empty")
        target_label = str(paths[0]) if len(paths) == 1 else f"{paths[0]} (+{len(paths) - 1})"
        selected, unreadable, truncated = _collect_harvest_candidates(paths, max_files=max_files)
        seen_inodes: set[tuple[int, int]] = set()
        for fpath, fp in selected:
            body, inode, err = safe_read_regular_file(
                fp,
                max_bytes=MAX_AC_FILE_BYTES,
                follow_symlink=False,
                strict_utf8=True,
            )
            if err is not None or body is None:
                unreadable.append(err or str(fp))
                continue
            if inode is not None and inode[1]:
                if inode in seen_inodes:
                    continue
                seen_inodes.add(inode)
            loaded_entries.append((fpath, body))

    all_domains: list[dict[str, Any]] = []
    total_laws = 0
    total_records = 0
    for lbl, body in loaded_entries:
        doms, nlaws, nrecs = _analyze_ac_entry(lbl, body)
        all_domains.extend(doms)
        total_laws += nlaws
        total_records += nrecs

    all_domains.sort(key=_domain_sort_key)

    health_counts = {b: 0 for b in HEALTH_BINS}
    shape_counts = {b: 0 for b in SHAPE_BINS}
    for d in all_domains:
        health_counts[d["health_bin"]] = health_counts.get(d["health_bin"], 0) + 1
        shape_counts[d["shape_bin"]] = shape_counts.get(d["shape_bin"], 0) + 1

    spot = _select_spotlight(all_domains, spotlight=spotlight)

    if expand is not None:
        chosen = _resolve_expand_target(all_domains, expand)
        return {
            "schema": MAP_SCHEMA,
            "level": 2,
            "target_label": target_label,
            "files_scanned": len(loaded_entries),
            "domains_total": len(all_domains),
            "laws_total": total_laws,
            "records_total": total_records,
            "truncated": truncated,
            "unreadable": sorted(dict.fromkeys(unreadable)),
            "health_bins": health_counts,
            "shape_bins": shape_counts,
            "expanded": chosen,
            "spotlight": chosen,
            "max_tokens": max_tokens,
        }

    if norm_bin is not None:
        if norm_bin in HEALTH_BINS:
            bin_kind = "health"
            matching = [d for d in all_domains if d["health_bin"] == norm_bin]
        else:
            bin_kind = "shape"
            matching = [d for d in all_domains if d["shape_bin"] == norm_bin]
        return {
            "schema": MAP_SCHEMA,
            "level": 1,
            "target_label": target_label,
            "files_scanned": len(loaded_entries),
            "domains_total": len(all_domains),
            "laws_total": total_laws,
            "records_total": total_records,
            "truncated": truncated,
            "unreadable": sorted(dict.fromkeys(unreadable)),
            "health_bins": health_counts,
            "shape_bins": shape_counts,
            "bin_kind": bin_kind,
            "bin_name": norm_bin,
            "bin_total": len(matching),
            "items": matching[:limit],
            "spotlight": matching[0] if matching else spot,
            "max_tokens": max_tokens,
        }

    return {
        "schema": MAP_SCHEMA,
        "level": 0,
        "target_label": target_label,
        "files_scanned": len(loaded_entries),
        "domains_total": len(all_domains),
        "laws_total": total_laws,
        "records_total": total_records,
        "truncated": truncated,
        "unreadable": sorted(dict.fromkeys(unreadable)),
        "health_bins": health_counts,
        "shape_bins": shape_counts,
        "spotlight": spot,
        "max_tokens": max_tokens,
    }


def build_ac_map(
    text: str,
    *,
    path: str | Path | None = None,
    spotlight: str | None = None,
    max_tokens: int = 350,
) -> dict[str, Any]:
    """Convenience single-document top-down map builder (wraps ``map_ac``)."""
    label = str(path) if path is not None else "<inline>"
    return map_ac(text=text, source_label=label, spotlight=spotlight, max_tokens=max_tokens)


def format_map_report(report: Mapping[str, Any], *, max_tokens: int | None = None) -> str:
    """Render Level 0 (`<= 350` tok), Level 1 (`--bin`), or Level 2 (`--expand`) atlas output."""
    budget = max_tokens if max_tokens is not None else int(report.get("max_tokens") or 350)
    level = int(report.get("level", 0))
    tgt = str(report.get("target_label") or "<target>")
    files_n = int(report.get("files_scanned", 0))
    doms_n = int(report.get("domains_total", 0))
    laws_n = int(report.get("laws_total", 0))
    recs_n = int(report.get("records_total", 0))
    trunc_s = "+" if report.get("truncated") else ""

    if level == 0:
        hb = report.get("health_bins") or {}
        sb = report.get("shape_bins") or {}
        lines = [
            f"PRISM AC MAP | files={files_n}{trunc_s} | domains={doms_n} | laws={laws_n} | records={recs_n}",
            "Health (4 bins): " + " | ".join(f"{b}={hb.get(b, 0)}" for b in HEALTH_BINS),
            "Shapes (4 bins): " + " | ".join(f"{b}={sb.get(b, 0)}" for b in SHAPE_BINS),
        ]
        spot = report.get("spotlight")
        if spot:
            lens_info = LENS_GUIDE.get(spot.get("lens", "science"), LENS_GUIDE["science"])
            msg = str(spot.get("top_message") or "")
            if len(msg) > 130:
                msg = msg[:127].rstrip() + "..."
            lines.extend([
                f"Spotlight [1]  : {spot['key']} ({spot['health_bin']} · {spot['shape_bin']})",
                f"  Why          : {msg}",
                f"  Lens focus   : [{lens_info['color']}/{spot['lens']}] {lens_info['focus']}",
            ])
            jump_target = spot["domain"] if files_n <= 1 else spot["key"]
            lines.append(f"Next (unpack)  : prism ac map {tgt} --expand {jump_target}")
            top_bin = next((b for b in HEALTH_BINS if hb.get(b, 0) > 0), "clean-rules")
            lines.append(f"Next (bin)     : prism ac map {tgt} --bin {top_bin}")
            lines.append(f"Explain term   : prism ac explain {spot['top_slug']}")
        else:
            lines.append("Spotlight [0]  : No .ac domains found.")
            lines.append("Explain term   : prism ac explain rule-table")
        if report.get("unreadable"):
            lines.append(f"Skipped        : {len(report['unreadable'])} unreadable path(s)")
        return _trim_to_token_budget(lines, budget)

    if level == 1:
        bname = str(report.get("bin_name") or "")
        bkind = str(report.get("bin_kind") or "health")
        btotal = int(report.get("bin_total", 0))
        items = report.get("items") or []
        desc = (_HEALTH_DESCRIPTIONS if bkind == "health" else _SHAPE_DESCRIPTIONS).get(bname, "")
        lines = [
            f"PRISM AC MAP | bin={bname} ({bkind}: {desc}) | showing {len(items)}/{btotal} domains",
        ]
        for item in items:
            code_tag = item.get("top_code") or "CLEAN"
            jump = item["domain"] if files_n <= 1 else item["key"]
            lines.append(
                f"  - {jump} [{item['health_bin']} · {item['shape_bin']} · "
                f"laws={item['laws']}, recs={item['records']}, top={code_tag}]"
            )
        if items:
            first_jump = items[0]["domain"] if files_n <= 1 else items[0]["key"]
            lines.append(f"Next: `prism ac map {tgt} --expand {first_jump}` | `prism ac explain {items[0]['top_slug']}`")
        return "\n".join(lines) + "\n"

    # Level 2: tactful unpack on arrival
    exp = report.get("expanded") or {}
    lens_info = LENS_GUIDE.get(exp.get("lens", "science"), LENS_GUIDE["science"])
    lines = [
        f"PRISM AC DOMAIN | {exp.get('key', '')} | health={exp.get('health_bin')} | shape={exp.get('shape_bin')} ({exp.get('topology')})",
        f"  Size   : laws={exp.get('laws', 0)} | records={exp.get('records', 0)} | holes={exp.get('holes', 0)}",
        f"  Axes   : live=[{', '.join(exp.get('live_axes') or ()) or 'none'}]"
        + (f" | INERT=[{', '.join(exp['inert_axes'])}]" if exp.get("inert_axes") else ""),
    ]
    outs = exp.get("outputs") or {}
    if outs:
        lines.append("  Outputs:")
        for ok_name, ost in list(outs.items())[:8]:
            form_s = str(ost.get("formula") or "")
            if len(form_s) > 90:
                form_s = form_s[:87].rstrip() + "..."
            lines.append(f"    - {ok_name} [{ost.get('posture')}] = {form_s}")
    lines.extend([
        f"  Focus  : {exp.get('top_message', '')}",
        f"  Fix    : {exp.get('top_fix', '')}",
        f"  Lens   : [{lens_info['color']}/{exp.get('lens')}] {lens_info['focus']}",
        f"  Explain: `prism ac explain {exp.get('top_slug', 'rule-table')}` | `prism ac explain {exp.get('shape_bin', 'rule-shape') if exp.get('shape_bin') in AC_CONCEPTS else 'rule-shape'}`",
    ])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 4. Root-First Spotlight Formatters (`doctor --spotlight`, `advise --spotlight`)
# ---------------------------------------------------------------------------


def format_doctor_spotlight(
    report: Mapping[str, Any],
    *,
    source_label: str = "<file>",
    max_tokens: int = 120,
) -> str:
    """Render a compact 1-spotlight doctor summary (`<= 120` tokens)."""
    sm = report.get("summary") or {}
    findings = report.get("findings") or []
    domains = report.get("domains") or {}

    if report.get("verdict") == "FAIL":
        hbin = "broken"
    else:
        warn_codes = {str(f.get("code", "")) for f in findings if f.get("severity") == "WARN"}
        hole_doms = {
            str(f.get("domain"))
            for f in findings
            if f.get("severity") == "WARN" and f.get("code") == "EMPTY_SPACE_HOLES" and f.get("domain")
        }
        if not warn_codes:
            hbin = "clean-rules"
        elif warn_codes == {"EMPTY_SPACE_HOLES"} and hole_doms and all(
            _is_purely_numeric_open_space("", domains[dn])
            for dn in hole_doms
            if dn in domains
        ):
            hbin = "open-numeric"
        else:
            hbin = "needs-fix"

    top_f = _top_finding_for(findings)
    short_lbl = _short_file_label(source_label)
    lines = [
        f"BIN: {hbin} | {short_lbl} (domains={sm.get('domains', 0)}, laws={sm.get('laws', 0)}, "
        f"recs={sm.get('records', 0)}, F:{sm.get('fail_count', 0)}/W:{sm.get('warn_count', 0)})",
    ]
    if top_f is not None:
        code = str(top_f.get("code", "SYNTAX_FIX"))
        slug = _code_to_slug(code)
        loc = str(top_f.get("domain") or "")
        if top_f.get("line"):
            loc = f"{loc}:{top_f['line']}" if loc else f"L{top_f['line']}"
        loc_s = f" ({loc})" if loc else ""
        fix_txt = str(top_f.get("fix") or "")
        if len(fix_txt) > 110:
            fix_txt = fix_txt[:107].rstrip() + "..."
        if hbin == "open-numeric":
            lines.append(f"Spotlight [1]: {code}{loc_s} — expected open number line ({sm.get('holes', 0)} probes).")
        else:
            lines.append(f"Spotlight [1]: [{top_f.get('severity')}] {code}{loc_s} -> {fix_txt}")
        lines.append(f"Next: `prism ac explain {slug}` | `prism ac map {short_lbl}` | `prism ac doctor {short_lbl}`")
    else:
        lines.append("Spotlight [1]: Clean rules (0 fail, 0 warn).")
        lines.append(f"Next: `prism ac map {short_lbl}` | `prism ac explain closed-finite-table`")
    return _trim_to_token_budget(lines, max_tokens)


def format_advise_spotlight(
    advice: Mapping[str, Any],
    *,
    max_tokens: int = 150,
) -> str:
    """Render a compact 1-spotlight before-line-1 hindsight card (`<= 150` tokens)."""
    topo = str(advice.get("topology") or "all")
    scars = list(advice.get("scars") or ())
    lines = [
        f"HINDSIGHT SPOTLIGHT | topology={topo} | {len(scars)} matched rule(s)",
    ]
    if scars:
        lead = scars[0]
        rule = str(lead.get("preflight_rule") or lead.get("title") or "")
        if len(rule) > 130:
            rule = rule[:127].rstrip() + "..."
        code = lead.get("doctor_code")
        slug = _code_to_slug(str(code)) if code else "hindsight"
        lines.append(f"Spotlight [1]: {rule} (`prism ac explain {slug}`)")
        for comp in scars[1:3]:
            crule = str(comp.get("title") or comp.get("preflight_rule") or "")
            if len(crule) > 72:
                crule = crule[:69].rstrip() + "..."
            cslug = _code_to_slug(str(comp["doctor_code"])) if comp.get("doctor_code") else "hindsight"
            lines.append(f"  + {crule} (`{cslug}`)")
    else:
        lines.append("Spotlight [1]: Start with 2+ orthogonal axes and check with `prism ac doctor`.")
    lines.append("Next: `prism ac advise` (full card) | `prism ac explain hindsight`")
    return _trim_to_token_budget(lines, max_tokens)


# Spec aliases from #273 Part 2 Track B
explain_ac_concept = explain_term
format_ac_explain = format_explain
format_ac_map = format_map_report

__all__ = [
    "AC_CONCEPTS",
    "EXPLAIN_CATEGORIES",
    "EXPLAIN_SCHEMA",
    "HEALTH_BINS",
    "LENS_GUIDE",
    "MAP_SCHEMA",
    "SHAPE_BINS",
    "build_ac_map",
    "classify_domain_health",
    "classify_domain_shape",
    "explain_ac_concept",
    "explain_term",
    "format_ac_explain",
    "format_ac_map",
    "format_advise_spotlight",
    "format_doctor_spotlight",
    "format_explain",
    "format_map_report",
    "list_concepts",
    "map_ac",
]
