"""In PowerShell a name says by its form what it is. So `Get-Total` is linked to that function, and not to a method `Get` or a `$Total`."""
from __future__ import annotations

import time

import pytest

from prism._powershell import PowerShellFile
from prism.skeleton import extract_ast_seam_edges, extract_call_edges, extract_skeleton

RATES = """function Get-Total($x) { $x }
function Sum($x) { $x }
$Total = 5
class Rates {
    [int] Get() {
        return 5
    }
}
"""


def _links(sources: dict[str, str]) -> set[tuple[str, str]]:
    entries = [entry for path, source in sources.items() for entry in extract_skeleton(source, path)]
    return {(a, b) for a, called in extract_call_edges(entries, sources, directed=True).items() for b in called}


def _used(line: str, **more: str) -> set[str]:
    """What `rates.ps1` has that a function with ``line`` in another file uses."""
    links = _links({"rates.ps1": RATES, "b.ps1": f"function Show-It {{\n    {line}\n}}\n", **more})
    return {b.split("::")[1] for a, b in links if a == "b.ps1::Show-It" and b.startswith("rates.ps1")}


@pytest.mark.parametrize(
    ("line", "used"),
    [
        ("Get-Total 5", "Get-Total"),
        ("Rates\\get-total 5", "Get-Total"),
        ("My-Tools\\get-total 5", "Get-Total"),
        ("My-Tools\\sum 5", "Sum"),
        ("Get-Item function:\\get-total", "Get-Total"),
        ("${function:Get-Total}", "Get-Total"),
        ("Mock 'Get-Total' { 5 }", "Get-Total"),
        ('. "$dir\\Get-Total.ps1"', "Get-Total"),
        ("& .\\Get-Total.ps1", "Get-Total"),
        ('"it is $(get-total 5)"', "Get-Total"),
        ('@"\n{ $(get-total "a") }\n"@', "Get-Total"),
        ("sum 5", "Sum"),
        ("Sum(5)", "Sum"),
        (". sum", "Sum"),
        ("Rates\\sum 5", "Sum"),
        ("foreach ($x in sum) { $x }", "Sum"),
        ("foreach (\n        $x in sum\n    ) { $x }", "Sum"),
        ("foreach (${item-name} in sum) { ${item-name} }", "Sum"),
        ("foreach (${item name} in sum) { ${item name} }", "Sum"),
        ("Mock Sum { 5 }", "Sum"),
        ("$function:sum", "Sum"),
        ("$total", "Total"),
        ("${TOTAL} + 1", "Total"),
        ("Get-It @total", "Total"),
        ("$total::One", "Total"),
        ('"it is $total: 5"', "Total"),
        ('"it is ${total}"', "Total"),
        ('"$($total.Count)"', "Total"),
        ("$total += 5", "Total"),
        ("$total[0] = 5", "Total"),
        ("$env:Total = 1; $total", "Total"),
        ('"$(Write-Output ``$total)"', "Total"),
        ("[rates]::new()", "Rates"),
        ("[uint32][Rates]::One", "Rates"),
        ("$x = [Collections.Generic.Dictionary[string, Rates[]]]::new()", "Rates"),
        ("[OutputType([Shop.Rates])] param()", "Rates"),
        ("New-Object -TypeName rates", "Rates"),
        ("$x.get(5)", "Rates.Get"),
        ("[Rates]::Get()", "Rates Rates.Get"),
    ],
)
def test_what_a_line_uses(line: str, used: str) -> None:
    assert _used(line) == set(used.split())


