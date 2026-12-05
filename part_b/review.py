# The human step. Run: python -m part_b.review list | show ID | approve ID | edit ID FIELD "text" | reject ID "reason"
# It changes a draft order's status, records who and when, and copies approved orders to their own file.
# Nothing is sent anywhere.
import argparse
import getpass
import json
import sys
from pathlib import Path

from part_a import config as base

from . import config

EDITABLE = {"title", "owner", "urgency", "what_to_check", "why_it_matters", "likely_cause"}
CHOICES = {"owner": ["site team", "developer", "plant operator"], "urgency": ["today", "this week", "when convenient"]}


class Refused(Exception):
    """A review action that is not allowed. The message is plain enough to show the reviewer."""


def runs(folder=None):
    found = [p for p in (folder or config.RUNS).glob("partB-*") if (p / "work_orders.json").exists()]
    made = lambda p: (p / "run_log.json" if (p / "run_log.json").exists() else p / "work_orders.json").stat().st_mtime
    return sorted(found, key=made)   # oldest first; reviewing a run does not change its place


def latest():
    found = runs()
    if not found:
        sys.exit("No triage run found. Run: python -m part_b.triage")
    return found[-1]


def load(run):
    return json.loads((run / "work_orders.json").read_text())


def save(run, orders):
    (run / "work_orders.json").write_text(json.dumps(orders, ensure_ascii=False, indent=1))
    approved = [o for o in orders if o["status"] == "approved"]
    (run / "approved_orders.json").write_text(json.dumps(approved, ensure_ascii=False, indent=1))


def find(orders, order_id):
    for o in orders:
        if o["id"].lower() == order_id.lower():
            return o
    raise Refused(f"No order {order_id}. Use 'list' to see the ids.")


def stamp(order, action, by, **more):
    order["history"].append({"action": action, "by": by, "at": base.now().isoformat(timespec="seconds"), **more})


def show(o):
    w, m = o["where"], o["money"]
    lines = [f"{o['id']}  [{o['status'].upper()}]  {o['title']}",
             f"For:        {o['owner']}   Urgency: {o['urgency']}",
             f"Where:      {', '.join(w['building'])}, floor(s) {', '.join(map(str, w['floors']))}",
             f"Meters:     {', '.join(w['meters'])}",
             f"Check:      {o['what_to_check']}",
             f"Why:        {o['why_it_matters']}",
             f"Cause:      {o['likely_cause']} (confidence: {o['confidence']})",
             f"Money:      {m['kind']}; AED {m['aed_per_night']:,.2f} a night, AED {m['aed_so_far']:,.2f} so far",
             f"Grouped by: {o['why_grouped']}",
             f"Wording by: {o['wording_by']}",
             "Evidence (worked out by code):"]
    lines += [f"  {n}. {text}" for n, text in enumerate(o["evidence"], 1)]
    lines += [f"History:    {h['action']} by {h['by']} at {h['at']}" + (f" ({h['note']})" if h.get("note") else "")
              for h in o["history"]]
    return "\n".join(lines)


def change(run, order_id, action, by, field=None, text=None, reason=None):
    """Approve, reject or edit one draft order. Used by the command and by the web page. Returns the order."""
    orders = load(run)
    o = find(orders, order_id)
    if not (by or "").strip():
        raise Refused("Say who is reviewing.")
    if o["status"] != "draft":
        raise Refused(f"{o['id']} is already {o['status']}.")
    if action == "approve":
        o["status"] = "approved"
        stamp(o, "approved", by)
    elif action == "reject":
        if not (reason or "").strip():
            raise Refused("A rejection needs a reason, so the next person knows why.")
        o["status"] = "rejected"
        stamp(o, "rejected", by, note=reason.strip())
    elif action == "edit":
        if field not in EDITABLE:
            raise Refused(f"You can edit: {', '.join(sorted(EDITABLE))}")
        text = (text or "").strip()
        if field in CHOICES and text not in CHOICES[field]:
            raise Refused(f"{field} must be one of: {', '.join(CHOICES[field])}")
        if not text:
            raise Refused("The new text is empty.")
        stamp(o, "edited", by, note=f"{field}: was '{o[field]}'")
        o[field] = text
    else:
        raise Refused(f"Unknown action {action}.")
    save(run, orders)
    return o


def act(run, args):
    orders = load(run)
    if args.action == "list":
        for o in orders:
            print(f"{o['id']}  {o['status']:<9} {o['owner']:<14} {o['urgency']:<15} "
                  f"AED {o['money']['aed_per_night']:>8,.2f}/night  {o['title']}")
        left = sum(o["status"] == "draft" for o in orders)
        return f"{len(orders)} orders, {left} still to review. Nothing is sent from here."
    if args.action == "show":
        return show(find(orders, args.id))
    o = change(run, args.id, args.action, args.by, getattr(args, "field", None), getattr(args, "text", None),
               getattr(args, "reason", None))
    return f"{o['id']} is now {o['status']}" + (" (edited, still needs approval)." if args.action == "edit" else ".") \
        + f" Saved in {run}. Nothing was sent."


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review the draft work orders from the morning triage")
    parser.add_argument("--run", type=Path, help="run folder (default: the latest runs/partB-*)")
    parser.add_argument("--by", default=getpass.getuser(), help="who is reviewing")
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "show", "approve", "edit", "reject"):
        p = sub.add_parser(name)
        # the same two options are also accepted after the action, so both word orders work
        p.add_argument("--run", type=Path, default=argparse.SUPPRESS)
        p.add_argument("--by", default=argparse.SUPPRESS)
        if name == "list":
            continue
        p.add_argument("id")
        if name == "edit":
            p.add_argument("field")
            p.add_argument("text")
        if name == "reject":
            p.add_argument("reason")
    args = parser.parse_args(argv)
    try:
        print(act(args.run or latest(), args))
    except Refused as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
