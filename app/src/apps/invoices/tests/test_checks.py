"""TASK-006b: the 8 checks, partner matching and the status decision."""

import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from apps.invoices.rules.checks import (
    CANNOT_REGISTER,
    NEEDS_REVIEW,
    READY,
    CheckOutcome,
    KnownInvoice,
    calculated_tax,
    check_dates,
    check_duplicate,
    check_handwriting,
    check_lines_match_subtotal,
    check_required_fields,
    check_supplier,
    check_tax,
    check_total,
    decide_status,
    run_checks,
)
from apps.invoices.rules.normalize import (
    HandwrittenNote,
    NormalizedInvoice,
    NormalizedLine,
    Problem,
    TaxBreakdown,
    invoice_from_data,
    invoice_to_data,
)
from apps.invoices.rules.partners import PartnerRecord, match_partner

PARTNERS = [
    PartnerRecord("P-1001", "株式会社山田製作所", ("ヤマダ製作所", "山田製作所"), "T1010001000101"),
    PartnerRecord("P-1002", "有限会社佐藤商店", ("佐藤商店",), "T2020002000202"),
    PartnerRecord("P-1003", "東京フーズ株式会社", ("東京フーズ",), "T3030003000303"),
]


def line(amount, tax_code="T10", description="品目") -> NormalizedLine:
    return NormalizedLine(description, None, "式", None, amount, tax_code)


def invoice(**overrides) -> NormalizedInvoice:
    """A correct invoice: 100,000 + 10% = 110,000."""
    fields = {
        "supplier_name": "株式会社山田製作所",
        "registration_no": "T1010001000101",
        "invoice_number": "YM-1",
        "issue_date": date(2026, 1, 7),
        "due_date": date(2026, 2, 28),
        "subtotal": 100000,
        "tax_total": 10000,
        "total": 110000,
        "lines": (line(60000), line(40000)),
        "tax_breakdown": {"T10": TaxBreakdown(100000, 10000)},
        "handwritten_marks": (),
        "problems": (),
    }
    fields.update(overrides)
    return NormalizedInvoice(**fields)


def test_correct_invoice_passes_every_check():
    outcomes = run_checks(invoice(), PARTNERS, [])
    assert [o.number for o in outcomes] == list(range(1, 9))
    assert all(o.passed for o in outcomes), [o.message for o in outcomes if not o.passed]
    assert decide_status(outcomes) == (READY, "All checks passed.")


# --- 1. Required fields ---


def test_required_fields_missing():
    result = check_required_fields(
        invoice(
            invoice_number=None,
            due_date=None,
            lines=(line(None),),
            tax_total=None,
            tax_breakdown={},
        )
    )
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert result.details["missing"] == [
        "invoice number",
        "due date",
        "line 1 amount",
        "consumption tax",
    ]
    assert result.message.startswith("Missing: invoice number, due date")


def test_required_fields_fail_on_normalization_problems():
    problem = Problem("issue_date", "2026/2/30", "'2026/2/30' is not a real date")
    result = check_required_fields(invoice(problems=(problem,)))
    assert not result.passed
    assert "Could not read: '2026/2/30' is not a real date." in result.message


def test_required_fields_accept_breakdown_instead_of_tax_total():
    assert check_required_fields(invoice(tax_total=None)).passed


# --- 2. Dates ---


def test_dates():
    assert check_dates(invoice()).passed
    result = check_dates(invoice(due_date=date(2026, 1, 1)))
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert result.message == "Due date 2026-01-01 is before issue date 2026-01-07."


# --- 3. Lines = subtotal ---


def test_lines_match_subtotal():
    assert check_lines_match_subtotal(invoice()).passed
    result = check_lines_match_subtotal(invoice(subtotal=100500))
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert result.message == (
        "Printed subtotal ¥100,500 is ¥500 more than the lines add up to (¥100,000)."
    )


# --- 4. Tax ---


def test_tax_uses_floor_per_code_like_the_api():
    # Invoice 03: 75,840 at 8% = 6,067.2 → 6,067; 39,500 at 10% = 3,950.
    inv = invoice(
        lines=(line(75840, "T08"), line(39500, "T10")),
        subtotal=115340,
        tax_total=None,
        total=125357,
        tax_breakdown={"T08": TaxBreakdown(75840, 6067), "T10": TaxBreakdown(39500, 3950)},
    )
    assert calculated_tax(inv) == {"T08": 6067, "T10": 3950}
    assert check_tax(inv).passed
    assert check_total(inv).passed


def test_tax_printed_wrong():
    result = check_tax(invoice(tax_total=10001, tax_breakdown={}))
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert result.message == "Tax is printed as ¥10,001 but calculates to ¥10,000."


def test_tax_breakdown_wrong_rate_assignment():
    result = check_tax(invoice(tax_breakdown={"T10": TaxBreakdown(90000, 9000)}))
    assert not result.passed
    assert "10% taxable amount is printed as ¥90,000 but the 10% lines add up to ¥100,000" in (
        result.message
    )


# --- 5. Total ---


def test_total_one_yen_off():
    # Invoice 09: lines 134,088 + tax 13,408 = 147,496, printed 147,497.
    inv = invoice(
        lines=(line(101121), line(32967)),
        subtotal=134088,
        tax_total=13408,
        total=147497,
        tax_breakdown={"T10": TaxBreakdown(134088, 13408)},
    )
    assert check_tax(inv).passed
    result = check_total(inv)
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert result.message == "Printed total ¥147,497 is ¥1 more than subtotal + tax (¥147,496)."