@pytest.mark.parametrize(
    "line",
    [
        "Get-Item -Total 5 -Sum 5 -Rates 5",
        "Set-Total; Get-Sum; Get-Rates; Total-Get",
        "$x.Total + $x.Sum + $x.Get + $x.Rates",
        "@{ Total = 5; Sum = 5; Get = 5; Rates = 5 }",
        "$sum + ${sum} + $get + $rates + $env:Total",
        "$local:Total + $private:Total + @local:Total",
        "Write-Output in sum",
        "Write-Output '\"$total\"'",
        '"$(Write-Output `$total)"',
        "Get-Total! 5; Get-Total? 5",
        "Get-It sum.log, Sum.log, Sum\\x, Sum/x, Sum:x",
        "\"it is $(Write-It '$total' <# sum #>)\"",
        "$Get-Total",
        "Write-It 'Get-Total 5, $total, sum, [Rates], .Get()'",
        'Write-It "Get-Total 5, `$total, sum, [Rates], .Get()"',
        "# Get-Total 5, $total, sum, [Rates], .Get()",
        "<# Get-Total 5, $total, [Rates] #> 5",
        "total 5; get 5",
        "[sum]5; [total]5",
        "Get-Item $dir\\Get-Total.log, .\\Get-Total.Tests.ps1",
    ],
)
def test_a_word_in_another_role_is_no_use(line: str) -> None:
    assert not _used(line)


@pytest.mark.parametrize(
    "line",
    [
        "$total = 5; $total",
        "[int]$total = 5; $total",
        "${total} = 5; $total",
        "$a, [int]$b, $total = 1, 2, 3; $total",
        "$total, $a = 1, 2; $total",
        "$total, [int]$a, $b = 1, 2, 3; $total",
        "param($x = { param($total) $total }) $x",
        "param($x = 5, [Parameter(Mandatory = $true)] [int]$total) $total",
        "param(\n        [ValidateRange(1, 5)]\n        $total = $(if ($x) { 5 }),\n        $y\n    )\n    $total",
        "foreach ($total in 1..5) { $total }",
        "foreach -parallel ($total in 1..5) { $total }",
        "Get-It -OutVariable total; $total",
        "Import-LocalizedData total; $total",
        "New-Variable -Name total -Value 5; $total",
        "Set-Variable total 5; $total",
        "data total { 5 }; $total",
    ],
)
def test_a_variable_of_its_own_is_not_the_one_outside(line: str) -> None:
    assert not _used(line)
    script = RATES + f"function Show-It {{\n    {line}\n}}\nfunction Show-All {{\n    $script:total\n    {line}\n}}\n"
    assert {(a.split("::")[1], b.split("::")[1]) for a, b in _links({"a.ps1": script})} == {("Show-All", "Total")}


def test_only_the_parameters_of_a_header_are_set_by_it() -> None:
    assert _used("param($x = $total) $x") == {"Total"}
    assert _used("param($x = { param($y) $y }, $z) $x; $total") == {"Total"}
    assert _used("param($x = (Join-It 5, $total)) $x") == {"Total"}
    script = "$Total = 5\nfunction Get-It($x, [int]$total) {\n    $total\n}\nfunction Set-It($x = $total) {\n    $x\n}\n"
    assert _links({"a.ps1": script}) == {("a.ps1::Set-It", "a.ps1::Total")}


def test_another_function_sets_its_own() -> None:
    script = "function Set-It {\n    $total = 6\n}\n$Total = 5\nfunction Show-It {\n    $total\n}\nfunction New-It {\n    $total = 7\n}\n"
    assert _links({"a.ps1": script}) == {("a.ps1::Show-It", "a.ps1::Total")}


def test_variables_of_a_script_and_of_a_class() -> None:
    block = "$Total = 5\nif ($x) {\n    $total = 6\n}\n"  # no scope of its own
    assert _links({"a.ps1": block}) == {("a.ps1::stmt_L2", "a.ps1::Total")}
    top_local = "$Rates = 1\n$Total = $local:Rates * 2\n"
    assert _links({"a.ps1": top_local}) == {("a.ps1::Total", "a.ps1::Rates")}
    assert not _links({"a.ps1": "$Rates = 1\n", "b.ps1": "$Total = $local:Rates * 2\n"})
    inside = "$Total = 5\nclass Rates {\n    [int]$Total\n    [int] Get([int]$x) {\n        return $total + $x\n    }\n    [int] Set() {\n        return $script:total\n    }\n}\n"
    assert _links({"a.ps1": inside}) == {("a.ps1::Rates.Set", "a.ps1::Total")}


