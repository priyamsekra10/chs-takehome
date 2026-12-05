# Loads one night's files and works out per-meter facts from the running totals:
# use per night, missed nights, readings that did not change, and the usual night.
import csv
import json
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta

VALUES = ["cooling_kwh", "volume_m3", "flow_m3h", "power_kw", "supply_c", "return_c"]
FILES = {"flags": "reading_flag.csv", "readings": "readings_last14.csv", "meters": "meters.csv",
         "buildings": "buildings.csv", "callouts": "building_callouts.csv", "tariff": "tariff_EXAMPLE.json"}


@dataclass
class Flag:
    id: str
    meter: str
    rule: str
    severity: str
    message: str
    nights: int
    first: date
    values: dict


@dataclass
class Night:
    night: date
    gap: int      # nights since the reading before (1 = read every night)
    kwh: float    # energy counted since the reading before
    m3: float     # water passed since the reading before
    stale: bool   # all six values the same as the reading before


@dataclass
class Meter:
    id: str
    building: str
    building_name: str
    unit: str
    floor: int
    unit_type: str = "apartment"
    gateway: str | None = None
    installed: date | None = None
    usual: float | None = None
    readings: list = field(default_factory=list)
    nights: list = field(default_factory=list)
    flags: list = field(default_factory=list)

    @property
    def rules(self):
        return sorted({f.rule for f in self.flags})

    def first(self, rule=None):
        return min(f.first for f in self.flags if rule in (None, f.rule))


@dataclass
class Data:
    night: date
    flags: list
    meters: dict
    buildings: dict
    callouts: list
    tariff: dict
    notes: list = field(default_factory=list)  # things about tonight's files a reader should know


NEEDED = {
    "flags": ["flag_id", "night", "building_id", "building_name", "unit", "floor", "meter_id", "rule", "severity",
              "nights_in_a_row", "first_flagged_night"],
    "readings": ["meter_id", "night", *VALUES],
}


def rows(path, needed=()):
    """One dict per row, with spaces trimmed. Stops with a plain message if a needed file or column is missing."""
    if not path.exists():
        if needed:
            sys.exit(f"Cannot run: the file {path} is missing.")
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:   # utf-8-sig copes with files saved from Excel
        reader = csv.DictReader(f)
        columns = [(c or "").strip() for c in reader.fieldnames or []]
        missing = [c for c in needed if c not in columns]
        if missing:
            sys.exit(f"Cannot run: {path} has no column called {', '.join(missing)}. It has: {', '.join(columns)}.")
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in reader]


def num(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def day(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def nights(readings):
    out = []
    for before, now in zip(readings, readings[1:]):
        same = all(before[v] == now[v] for v in VALUES)
        out.append(Night(now["night"], (now["night"] - before["night"]).days,
                         round(now["cooling_kwh"] - before["cooling_kwh"], 2),
                         round(now["volume_m3"] - before["volume_m3"], 2), same))
    return out


def load(paths):
    info = {r["meter_id"]: r for r in rows(paths["meters"]) if r.get("meter_id")}
    meters, flags, notes, seen = {}, [], [], set()
    flag_rows = rows(paths["flags"], NEEDED["flags"])
    night = max((d for d in (day(r["night"]) for r in flag_rows) if d), default=None)
    for r in flag_rows:
        rule = r["rule"].upper()
        if not r["meter_id"] or not rule or (r["meter_id"], rule) in seen:
            notes.append(f"Flag row {r['flag_id'] or '(no id)'} was skipped: "
                         + ("it repeats an earlier flag." if r["meter_id"] and rule else "it has no meter or no rule."))
            continue
        seen.add((r["meter_id"], rule))
        count = max(int(num(r["nights_in_a_row"]) or 1), 1)
        first = day(r["first_flagged_night"]) or (day(r["night"]) or night) - timedelta(days=count - 1)
        flag = Flag(r["flag_id"], r["meter_id"], rule, r["severity"], r.get("message", ""), count, first,
                    {v: num(r.get(v)) for v in VALUES})
        flags.append(flag)
        if flag.meter not in meters:
            m = info.get(flag.meter, {})
            meters[flag.meter] = Meter(flag.meter, r["building_id"], r["building_name"], r["unit"],
                                       int(num(r["floor"]) or num(m.get("floor")) or 0),
                                       m.get("unit_type") or "apartment", m.get("gateway_id") or None,
                                       day(m.get("installed")), num(m.get("typical_kwh_per_night")))
        meters[flag.meter].flags.append(flag)
    read = {}
    for r in rows(paths["readings"], NEEDED["readings"]):
        when = day(r["night"])
        if r["meter_id"] in meters and when and all(num(r[v]) is not None for v in VALUES):
            read[r["meter_id"], when] = {"night": when, **{v: num(r[v]) for v in VALUES}}  # a repeated row replaces the earlier one
    for (meter, _), reading in sorted(read.items()):
        meters[meter].readings.append(reading)
    for m in meters.values():
        m.nights = nights(m.readings)
    if flags and not info:
        notes.append("The meter file is missing or empty, so gateways, install dates and usual use are not known tonight.")
    unread = sum(not m.readings for m in meters.values())
    if unread:
        notes.append(f"{unread} flagged meter(s) have no readings in the readings file.")
    if not paths["tariff"].exists():
        sys.exit(f"Cannot run: the tariff file {paths['tariff']} is missing.")
    buildings = {r["building_id"]: r for r in rows(paths["buildings"]) if r.get("building_id")}
    return Data(night, flags, meters, buildings, rows(paths["callouts"]), json.loads(paths["tariff"].read_text()), notes)
