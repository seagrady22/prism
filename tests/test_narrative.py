"""Tests for `prism.narrative` — zero-dep prose spectroscopy & zero-overhead isolation."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from prism import hydrate_spans
from prism.cli import main as cli_main
from prism.narrative import (
    analyze_narrative,
    analyze_paragraph_fft,
    analyze_structural_hubs,
    analyze_subtext_phase_delta,
    compare_narratives,
    compute_narrative_band_spectrum,
    extract_narrative_chords,
    extract_narrative_skeleton,
    format_narrative_comparison,
    format_narrative_report,
    split_dialogue_narration,
    split_paragraphs,
)
from prism.platonic_hz import analyze_source_fft

PRISM_ROOT = Path(__file__).resolve().parents[1]


def _synthetic_subtext_story() -> str:
    """Compact deterministic story with strong spoken-vs-unspoken split, a central content hub,
    and localized chronological scenes."""
    paras = [
        # Act 1: Porch / Rat / Sovereign hub "Zoltan"
        'Clara sat on the cold porch under the dim "sun," watching Zoltan grip the sparrow. '
        "Zoltan never blinked; Zoltan watched every porch, every shadow, every silent breath.",
        '"Oh, yes, wonderful day! Fine, lovely, cheerful weather, dear!" Clara smiled tightly.',
        "Inside, her mind trembled in dread and silent terror. Nobody dared stop smiling when Zoltan listened.",
        "Zoltan walked past the garden gate and stared into the cellar. Dead leaves drifted across the empty porch.",
        '"It is so good and pleasant, Zoltan! Everything is happy and fine!" Arthur called aloud.',
        "Arthur could not breathe; his terrified thoughts raced in darkness because Zoltan never forgot a doubt.",
        # Act 2: Cellar / Lantern / Clockwork localized motif
        "Down in the cellar, Zoltan tapped the brass lantern beside the rusted clockwork pendulum. "
        "The lantern flickered over damp stone while the clockwork ticked slowly.",
        "Every pendulum swing echoed through the cellar around the brass lantern and rusted clockwork gears. "
        "Zoltan listened to the pendulum and broke the clockwork spring in silence.",
        "In the dark cellar, the broken lantern smoked and the dead pendulum froze. "
        "Zoltan left the cellar and walked back through the quiet hall without a word.",
        # Act 3: Dinner / Violin / Cake localized motif
        '"What a marvelous, lovely, happy supper! Play the violin, sweet friends, yes!" Clara cried brightly.',
        "At the dinner table, nobody touched the frosted cake while Marcus tuned the wooden violin. "
        "Marcus stared at the violin bow and whispered dark, frightened thoughts beneath his breath.",
        '"Good! Fine! Wonderful cake, Marcus! Smile and play the violin, please!" Arthur shouted cheerily.',
        "Marcus dropped the violin beside the untouched cake; his terrified mind snapped under the silence. "
        "No music remained, nothing moved, and Zoltan looked across the darkened table.",
        # Act 4: Snow / Void
        "The candle died in the dark room. Zoltan sat motionless while their silent dread filled the empty void.",
        '"Such a lovely, wonderful, happy evening, yes, truly good!" Clara mumbled into the darkness.',
        "Outside, dead snow buried the empty valley, and nobody dared think a forbidden thought under Zoltan.",
    ]
    return "\n\n".join(paras) + "\n"


def test_zero_overhead_and_zero_external_deps() -> None:
    """`prism.narrative` must stay completely unloaded on normal core usage and require zero third-party deps."""
    code = """
import sys
class _BlockThirdParty:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('numpy', 'scipy', 'wn', 'lab'):
            raise ImportError(f'{fullname} blocked')
        return None
sys.meta_path.insert(0, _BlockThirdParty())

import prism
from prism import extract_skeleton, compress_skeleton, run_repo_xray
from prism.mcp_server import PrismMCPServer