def test_a_variable_that_a_file_sets_is_not_the_one_of_another_file() -> None:
    texts = {"a.psm1": "data Texts {\n    5\n}\n"}
    use = "function Show-It {\n    $texts\n}\n"
    assert _links({**texts, "b.psm1": use}) == {("b.psm1::Show-It", "a.psm1::Texts")}
    for own in ("Import-LocalizedData -BindingVariable Texts", "Import-LocalizedData texts -FileName a.psd1", "function Set-It {\n    $script:texts = 5\n}"):
        assert not {link for link in _links({**texts, "b.psm1": f"{own}\n{use}"}) if link[1].startswith("a.psm1")}
    # A local variable inside another function in b.ps1 must not shadow a.ps1's script variable for Run-Test
    assert _links(
        {
            "a.ps1": "$Value = 123\n",
            "b.ps1": "function Other {\n    $Value = 7\n}\nfunction Run-Test {\n    $Value\n}\n",
        }
    ) == {("b.ps1::Run-Test", "a.ps1::Value")}


def test_what_powershell_sets_itself_is_no_entry_to_use() -> None:
    script = "$null = Get-Item a\n$ErrorActionPreference = 'Stop'\nparam($x)\nfunction Show-It {\n    param($y)\n    $null; $ErrorActionPreference; $param\n}\n"
    assert not _links({"a.ps1": script, "b.ps1": script})


@pytest.mark.parametrize("scope", ["", "script:"])
def test_functions_of_its_own(scope: str) -> None:
    inner = f"function Show-It {{\n    function {scope}Get-Total {{ 5 }}\n    Get-Total\n}}\n"
    assert not _links({"rates.ps1": RATES, "b.ps1": inner})
    assert _used("Export-ModuleMember -Function Get-Total") == {"Get-Total"}  # this declares nothing
    assert not _links({"rates.ps1": RATES, "b.ps1": "if ($x) { function Get-Total { 5 }; Get-Total }\n"})
    again = "function sum($x) {\n    Sum ($x - 1)\n}\n"
    assert not _links({"rates.ps1": RATES, "b.ps1": again})


def test_classes_use_classes() -> None:
    big = "class Big : Rates, IList[int] {\n    [int] Get() {\n        return [Rates]::Get()\n    }\n}\nconfiguration Shop {\n    Rates pay { Get = 5 }\n}\n"
    assert {(a.split("::")[1], b.split("::")[1]) for a, b in _links({"rates.ps1": RATES, "b.ps1": big})} == {
        ("Big", "Rates"),
        ("Big.Get", "Rates"),
        ("Big.Get", "Rates.Get"),
        ("Shop", "Rates"),
    }


def test_a_method_belongs_to_a_class() -> None:
    body = "class {0} {{\n    [{0}]$Next\n    [int] Get() {{\n        return $this.Pay()\n    }}\n    [int] Pay() {{\n        return 5\n    }}\n}}\n"
    use = "function Show-It {\n    [Rates]::Get()\n}\nfunction Show-Any($x) {\n    $x.Get()\n}\n"
    assert _links({"a.ps1": body.format("Rates") + body.format("Fees"), "b.ps1": use}) == {
        ("a.ps1::Rates.Get", "a.ps1::Rates.Pay"),
        ("a.ps1::Fees.Get", "a.ps1::Fees.Pay"),
        ("b.ps1::Show-It", "a.ps1::Rates"),
        ("b.ps1::Show-It", "a.ps1::Rates.Get"),
    }
    same_name = {f"{name}.ps1": "class Rates {\n    [Rates]$Next\n}\n" for name in "ab"}
    assert not _links(same_name)


def test_names_of_one_or_two_letters_are_no_links() -> None:
    script = "$ab = 5\nfunction cd {\n    $ab\n}\nfunction Show-It {\n    cd $ab\n}\n"
    assert not _links({"a.ps1": script})
    assert _links({"a.ps1": script.replace("ab", "abc").replace("cd", "cde")}) == {
        ("a.ps1::cde", "a.ps1::abc"),
        ("a.ps1::Show-It", "a.ps1::abc"),
        ("a.ps1::Show-It", "a.ps1::cde"),
    }


