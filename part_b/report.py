# Writes what people read: the draft work orders (JSON) and the morning summary (markdown).
# Every number here comes from the groups and cards, never from the AI.
from .cards import spread
from .explain import urgency
from .money import KINDS

WHY = {
    "gateway": "same rule and same start (within a night) on a shared gateway",
    "install batch": "same rule and same start, installed within days of each other, on the same or next-door floors",
    "several gateways": "the same rule started the same night on a pile of meters on each of several gateways",
    "riser": "same rule, same start (within a night), one above the other on the same riser",
    "floors": "same rule, same start night and next-door floors",
    "building-wide": "more than 10% of the building on one rule, spread over many gateways",
    "same jump": "the running total fell by the same amount on the same night",
    "new installs": "new meters in one building failing the same rule",
    "catch-up": "each missed nights just before tonight",
    "visit list": "separate meters with the same kind of flag; no shared cause found, listed for one visit",
}
ASSUMPTIONS = [
    "Usual use is the `typical_kwh_per_night` column. Weather is not in the data.",
    "Tariff and kWh per m3 come from the tariff file given (an example, not a real tariff).",
    "Bill too low: expected use minus recorded use, times the tariff. Expected use is the water that passed times the "
    "typical kWh per m3, or the usual night when no water was measured. Only the run of short nights up to tonight is counted.",
    "A meter that has never counted energy: the nightly shortfall seen in the readings, times the nights since install.",
    "Bill too high: recorded use minus usual use, times the tariff. This is a credit we may owe, not lost revenue.",
    "Delayed: a usual night for each night with no fresh reading. It is recovered when reading resumes, but only if the "
    "meter itself kept counting. The data cannot show that.",
    "Bill cannot be trusted: one usual night's bill is held for each night until the running total is fixed.",
    "Less cooling delivered (warm supply water): the meter is right and the bill is lower because less cooling was "
    "delivered. The figure is lower sales. Whether residents are owed anything is a business decision.",
    "'So far' only goes back as far as the readings in the file (14 nights). 'At least' marks a fault that is older than that.",
]


def where(g):
    ms = g.meters
    return {"building": sorted({m.building_name for m in ms}), "floors": sorted({m.floor for m in ms}),
            "units": [m.unit for m in ms], "meters": [m.id for m in ms],
            "gateways": sorted({m.gateway for m in ms if m.gateway})}


def why_grouped(g):
    if len(g.meters) == 1:
        return "one meter"
    return "; ".join(WHY[w] for w in sorted(g.why))


def orders(groups, cards, wording):
    out = []
    for g in groups:
        if g.id not in wording:
            continue  # nothing to do, for example a catch-up after missed nights
        w, by, _ = wording[g.id]
        out.append({
            "id": f"WO-{len(out) + 1:02d}", "group": g.id, "status": "draft",
            "owner": w["owner"], "urgency": urgency(g), "title": w["title"], "where": where(g),
            "what_to_check": w["check"], "why_it_matters": w["why"],
            "likely_cause": w["cause"], "confidence": w["confidence"], "cause_based_on_facts": w["based_on"],
            "evidence": list(cards[g.id]["facts"].values()),
            "money": {"kind": KINDS[g.kind], "aed_per_night": g.per_night, "aed_so_far": g.so_far,
                      "nights": g.nights, "older_than_the_readings": g.at_least},
            "why_grouped": why_grouped(g), "wording_by": by, "history": [],
        })
    return out


def place(g):
    w = where(g)
    return f"{', '.join(w['building'])}, floor {spread(w['floors'])}"


def aed(g, value):
    return f"{'at least ' if g.at_least and value == g.so_far else ''}{value:,.2f}"


def quiet_title(g):
    """A plain title for a group that needs no work order."""
    n = f"{len(g.meters)} meter{'s' if len(g.meters) > 1 else ''}"
    return f"{n} caught up after missed nights" if "catch-up" in g.why else f"{n} with nothing to do"


