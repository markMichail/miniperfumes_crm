from __future__ import annotations

import frappe
from frappe.model.document import Document


def parse_allowed_trial_days(raw_value: str | None) -> list[int]:
    if not raw_value:
        return [30, 60]
    days: list[int] = []
    for part in str(raw_value).split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        try:
            val = int(cleaned)
        except ValueError as exc:
            frappe.throw(f"Invalid trial period '{cleaned}'. Enter comma-separated positive integers (e.g. 30,60).")
            raise exc
        if val <= 0:
            frappe.throw("Trial periods must be positive integers.")
        if val not in days:
            days.append(val)
    if not days:
        frappe.throw("At least one allowed trial period is required (e.g. 30,60).")
    return days


class MiniPerfumesSettings(Document):
    def validate(self):
        parsed = parse_allowed_trial_days(self.allowed_trial_days)
        self.allowed_trial_days = ",".join(str(d) for d in parsed)

        if int(self.default_sales_payment_days or 0) <= 0:
            frappe.throw("Sales Order payment terms must be a positive number of days.")
        if int(self.default_settlement_payment_days or 0) <= 0:
            frappe.throw("Trial Settlement payment terms must be a positive number of days.")
