"""VB6, VBA, Apex and LaTeX all name files `.cls`, and VB6 and VBA name modules `.bas`: what is in a file decides."""
from __future__ import annotations

import pytest

from prism.skeleton import extract_skeleton

_HEAD = 'VERSION 1.0 CLASS\nBEGIN\n  MultiUse = -1  \'True\nEND\nAttribute VB_Name = "Invoice"\n'
_CLASS = """Option Explicit
Private mTotal As Currency

Public Property Get Total() As Currency
    Total = mTotal
End Property

Public Property Let Total(ByVal amount As Currency)
    mTotal = amount
End Property

Public Sub AddLine(ByVal amount As Currency)
    mTotal = mTotal + amount
End Sub
"""
_MODULE = """Attribute VB_Name = "Payroll"
Private Declare PtrSafe Function GetTickCount Lib "kernel32" () As Long

Public Type Employee
    Name As String
    Rate As Currency
End Type

Public Enum PayKind
    Hourly = 1
    Salary = 2
End Enum

Public Function Pay(hours As Double) As Currency
    Pay = hours * 2
End Function
"""
_APEX = "@RestResource\npublic with sharing class InvoiceService {\n    public void addLine(Decimal amount) {\n    }\n}\n"
_LATEX = "% Option explicit, for public class use\n\\ProvidesClass{letter}\n\\newcommand{\\sender}[1]{#1}\n"


def _names(source: str, path: str) -> list[str]:
    return [e.event_id.removeprefix(f"{path}::") for e in extract_skeleton(source, path)]


@pytest.mark.parametrize("path", ["Invoice.cls", "INVOICE.CLS"])
@pytest.mark.parametrize("head", [_HEAD, "", "' Invoices\n\n"], ids=["exported", "no head", "a comment first"])
def test_a_class_module_of_vb6_or_vba(path: str, head: str) -> None:
    assert _names(head + _CLASS, path)[-3:] == ["property_get:Total", "property_let:Total", "sub:AddLine"]


def test_a_module_of_vb6_or_vba() -> None:
    assert _names(_MODULE, "Payroll.bas") == ["vba_header", "type:Employee", "enum:PayKind", "function:Pay"]


def test_the_same_module_gets_the_same_names_with_each_ending() -> None:
    assert _names(_MODULE, "Payroll.bas") == _names(_MODULE, "Payroll.cls") == _names(_MODULE, "Payroll.vba")


@pytest.mark.parametrize("kind", ["VB.Form", "{C62A69F0-16DC-11CE-9E98-00AA00574A4F}"], ids=["VB6", "Excel"])
def test_a_form(kind: str) -> None:
    form = f'VERSION 5.00\nBegin {kind} frmMain\n   Caption = "Payroll"\nEnd\nAttribute VB_Name = "frmMain"\nPrivate Sub cmdRun_Click()\nEnd Sub\n'
    assert _names(form, "frmMain.frm") == ["vba_header", "form:frmMain", "vba_header@5", "sub:cmdRun_Click"]


def test_an_apex_class() -> None:
    assert _names(_APEX, "InvoiceService.cls") == _names(_APEX, "InvoiceService.apex") == ["erp:class:InvoiceService"]
    inherited = "public inherited sharing class SharedService {\n}\n"
    assert _names(inherited, "SharedService.cls") == _names(inherited, "SharedService.apex") == ["erp:class:SharedService"]
    same_line = "@isTest private class InvoiceTest {\n}\n"
    assert _names(same_line, "InvoiceTest.cls") == _names(same_line, "InvoiceTest.apex") == ["erp:class:InvoiceTest"]


def test_headerless_vb6_class_and_latex_protection_and_guid_validation() -> None:
    # Headerless VB6/VBA class module without Option Explicit or Attribute VB_
    no_option = _CLASS.replace("Option Explicit\n", "")
    assert _names(no_option, "Invoice.cls") == ["property_get:Total", "property_let:Total", "sub:AddLine"]
    assert _names("\ufeff" + _HEAD + no_option, "Invoice.cls")[-3:] == ["property_get:Total", "property_let:Total", "sub:AddLine"]

    # LaTeX class stays LaTeX even when a comment or verbatim block mentions Apex/VB keywords
    latex_with_example = _LATEX + "\\iffalse\npublic class Example {}\nOption Explicit\n\\fi\n"
    assert _names(latex_with_example, "letter.cls")[:2] == ["pkg_header", "sender"]

    # Malformed GUIDs in .frm Begin lines are not mistaken for Excel/Word UserForm controls
    bad_form = 'VERSION 5.00\nBegin {---} frmBad\nEnd\nPrivate Sub Run()\nEnd Sub\n'
    assert "form:frmBad" not in _names(bad_form, "frmBad.frm")


def test_other_files_with_these_endings_are_read_as_before() -> None:
    assert _names(_LATEX, "letter.cls") == ["pkg_header", "sender"]
    assert _names("Public Sub Main()\nEnd Sub\n", "main.bas") == ["Sub:Main"]
    assert _names("Option Base 1\nPublic Sub Main()\nEnd Sub\n", "classic.bas") == ["vb_imports", "Sub:Main"]
