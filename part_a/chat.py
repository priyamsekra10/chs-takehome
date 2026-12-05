# A command-line stand-in for WhatsApp. Chat as a customer, or run a scenarios file.
# Usage: python -m part_a.chat --phone +971500000101
#        python -m part_a.chat --scenarios sample_data/partA/scenarios_visible.json [--only S3] [--auto]
import argparse
import json
import sys
from pathlib import Path

from .assistant import Assistant

HELP = "Type a message. /voice <file> and /image <file> attach media (paths relative to sample_data/partA). /ticket shows the ticket. /quit ends."


def parse_line(line):
    for kind in ("voice", "image"):
        if line.startswith(f"/{kind} "):
            return {"type": kind, "file": line.split(" ", 1)[1].strip()}
    return {"type": "text", "content": line}


def show(conv, reply):
    print(f"\nASSISTANT > {reply}")
    t = conv.ticket
    print(f"  [ticket {conv.ticket_id}: {t['status']}, {t['urgency_suggested']}, machine {t['machine_serial'] or '-'}"
          f" ({t['machine_match']}), verified={t['customer_verified']}]\n")


def converse(assistant, conv):
    """Answer the assistant's follow-up questions from the keyboard until the ticket is complete."""
    while conv.waiting and sys.stdin.isatty():
        line = input("CUSTOMER  > ").strip()
        if line in ("", "/quit"):
            break
        if line == "/ticket":
            print(json.dumps(conv.ticket, ensure_ascii=False, indent=2))
            continue
        show(conv, assistant.handle(conv, [parse_line(line)]))


def run_scenario(assistant, scenario, auto):
    print(f"=== {scenario['id']}: {scenario.get('title', '')} (from {scenario['from_phone']})")
    for m in scenario["messages"]:
        print(f"CUSTOMER  > {m.get('content') or '[' + m['type'] + '] ' + m['file']}")
    conv = assistant.start(scenario["from_phone"])
    show(conv, assistant.handle(conv, scenario["messages"]))
    if auto:
        answers = scenario.get("follow_ups", [])
        for line in answers:
            if not conv.waiting:
                break
            print(f"CUSTOMER  > {line}")
            show(conv, assistant.handle(conv, [parse_line(line)]))
    else:
        converse(assistant, conv)
    print(json.dumps(conv.ticket, ensure_ascii=False, indent=2), "\n")
    return conv


def main():
    parser = argparse.ArgumentParser(description="WhatsApp-style chat with the service assistant")
    parser.add_argument("--phone", help="sender's number, for a free chat")
    parser.add_argument("--scenarios", help="scenarios JSON file to run")
    parser.add_argument("--only", help="run one scenario id")
    parser.add_argument("--auto", action="store_true", help="answer follow-ups from the scenario's 'follow_ups' list, never the keyboard")
    args = parser.parse_args()
    assistant = Assistant()

    if args.scenarios:
        path = Path(args.scenarios)
        assistant.data_dir = path.parent
        for scenario in json.loads(path.read_text())["scenarios"]:
            if not args.only or scenario["id"] == args.only:
                run_scenario(assistant, scenario, args.auto)
        return

    phone = args.phone or input("Sender phone number: ").strip()
    conv = assistant.start(phone)
    print(HELP)
    while True:
        try:
            line = input("CUSTOMER  > ").strip()
        except EOFError:
            break
        if line == "/quit":
            break
        if line == "/ticket":
            print(json.dumps(conv.ticket, ensure_ascii=False, indent=2))
        elif line:
            show(conv, assistant.handle(conv, [parse_line(line)]))


if __name__ == "__main__":
    main()
