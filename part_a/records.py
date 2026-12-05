# Customer and machine records. Code, not the AI, decides who is verified and which machine a serial belongs to.
import json
import re
from dataclasses import dataclass

from . import config

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _load(name):
    return json.loads((config.DATA / name).read_text())


@dataclass
class Caller:
    phone: str
    verified: bool
    customer: dict | None = None
    contact: dict | None = None

    @property
    def site_ids(self):
        return [s["site_id"] for s in self.customer["sites"]] if self.customer else []


class Records:
    def __init__(self):
        self.customers = _load("customers.json")["customers"]
        self.machines = _load("machines.json")["machines"]
        self.open_tickets = _load("open_tickets.json")["tickets"]

    def caller(self, phone):
        want = clean_phone(phone)
        for customer in self.customers:
            for contact in customer["contacts"]:
                if contact.get("authorised") and clean_phone(contact["phone"]) == want:
                    return Caller(phone, True, customer, contact)
        return Caller(phone, False)

    def machines_of(self, caller):
        return [m for m in self.machines if m["site_id"] in caller.site_ids]

    def open_tickets_of(self, caller):
        if not caller.verified:
            return []
        return [t for t in self.open_tickets if t["customer_id"] == caller.customer["customer_id"]]

    def match_serial(self, raw, caller):
        """Returns (machine, 'exact' | 'near' | None). Only looks at the caller's own machines."""
        want = clean_serial(raw)
        if not want:
            return None, None
        own = self.machines_of(caller)
        for machine in own:
            if clean_serial(machine["serial"]) == want:
                return machine, "exact"
        near = [m for m in own if _distance(clean_serial(m["serial"]), want) == 1]
        if len(near) == 1:
            return near[0], "near"
        return None, None

    def record_strings(self, caller=None):
        """Names and serials that must never appear in a reply unless they belong to this caller."""
        own_sites = set(caller.site_ids) if caller else set()
        own_id = caller.customer["customer_id"] if caller and caller.customer else None
        out = set()
        for customer in self.customers:
            if customer["customer_id"] != own_id:
                out.add(customer["name"])
                out.update(c["name"] for c in customer["contacts"])
        out.update(m["serial"] for m in self.machines if m["site_id"] not in own_sites)
        return out


def clean_phone(phone):
    """+971 50 000 0101, 00971500000101 and 971500000101 are the same number."""
    return re.sub(r"\D", "", phone or "").lstrip("0")


def clean_serial(raw):
    """Upper case, Arabic and Urdu digits turned into 0-9, and everything except letters and digits dropped."""
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper().translate(DIGITS))


def _distance(a, b):
    if abs(len(a) - len(b)) > 1:
        return 2
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]
