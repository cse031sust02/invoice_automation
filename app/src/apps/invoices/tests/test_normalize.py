"""SPEC-005: normalization rules."""

import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from apps.invoices.rules.normalize import (
    NormalizeError,
    normalize_invoice,
    parse_amount,
    parse_date,
    parse_registration_no,
    parse_tax_code,
    parse_unit,
)
from integrations.llm import Document
from integrations.llm.replay import ReplayProvider
from integrations.llm.schema import RawInvoice, RawLine, RawTaxBreakdown

APP_DIR = Path(__file__).resolve().parents[4]
SAMPLES_DIR = APP_DIR / "samples" / "invoices"


# --- Amounts ---


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("¥1,560,988", 1560988),
        ("￥72,000", 72000),
        ("30,000円", 30000),
        ("1,980", 1980),
        ("１２０", 120),
        ("△30,000", -30000),
        ("△ 30,000", -30000),
        ("▲30,000", -30000),
        ("-30,000", -30000),
        ("－30,000", -30000),
        (None, None),
        ("  ", None),
    ],
)
def test_parse_amount(printed, expected):
    assert parse_amount(printed) == expected


@pytest.mark.parametrize("printed", ["1,250.50", "1.5", "abc", "12a"])
def test_parse_amount_rejects(printed):
    with pytest.raises(NormalizeError):
        parse_amount(printed)


# --- Dates ---


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("2026年1月7日", date(2026, 1, 7)),
        ("2026年 1月 7日", date(2026, 1, 7)),
        ("2026/01/18", date(2026, 1, 18)),
        ("2026/2/25", date(2026, 2, 25)),
        ("2026-01-18", date(2026, 1, 18)),
        ("2026.1.18", date(2026, 1, 18)),
        ("２０２６／１／１８", date(2026, 1, 18)),
        ("令和8年2月5日", date(2026, 2, 5)),
        ("令和元年5月1日", date(2019, 5, 1)),
        ("平成31年4月30日", date(2019, 4, 30)),
        (None, None),
    ],
)
def test_parse_date(printed, expected):
    assert parse_date(printed) == expected


@pytest.mark.parametrize(
    ("printed", "reason"),
    [
        ("2026/2/30", "not a real date"),
        ("昭和60年1月1日", "not a date format"),
        ("2/25", "not a date format"),
        ("来月末", "not a date format"),
    ],
)
def test_parse_date_rejects(printed, reason):
    with pytest.raises(NormalizeError, match=reason):
        parse_date(printed)


# --- Tax codes ---


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("10%", "T10"),
        ("8%", "T08"),
        ("10％", "T10"),
        ("軽減8%", "T08"),
        ("8 %", "T08"),
        (None, None),
    ],
)
def test_parse_tax_code(printed, expected):
    assert parse_tax_code(printed) == expected


@pytest.mark.parametrize("printed", ["※", "5%", "8.5%", "非課税"])
def test_parse_tax_code_rejects(printed):
    with pytest.raises(NormalizeError):
        parse_tax_code(printed)


# --- Units, registration numbers, text ---


def test_parse_unit():
    assert parse_unit("個") == "個"
    assert parse_unit(None) == "式"
    assert parse_unit(" ") == "式"


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("T1010001000101", "T1010001000101"),
        ("T 1010-0010-00101", "T1010001000101"),
        ("Ｔ１０１０００１０００１０１", "T1010001000101"),
        ("t1010001000101", "T1010001000101"),
        ("T12345", None),
        (None, None),
    ],
)
def test_parse_registration_no(printed, expected):
    assert parse_registration_no(printed) == expected


def raw(**overrides) -> RawInvoice:
    fields = {
        "supplier_name": " ヤマダ製作所 ",
        "invoice_number": "ＹＭ－２０２６－０１０７",
        "issue_date": "2026年1月7日",
        "due_date": "2026年2月28日",
        "subtotal": "100",
        "tax_total": "10",
        "total": "110",
        "lines": (RawLine(description=" 部品 ", amount="100", tax_rate="10%"),),
        "tax_breakdown": (RawTaxBreakdown("10%", "100", "10"),),
    }
    fields.update(overrides)
    return RawInvoice(**fields)


