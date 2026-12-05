# The decisions, in plain code: which machine, how urgent, is it a duplicate, what is still missing.
# The AI's form is an input here; nothing the AI says can skip these rules.
import re
from dataclasses import dataclass, field

SAFETY_WORDS = re.compile(
    r"smoke|smoking|burning|burnt smell|on fire|\bfire\b|spark|gas smell|smell of gas|refrigerant smell"
    r"|smell of refrigerant|gas leak|refrigerant leak|water (leak\w* )?(near|on|onto|into) (the )?(electric|panel|wiring|socket)",
    re.I,
)
RANK = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}
URGENCY_QUESTION = "how urgent it is for the business"


@dataclass
class Facts:
    """What we know so far in one conversation. Filled across turns."""
    language: str | None = None
    caller_name: str | None = None
    company: str | None = None
    site: str | None = None
    serial_stated: str | None = None
    machine: dict | None = None
    machine_match: str = "unknown"
    symptoms: list = field(default_factory=list)
    error_codes: list = field(default_factory=list)
    equipment_down: bool = False
    business_impact: str | None = None
    safety: bool = False
    urgency: str = "P3"
    urgency_reason: str = ""
    requested_time: str | None = None
    duplicate_of: str | None = None
    enquiry: str | None = None
    enquiry_this_turn: bool = False
    summary_en: str = ""
    notes: list = field(default_factory=list)


def merge(facts, turn):
    facts.language = turn.language or facts.language
    for name in ("caller_name", "company", "site", "business_impact", "requested_time"):
        setattr(facts, name, getattr(turn, name) or getattr(facts, name))
    facts.serial_stated = turn.serial_in_photo or turn.serial_in_text or facts.serial_stated
    facts.symptoms = turn.symptoms or facts.symptoms
    facts.enquiry = turn.enquiry_en or facts.enquiry
    facts.enquiry_this_turn = bool(turn.enquiry_en)
    for code in turn.error_codes:
        if code not in facts.error_codes:
            facts.error_codes.append(code)
    facts.equipment_down = facts.equipment_down or turn.equipment_down
    facts.summary_en = turn.summary_en or facts.summary_en


def pick_machine(facts, turn, caller, records):
    """Only a verified caller's own machines can be matched. Near or guessed matches need a yes."""
    if not caller.verified:
        return
    if facts.machine_match == "inferred_needs_confirmation" and turn.confirms_machine == "yes":
        facts.machine_match = "confirmed_by_customer"
        return
    if turn.confirms_machine == "no":
        facts.machine, facts.machine_match = None, "unknown"
    if _photo_and_words_disagree(facts, turn, caller, records):
        return
    for raw, exact_label in ((turn.serial_in_photo, "matched_from_photo"), (turn.serial_in_text, "confirmed_by_customer")):
        machine, how = records.match_serial(raw, caller)
        if machine:
            facts.machine = machine
            facts.machine_match = exact_label if how == "exact" else "inferred_needs_confirmation"
            return
        if raw:
            facts.notes.append(f"Serial '{raw}' given by the customer is not on this customer's record.")
    if turn.machine_pick:
        machine, how = records.match_serial(turn.machine_pick, caller)
        if machine and how == "exact":
            named = turn.machine_pick_basis == "named_by_customer"
            facts.machine = machine
            facts.machine_match = "confirmed_by_customer" if named else "inferred_needs_confirmation"
            return
    if facts.machine is None:
        own = records.machines_of(caller)
        if len(own) == 1:
            facts.machine, facts.machine_match = own[0], "inferred_needs_confirmation"
            facts.notes.append("Only one machine on record for this customer; assumed, not confirmed.")


