from __future__ import annotations

import frappe
from frappe.model.document import Document

from miniperfumes_crm.permissions.constants import CRM_PERMISSION_FIELDS, ROLE_TEMPLATE_DEFAULTS


class CRMUserPermission(Document):
    def validate(self):
        if self.user in ("Guest",):
            frappe.throw("Guest cannot be assigned CRM User Permissions.")

        if self.role_template not in ROLE_TEMPLATE_DEFAULTS:
            frappe.throw(f"Invalid role template: {self.role_template}")

        # Ensure every permission flag is normalized to 0 or 1
        for field in CRM_PERMISSION_FIELDS:
            setattr(self, field, 1 if int(getattr(self, field, 0) or 0) else 0)

    def apply_role_template_defaults(self):
        defaults = ROLE_TEMPLATE_DEFAULTS.get(self.role_template, {})
        for field in CRM_PERMISSION_FIELDS:
            setattr(self, field, 1 if defaults.get(field) else 0)
