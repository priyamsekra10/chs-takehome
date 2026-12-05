# Puts flagged meters that share a cause into one group, using plain rules: same gateway, install batch or
# riser with the same start, a spread across a whole building, an identical jump, new installs, catch-ups.
from dataclasses import dataclass, field
from itertools import combinations

from . import config

MONEY_FIRST = {"low": 0, "high": 0, "delayed": 0, "hold": 0, "delivered": 0, "unknown": 1, "none": 2}


@dataclass
class Group:
    meters: list
    why: set = field(default_factory=set)
    id: str = ""
    kind: str = "unknown"
    per_night: float = 0.0
    so_far: float = 0.0
    nights: int = 0
    at_least: bool = False

    @property
    def rules(self):
        return sorted({r for m in self.meters for r in m.rules})


class Links:
    def __init__(self, ids):
        self.parent = {i: i for i in ids}
        self.why = {i: set() for i in ids}

    def find(self, i):
        while self.parent[i] != i:
            i = self.parent[i]
        return i

    def join(self, a, b, why):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.parent[b] = a
            self.why[a] |= self.why[b]
        self.why[a].add(why)


def near(a, b, rule):
    """Why two meters in one building that broke the same rule probably share a cause, or None."""
    apart = abs((a.first(rule) - b.first(rule)).days)
    if apart > config.START_WINDOW:
        return None
    if a.gateway and a.gateway == b.gateway:
        return "gateway"
    close = abs(a.floor - b.floor) <= 1
    if close and a.installed and b.installed and abs((a.installed - b.installed).days) <= config.INSTALL_WINDOW:
        return "install batch"   # a whole building may be installed in one week, so the floors must be close too
    if abs(a.floor - b.floor) == 1 and riser(a) and riser(a) == riser(b):
        return "riser"
    if apart == 0 and close:
        return "floors"
    return None


def riser(m):
    """The unit number without its floor: A-505 on floor 5 is stack 05, so it sits under A-605."""
    digits = "".join(c for c in m.unit if c.isdigit())
    floor = str(m.floor)
    return digits[len(floor):] if m.floor > 0 and digits.startswith(floor) and len(digits) > len(floor) else None


def new(m, night):
    return m.installed and (night - m.installed).days <= config.NEW_INSTALL_DAYS


def wide(ids, meters, building):
    """More than 10% of a building on one rule, and not piled on one gateway."""
    total = int((building or {}).get("meters_checked") or 0)
    if not total or len(ids) / total <= config.BUILDING_SHARE:
        return False
    gateways = [meters[i].gateway for i in ids if meters[i].gateway]
    return not gateways or max(gateways.count(g) for g in set(gateways)) / len(ids) <= config.GATEWAY_SHARE


def piles(links, rest):
    """Three or more meters already tied together through a gateway: (rule, first night, one member)."""
    found = {}
    for m in rest:
        found.setdefault(links.find(m.id), []).append(m)
    return [(rule, min(m.first(rule) for m in ms), root) for root, ms in found.items()
            if len(ms) >= config.PILE and "gateway" in links.why[root]
            for rule in set.intersection(*(set(m.rules) for m in ms))]


def build(data, judged):
    meters = data.meters
    links = Links(meters)
    caught_up = [i for i, x in judged.items() if x.kind == "none" and "U1" in meters[i].rules]
    rest = [m for m in meters.values() if m.id not in caught_up]
    for a, b in combinations(rest, 2):
        if a.building != b.building:
            continue
        for rule in set(a.rules) & set(b.rules):
            why = near(a, b, rule)
            if not why and new(a, data.night) and new(b, data.night):
                why = "new installs"
            if why:
                links.join(a.id, b.id, why)
    # the same rule starting the same night on a pile of meters on each of several gateways, in any building
    for a, b in combinations(piles(links, rest), 2):
        if a[0] == b[0] and abs((a[1] - b[1]).days) <= config.START_WINDOW:
            links.join(a[2], b[2], "several gateways")
    by_rule = {}
    for m in rest:
        for rule in m.rules:
            by_rule.setdefault((m.building, rule), []).append(m.id)
    for (building, rule), ids in by_rule.items():
        if wide(ids, meters, data.buildings.get(building)):
            for i in ids[1:]:
                links.join(ids[0], i, "building-wide")
    drops = {}
    for m in rest:
        if "R1" in m.rules and m.nights and m.nights[-1].kwh < 0:
            drops.setdefault(round(-m.nights[-1].kwh, 1), []).append(m.id)
    for ids in drops.values():
        for i in ids[1:]:
            links.join(ids[0], i, "same jump")
    for i in caught_up[1:]:
        links.join(caught_up[0], i, "catch-up")
    if len(caught_up) == 1:
        links.why[caught_up[0]].add("catch-up")
    # single meters that cost nothing or cannot be judged: one visit list per building and rule
    alone = {}
    for m in rest:
        if sum(links.find(i) == links.find(m.id) for i in meters) == 1 and judged[m.id].kind in ("none", "unknown"):
            alone.setdefault((m.building, tuple(m.rules), judged[m.id].kind), []).append(m.id)
    for ids in alone.values():
        for i in ids[1:]:
            links.join(ids[0], i, "visit list")
    found = {}
    for i in sorted(meters):
        found.setdefault(links.find(i), []).append(meters[i])
    groups = [total(Group(members, links.why[root]), judged) for root, members in found.items()]
    groups.sort(key=lambda g: (MONEY_FIRST[g.kind], -g.per_night, g.meters[0].id))
    for n, g in enumerate(groups, 1):
        g.id = f"G{n:02d}"
    return groups


def total(g, judged):
    kinds = [judged[m.id].kind for m in g.meters]
    g.kind = max(sorted(set(kinds)), key=kinds.count)
    g.per_night = round(sum(judged[m.id].per_night for m in g.meters), 2)
    g.so_far = round(sum(judged[m.id].so_far for m in g.meters), 2)
    g.nights = max(judged[m.id].nights for m in g.meters)
    g.at_least = any(judged[m.id].at_least for m in g.meters)
    return g