def block(g, card, order):
    lines = [f"### {g.id}: {order['title'] if order else quiet_title(g) + ' (' + place(g) + ')'}",
             f"- Where: {place(g)}. Meters ({len(g.meters)}): {', '.join(m.id for m in g.meters)}",
             f"- Why one group: {why_grouped(g)}"]
    if order:
        lines += [f"- Likely cause ({order['confidence']} confidence): {order['likely_cause']}",
                  f"- Order {order['id']} for the {order['owner']}, urgency {order['urgency']}: {order['what_to_check']}",
                  f"- Why it matters: {order['why_it_matters']}"]
    else:
        lines.append("- No action needed, so no work order.")
    cited = [str(n) for n in (order or {}).get("cause_based_on_facts", [])]
    lines.append("- Facts the cause rests on (worked out by code; `review show` lists them all):" if cited
                 else "- Evidence (worked out by code):")
    lines += [f"  {n}. {text}" for n, text in card["facts"].items() if not cited or n in cited]
    return "\n".join(lines)


def summary(data, groups, cards, wording, orders):
    by_group = {o["group"]: o for o in orders}
    paid = [g for g in groups if g.kind not in ("none", "unknown")]
    by_ai = sum(1 for _, by, _ in wording.values() if by == "ai")
    if not data.flags:
        return "# Morning summary\n\nNo flags in tonight's file, so there is nothing to triage and no work order.\n"
    out = [f"# Morning summary: night of {data.night.isoformat()}", "",
           f"{len(data.flags)} flags on {len(data.meters)} meters in {len({m.building for m in data.meters.values()})} "
           f"buildings. They fall into {len(groups)} groups: {sum(len(g.meters) > 1 for g in groups)} with more than one "
           f"meter, {sum(len(g.meters) == 1 for g in groups)} single meters.", "",
           f"{len(orders)} work orders are drafted. Nothing has been sent. Each one stays a draft until a person "
           f"approves, edits or rejects it with `python -m part_b.review`.", "",
           f"Wording: the AI wrote {by_ai} of {len(wording)} orders and passed the check. "
           f"A plain template wrote {len(wording) - by_ai}."]
    failed = sorted({r for _, by, reasons in wording.values() if by == "template" for r in reasons})
    out += [f"Why the template was used: {'; '.join(failed)}."] if failed else []
    out += ["", "Notes on tonight's files:", *[f"- {n}" for n in data.notes]] if data.notes else []
    out += ["", "## Money by kind (AED)", "", "| What the money is | Groups | Per night | So far |", "|---|---|---|---|"]
    for kind in ("low", "high", "delayed", "hold", "delivered"):
        some = [g for g in paid if g.kind == kind]
        if some:
            out.append(f"| {KINDS[kind]} | {len(some)} | {sum(g.per_night for g in some):,.2f} | {sum(g.so_far for g in some):,.2f} |")
    out += ["", "These are different kinds of money, so they are not added together. See the assumptions at the end.", "",
            "## Ranked by AED at risk per night", "",
            "| Group | Where | Meters | Rules | What the money is | AED a night | AED so far | Confidence in cause | Owner | Urgency | Order |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for g in paid:
        o = by_group[g.id]
        out.append(f"| {g.id} | {place(g)} | {len(g.meters)} | {', '.join(g.rules)} | {KINDS[g.kind]} | {aed(g, g.per_night)} | "
                   f"{aed(g, g.so_far)} | {o['confidence']} | {o['owner']} | {o['urgency']} | {o['id']} |")
    out += ["", "## Each group, in the same order", ""]
    out += [block(g, cards[g.id], by_group.get(g.id)) + "\n" for g in paid]
    for kind, title in (("unknown", "Cannot tell from this data"), ("none", "No effect on the bill")):
        out += [f"## {title}", ""]
        out += [block(g, cards[g.id], by_group.get(g.id)) + "\n" for g in groups if g.kind == kind]
    out += ["## What the existing dashboard says", ""]
    for c in data.callouts:
        ours = [g for g in groups if any(m.building == c["building_id"] and c["rule"] in m.rules for m in g.meters)]
        out.append(f"- {c['building_name']}: {c['line']} Here: "
                   + ", ".join(f"{g.id} ({len(g.meters)} meter(s))" for g in ours) + ".")
    out += [] if data.callouts else ["- No lines tonight."]
    missed = [g for g in groups if len(g.meters) > 1 and "visit list" not in g.why and "catch-up" not in g.why
              and any("does not show this group" in t for t in cards[g.id]["facts"].values())]
    if missed:
        out += ["", "Groups with a shared cause that the dashboard does not show (under its 10% line): "
                + ", ".join(f"{g.id} ({len(g.meters)} meters, {place(g)})" for g in missed) + "."]
    out += ["", "## Assumptions behind the money", ""] + [f"- {a}" for a in ASSUMPTIONS]
    return "\n".join(out) + "\n"
