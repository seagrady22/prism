"""Cross-version (Python 3.10-3.15) bare-CR and Unicode tokenization tests."""
from __future__ import annotations

from prism._defects_regex import _NOQA_S506_RE, _comment_noqa_s506_lines
from prism.bio_primitives import splice_mixed_source
from prism.blind_prime import alpha_normalize_source
from prism.defects import scan_python_defects
from prism.radiation import strip_comments_and_strings
from prism.skeleton_types import split_source_lines, strip_py_comments


def test_bare_cr_non_ascii_across_all_python_tokenizers() -> None:
    """Python 3.12+ C tokenizer must not raise UnicodeDecodeError on bare-CR + UTF-8."""
    sql_body = "SELECT id, name FROM users WHERE active = 1 -- " + ("x" * 100)
    src = (
        "import re\r"
        "x = '前'  # noqa: S506\r"
        "def 計算(値):\r"
        f'    """{sql_body}"""\r'
        "    return 値 + 1  # trailing comment\r"
    )

    stripped = strip_py_comments(src)
    assert "# noqa" not in stripped
    assert "# trailing" not in stripped
    assert "x = '前'" in stripped
    assert stripped.count("\r") == src.count("\r")

    assert _comment_noqa_s506_lines(src) == {2}
    assert scan_python_defects({"app/cr_unicode.py": src}) == []

    rad = strip_comments_and_strings(src, "app/cr_unicode.py")
    assert "noqa" not in rad
    assert "SELECT" not in rad
    assert "return 値 + 1" in rad

    blind = alpha_normalize_source(src, path="app/cr_unicode.py")
    assert "計算" not in blind.blind_source
    assert "値" not in blind.blind_source
    assert "return" in blind.blind_source
    compile(blind.blind_source, "", "exec")

    spliced = splice_mixed_source(src, "app/cr_unicode.py")
    assert len(spliced["introns"]) == 1
    assert spliced["introns"][0]["kind"] == "embedded_sql"
    assert spliced["introns"][0]["start_line"] == 4
    assert "SELECT" not in spliced["exon_code"]
    assert "return 値 + 1" in spliced["exon_code"]


def test_bare_cr_token_error_fallback_preserves_lines_and_statements() -> None:
    """Fallback paths on malformed bare-CR files must preserve line count and next statements."""
    # Unmatched '(' triggers TokenError consistently across Python 3.10-3.15
    mixed = "(\r#注\nπ=1"
    stripped = strip_py_comments(mixed)
    assert "#注" not in stripped
    assert len(split_source_lines(stripped)) == 3
    assert "π=1" in stripped

    rad = strip_comments_and_strings(mixed, "mixed.py")
    assert "#注" not in rad
    assert len(split_source_lines(rad)) == 3
    assert "π=1" in rad

    blind_err = alpha_normalize_source("x=1 # hi\ry=(2", path="broken.py")
    assert "# hi" not in blind_err.blind_source
    assert "v0=1" in blind_err.blind_source
    assert "v1=(2" in blind_err.blind_source


def test_form_feed_and_unicode_line_sep_keep_token_offsets_and_syntax_valid() -> None:
    """Strings containing \\x0c, \\x0b, U+2028, or U+2029 must keep offsets aligned and compile cleanly."""
    sql_body = "SELECT id, name FROM records WHERE kind = 'demo' -- " + ("y" * 100)
    src = (
        "SEP = '\x0c\x0b\u2028\u2029'\n"
        "def process_item(secret_value):\n"
        f'    """{sql_body}"""\n'
        "    return secret_value + 1\n"
    )

    blind = alpha_normalize_source(src, path="app/sep.py", strip_comments=True)
    assert "process_item" not in blind.blind_source
    assert "secret_value" not in blind.blind_source
    assert "'\x0c\x0b\u2028\u2029'" in blind.blind_source
    assert "return v" in blind.blind_source
    compile(blind.blind_source, "", "exec")

    spliced = splice_mixed_source(src, "app/sep.py")
    assert len(spliced["introns"]) == 1
    assert spliced["introns"][0]["kind"] == "embedded_sql"
    assert spliced["introns"][0]["start_line"] == 3
    assert "SELECT" not in spliced["exon_code"]
    assert "return secret_value + 1" in spliced["exon_code"]


def test_crlf_fstring_length_and_noqa_s506_parity() -> None:
    """CRLF sources preserve embedded f-string CRLFs, exact >=120-char intron lengths, and noqa boundaries."""
    src = "import yaml\r\ndata = yaml.load(raw)  # noqa: S506\r\n"
    assert _comment_noqa_s506_lines(src) == {2}
    assert scan_python_defects({"app/crlf.py": src}) == []
    assert _NOQA_S506_RE.search("# noqa:\rS506") is None
    stripped = strip_py_comments(src)
    assert stripped.endswith("\r\n")
    assert "# noqa" not in stripped
    assert "data = yaml.load(raw)" in stripped

    # Preserve embedded CRLF inside multiline f-string when strip_comments=False (Py 3.10-3.15)
    fstr_src = 'x=1\r\ny=f"""a\r\n{x}"""'
    blind = alpha_normalize_source(fstr_src, path="app/fstr.py", strip_comments=False)
    assert blind.blind_source == 'v0=1\r\nv1=f"""a\r\n{v0}"""'

    # Preserve exact raw token length (>= 120) for CRLF-delimited docstrings
    doc_src = 'x="""' + ("a" * 112) + '\r\n"""'
    spliced = splice_mixed_source(doc_src, "app/doc.py")
    assert spliced["mixed"] is True
    assert len(spliced["introns"]) == 1
