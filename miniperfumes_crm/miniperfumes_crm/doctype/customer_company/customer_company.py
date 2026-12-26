from __future__ import annotations

import re

import frappe
from frappe.model.document import Document

COUNTRY_DEFAULTS: dict[str, tuple[str, str]] = {
    "Sweden": ("SEK", "Standard Selling"),
    "Denmark": ("DKK", "Standard Selling - DKK"),
}


def normalize_country(country: str | None) -> str:
    raw = (country or "Sweden").strip().lower()
    if raw in ("denmark", "dk", "danmark"):
        return "Denmark"
    return "Sweden"


def normalize_org_no(org_no: str | None, country: str | None = None) -> str:
    """Normalize Swedish/Danish registration or CVR number for duplicate matching.

    Strips spaces, hyphens, punctuation, and leading country prefixes (`SE`/`DK`).
    """
    raw = (org_no or "").strip().upper()
    if not raw:
        return ""
    alnum = re.sub(r"[^0-9A-Z]", "", raw)
    if alnum.startswith("SE") and len(alnum) > 2 and alnum[2:].isdigit():
        alnum = alnum[2:]
    elif alnum.startswith("DK") and len(alnum) > 2 and alnum[2:].isdigit():
        alnum = alnum[2:]
    return alnum


class CustomerCompany(Document):
    def validate(self):
        self.country = normalize_country(self.country)
        self.normalized_org_no = normalize_org_no(self.org_no, self.country)

        if self.normalized_org_no:
            self.needs_org_no_review = 0
            existing = frappe.db.get_value(
                "Customer Company",
                {
                    "country": self.country,
                    "normalized_org_no": self.normalized_org_no,
                    "name": ["!=", self.name or ""],
                },
                "name",
            )
            if existing:
                frappe.throw(
                    f"A company already exists for {self.country} with Org. No / CVR '{self.org_no}' ({existing})."
                )
        else:
            self.needs_org_no_review = 1

        default_currency, default_pl = COUNTRY_DEFAULTS[self.country]
        self.currency = default_currency
        self.default_price_list = default_pl
