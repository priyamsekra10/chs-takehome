# A local web page for the morning triage: the ranked work orders, what the reviewer sees for each one,
# and Approve / Edit / Reject. It calls the same review code as the command. Nothing is sent anywhere.
# Usage: python -m part_b.web   then open http://127.0.0.1:8766
import argparse
import getpass
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from part_a import config as base

from . import config, facts, review, triage

PAGE = Path(__file__).with_name("web.html")
MONEY = ["bill too low (lost revenue)", "bill too high (credit risk)", "billing delayed", "bill cannot be trusted",
         "less cooling delivered"]


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Desk:
    """Everything the page can do, kept apart from HTTP so it can be tested without a browser."""

    def __init__(self, runs=None, ai=None):
        self.runs = Path(runs or config.RUNS)
        self.ai = ai                   # a stand-in AI for tests; None means the real one, in the mode set by CHS_REPLAY
        self.lock = threading.Lock()   # one change at a time: the orders live in one file

    def folder(self, name=None):
        found = {p.name: p for p in review.runs(self.runs)}
        if name is None:
            return list(found.values())[-1] if found else None
        if name not in found:
            raise Problem(404, "No such triage run.")
        return found[name]

    def state(self, name=None):
        """Everything the page shows for one run: the header numbers, the money by kind and every order."""
        mode = self.ai.mode if self.ai else base.REPLAY
        setup = {"reviewer": getpass.getuser(), "mode": mode, "model": config.MODEL, "choices": review.CHOICES,
                 "editable": sorted(review.EDITABLE), "runs": [p.name for p in review.runs(self.runs)][::-1]}
        run = self.folder(name)
        if run is None:
            return setup | {"run": None}
        orders = review.load(run)
        log = json.loads((run / "run_log.json").read_text())
        with_order = {o["group"] for o in orders}
        money = [{"kind": kind, "groups": len(some), "per_night": round(sum(o["money"]["aed_per_night"] for o in some), 2),
                  "so_far": round(sum(o["money"]["aed_so_far"] for o in some), 2)}
                 for kind in MONEY if (some := [o for o in orders if o["money"]["kind"] == kind])]
        quiet = [{"group": g, "meters": [m["meter"] for m in c["meters"]], "building": c["building"],
                  "title": log.get("no_action", {}).get(g, "Nothing to do"),
                  "why": list(c["facts"].values())[-1]} for g, c in log["cards"].items() if g not in with_order]
        return setup | {
            "run": run.name, "night": log["night"], "flags": log["flags"], "meters": log["meters"],
            "groups": log["groups"], "notes": log.get("notes", []), "run_model": log["model"], "tokens": log["tokens"],
            "by_ai": sum(o["wording_by"] == "ai" for o in orders), "money": money, "orders": orders, "no_action": quiet,
            "summary": (run / "summary.md").read_text()}

    def change(self, name, order_id, action, body):
        run = self.folder(name)
        if run is None:
            raise Problem(404, "No triage run yet.")
        try:
            with self.lock:
                review.change(run, order_id, action, str(body.get("by", "")), body.get("field"), body.get("text"),
                              body.get("reason"))
        except review.Refused as e:
            known = any(o["id"].lower() == order_id.lower() for o in review.load(run))
            raise Problem(409 if known else 404, str(e)) from e
        return self.state(run.name)

    def triage(self):
        """Run the triage on the sample night into a new folder. Live or from saved answers, as CHS_REPLAY says."""
        if not self.lock.acquire(blocking=False):
            raise Problem(409, "A triage run is already going. Wait for it to finish.")
        try:
            paths = {name: config.DATA / file for name, file in facts.FILES.items()}
            out, _, _ = triage.run(paths, self.runs / f"partB-{base.now():%Y%m%d-%H%M%S}", self.ai)
        finally:
            self.lock.release()
        return self.state(out.name)


def handler_for(desk):
    posts = [(r"/api/triage", lambda m, b: desk.triage()),
             (r"/api/runs/([\w.-]+)/orders/([\w-]+)/(approve|reject|edit)",
              lambda m, b: desk.change(m[1], m[2], m[3], b))]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                if self.path in ("/", "/index.html"):
                    return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                match = re.fullmatch(r"/api/state(?:\?run=([\w.-]+))?", self.path)
                if match:
                    return self._json(200, desk.state(match[1]))
                raise Problem(404, "Not found")
            except Problem as e:
                self._json(e.status, {"error": str(e)})

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if size > 100_000:
                    raise Problem(413, "That is too much text.")
                body = json.loads(self.rfile.read(size) or b"{}")
                for pattern, action in posts:
                    match = re.fullmatch(pattern, self.path)
                    if match:
                        return self._json(200, action(match, body if isinstance(body, dict) else {}))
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
            pass  # each order's own history records who did what and when

    return Handler


def make_server(desk=None, port=8766):
    return ThreadingHTTPServer(("127.0.0.1", port), handler_for(desk or Desk()))


def main():
    parser = argparse.ArgumentParser(description="Web page to review the morning triage's draft work orders")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    server = make_server(port=args.port)
    print(f"Open http://127.0.0.1:{args.port}  (Ctrl+C to stop). Nothing is sent from this page.")
    server.serve_forever()


if __name__ == "__main__":
    main()
