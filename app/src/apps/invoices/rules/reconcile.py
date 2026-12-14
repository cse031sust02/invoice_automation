"""Compare what we registered with what the accounting system holds. Pure."""

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Record:
    """One registered invoice, in the fields both sides know."""

    accounting_id: str
    partner_code: str
    invoice_number: str
    issue_date: date | None
    due_date: date | None
    subtotal: int | None
    total_amount: int | None
    line_count: int
    label: str = ""  # how to name it in the report, e.g. the file name


FIELDS = (
    "partner_code",
    "invoice_number",
    "issue_date",
    "due_date",
    "subtotal",
    "total_amount",
    "line_count",
)


@dataclass
class Difference:
    accounting_id: str
    label: str
    field: str
    ours: object
    theirs: object


@dataclass
class Report:
    matches: list[str] = field(default_factory=list)
    only_ours: list[Record] = field(default_factory=list)
    only_theirs: list[Record] = field(default_factory=list)
    differences: list[Difference] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.only_ours or self.only_theirs or self.differences)


def reconcile(ours: list[Record], theirs: list[Record]) -> Report:
    report = Report()
    by_id = {r.accounting_id: r for r in theirs}
    seen = set()
    for mine in ours:
        other = by_id.get(mine.accounting_id)
        if other is None:
            report.only_ours.append(mine)
            continue
        seen.add(mine.accounting_id)
        diffs = [
            Difference(
                mine.accounting_id, mine.label, name, getattr(mine, name), getattr(other, name)
            )
            for name in FIELDS
            if getattr(mine, name) != getattr(other, name)
        ]
        if diffs:
            report.differences += diffs
        else:
            report.matches.append(mine.accounting_id)
    report.only_theirs = [r for r in theirs if r.accounting_id not in seen]
    return report