def test_arithmetic_checks_skip_when_lines_incomplete():
    inv = invoice(lines=(line(None),))
    for check in (check_lines_match_subtotal, check_tax, check_total):
        result = check(inv)
        assert result.passed and result.details == {"skipped": True}


# --- 6. Handwriting ---


@pytest.mark.parametrize("text", ["3456 5 に変更", "→ 3/15", "訂正 2/28", "金額修正"])
def test_handwritten_correction_needs_review_even_near_other(text):
    result = check_handwriting(invoice(handwritten_marks=(HandwrittenNote(text, "other"),)))
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert text in result.message


def test_handwriting_on_a_sent_field_needs_review():
    result = check_handwriting(invoice(handwritten_marks=(HandwrittenNote("3/15", "due_date"),)))
    assert not result.passed


def test_receipt_stamp_and_notes_pass():
    marks = (HandwrittenNote("受領 1/20 経理", "other"), HandwrittenNote("至急", "other"))
    result = check_handwriting(invoice(handwritten_marks=marks))
    assert result.passed
    assert result.details["notes"] == ["受領 1/20 経理", "至急"]


# --- 7. Supplier ---


@pytest.mark.parametrize(
    ("name", "reg", "code", "method"),
    [
        ("株式会社山田製作所", "T1010001000101", "P-1001", "registration_no"),
        ("全然違う名前", "T1010001000101", "P-1001", "registration_no"),
        ("ヤマダ製作所", None, "P-1001", "name"),
        ("山田 製作所", None, "P-1001", "name"),
        ("(株)山田製作所", None, "P-1001", "name_without_legal_form"),
        ("㈱山田製作所", None, "P-1001", "name_without_legal_form"),
        ("佐藤商店", None, "P-1002", "name"),
    ],
)
def test_supplier_matches(name, reg, code, method):
    result = check_supplier(invoice(supplier_name=name, registration_no=reg), PARTNERS)
    assert result.passed, result.message
    assert (result.details["partner_code"], result.details["method"]) == (code, method)


def test_unknown_supplier_cannot_register():
    result = check_supplier(
        invoice(supplier_name="新星ロジスティクス株式会社", registration_no="T9090009000909"),
        PARTNERS,
    )
    assert (result.passed, result.outcome) == (False, CANNOT_REGISTER)
    assert result.message == (
        "Supplier '新星ロジスティクス株式会社' (registration number T9090009000909) "
        "is not in the accounting system's partner list."
    )


def test_registration_number_and_name_disagree_needs_review():
    result = check_supplier(
        invoice(supplier_name="佐藤商店", registration_no="T1010001000101"), PARTNERS
    )
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert "belongs to 株式会社山田製作所" in result.message


def test_name_matches_but_printed_registration_number_differs_needs_review():
    result = check_supplier(
        invoice(supplier_name="ヤマダ製作所", registration_no="T9999999999999"), PARTNERS
    )
    assert (result.passed, result.outcome) == (False, NEEDS_REVIEW)
    assert "is not 株式会社山田製作所's" in result.message


def test_ambiguous_name_is_a_conflict():
    twins = [*PARTNERS, PartnerRecord("P-2000", "山田製作所株式会社", (), "T0000000000000")]
    match = match_partner("(株)山田製作所", None, twins)
    assert match.partner is None and "several partners" in match.conflict


# --- 8. Duplicate ---


def test_duplicate_in_accounting_system():
    known = [KnownInvoice("P-1001", "YM-1", "the accounting system (ACC-0001)")]
    result = check_duplicate(invoice(), "P-1001", known)
    assert (result.passed, result.outcome) == (False, CANNOT_REGISTER)
    assert result.message == (
        "Invoice YM-1 from this supplier is already in the accounting system (ACC-0001)."
    )


def test_same_number_other_supplier_is_not_a_duplicate():
    known = [KnownInvoice("P-1002", "YM-1", "x")]
    assert check_duplicate(invoice(), "P-1001", known).passed


def test_duplicate_skipped_when_supplier_unknown():
    result = run_checks(invoice(supplier_name="誰か", registration_no=None), PARTNERS, [])[7]
    assert result.passed and result.details == {"skipped": True}


# --- Status decision ---


def outcome(passed, kind="") -> CheckOutcome:
    return CheckOutcome(1, "x", passed, kind, f"{kind or 'ok'} message")


def test_cannot_register_wins_over_needs_review():
    status, reason = decide_status(
        [outcome(False, NEEDS_REVIEW), outcome(False, CANNOT_REGISTER), outcome(True)]
    )
    assert (status, reason) == (CANNOT_REGISTER, "CANNOT_REGISTER message")


def test_needs_review_reason_is_first_failure():
    assert decide_status([outcome(True), outcome(False, NEEDS_REVIEW)]) == (
        NEEDS_REVIEW,
        "NEEDS_REVIEW message",
    )


# --- Storage and purity ---


def test_data_round_trip():
    inv = invoice(
        handwritten_marks=(HandwrittenNote("至急", "other", "urgent"),),
        problems=(Problem("total", "x", "bad"),),
    )
    assert invoice_from_data(invoice_to_data(inv)) == inv


def test_rules_import_no_django_or_network():
    code = (
        "import sys; import apps.invoices.rules.checks; "
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "('django', 'socket', 'http', 'urllib', 'google', 'integrations')]; print(bad)"
    )
    src = Path(__file__).resolve().parents[3]
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=src, capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
