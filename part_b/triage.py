# Morning triage. Run: python -m part_b.triage [--flags FILE --readings FILE ...]
# Code works out the facts, the money and the groups. The AI words the cause and the work order from an
# evidence card. Code checks that wording. Everything is written as drafts under runs/ for a person to review.
import argparse
import json
import time
from pathlib import Path

from part_a import config as base
from part_a.ai import AI

from . import cards, config, explain, facts, groups, money, report


def tokens(ai):
    used = [c["usage"] for c in ai.calls if c.get("usage")]
    price = config.PRICES.get(config.MODEL, config.PRICES["claude-sonnet-5-5"])
    out = {k: sum(u[k] for u in used) for k in price}
    return out | {"live_calls": len(used), "usd": round(sum(out[k] * price[k] for k in price) / 1e6, 4)}


def run(paths, out=None, ai=None):
    started = time.time()
    data = facts.load(paths)
    judged = {i: money.judge(m, data.tariff, data.night) for i, m in data.meters.items()}
    found = groups.build(data, judged)
    all_cards = {g.id: cards.card(g, data, judged) for g in found}
    ai = ai or AI()
    log = []
    wording = explain.explain(ai, [all_cards[g.id] for g in found if "catch-up" not in g.why], found, log)
    drafts = report.orders(found, all_cards, wording)
    out = Path(out or config.RUNS / f"partB-{base.now():%Y%m%d-%H%M%S}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.md").write_text(report.summary(data, found, all_cards, wording, drafts))
    (out / "work_orders.json").write_text(json.dumps(drafts, ensure_ascii=False, indent=1))
    used = tokens(ai)
    (out / "run_log.json").write_text(json.dumps({
        "night": str(data.night), "notes": data.notes, "files": {k: str(v) for k, v in paths.items()}, "mode": ai.mode,
        "model": config.MODEL, "flags": len(data.flags), "meters": len(data.meters), "groups": len(found),
        "orders": len(drafts), "tokens": used,
        "no_action": {g.id: report.quiet_title(g) for g in found if g.id not in {d["group"] for d in drafts}}, "seconds": round(time.time() - started, 1),
        "meter_money": {i: vars(x) for i, x in sorted(judged.items())},
        "cards": all_cards, "ai": log, "ai_calls": ai.calls}, ensure_ascii=False, indent=1, default=str))
    return out, used, wording


def review_command(out):
    return f"python -m part_b.review --run {out} list"


def main():
    parser = argparse.ArgumentParser(description="Morning triage on one night of billing flags")
    for name, file in facts.FILES.items():
        parser.add_argument(f"--{name}", type=Path, default=config.DATA / file)
    parser.add_argument("--out", type=Path, help="folder for this run (default: runs/partB-<time>)")
    args = parser.parse_args()
    out, used, wording = run({name: getattr(args, name) for name in facts.FILES}, args.out)
    by_ai = sum(1 for _, by, _ in wording.values() if by == "ai")
    print(f"Summary:     {out / 'summary.md'}")
    print(f"Work orders: {out / 'work_orders.json'} (all drafts, nothing sent)")
    print(f"Wording:     AI {by_ai}, template {len(wording) - by_ai}")
    if used["live_calls"]:
        print(f"Tokens:      {used['live_calls']} live AI calls on {config.MODEL}: {used['input']} input, "
              f"{used['cache_read']} read from cache, {used['cache_write']} written to cache, {used['output']} output")
        print(f"Cost:        about USD {used['usd']:.2f} at list price")
    else:
        print("Tokens:      no live AI calls (replay mode, or the AI was not available)")
    print(f"Review:      {review_command(out)}")


if __name__ == "__main__":
    main()