src = 'def add(a: int, b: int) -> int:\\n    return a + b\\n'
evs = extract_skeleton(src, 'demo.py')
assert evs
assert callable(compress_skeleton) and callable(run_repo_xray) and callable(PrismMCPServer)
# Strictly zero eager import overhead on code/MCP paths:
assert 'prism.narrative' not in sys.modules, 'prism.narrative must stay lazy until invoked'

# Lazy import works with all third-party deps blocked:
from prism import analyze_narrative
rep = analyze_narrative('Paragraph one.\\n\\n"Hello, wonderful friend!" she said.\\n\\nDark silence fell.')
assert 'prism.narrative' in sys.modules
assert rep.paragraph_count == 3
print('NARRATIVE_ZERO_OVERHEAD_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "NARRATIVE_ZERO_OVERHEAD_OK" in proc.stdout


def test_blank_line_collapsed_fft_eliminates_nyquist_artifact() -> None:
    # Build 24 double-spaced paragraphs whose lengths form a smooth slow wave (period = 12 paras)
    wave_lens = [8, 12, 18, 26, 34, 40, 42, 40, 34, 26, 18, 12] * 2
    prose = "\n\n".join(" ".join(["word"] * n) + "." for n in wave_lens) + "\n"

    # Raw line-stream FFT gets tricked by text/blank/text/blank alternation -> peak at 0.50 Hz!
    raw_fft = analyze_source_fft(prose)
    assert raw_fft.peak_hz == 0.5
    assert raw_fft.high_hz_share > 0.65

    # Narrative paragraph FFT collapses blank lines -> eliminates Nyquist spike & recovers low-Hz wave!
    para_fft = analyze_paragraph_fft(prose, null_seed=42)
    assert para_fft.spectrum.sample_count == 24
    assert para_fft.spectrum.peak_hz < 0.15
    assert para_fft.spectrum.high_hz_share < 0.05
    assert para_fft.low_hz_excess > 2.0


def test_dialogue_split_handles_curly_quotes_scare_quotes_and_subtext_flip() -> None:
    story = _synthetic_subtext_story()
    split = split_dialogue_narration(story)
    # Scare quote `"sun,"` stays in narration, spoken utterances extracted cleanly
    assert "sun" in split.narration_text.lower()
    assert all(utt.lower() != "sun," for _, utt in split.utterances)
    assert split.dialogue_words > 0 and split.narration_words > 0

    delta = analyze_subtext_phase_delta(story)
    assert delta.mode == "dual_track"
    assert delta.polarity_dialogue > 0.5
    assert delta.polarity_narration < 0.0
    assert delta.polarity_shift > 0.7
    assert delta.js_divergence_bits > 0.3
    assert delta.subtext_tension > 0.4

    # Curly quotes work identically
    curly = "\u201cYes, wonderful day!\u201d she smiled.\n\nDarkness never left the dead room."
    cs = split_dialogue_narration(curly)
    assert cs.dialogue_words == 3
    assert "wonderful" in cs.dialogue_text.lower()

    # Monologue-only text degrades cleanly without bogus tension
    mono = "I watched the dark wall in silence.\n\nNothing stirred inside my terrified mind.\n\nNo sound came."
    md = analyze_subtext_phase_delta(mono)
    assert md.mode == "monologue_only"
    assert md.subtext_tension == 0.0


def test_blind_laplacian_hubs_chords_and_band_spectrum() -> None:
    story = _synthetic_subtext_story()
    hubs = analyze_structural_hubs(story, window=2, max_vocab=48)
    assert hubs.fiedler_lambda > 0.0
    # Zoltan appears across all acts and should fuse into the structural backbone or top nodes
    struct_names = {t["token"] for t in hubs.structural_tokens}
    hub_names = {t["token"] for t in hubs.content_hubs}
    assert "zoltan" in struct_names or "zoltan" in hub_names

    # Localized cellar/clockwork/lantern & violin/cake scenes produce real phase chords
    chords = extract_narrative_chords(story, min_count=3, min_low_ratio=1.5, min_cosine=0.6, null_seed=42)
    assert chords.total_tokens > 100
    assert len(chords.chords) >= 1
    found_tokens = {m["token"] for c in chords.chords for m in c.members}
    assert found_tokens & {"cellar", "clockwork", "lantern", "pendulum", "violin", "cake"}

    bs = compute_narrative_band_spectrum(story, null_seed=42)
    assert set(bs.bands) == {"punctuation", "function", "pronoun_voice", "content_violet"}
    assert bs.bands["content_violet"]["macro_coherence"] > 1.0


def test_narrative_skeleton_disjoint_and_100pct_lossless_hydration() -> None:
    story = _synthetic_subtext_story()
    # Repeat paragraphs slightly to exceed 450-token single-beat floor
    long_story = (story + "\n") * 4
    evs = extract_narrative_skeleton(long_story, "story.txt", max_sections=6)
    assert len(evs) >= 2
    # Strictly ordered & disjoint
    for prev, cur in zip(evs, evs[1:]):
        assert prev.end_line < cur.start_line
    # 100% byte-exact lossless hydration via Prism core
    lines = long_story.splitlines()
    hydrated = hydrate_spans(evs, {"story.txt": long_story}, [e.event_id for e in evs])
    assert len(hydrated) == len(evs)
    for ev, span in zip(evs, hydrated):
        expected = "\n".join(lines[ev.start_line - 1 : ev.end_line])
        assert span.source == expected


def test_cli_narrative_single_json_query_and_compare(tmp_path: Path, capsys) -> None:
    story_a = tmp_path / "good_life_demo.txt"
    story_b = tmp_path / "warm_story.txt"
    story_a.write_text(_synthetic_subtext_story(), encoding="utf-8")
    story_b.write_text(
        '"What a wonderful, happy morning, dear friend!" Mary laughed warmly.\n\n'
        "The bright garden bloomed with sweet roses and gentle sunshine.\n\n"
        '"Yes, lovely and kind, truly the best day!" John smiled.\n\n'
        "They walked together in warm comfort and cheerful hope along the sunny lane.\n",
        encoding="utf-8",
    )

    # Single file text mode + --query granular cloud
    rc = cli_main(["narrative", str(story_a), "--query", "lantern clockwork", "--segments", "4"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "PRISM NARRATIVE" in out
    assert "SUBTEXT PHASE DELTA" in out
    assert "PRISM GRANULAR CLOUD" in out

    # Multi-file --compare --json
    rc2 = cli_main(["narrative", str(story_a), str(story_b), "--compare", "--json", "--no-null"])
    assert rc2 == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["reports"]) == 2
    assert len(payload["comparison"]) == 2

    # Direct comparison formatter
    reps = [
        analyze_narrative(story_a.read_text(encoding="utf-8"), title="Dread"),
        analyze_narrative(story_b.read_text(encoding="utf-8"), title="Warm"),
    ]
    comp = compare_narratives(reps)
    assert comp[0]["subtext_tension"] > comp[1]["subtext_tension"]
    assert "PRISM NARRATIVE CORPUS COMPARISON" in format_narrative_comparison(reps)
    assert "PRISM NARRATIVE" in format_narrative_report(reps[0])


def test_narrative_whitespace_blank_line_and_colliding_basename_query(tmp_path: Path, capsys) -> None:
    from prism.narrative import split_paragraphs

    # Whitespace-only blank line separates 2 paragraphs (joining soft-wrapped lines in paragraph 1)
    assert split_paragraphs("one\ntwo\n \nthree") == ("one two", "three")

    # Colliding basenames a/story.txt and b/story.txt both participate in --query granular cloud
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    fa = tmp_path / "a" / "story.txt"
    fb = tmp_path / "b" / "story.txt"
    fa.write_text("The brass telescope revealed a crimson nebula above the cliff.\n", encoding="utf-8")
    fb.write_text("The harbor lighthouse pulsed through thick fog at dawn.\n", encoding="utf-8")

    rc = cli_main(["narrative", str(fa), str(fb), "--query", "telescope nebula", "--json", "--no-null"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert "telescope" in payload["granular_cloud"]["cloud"].lower()