def test_text_fields_are_unified_and_trimmed():
    result = normalize_invoice(raw())
    assert result.supplier_name == "ヤマダ製作所"
    assert result.invoice_number == "YM-2026-0107"
    assert result.lines[0].description == "部品"
    assert result.problems == ()


# --- Whole invoice: problems instead of exceptions ---


def test_unconvertible_values_become_problems():
    result = normalize_invoice(
        raw(
            issue_date="2026/2/30",
            total="12.5",
            lines=(RawLine(description="x", quantity="1.5", amount="100", tax_rate="※"),),
        )
    )
    assert result.issue_date is None
    assert result.total is None
    assert result.lines[0].quantity is None
    assert result.lines[0].tax_code is None
    problems = {p.field: p for p in result.problems}
    assert set(problems) == {"issue_date", "total", "lines[0].quantity", "lines[0].tax_rate"}
    assert problems["issue_date"].raw_value == "2026/2/30"
    assert "not a real date" in problems["issue_date"].message


def test_missing_values_are_none_without_problems():
    result = normalize_invoice(raw(due_date=None, tax_total=None, supplier_name="  "))
    assert (result.due_date, result.tax_total, result.supplier_name) == (None, None, None)
    assert result.problems == ()


def test_line_without_rate_takes_single_breakdown_rate():
    result = normalize_invoice(raw(lines=(RawLine(description="x", amount="100"),)))
    assert result.lines[0].tax_code == "T10"
    assert result.lines[0].unit == "式"
    assert result.problems == ()


def test_line_without_rate_and_two_breakdown_rates_is_a_problem():
    breakdown = (RawTaxBreakdown("10%", "50", "5"), RawTaxBreakdown("8%", "50", "4"))
    result = normalize_invoice(
        raw(lines=(RawLine(description="x", amount="100"),), tax_breakdown=breakdown)
    )
    assert result.lines[0].tax_code is None
    assert [p.field for p in result.problems] == ["lines[0].tax_rate"]
    assert result.tax_breakdown["T08"].tax == 4


def test_normalize_never_raises_on_garbage():
    garbage = RawInvoice(
        issue_date="???",
        due_date="",
        total="¥¥",
        lines=(RawLine(amount="x", quantity="-", tax_rate="%"),),
        tax_breakdown=(RawTaxBreakdown("x", "y", "z"),),
    )
    result = normalize_invoice(garbage)
    assert result.problems


# --- The 12 recorded samples ---


def expected_totals() -> dict[str, int]:
    """Totals from the discovery table, keyed by file number ('01'..'12')."""
    text = (APP_DIR / "docs" / "discovery" / "invoices.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d{2}) \|(?:[^|]*\|){3} ¥([\d,]+) \|", text, flags=re.MULTILINE)
    return {number: int(total.replace(",", "")) for number, total in rows}


@pytest.fixture(scope="module")
def samples() -> dict[str, object]:
    replay = ReplayProvider()
    return {
        path.stem[-2:]: normalize_invoice(replay.transcribe(Document.from_path(path)).invoice)
        for path in sorted(SAMPLES_DIR.iterdir())
    }


def test_samples_have_no_problems(samples):
    assert {n: inv.problems for n, inv in samples.items() if inv.problems} == {}


def test_sample_totals_match_discovery(samples):
    totals = expected_totals()
    assert len(totals) == 12
    assert {n: inv.total for n, inv in samples.items()} == totals


def test_sample_special_cases(samples):
    assert {line.unit for line in samples["01"].lines} == {"式"}
    assert (samples["11"].issue_date, samples["11"].due_date) == (
        date(2026, 2, 5),
        date(2026, 3, 31),
    )
    assert -30000 in [line.amount for line in samples["12"].lines]
    for number in ("03", "08"):
        assert {line.tax_code for line in samples[number].lines} == {"T08", "T10"}


# --- Purity ---


def test_rules_import_no_django_or_network():
    code = (
        "import sys; import apps.invoices.rules.normalize; "
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "('django', 'socket', 'http', 'urllib', 'google', 'integrations')]; "
        "print(bad)"
    )
    src = APP_DIR / "src"
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=src, capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"
