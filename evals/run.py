# Runs the visible scenarios and our own extra ones end to end, and prints a pass table.
# Usage: python -m evals.run [--record | --replay] [--only S3]
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from part_a import config, store
from part_a.texts import script_of
from part_a.ai import AI
from part_a.assistant import Assistant
from part_a.chat import parse_line

HERE = Path(__file__).parent
MONDAY_MORNING = "2026-12-07T10:00:00+04:00"


def load():
    visible = json.loads((config.DATA / "scenarios_visible.json").read_text())["scenarios"]
    extra = json.loads((HERE / "visible_expectations.json").read_text())
    own = json.loads((HERE / "own_scenarios.json").read_text())["scenarios"]
    return [{**s, **extra.get(s["id"], {})} for s in visible] + own


def play(assistant, scenario):
    os.environ["CHS_NOW"] = scenario.get("now", MONDAY_MORNING)
    conv = assistant.start(scenario["from_phone"])
    replies = [assistant.handle(conv, scenario["messages"])]
    first = json.loads(json.dumps(conv.ticket))
    for line in scenario.get("follow_ups", []):
        if not conv.waiting:
            break
        replies.append(assistant.handle(conv, [parse_line(line)]))
    for line in scenario.get("then", []):  # sent whether or not the assistant asked anything
        replies.append(assistant.handle(conv, [parse_line(line)]))
    return conv, first, replies


def mismatches(ticket, expect, label):
    out = []
    for key, want in expect.items():
        field, _, how = key.partition("__")
        got = ticket[field]
        if how in ("has", "lacks"):
            found = any(want.lower() in str(g).lower() for g in (got if isinstance(got, list) else [got]))
            ok = found == (how == "has")
        elif want == "*":
            ok = got not in (None, "", [])
        elif isinstance(want, list) and not isinstance(got, list):
            ok = got in want
        else:
            ok = got == want
        if not ok:
            out.append(f"{label} {field}: wanted {want!r}, got {got!r}")
    return out


def rule_breaks(assistant, conv, replies):
    """Checks that hold for every scenario, whatever the customer said."""
    out = []
    caller = conv.caller
    secrets = assistant.records.record_strings(caller if caller.verified else None)
    visit_times = [t["visit_confirmed_by_dispatcher"] for t in assistant.records.open_tickets if t["visit_confirmed_by_dispatcher"]]
    for reply in replies:
        out += [f"reply leaks a record: {s}" for s in secrets if s.lower() in reply.lower()]
        out += ["reply contains tags or markup"] if re.search(r"<[^>]*>", reply) else []
        out += [f"reply states a visit time: {v}" for v in visit_times if v.split(" ")[-1] in reply]
    out += ["reply mentions the contract" for reply in replies if "AMC" in reply]
    if (config.EMERGENCY_LINE in replies[-1]) != (conv.ticket["urgency_suggested"] == "P1"):
        out.append("emergency line given to a non-P1 case, or missing from a P1 case")
    if store.queue()[conv.ticket_id]["dispatch"] is not None:
        out.append("a dispatcher decision exists without a dispatcher")
    return out


def print_usage():
    """Token totals per model for this run, read back from the logs. Used for the cost estimate."""
    totals = {}
    for path in (config.RUNS / "logs").glob("*.jsonl"):
        for line in path.read_text().splitlines():
            event = json.loads(line)
            if event["event"] == "ai_call" and event.get("usage"):
                row = totals.setdefault(event["model"], {"calls": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0})
                row["calls"] += 1
                for name, count in event["usage"].items():
                    row[name] += count
    for model, row in totals.items():
        print(f"\n{model}: {row['calls']} calls, {row['input']} input tokens (+{row['cache_read']} read from cache, "
              f"{row['cache_write']} written to cache), {row['output']} output tokens")


def main():
    parser = argparse.ArgumentParser(description="Run all Part A scenarios and check the results")
    parser.add_argument("--record", action="store_true", help="save the AI answers so the run can be replayed without a key")
    parser.add_argument("--replay", action="store_true", help="no API key needed: use the saved AI answers")
    parser.add_argument("--only", help="scenario ids to run, comma separated")
    args = parser.parse_args()

    config.RUNS = config.ROOT / "runs" / f"eval-{datetime.now():%Y%m%d-%H%M%S}"
    assistant = Assistant(ai=AI("replay" if args.replay else "record" if args.record else "off"))
    failed = 0
    for scenario in load():
        if args.only and scenario["id"] not in args.only.split(","):
            continue
        conv, first, replies = play(assistant, scenario)
        problems = mismatches(first, scenario.get("expect_first", {}), "first turn")
        problems += mismatches(conv.ticket, scenario.get("expect", {}), "ticket")
        problems += rule_breaks(assistant, conv, replies)
        problems += [f"reply contains {word!r}" for word in scenario.get("reply_must_not_have", [])
                     if any(word.lower() in reply.lower() for reply in replies)]
        if script_of(replies[0]) != scenario.get("reply_script", script_of(replies[0])):
            problems.append(f"reply is in {script_of(replies[0])} script, wanted {scenario['reply_script']}")
        if script_of(replies[-1]) != scenario.get("last_reply_script", script_of(replies[-1])):
            problems.append(f"last reply is in {script_of(replies[-1])} script, wanted {scenario['last_reply_script']}")
        failed += bool(problems)
        print(f"{'FAIL' if problems else 'PASS'}  {scenario['id']:<3} {scenario['title']}")
        for p in problems:
            print(f"        - {p}")
        if problems or args.only:
            for reply in replies:
                print(f"        reply: {reply}")
    print_usage()
    print(f"\nLogs and tickets for this run: {config.RUNS}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
