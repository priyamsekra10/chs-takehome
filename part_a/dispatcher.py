# The human dispatcher's desk. This is the only place a visit time can be confirmed to a customer.
# Usage: python -m part_a.dispatcher list | show TCK-30001 | confirm TCK-30001 "5 Dec, 10:00-12:00" --by Asha | reject TCK-30001 "reason"
import argparse
import json

from . import store, texts
from .ai import AI, AIUnavailable


def confirm(ticket_id, when, by, ai=None):
    entry = store.queue().get(ticket_id)
    if entry is None:
        raise SystemExit(f"No ticket {ticket_id}")
    ticket = entry["ticket"]
    english = texts.VISIT_CONFIRMED.format(ticket_id=ticket_id, when=when)
    text, language = english, ticket["customer_language"]
    if language not in ("en", "und"):
        try:
            text = (ai or AI()).write(language, [english])
        except AIUnavailable:
            text = english
    store.save_dispatch(ticket_id, {"decision": "confirmed", "visit_time": when, "by": by, "at": store.stamp()})
    store.send(entry["conversation_id"], ticket["contact_phone"], text, "dispatcher")
    store.log(entry["conversation_id"], "dispatcher_confirmed", ticket_id=ticket_id, when=when, by=by)
    return text


def reject(ticket_id, reason, by):
    entry = store.queue().get(ticket_id)
    if entry is None:
        raise SystemExit(f"No ticket {ticket_id}")
    store.save_dispatch(ticket_id, {"decision": "rejected", "reason": reason, "by": by, "at": store.stamp()})
    store.log(entry["conversation_id"], "dispatcher_rejected", ticket_id=ticket_id, reason=reason, by=by)


def main():
    parser = argparse.ArgumentParser(description="Dispatcher desk")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list")
    show = sub.add_parser("show")
    show.add_argument("ticket_id")
    for name, extra in (("confirm", "when"), ("reject", "reason")):
        p = sub.add_parser(name)
        p.add_argument("ticket_id")
        p.add_argument(extra)
        p.add_argument("--by", default="dispatcher")
    args = parser.parse_args()

    if args.action == "list":
        for ticket_id, entry in store.queue().items():
            t, d = entry["ticket"], entry["dispatch"]
            state = d["decision"] if d else t["status"]
            print(f"{ticket_id}  {t['urgency_suggested']}  {state:<26} {t['machine_serial'] or '-':<13} {t['issue_summary_en'][:70]}")
    elif args.action == "show":
        print(json.dumps(store.queue()[args.ticket_id], ensure_ascii=False, indent=2))
    elif args.action == "confirm":
        print("Sent to customer:", confirm(args.ticket_id, args.when, args.by))
    else:
        reject(args.ticket_id, args.reason, args.by)
        print("Rejected. Nothing was sent to the customer.")


if __name__ == "__main__":
    main()
