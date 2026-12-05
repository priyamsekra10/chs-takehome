# Builds the English ticket for technicians from what the code has decided, and checks it against ticket_schema.json.
import json

import jsonschema

from . import config

SCHEMA = json.loads((config.DATA / "ticket_schema.json").read_text())


def build(conv, status, missing_info):
    facts, caller = conv.facts, conv.caller
    machine = facts.machine or {}
    contact = caller.contact or {}
    notes = list(facts.notes)
    if facts.enquiry:
        notes.append(f"Customer asked: {facts.enquiry} (not answered by the assistant).")
    if not caller.verified:
        notes.append("Sender is not an authorised contact. Call back to verify before anything is booked.")
        if facts.serial_stated:
            notes.append(f"Serial as given by the sender (not checked against records): {facts.serial_stated}.")
        if facts.company or facts.site:
            notes.append(f"Sender says: company '{facts.company or '-'}', site '{facts.site or '-'}'.")
    ticket = {
        "customer_id": caller.customer["customer_id"] if caller.verified else None,
        "customer_verified": caller.verified,
        "contact_name": contact.get("name") or facts.caller_name,
        "contact_phone": caller.phone,
        "site_id": machine.get("site_id") or (caller.site_ids[0] if len(caller.site_ids) == 1 else None),
        "machine_serial": machine.get("serial"),
        "machine_match": facts.machine_match if machine else "unknown",
        "machine_type": machine.get("type"),
        "issue_summary_en": facts.summary_en or "No details captured yet. See original messages.",
        "symptoms": facts.symptoms,
        "error_codes": facts.error_codes,
        "urgency_suggested": facts.urgency,
        "urgency_reason": facts.urgency_reason or "Not assessed yet.",
        "safety_concern": facts.safety,
        "customer_language": facts.language or "und",
        "customer_requested_time": facts.requested_time,
        "contract_level_on_record": machine.get("contract_id"),
        "attachments": conv.attachments,
        "original_messages": conv.original_messages,
        "missing_info": missing_info,
        "duplicate_of": facts.duplicate_of,
        "status": status,
        "dispatcher_confirmation_required": True,
        "notes_for_dispatcher": " ".join(notes),
    }
    jsonschema.validate(ticket, SCHEMA)
    return ticket
