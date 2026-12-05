# Where things are kept on disk: the dispatcher's ticket queue, the messages sent, and one log per conversation.
import json
from datetime import datetime, timezone

from . import config


def _read(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def queue():
    return _read(config.RUNS / "tickets.json", {})


def next_ticket_id():
    """A simple counter on disk, so two chats open at once never share an id."""
    path = config.RUNS / "last_ticket_number.txt"
    number = int(path.read_text()) + 1 if path.exists() else 30001
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(number))
    return f"TCK-{number}"


def save_ticket(ticket_id, conversation_id, ticket):
    tickets = queue()
    entry = tickets.get(ticket_id, {"ticket_id": ticket_id, "conversation_id": conversation_id,
                                    "created_at": stamp(), "dispatch": None})
    entry["ticket"] = ticket
    entry["updated_at"] = stamp()
    tickets[ticket_id] = entry
    _write(config.RUNS / "tickets.json", tickets)


def save_dispatch(ticket_id, dispatch):
    tickets = queue()
    tickets[ticket_id]["dispatch"] = dispatch
    _write(config.RUNS / "tickets.json", tickets)


def log(conversation_id, event, **data):
    path = config.RUNS / "logs" / f"{conversation_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps({"at": stamp(), "event": event, **data}, ensure_ascii=False, default=str) + "\n")


def send(conversation_id, phone, text, sender):
    """The only way a message reaches the customer. `sender` is 'assistant' or 'dispatcher'."""
    message = {"at": stamp(), "to": phone, "sender": sender, "text": text}
    path = config.RUNS / "outbox.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(message, ensure_ascii=False) + "\n")
    log(conversation_id, "sent", sender=sender, text=text)
    return message
