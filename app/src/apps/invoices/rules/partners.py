"""Match the printed supplier to the partner master. Pure functions."""

import re
import unicodedata
from dataclasses import dataclass

LEGAL_FORMS = ("株式会社", "有限会社", "合同会社", "(株)", "(有)", "(同)")


@dataclass(frozen=True)
class PartnerRecord:
    code: str
    name: str
    aliases: tuple[str, ...]
    registration_no: str


@dataclass(frozen=True)
class PartnerMatch:
    partner: PartnerRecord | None
    method: str  # registration_no, name, name_without_legal_form, or none
    conflict: str = ""  # set when the evidence disagrees: a human must decide


def compact_name(name: str) -> str:
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", name))


def without_legal_form(name: str) -> str:
    for form in LEGAL_FORMS:
        name = name.replace(form, "")
    return name


def _names(partner: PartnerRecord) -> list[str]:
    return [compact_name(n) for n in (partner.name, *partner.aliases)]


def _by_name(printed: str, partners: list[PartnerRecord]) -> tuple[list[PartnerRecord], str]:
    name = compact_name(printed)
    exact = [p for p in partners if name in _names(p)]
    if exact:
        return exact, "name"
    bare = without_legal_form(name)
    loose = [p for p in partners if bare in [without_legal_form(n) for n in _names(p)]]
    return loose, "name_without_legal_form"


def match_partner(
    name: str | None, registration_no: str | None, partners: list[PartnerRecord]
) -> PartnerMatch:
    by_reg = next(
        (p for p in partners if registration_no and p.registration_no == registration_no), None
    )
    by_name, name_method = _by_name(name, partners) if name else ([], "none")

    if len(by_name) > 1:
        codes = ", ".join(p.code for p in by_name)
        if by_reg and by_reg in by_name:
            return PartnerMatch(by_reg, "registration_no")
        return PartnerMatch(None, "none", f"'{name}' matches several partners ({codes})")

    named = by_name[0] if by_name else None
    if by_reg:
        if named and named != by_reg:
            return PartnerMatch(
                None,
                "none",
                f"Registration number {registration_no} belongs to {by_reg.name}, "
                f"but the printed name '{name}' is {named.name}",
            )
        return PartnerMatch(by_reg, "registration_no")
    if named:
        if registration_no and named.registration_no and registration_no != named.registration_no:
            return PartnerMatch(
                named,
                name_method,
                f"Printed registration number {registration_no} is not {named.name}'s "
                f"({named.registration_no})",
            )
        return PartnerMatch(named, name_method)
    return PartnerMatch(None, "none")
