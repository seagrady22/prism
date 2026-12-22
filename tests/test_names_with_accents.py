"""The map has every name as it stands in the file, also with letters outside A to Z: Überstunden, état, 合計."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

import prism
from prism._plain_names import _other_word_rx, plain_names, _STRETCH_RX
from prism.lang_registry import LANG_WRAPPERS
from prism.mcp_server import PrismMCPServer
from prism.skeleton import KNOWS_OTHER_LETTERS, extract_skeleton
from prism.skeleton_types import estimate_tokens, split_source_lines

NAMES = ("Overtime", "orders", "state")
IN_OTHER_LETTERS = {
    "German and French": ("Überstunden", "aufträge", "état"),
    "Russian": ("Сотрудник", "заказы", "счёт"),
    "Japanese": ("残業", "注文", "状態"),
}
SAMPLES = {
    "pay.cs": "public class Overtime {\n    public int orders(int state) {\n        return state;\n    }\n}\n",
    "pay.vb": "Public Class Overtime\n    Public Function orders(state As Integer) As Integer\n        Return state\n    End Function\nEnd Class\n",
    "pay.bas": "Public Function orders(state As Integer) As Integer\n    orders = state\nEnd Function\nPublic Sub Overtime()\nEnd Sub\n",
    "pay.vbs": "Class Overtime\n  Public Sub orders()\n  End Sub\nEnd Class\nSub state()\nEnd Sub\n",
    "pay.sql": "CREATE TABLE orders (\n    Id INT\n);\nGO\nCREATE PROCEDURE Overtime\nAS\nBEGIN\n    SELECT 1;\nEND\nGO\nCREATE VIEW state AS SELECT 1;\n",
    "pay.ps1": "function Get-orders {\n    param($state)\n    return 1\n}\nfunction Overtime { return 2 }\n",
    "pay.bat": "@echo off\ncall :orders\ngoto :eof\n:orders\necho 1\ngoto :eof\n:Overtime\necho 2\n",
    "pay.java": "public class Overtime {\n    public int orders(int state) {\n        return state;\n    }\n}\n",
    "pay.ts": "export class Overtime {\n    orders(state: number): number {\n        return state;\n    }\n}\nexport const state = (x: number) => { return x; };\n",
    "pay.go": "package main\n\ntype Overtime struct {\n\tA int\n}\n\nfunc (o Overtime) orders(state int) int {\n\treturn state\n}\n",
    "pay.rs": "pub struct Overtime {\n    a: i32,\n}\n\nimpl Overtime {\n    pub fn orders(&self) -> i32 {\n        1\n    }\n}\n\nfn state() -> i32 {\n    1\n}\n",
    "pay.cpp": "class Overtime {\npublic:\n    int orders(int state) {\n        return state;\n    }\n};\n\nint state() {\n    return 1;\n}\n",
    "pay.php": "<?php\nclass Overtime {\n    public function orders($state) {\n        return $state;\n    }\n}\nfunction state() {\n    return 1;\n}\n",
    "pay.pas": "unit orders;\ninterface\nfunction Overtime(state: Integer): Integer;\nimplementation\nfunction Overtime(state: Integer): Integer;\nbegin\n  Result := state;\nend;\nend.\n",
    "pay.css": ".Overtime { color: red; }\n#state { color: blue; }\n",
    "pay.yaml": "Overtime:\n  orders: 1\nstate:\n  orders: 2\n",
    "pay.clingo": "orders(1..3).\n#show orders/1.\n#show state/2.\n",
    "pay.pig": "DEFINE state 'x';\norders = LOAD 'Overtime';\nSTORE orders INTO 'state';\n",
}


@pytest.mark.parametrize("language", IN_OTHER_LETTERS)
@pytest.mark.parametrize("path", SAMPLES)
def test_a_name_in_other_letters_is_found_like_any_other(path: str, language: str) -> None:
    def translated(text: str) -> str:
        for name, other in zip(NAMES, IN_OTHER_LETTERS[language]):
            text = text.replace(name, other)
        return text

    source = translated(SAMPLES[path])
    found = extract_skeleton(source, path)
    expected = extract_skeleton(SAMPLES[path], path)
    assert [(e.event_id, e.kind, e.start_line, e.end_line, e.signature) for e in found] == [
        (translated(e.event_id), e.kind, e.start_line, e.end_line, translated(e.signature)) for e in expected
    ]
    assert any(name in e.event_id for name in IN_OTHER_LETTERS[language] for e in found)
    lines = split_source_lines(source)
    assert [e.raw_tokens for e in found] == [estimate_tokens("\n".join(lines[e.start_line - 1 : e.end_line])) for e in found]


def test_a_heading_gets_the_anchor_that_github_gives_it() -> None:
    found = extract_skeleton("# Über Cafés\n\ntext\n\n## 安装\n\ntext\n", "README.md")
    assert [e.event_id for e in found] == ["README.md#über-cafés", "README.md#安装"]
    underscored = extract_skeleton("# 東京_日本\n\ntext\n\n## intro été_test end\n\ntext\n", "x.md")
    assert [e.event_id for e in underscored] == ["x.md#東京-日本", "x.md#intro-été-test-end"]


def test_a_text_that_was_cut_short_ends_in_its_own_letters() -> None:
    line = "public decimal Zuschläge(decimal für, string größe, string 部門の名前, string 説明文はとても長いです, int 残業時間の合計を計算する) {"
    [method] = extract_skeleton(f"class A {{\n{line}\n    return 1;\n}}\n}}\n", "pay.cs")[1:]
    assert method.event_id == "pay.cs::A.Zuschläge"
    assert len(method.signature) == 100 and line.startswith(method.signature.removesuffix("..."))
    policy = '<policyDefinitions>\n<policies>\n<policy name="Überwachungsrichtlinieneinstellungen" class="Machine">\n</policy>\n</policies>\n</policyDefinitions>\n'
    assert "::gpo:policy:Überwachungsrichtliniene" in " ".join(e.event_id for e in extract_skeleton(policy, "pay.admx"))


def test_every_name_gets_plain_letters_of_its_own() -> None:
    words = ["für", "Für", "FÜR", "İzmir", "合計", "éq", "e\u0301te\u0301", "m²", "x_für"]
    plain = plain_names(" → ".join(words) + " fur fqr7 Fxr_fzr x_fqr “q” σ …")
    assert list(plain) == words  # no single letters
    for word, p in plain.items():
        assert p.isascii() and [c.isupper() for c in p] == [c.isupper() for c in word]
        assert all(old == new for old, new in zip(word, p) if old.isascii())
    assert plain["für"] == plain["Für"].lower() == plain["FÜR"].lower()
    given = {p.lower() for p in plain.values()}
    assert len(given) == len(words) - 2 and not given & {"fur", "fqr", "fqr7", "fxr", "fzr", "fxr_fzr", "x_fqr"}
    assert plain_names("x → y “z” …") == {}


def test_more_names_of_one_shape_than_there_are_letters() -> None:
    names = [f"a{chr(c)}" for c in range(ord("а"), ord("я") + 1)]
    plain = plain_names(" ".join(names))
    assert len(plain) == len(set(plain.values())) == 26 < len(names)
    source = "".join(f"function {name}() {{\n  return 1;\n}}\n" for name in names)
    assert [e.event_id for e in extract_skeleton(source, "a.js")][:26] == [f"a.js::{name}" for name in names[:26]]


def test_parsers_with_letters_of_their_own_get_the_file_as_it_is() -> None:
    def own_letters(module: Path) -> bool:
        tree = ast.parse(module.read_text(encoding="utf-8"))
        texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        docs = [ast.get_docstring(n, clean=False) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))]
        return any(c.isalpha() and not c.isascii() for text in texts if text not in docs for c in text)

    with_own = {f"prism.{p.stem}" for p in Path(prism.__file__).parent.glob("lang_*.py") if own_letters(p)}
    assert {LANG_WRAPPERS[name][0] for name in KNOWS_OTHER_LETTERS if name in LANG_WRAPPERS} == with_own
    found = extract_skeleton("Процедура Расчёт()\nКонецПроцедуры\n", "pay.bsl")
    assert found[0].signature == "Процедура Расчёт()"


def test_the_server_finds_a_method_by_its_name(tmp_path: Path) -> None:
    (tmp_path / "Lohn.cs").write_text("class Löhne {\n  int Überstunden() {\n    return 7;\n  }\n  int hours() {\n    return 8;\n  }\n}\n", encoding="utf-8")
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    for name, line in [("Löhne.Überstunden", "return 7;"), ("Löhne.hours", "return 8;")]:
        [span] = server.tool_prism_hydrate({"path": "Lohn.cs", "event_ids": [name]})["spans"]
        assert span["event_id"] == f"Lohn.cs::{name}" and line in span["source"]


def test_combining_marks_distinct_forms_and_reserved_stand_ins() -> None:
    # Indic, Thai, Hebrew and Arabic combining marks stay part of the identifier
    for name in ("नमस्ते", "हिंदी", "สวัสดี", "שָׁלוֹם", "عَرَبِيّ"):
        evs = extract_skeleton(f"public class {name} {{\n  public int run() {{ return 1; }}\n}}\n", "a.cs")
        assert [e.event_id for e in evs] == [f"a.cs::{name}", f"a.cs::{name}.run"]

    # Distinct Unicode forms with identical lower/upper flags never share a stand-in
    forms = plain_names("\u00c5a \u212ba a\u01c5 a\u01c6")
    assert len(forms) == len(set(forms.values())) == 4

    # Stand-ins never turn into parser @L<n> line tags or reserved keywords like "class"
    reserve_l2 = " ".join(f"{c}2" for c in "qxzjkvwybpfghmducrt")
    assert plain_names(f"// {reserve_l2}\nfunction É2() {{}}\n").get("É2") != "L2"
    reserve_class = " ".join(f"{c}lass" for c in "qxzjkvwybpfghmdu")
    assert plain_names(f"// {reserve_class}\nfunction çlass() {{}}\n").get("çlass") != "class"


def test_searching_in_two_steps_finds_the_same_words() -> None:
    text = "été_1 x→y “für” naïve—über12 हिंदी, a合計b(шаг2) 𑀓𑀸𑀫 e\u0301tat É\n—\u0301a 3é é3 _ü ü_ Straße/Öl plain"
    exact = _other_word_rx()
    assert [word for stretch in _STRETCH_RX.findall(text) for word in exact.findall(stretch)] == exact.findall(text)
    assert len(exact.findall(text)) == 17
