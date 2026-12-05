# The assistant: takes a batch of customer messages and returns one reply.
# Flow per turn: read media -> AI fills a form -> code decides -> AI words the reply -> checks -> ticket saved.
# It has no way to confirm a visit time; only dispatcher.py can do that.
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import config, media, rules, store, texts, ticket
from .ai import AI, AIUnavailable
from .records import DIGITS, Caller, Records


@dataclass
class Conversation:
    phone: str
    caller: Caller
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    facts: rules.Facts = field(default_factory=rules.Facts)
    history: list = field(default_factory=list)
    original_messages: list = field(default_factory=list)
    attachments: list = field(default_factory=list)
    follow_ups: int = 0
    asked: dict = field(default_factory=dict)  # question -> times asked
    last_text: str = ""  # the customer's latest typed message, to see which alphabet they write in
    waiting: bool = False  # True when the last reply asked the customer something
    ticket_id: str | None = None
    ticket: dict | None = None


class Assistant:
    def __init__(self, ai=None, records=None, data_dir=None):
        self.ai = ai or AI()
        self.records = records or Records()
        self.data_dir = Path(data_dir or config.DATA)

    def start(self, phone):
        conv = Conversation(phone, self.records.caller(phone))
        conv.ticket_id = store.next_ticket_id()
        if conv.caller.verified:
            conv.facts.language = conv.caller.customer.get("language_preference")
        store.log(conv.id, "start", phone=phone, verified=conv.caller.verified)
        return conv

    def handle(self, conv, messages):
        """messages: [{'type': 'text'|'voice'|'image', 'content' or 'file'}]. Returns the reply text."""
        first_new = len(conv.attachments)
        lines, images, heard_nothing = self._take_in(conv, messages)
        if heard_nothing:
            # We do not know what language they spoke, so use the one on record and add English.
            table = texts.UNCLEAR_VOICE if any(m["type"] == "voice" for m in messages) else texts.UNCLEAR_PHOTO
            reply = texts.fixed(table, conv.facts.language or "en")
            if table["en"] not in reply:
                reply += "\n" + table["en"]
            conv.waiting = True
            return self._finish(conv, reply, "needs_info", ["message could not be read; customer asked to resend or type"])
        try:
            turn = self.ai.read(self._context(conv, lines), images)
        except AIUnavailable as e:
            return self._ai_down(conv, e)
        finally:
            self._log_calls(conv)

        facts = conv.facts
        rules.merge(facts, turn)
        machine_before = facts.machine
        rules.pick_machine(facts, turn, conv.caller, self.records)
        rules.note_other_units(facts, turn, conv.caller, self.records)
        rules.set_urgency(facts, turn, safety=self._is_safety_case(conv, turn),
                          machine_changed=facts.machine is not machine_before)
        rules.find_duplicate(facts, conv.caller, self.records)
        self._describe_attachments(conv.attachments[first_new:], turn)
        missing = rules.missing(facts, conv.caller)
        ask = self._questions(conv, missing)
        status = "escalated_to_human_now" if facts.urgency == "P1" else "needs_info" if ask else "pending_dispatcher_review"
        store.log(conv.id, "decided", status=status, missing=missing, facts=_plain(facts))

        reply = self._reply(conv, status, ask)
        conv.waiting = bool(ask)
        conv.follow_ups += bool(ask)
        for item in ask:
            conv.asked[item] = conv.asked.get(item, 0) + 1
        conv.history.append({"from": "customer", "text": turn.message_en})
        conv.history.append({"from": "assistant", "text": reply})
        return self._finish(conv, reply, status, missing)

    def _is_safety_case(self, conv, turn):
        """The reader's word, plus a keyword net. If a safety word appears but the reader saw no risk
        ("no smoke", "the smoking area"), a second model decides, and any doubt or failure counts as a yes."""
        word = rules.safety_word(turn)
        if turn.safety_risk or not word:
            return turn.safety_risk
        try:
            second = self.ai.hazard(turn.message_en).reports_hazard
        except AIUnavailable:
            second = True
        finally:
            self._log_calls(conv)
        store.log(conv.id, "safety_second_opinion", word=word, reports_hazard=second)
        if not second:
            conv.facts.notes.append(f"The word '{word}' is in the message; two AI checks read it as no safety risk.")
        return second

    def _questions(self, conv, missing):
        """What to ask this turn: at most two things, nothing a third time, nothing in a safety case,
        and in any other emergency only which machine it is."""
        facts = conv.facts
        if facts.safety or conv.follow_ups >= config.MAX_FOLLOW_UPS:
            return []
        items = [m for m in missing if conv.asked.get(m, 0) < 2]
        if facts.urgency == "P1":
            items = [m for m in items if "machine" in m]
        return items[:2] if rules.worth_asking(items) else []

    def _take_in(self, conv, messages):
        lines, images, understood = [], [], 0
        for m in messages:
            if m["type"] == "text":
                understood += 1
                lines.append(f"[text] {m['content']}")
                conv.last_text = m["content"]
                conv.original_messages.append(m["content"])
            elif m["type"] == "voice":
                voice = media.transcribe(self.data_dir / m["file"], self.ai.mode)
                store.log(conv.id, "voice", file=m["file"], **asdict(voice))
                attachment = {"type": "voice", "file": m["file"], "transcript_original": voice.text,
                              "transcript_en": None, "description_en": f"Voice note, {voice.seconds}s."}
                if voice.clear:
                    understood += 1
                    lines.append(f"[voice note, transcribed by Whisper, language '{voice.language}'] {voice.text}")
                    conv.original_messages.append(f"[voice] {voice.text}")
                else:
                    lines.append("[voice note: could not be understood]")
                    attachment["description_en"] = f"Voice note, {voice.seconds}s. Could not be understood ({voice.reason})."
                    conv.original_messages.append(f"[voice] (unclear: {voice.reason})")
                conv.attachments.append(attachment)
            elif m["type"] == "image":
                conv.original_messages.append(f"[image] {m['file']}")
                if not media.readable_image(self.data_dir / m["file"]):
                    lines.append("[photo: could not be opened]")
                    conv.attachments.append({"type": "image", "file": m["file"], "description_en": "Photo could not be opened."})
                    continue
                understood += 1
                images.append(self.data_dir / m["file"])
                lines.append(f"[photo attached: image {len(images)}]")
                conv.attachments.append({"type": "image", "file": m["file"], "description_en": ""})
        store.log(conv.id, "received", messages=messages)
        return lines, images, understood == 0

    def _context(self, conv, lines):
        caller, facts = conv.caller, conv.facts
        out = []
        if caller.verified:
            contact, customer = caller.contact, caller.customer
            out.append(f"Sender: verified contact {contact['name']} ({contact['role']}) of {customer['name']}.")
            out.append("Machines on record:")
            out += [f"- {m['serial']} | {m['type']} | {m['location_in_site']}" for m in self.records.machines_of(caller)]
            tickets = self.records.open_tickets_of(caller)
            out.append("Open tickets:" if tickets else "Open tickets: none")
            out += [f"- {t['ticket_id']} | {t['machine_serial']} | {t['summary_en']}" for t in tickets]
        else:
            out.append("Sender: unverified phone number. No records are available.")
            out.append("Machines on record: none available")
            out.append("Open tickets: none available")
        if facts.machine and facts.machine_match == "inferred_needs_confirmation":
            m = facts.machine
            out.append(f"We asked the customer to confirm this unit: {m['serial']} | {m['type']} | {m['location_in_site']}")
        if facts.symptoms:
            out.append(f"Symptoms noted so far: {'; '.join(facts.symptoms)}")
        out.append("\nConversation so far:")
        out += [f"{h['from']}: {h['text']}" for h in conv.history] or ["(none)"]
        out.append("\nNew messages from the customer:")
        out += lines
        return "\n".join(out)

    def _reply(self, conv, status, ask):
        facts = conv.facts
        language = facts.language or "en"
        points = self._points(conv, status, ask)
        table = texts.SAFETY if facts.safety else texts.EMERGENCY if facts.urgency == "P1" else texts.LOGGED
        safe = texts.fixed(table, language)
        for attempt in (1, 2):
            try:
                script = texts.reply_script(language, conv.last_text)
                draft = self.ai.write(language, points, script)
                problems = self._problems(conv, draft, script)
            except AIUnavailable as e:
                problems = [f"AI unavailable: {e}"]
                draft = None
            finally:
                self._log_calls(conv)
            store.log(conv.id, "reply_checked", attempt=attempt, draft=draft, problems=problems)
            if not problems:
                return draft
        store.log(conv.id, "reply_replaced", level="WARNING", used="fixed safe message")
        return safe

    def _points(self, conv, status, ask):
        facts, caller = conv.facts, conv.caller
        points = []
        if facts.safety:
            points.append("For their safety: switch the equipment off at the isolator only if it is safe to do so, "
                          "and keep people away.")
        if facts.duplicate_of:
            points.append(f"We already have an open ticket {facts.duplicate_of} for this unit, and the team has been given this update.")
        if facts.enquiry_this_turn and caller.verified:
            points.append("Their question has been passed to the dispatcher, who will get back to them. "
                          "We cannot answer it in this chat.")
        elif facts.enquiry_this_turn:
            points.append("We cannot share ticket or equipment details with a phone number we have not verified.")
        if status == "escalated_to_human_now":
            points.append(f"This is logged as an emergency (ticket {conv.ticket_id}) and has been escalated to the duty team.")
            points.append(f"They can call the emergency line {config.EMERGENCY_LINE}.")
        if ask:
            points.append("Thank them briefly, then ask only this:" if status == "needs_info" else "Then ask only this:")
            points += [f"  ask: {self._question(conv, item)}" for item in ask]
        elif status == "pending_dispatcher_review" and not facts.duplicate_of:
            points.append(f"Their request is logged as ticket {conv.ticket_id}.")
        if facts.requested_time:
            points.append(f"Their requested time ({facts.requested_time}) has been passed to the dispatcher. It is a request, not a confirmed time.")
        if status == "pending_dispatcher_review":
            if caller.verified:
                points.append("The service team will contact them to confirm.")
            else:
                points.append("A member of the team will call them back to verify their details before anything is arranged.")
            if not config.desk_open():
                points.append("The dispatcher desk is closed right now (open Monday to Friday, 08:00-17:00 Dubai time); the team will respond when it opens.")
        return points

    def _question(self, conv, item):
        facts, caller = conv.facts, conv.caller
        if item.startswith("which machine"):
            if caller.verified:
                options = "; ".join(f"{m['type']} at {m['location_in_site']}" for m in self.records.machines_of(caller))
                return f"which unit it is ({options}), or to send the serial number or a photo of the nameplate"
            return "the serial number on the unit, or a photo of its nameplate"
        if item.startswith("customer to confirm"):
            m = facts.machine
            return f"to confirm the unit is the {m['type']} at {m['location_in_site']}"
        return {
            "caller name": "their name",
            "company and site": "their company name and which site this is",
            "what is wrong": "what the problem is and any error code on the display",
            rules.URGENCY_QUESTION: "how this is affecting their work right now",
        }[item]

    def _problems(self, conv, draft, script=None):
        """Code checks first (cannot be talked round), then the AI check for promises."""
        facts, caller = conv.facts, conv.caller
        problems = []
        if re.search(r"<[^>]*>", draft):
            problems.append("contains tags or markup, not plain text")
        lowered = draft.lower()
        for secret in self.records.record_strings(caller if caller.verified else None):
            if secret.lower() in lowered:
                problems.append(f"mentions a record that is not this sender's: {secret}")
        has_line = "".join(c for c in draft.translate(DIGITS) if c.isdigit()).find("97140000000") >= 0
        if has_line != (facts.urgency == "P1"):
            problems.append("emergency line must appear for P1 cases and only then")
        if script and texts.script_of(draft) != script:
            problems.append(f"written in the wrong alphabet, wanted {script}")
        if problems:
            return problems
        verdict = self.ai.check(draft)
        if verdict.promises_time or verdict.mentions_price_or_cover or verdict.gives_repair_instructions:
            problems.append(f"AI check: {verdict.reason}")
        return problems

    def _describe_attachments(self, new, turn):
        """Fill in what the AI saw in this turn's photos and heard in its voice notes."""
        voices = [a for a in new if a["type"] == "voice" and a["transcript_original"]]
        for a in new:
            if a["type"] == "image" and not a["description_en"]:
                a["description_en"] = turn.photo_notes_en or "Photo from customer."
        if len(voices) == 1:
            voices[0]["transcript_en"] = turn.message_en

    def _ai_down(self, conv, error):
        store.log(conv.id, "ai_down", level="ERROR", error=str(error))
        note = "AI service was unavailable for this message. Read the original messages and follow up by hand."
        if note not in conv.facts.notes:
            conv.facts.notes.append(note)
        language = conv.facts.language or "en"
        conv.waiting = False
        return self._finish(conv, texts.fixed(texts.LOGGED, language), "needs_info",
                            ["AI unavailable: details not extracted"])

    def _finish(self, conv, reply, status, missing_info):
        conv.ticket = ticket.build(conv, status, missing_info)
        store.save_ticket(conv.ticket_id, conv.id, conv.ticket)
        store.log(conv.id, "ticket", ticket_id=conv.ticket_id, ticket=conv.ticket)
        store.send(conv.id, conv.phone, reply, "assistant")
        return reply

    def _log_calls(self, conv):
        for call in self.ai.calls:
            store.log(conv.id, "ai_call", **call)
        self.ai.calls.clear()


def _plain(facts):
    out = asdict(facts)
    out["machine"] = (facts.machine or {}).get("serial")
    return out
