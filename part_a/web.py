# A local web page that stands in for WhatsApp: chat as a customer, attach a photo or a voice note,
# and work the dispatcher's desk on the same screen.
# Usage: python -m part_a.web   then open http://127.0.0.1:8765
import argparse
import base64
import binascii
import json
import mimetypes
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, dispatcher, store
from .assistant import Assistant

PAGE = Path(__file__).with_name("web.html")
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
VOICES = {".ogg", ".oga", ".opus", ".mp3", ".m4a", ".mp4", ".wav", ".webm", ".aac", ".amr"}
MAX_BODY = 20 * 1024 * 1024


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Desk:
    """Everything the page can do, kept apart from HTTP so it can be tested without a browser."""

    def __init__(self, assistant=None):
        self.assistant = assistant or Assistant()
        self.chats = {}
        self.lock = threading.Lock()  # one message at a time; the assistant is not built for two at once

    def setup(self):
        scenarios = json.loads((config.DATA / "scenarios_visible.json").read_text())["scenarios"]
        contacts = [{"phone": c["phone"], "name": c["name"], "company": customer["name"]}
                    for customer in self.assistant.records.customers for c in customer["contacts"]]
        return {"contacts": contacts, "scenarios": scenarios, "desk_open": config.desk_open(),
                "emergency_line": config.EMERGENCY_LINE}

    def start(self, phone):
        phone = (phone or "").strip()
        if not re.fullmatch(r"\+?[\d\s-]{6,20}", phone):
            raise Problem(400, "Enter a phone number, for example +971500000101")
        conv = self.assistant.start(phone)
        self.chats[conv.id] = conv
        return {"chat_id": conv.id, "phone": phone, "ticket_id": conv.ticket_id}

    def message(self, chat_id, text="", files=(), sample=()):
        """One turn from the customer: typed text, uploaded files, or media that ships with the samples."""
        conv = self.chats.get(chat_id)
        if conv is None:
            raise Problem(404, "No such chat. Start a new one.")
        messages = [{"type": "text", "content": text.strip()}] if text.strip() else []
        messages += [self._sample(m) for m in sample]
        messages += [self._save(f) for f in files]
        if not messages:
            raise Problem(400, "Nothing to send")
        with self.lock:
            reply = self.assistant.handle(conv, messages)
        return {"reply": reply, "ticket": conv.ticket, "waiting": conv.waiting}

    def _sample(self, m):
        if m.get("type") == "text":
            return {"type": "text", "content": str(m.get("content", ""))}
        path = inside(config.DATA, str(m.get("file", "")))
        if path is None or m.get("type") not in ("voice", "image"):
            raise Problem(400, "Unknown sample file")
        return {"type": m["type"], "file": str(path)}

    def _save(self, upload):
        """Keep an uploaded photo or voice note under runs/uploads and hand its path to the assistant."""
        ext = Path(str(upload.get("name", ""))).suffix.lower()
        kind = "image" if ext in IMAGES else "voice" if ext in VOICES else None
        if kind is None:
            raise Problem(400, "Only photos and voice notes can be attached")
        try:
            data = base64.b64decode(upload.get("data", ""), validate=True)
        except (binascii.Error, ValueError):
            raise Problem(400, "The attachment did not arrive in one piece") from None
        folder = config.RUNS / "uploads"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{uuid.uuid4().hex[:12]}{ext}"
        path.write_bytes(data)
        return {"type": kind, "file": str(path)}

    def tickets(self):
        rows = []
        for ticket_id, entry in store.queue().items():
            t, d = entry["ticket"], entry["dispatch"]
            rows.append({"ticket_id": ticket_id, "chat_id": entry["conversation_id"], "urgency": t["urgency_suggested"],
                         "state": d["decision"] if d else t["status"], "dispatch": d, "ticket": t})
        return {"tickets": rows[::-1]}

    def confirm(self, ticket_id, when, by):
        """The dispatcher's action. This is the only call on the page that can send a visit time."""
        if not (when or "").strip():
            raise Problem(400, "Enter the visit time first")
        entry = self._entry(ticket_id)
        text = dispatcher.confirm(ticket_id, when.strip(), (by or "dispatcher").strip(), ai=self.assistant.ai)
        return {"sent": text, "chat_id": entry["conversation_id"]}

    def reject(self, ticket_id, reason, by):
        if not (reason or "").strip():
            raise Problem(400, "Enter a reason first")
        self._entry(ticket_id)
        dispatcher.reject(ticket_id, reason.strip(), (by or "dispatcher").strip())
        return {"sent": None}

    def _entry(self, ticket_id):
        entry = store.queue().get(ticket_id)
        if entry is None:
            raise Problem(404, f"No ticket {ticket_id}")
        return entry


def inside(folder, relative):
    """The file at folder/relative, or None if that would step outside the folder."""
    path = (folder / relative).resolve()
    return path if path.is_file() and path.is_relative_to(folder.resolve()) else None


def handler_for(desk):
    posts = [(r"/api/chats", lambda m, b: desk.start(b.get("phone"))),
             (r"/api/chats/(\w+)/messages", lambda m, b: desk.message(m[1], b.get("text", ""), b.get("files", []), b.get("sample", []))),
             (r"/api/tickets/([\w-]+)/confirm", lambda m, b: desk.confirm(m[1], b.get("when"), b.get("by"))),
             (r"/api/tickets/([\w-]+)/reject", lambda m, b: desk.reject(m[1], b.get("reason"), b.get("by")))]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/setup":
                return self._json(200, desk.setup())
            if self.path == "/api/tickets":
                return self._json(200, desk.tickets())
            media = re.fullmatch(r"/media/(sample|uploads)/([\w./-]+)", self.path)
            path = media and inside(config.DATA if media[1] == "sample" else config.RUNS / "uploads", media[2])
            if path:
                return self._send(200, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self._json(404, {"error": "Not found"})

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if size > MAX_BODY:
                    raise Problem(413, "That file is too big to send (20 MB at most)")
                body = json.loads(self.rfile.read(size) or b"{}")
                for pattern, action in posts:
                    match = re.fullmatch(pattern, self.path)
                    if match:
                        return self._json(200, action(match, body))
                raise Problem(404, "Not found")
            except Problem as e:
                self._json(e.status, {"error": str(e)})
            except json.JSONDecodeError:
                self._json(400, {"error": "Bad request"})

        def _json(self, status, data):
            self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _send(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass  # the run log in runs/logs already records every message

    return Handler


def make_server(desk=None, port=8765):
    return ThreadingHTTPServer(("127.0.0.1", port), handler_for(desk or Desk()))


def main():
    parser = argparse.ArgumentParser(description="WhatsApp-style web chat and dispatcher desk")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = make_server(port=args.port)
    print(f"Open http://127.0.0.1:{args.port}  (Ctrl+C to stop)")
    server.serve_forever()


if __name__ == "__main__":
    main()