def test_a_use_in_a_long_string_keeps_its_line() -> None:
    text = '@"\na\n$total\nb $(Get-It `\n 5)\nc\n"@'
    script = f"$Total = 5\n$Other = 6\nfunction Show-It {{\n    {text}\n}}\nfunction Set-It {{\n    $other\n}}\n"
    assert _links({"a.ps1": script}) == {("a.ps1::Show-It", "a.ps1::Total"), ("a.ps1::Set-It", "a.ps1::Other")}
    here_path = '& @"\n./Get-Total/\n./Get-Total.ps1\n"@'
    path_script = f"function Show-It {{\n    {here_path}\n}}\n"
    assert _links({"rates.ps1": RATES, "b.ps1": path_script}) == {("b.ps1::Show-It", "rates.ps1::Get-Total")}
    from prism._comments import without_comments_and_strings

    kept = without_comments_and_strings(here_path, "b.ps1", string=" ", keep_interpolated=True)
    assert kept is not None and "\\Get-Total" not in kept.splitlines()[1] and "\\Get-Total" in kept.splitlines()[2]


def test_a_manifest_names_functions_and_classes() -> None:
    manifest = (
        "@{\n# 'Sum'\nFunctionsToExport = @('get-total',\n    'Sum')\n"
        "DscResourcesToExport = 'rates'\nVariablesToExport = 'total'\n"
        "Author = 'Get-Total'\nDescription = 'Sum of all'\n}\n"
    )
    assert _links({"rates.psm1": RATES, "other.psm1": "function Rates {\n    5\n}\n", "rates.psd1": manifest}) == {
        ("rates.psd1::key:FunctionsToExport", "rates.psm1::Get-Total"),
        ("rates.psd1::key:FunctionsToExport", "rates.psm1::Sum"),
        ("rates.psd1::key:DscResourcesToExport", "rates.psm1::Rates"),
        ("rates.psd1::key:VariablesToExport", "rates.psm1::Total"),
    }


def test_links_to_and_from_other_languages() -> None:
    cs = "namespace Shop;\npublic class Rates\n{\n    public static int Pay(int x)\n    {\n        return Environment.Exit(Sum(x));\n    }\n}\n"
    script = "function Environment {\n    5\n}\nfunction Sum {\n    5\n}\nfunction Show-It {\n    Pay -Rates 5\n}\nfunction Set-It {\n    [Shop.Rates]::Pay(5)\n}\n"
    assert {(a, b.rsplit(":", 1)[-1]) for a, b in _links({"Rates.cs": cs, "a.ps1": script})} == {("a.ps1::Set-It", "Rates"), ("a.ps1::Set-It", "Rates.Pay")}
    batch = "@echo off\n:build\npowershell -File a.ps1 -Command Set-It\nexit /b\n"
    assert ("b.cmd::build", "a.ps1::Set-It") in _links({"b.cmd": batch, "a.ps1": script})


@pytest.mark.parametrize(
    ("sources", "link"),
    [
        ({"a.psm1": "function Get-Total {\n    5\n}\n", "b.ps1": "function Show-It {\n    Get-Total\n}\n"}, ("b.ps1::Show-It", "a.psm1::Get-Total")),
        (
            {"a.bas": "Public Function GetTotal(x)\n    GetTotal = x\nEnd Function\n", "b.frm": "VERSION 5.00\nBegin VB.Form b\nEnd\nPrivate Sub Form_Load()\n    x = GetTotal(5)\nEnd Sub\n"},
            ("b.frm::sub:Form_Load", "a.bas::Function:GetTotal"),
        ),
    ],
    ids=["PowerShell", "VB6"],
)
def test_the_files_of_one_project_are_one_family(sources: dict[str, str], link: tuple[str, str]) -> None:
    entries = [entry for path, source in sources.items() for entry in extract_skeleton(source, path)]
    called, _callers = extract_ast_seam_edges(entries, sources)
    assert [target for target, _why in called[link[0]]] == [link[1]]


@pytest.mark.parametrize(
    "part",
    ["$a", "a-", "a\\", "[a", "[a][a", "$a, ", "param(", "param($a, ", '"$(', '"$a"', "${a", "-aVariable a ", "class a : ", "foreach (${a ", "é", "e\u0301", "$e\u0301"],
)
def test_odd_code_is_read_once(part: str) -> None:
    began = time.perf_counter()
    PowerShellFile(part * (80_000 // len(part)), "a.ps1")
    assert time.perf_counter() - began < 8
