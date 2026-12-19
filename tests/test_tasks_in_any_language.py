"""A task finds the files and entries it is about in every language, not only in words from A to Z."""
from __future__ import annotations

from pathlib import Path

import pytest

from prism.lambdaphone import focus_repo
from prism.skeleton import extract_skeleton, score_task_relevance
from prism.skeleton_types import plain_words

# a task, a name in the file it is about, and a name in another file
TASKS = {
    "German": ("Löhne", "Löhne", "Hühne"),
    "Spanish, name without accents": ("el número de la factura", "numeroActual", "direccionCliente"),
    "Spanish, task without accents": ("el numero de la factura", "NúmeroActual", "direcciónCliente"),
    "Polish": ("popraw łączna kwota", "Łączna_kwota", "Adres_klienta"),
    "Russian": ("исправить расчет зарплаты", "РасчётЗарплаты", "ПечатьОтчёта"),
    "Greek": ("υπολογισμός μισθού", "ΥπολογισμόςΜισθού", "Εκτύπωση"),
    "German, sharp S": ("STRAẞE", "Straße", "Haus"),
    "Arabic": ("إصلاح حساب الرواتب", "حساب_الرواتب", "عنوان_العميل"),
    "Arabic, vocalized": ("رَاتِب الموظف", "راتب", "عنوان"),
    "Hebrew, vocalized": ("חישוב עִבְרִית", "עברית", "כתובת"),
    "Hindi": ("वेतन की गणना", "वेतन", "वतन"),
    "Hindi, vowel marks": ("हिंदी सीमा", "हिंदी", "ग्राहक"),
    "Myanmar": ("မြန်မာ ဖိုင်", "မြန်မာ", "အခြား"),
    "Khmer": ("ភាសា ខ្មែរ", "ភាសា", "ផ្សេង"),
    "Japanese": ("残業時間の計算を直す", "残業時間", "顧客住所"),
    "Japanese, half-width": ("ﾃﾞｰﾀの計算", "データ", "顧客住所"),
    "Chinese": ("修复加班工资计算", "加班工资", "客户地址"),
    "Korean": ("초과근무를 계산", "초과근무", "고객주소"),
}


@pytest.mark.parametrize(("task", "name", "other"), TASKS.values(), ids=TASKS)
def test_focus_finds_the_file_a_task_is_about(tmp_path: Path, task: str, name: str, other: str) -> None:
    for file, word in ("a.cs", name), ("b.cs", other):
        (tmp_path / file).write_text(f"// {word}\nclass A {{ }}\n", encoding="utf-8")
    assert [hit.path for hit in focus_repo(tmp_path, task, use_git_cochange=False).hits] == ["a.cs"]


@pytest.mark.parametrize(("task", "name", "other"), TASKS.values(), ids=TASKS)
def test_the_map_puts_the_entry_a_task_is_about_first(task: str, name: str, other: str) -> None:
    source = f"def pay():\n    return '{name}'\n\n\ndef show():\n    return '{other}'\n"
    pay, show = score_task_relevance(extract_skeleton(source, "a.py"), task)
    assert pay > 0 == show


def test_the_words_of_a_text() -> None:
    assert plain_words("Straße Łódź cœur İzmir е́ ＡＢＣ") == "Strasse Lodz coeur Izmir е ABC"
    assert plain_words("int 合計X2, 税。").split() == ["int", "合計", "X2,", "税", "。"]
    same = "def _x1(a: int) -> str:  # naive"
    assert plain_words(same) is same