def _photo_and_words_disagree(facts, turn, caller, records):
    """A photo of one unit and words about another: trust neither, and ask which one."""
    shown, how = records.match_serial(turn.serial_in_photo, caller)
    named = turn.serial_in_text or (turn.machine_pick if turn.machine_pick_basis == "named_by_customer" else None)
    said, how_said = records.match_serial(named, caller)
    if not (shown and said and how == how_said == "exact") or shown is said:
        return False
    facts.machine, facts.machine_match = None, "unknown"
    facts.notes.append(f"The photo shows {shown['serial']} but the customer's words point to {said['serial']}. "
                       "Customer was asked which one.")
    return True


def safety_word(turn):
    """The safety word found in the message, if any. A net under the AI, not a verdict on its own."""
    found = SAFETY_WORDS.search(f"{turn.message_en} {' '.join(turn.symptoms)}")
    return found.group(0) if found else None


def note_other_units(facts, turn, caller, records):
    """One ticket is one machine. Any other unit the customer reports goes in a note for the dispatcher."""
    for raw in turn.also_reported:
        machine, how = records.match_serial(raw, caller)
        if machine and how == "exact" and machine is not facts.machine:
            note = (f"Customer also reports a fault on {machine['serial']} ({machine['type']}, "
                    f"{machine['location_in_site']}). Raise a separate ticket.")
            if note not in facts.notes:
                facts.notes.append(note)


def set_urgency(facts, turn, safety=False, machine_changed=False):
    """The AI suggests a level; these rules can raise or cap it. It only comes down if the machine changed."""
    facts.safety = facts.safety or safety
    level, reason = turn.urgency, turn.urgency_reason
    machine = facts.machine or {}
    if facts.safety:
        level, reason = "P1", "Safety risk reported by the customer."
    elif facts.equipment_down and "cold-room" in machine.get("type", "").lower() and not turn.customer_says_not_urgent:
        level, reason = "P1", "Cold room down: stock at risk."
    elif facts.equipment_down and machine.get("business_critical") and RANK[level] > 2:
        level, reason = "P2", "Business-critical equipment is down."
    elif level == "P1" and machine and not machine.get("business_critical"):
        level, reason = "P2", "Equipment down. Not a safety case and not marked business-critical, so not P1."
    if machine_changed or RANK[level] <= RANK[facts.urgency] or not facts.urgency_reason:
        facts.urgency, facts.urgency_reason = level, reason


def find_duplicate(facts, caller, records):
    open_tickets = records.open_tickets_of(caller)
    facts.duplicate_of = None
    if facts.machine and facts.machine_match != "inferred_needs_confirmation":  # never on a guess
        for ticket in open_tickets:
            if ticket["machine_serial"] == facts.machine["serial"]:
                facts.duplicate_of = ticket["ticket_id"]
                return
    others = [t["ticket_id"] for t in open_tickets if t["ticket_id"] != facts.duplicate_of]
    note = f"Customer has other open ticket(s): {', '.join(others)}."
    if others and note not in facts.notes:
        facts.notes.append(note)


def missing(facts, caller):
    """What a dispatcher would still need. Order is the order we ask in."""
    if facts.enquiry and not facts.symptoms:
        return []  # a question about an existing job, not a new fault: nothing to collect
    out = []
    if not caller.verified:
        if not facts.caller_name:
            out.append("caller name")
        if not (facts.company or facts.site):
            out.append("company and site")
    if facts.machine is None and not (not caller.verified and facts.serial_stated):
        out.append("which machine (serial number or nameplate photo)")
    elif facts.machine_match == "inferred_needs_confirmation" and caller.verified and not single_machine(facts):
        out.append("customer to confirm the machine")
    if not facts.symptoms:
        out.append("what is wrong")
    if not (facts.business_impact or facts.safety or facts.equipment_down):
        out.append(URGENCY_QUESTION)
    return out


def worth_asking(missing):
    """The urgency question never holds a ticket up on its own; it only rides along with another question."""
    return any(item != URGENCY_QUESTION for item in missing)


def single_machine(facts):
    return any("Only one machine on record" in n for n in facts.notes)
