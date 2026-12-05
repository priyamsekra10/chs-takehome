# Helpers for the Part B tests: a made-up meter, a stand-in AI, and the sample night loaded once.
import json
from datetime import date, timedelta

from part_a.ai import AIUnavailable
from part_b import config, facts, groups, money
from part_b.explain import Orders

TARIFF = {"cooling_tariff_per_kwh": 0.5, "typical_kwh_per_m3": 2.326}
NIGHT = date(2027, 3, 10)


def meter(rules, usual, steps, flag_nights=1, installed=date(2025, 1, 1), start=(1000.0, 500.0), **more):
    """steps: one (kwh, m3) or (kwh, m3, gap) per reading after the first, ending on NIGHT."""
    steps = [s if len(s) == 3 else (*s, 1) for s in steps]
    night = NIGHT - timedelta(days=sum(s[2] for s in steps))
    kwh, m3 = start
    readings = [{"night": night, "cooling_kwh": kwh, "volume_m3": m3, "flow_m3h": 0.5, "power_kw": 1.2, "supply_c": 7.0, "return_c": 9.0}]
    for add_kwh, add_m3, gap in steps:
        night, kwh, m3 = night + timedelta(days=gap), round(kwh + add_kwh, 2), round(m3 + add_m3, 2)
        fresh = add_kwh or add_m3
        readings.append({**readings[-1], "night": night, "cooling_kwh": kwh, "volume_m3": m3,
                         "flow_m3h": 0.5 + 0.001 * len(readings) if fresh else readings[-1]["flow_m3h"]})
    m = facts.Meter(more.get("id", "X-1"), "B1", "Tower 1", "101", more.get("floor", 1), "apartment",
                    more.get("gateway", "GW-1"), installed, usual, readings, facts.nights(readings))
    m.flags = [facts.Flag(f"F{n}", m.id, rule, "High", "", flag_nights, NIGHT - timedelta(days=flag_nights - 1), {})
               for n, rule in enumerate(rules)]
    return m


def sample():
    data = facts.load({name: config.DATA / file for name, file in facts.FILES.items()})
    judged = {i: money.judge(m, data.tariff, data.night) for i, m in data.meters.items()}
    return data, judged, groups.build(data, judged)


def group_of(found, meter_id):
    return next(g for g in found if any(m.id == meter_id for m in g.meters))


def good(card):
    return {"group": card["group"], "title": f"Check meters in {card['building'][0]}", "cause": "A shared fault is likely.",
            "confidence": "medium", "based_on": [1], "owner": card["owners_allowed"][0],
            "check": "Visit and check the sensors.", "why": "The bills may be wrong."}


class FakeAI:
    """Plays the AI. `answer` turns one card into one order; `down` makes every call fail."""
    mode = "off"

    def __init__(self, answer=good, down=False):
        self.answer, self.down, self.calls = answer, down, []

    def form(self, kind, model, system, content, form):
        if self.down:
            raise AIUnavailable("triage: network error")
        cards = json.loads(content[0]["text"].split("\n", 1)[1])
        self.calls.append({"kind": kind, "usage": None})
        return Orders(orders=[self.answer(c) for c in cards])
