# Builds the evidence card for one group: every fact and number the AI may use, worked out by code.
# The rule table is the one in the brief's primer: plain words, usual cause, who usually fixes it.
from datetime import timedelta

from . import config
from .money import KINDS

RULES = {
    "R1": ("running total went down", "meter replaced, or wrong register read", ["site team", "developer"]),
    "R2": ("running total reset to zero", "meter replaced or memory reset", ["site team"]),
    "R3": ("running total is negative", "software or decoding error", ["developer"]),
    "E1": ("no energy counted although water has passed", "temperature sensors missing, swapped or broken, or a calculator fault", ["site team"]),
    "E2": ("energy stopped counting while water flowed", "sensor or calculator fault that started recently", ["site team"]),
    "E3": ("very low energy for the water used", "sensors in the wrong place, or a bypass", ["site team"]),
    "E4": ("very high energy for the water used", "return sensor reads too warm, or wrong meter setting", ["site team"]),
    "E5": ("the meter's own power does not match flow x temperature difference", "wrong meter configuration", ["site team", "developer"]),
    "T1": ("temperature outside the possible range", "failed or disconnected sensor", ["site team"]),
    "T2": ("return colder than supply while water flows", "supply and return sensors swapped, or meter in heating mode", ["site team"]),
    "T3": ("supply too warm while water flows", "one meter: a sensor; most of a building: a plant problem", ["site team", "plant operator"]),
    "F1": ("water flowing backwards", "flow sensor fitted the wrong way round", ["site team"]),
    "F2": ("water flowing with no temperature difference", "valve stuck open or actuator failed", ["site team"]),
    "U1": ("tonight's use is four or more times the usual night", "real heavy use, a catch-up after missed nights, or a meter error", ["site team", "developer"]),
    "U2": ("all six values identical to the last readings", "software resending stored values, or a meter that stopped updating", ["developer", "site team"]),
}
OTHER = ("a rule this tool does not know", "not known", ["site team", "developer"])


def spread(values, unit=""):
    values = [v for v in values if v is not None]
    if not values:
        return "not known"
    low, high = min(values), max(values)
    return f"{low}{unit}" if low == high else f"{low} to {high}{unit}"


def owners(g):
    count = lambda rule: -sum(rule in m.rules for m in g.meters)
    out = []
    for rule in sorted(g.rules, key=count):
        out += [o for o in RULES.get(rule, OTHER)[2] if o not in out]
    return out


def facts(g, data, judged):
    ms, night = g.meters, data.night
    names = sorted({m.building_name for m in ms})
    out = [f"{len(ms)} meter(s) in {', '.join(names)}, floor(s) {spread([m.floor for m in ms])}."]
    for rule in g.rules:
        hit = [f for m in ms for f in m.flags if f.rule == rule]
        out.append(f"Rule {rule} ({RULES.get(rule, OTHER)[0]}, severity {hit[0].severity}): {len(hit)} of the {len(ms)} "
                   f"meter(s). The nightly rule first flagged it on {spread([f.first.isoformat() for f in hit])}.")
    gateways = sorted({m.gateway for m in ms if m.gateway})
    if gateways:
        out.append(f"Gateways ({len(gateways)}): " + ", ".join(f"{x} ({sum(m.gateway == x for m in ms)} meter(s))" for x in gateways) + ".")
    installs = [m.installed for m in ms if m.installed]
    if installs:
        days = (max(installs) - min(installs)).days
        batch = f" All were installed within {days} day(s) of each other." if len(ms) > 1 and days <= 2 * config.INSTALL_WINDOW else ""
        out.append(f"Installed {spread([d.isoformat() for d in installs])}.{batch}")
    if len(names) == 1 and len(ms) > 1:
        out.append(share(g, data))
    out += others(g, data) + started(g, judged) + before(g, data, judged) + pattern(g, data, judged) + power(g, data)
    last = [m.readings[-1] for m in ms if m.readings]
    if last:
        typical = data.tariff.get("typical_delta_t_c")
        out.append(f"{when(last, night)}: supply {spread([r['supply_c'] for r in last], ' C')}, return "
                   f"{spread([r['return_c'] for r in last], ' C')}, flow {spread([r['flow_m3h'] for r in last], ' m3/h')}, "
                   f"meter power {spread([r['power_kw'] for r in last], ' kW')}. Return minus supply is "
                   f"{spread([round(r['return_c'] - r['supply_c'], 1) for r in last], ' C')}"
                   + (f"; typical is {typical} C." if typical else "."))
    usual = [m.usual for m in ms if m.usual]
    recent = [judged[m.id].recent for m in ms if judged[m.id].recent is not None]
    if usual and len(recent) == len(ms):
        out.append(f"Usual use adds up to {sum(usual):.1f} kWh a night. Over the nights counted the meter(s) recorded "
                   f"{sum(recent):.1f} kWh a night, which is {100 * sum(recent) / sum(usual):.0f}% of usual.")
    out.append(money_line(g, judged))
    return out


def when(last, night):
    """'Tonight', unless some of these meters last reported on an earlier night."""
    if all(r["night"] == night for r in last):
        return f"Tonight ({night.isoformat()})"
    return f"Latest reading on file ({spread([r['night'].isoformat() for r in last])}, not tonight for every meter)"


def share(g, data):
    b = data.buildings.get(g.meters[0].building) or {}
    checked = int(b.get("meters_checked") or 0)
    if not checked:
        return "The number of meters in the building is not on file."
    pct = 100 * len(g.meters) / checked
    said = [c for c in data.callouts if c["building_id"] == g.meters[0].building and c["rule"] in g.rules]
    if said and len(g.meters) >= int(said[0]["meters_flagged"]) / 2:
        note = f"The existing dashboard already prints a line for rule {said[0]['rule']} in this building."
    elif pct > 100 * config.BUILDING_SHARE:
        note = "The existing dashboard has no line for it."
    else:
        note = (f"The existing dashboard only prints a line above {100 * config.BUILDING_SHARE:.0f}% of a building, "
                f"so it does not show this group today.")
    return f"That is {len(g.meters)} of {checked} meters in the building ({pct:.1f}%). {note}"


def others(g, data):
    """Say how many other flagged meters in the building broke the same rule, so one meter is not read as the only one."""
    mine, out = {m.id for m in g.meters}, []
    for building in sorted({m.building for m in g.meters}):
        for rule in g.rules:
            count = sum(m.building == building and rule in m.rules and m.id not in mine for m in data.meters.values())
            name = next(m.building_name for m in g.meters if m.building == building)
            apart = " They did not link to this group: another start night, or no shared gateway, riser or install batch." if count else ""
            out.append(f"Other meters in {name} that broke rule {rule} tonight and are not in this group: {count}.{apart}")
    return out


def power(g, data):
    """Does the meter's own power agree with flow x temperature difference? If so its sums match what its sensors read."""
    k = data.tariff.get("conversion_constant", 1.163)
    last = [m.readings[-1] for m in g.meters if m.readings]
    if not last:
        return []
    agree = sum(abs(r["power_kw"] - k * r["flow_m3h"] * (r["return_c"] - r["supply_c"])) <= max(0.1, 0.1 * abs(r["power_kw"]))
                for r in last)
    n = len(last)
    which = ("this meter" if agree else "this meter: it does NOT agree") if n == 1 else \
        f"all {n} meters" if agree == n else f"none of the {n} meters: it does NOT agree on any of them" if not agree else \
        f"{agree} of the {n} meters, and does NOT agree on the other {n - agree}"
    return [f"At the latest reading the meter's own power agrees with flow x temperature difference on {which}."]


def started(g, judged):
    """When the fault starts in the readings. The rule often flags it some nights later, so the two are kept apart."""
    since = [judged[m.id].since for m in g.meters if judged[m.id].since]
    if not since or g.at_least or len(since) < len(g.meters):
        return []
    flagged = spread([m.first().isoformat() for m in g.meters])
    dates = spread([d.isoformat() for d in since])
    if g.kind == "delayed":
        fresh = [max(r["night"] for r in m.readings if r["night"] < judged[m.id].since) for m in g.meters]
        text = f"In the readings the values stopped changing on {dates}. The last fresh reading is from {spread([d.isoformat() for d in fresh])}."
    else:
        text = f"In the readings the fault starts on {dates} (the first night of the unbroken run up to tonight)."
    if dates != flagged:
        late = min(m.first() for m in g.meters) >= min(since)
        text += (f" The nightly rule first flagged it on {flagged}, which is only when the check noticed. "
                 f"The date from the readings is the date something changed." if late else
                 f" The nightly rule first flagged it on {flagged}, before this run, so the fault may have come and gone before.")
    return [text]


def before(g, data, judged):
    """What the meters recorded before the fault began, and how long after install it began."""
    if g.kind in ("none", "unknown"):
        return []
    if g.at_least:
        return ["The fault is older than the readings in the file, so its start date is not known."]
    usual, was = 0.0, 0.0
    for m in g.meters:
        start = data.night - timedelta(days=judged[m.id].nights)
        earlier = [n for n in m.nights if n.night <= start]
        if not earlier or not m.usual:
            return []
        usual, was = usual + m.usual, was + sum(n.kwh for n in earlier) / sum(n.gap for n in earlier)
    out = [f"Before the nights counted, the same meter(s) recorded {was:.1f} kWh a night against a usual {usual:.1f}."]
    installs = [m.installed for m in g.meters if m.installed]
    if installs:
        days = (min(judged[m.id].since or m.first() for m in g.meters) - max(installs)).days
        if days > config.NEW_INSTALL_DAYS:
            out.append(f"The fault began {days} days after the latest install date in the group.")
    return out


def pattern(g, data, judged):
    ms, out = g.meters, []
    if "building-wide" in g.why:
        floors = len({m.floor for m in ms})
        out.append(f"The meters are spread over {floors} floors and {len({m.gateway for m in ms})} gateways, "
                   f"so no single floor or gateway explains them.")
    if "several gateways" in g.why:
        places = len({m.building for m in ms})
        out.append(f"The same rule started within a night of each other on {len({m.gateway for m in ms if m.gateway})} gateways "
                   + (f"in {places} buildings. Gateways in different buildings share only the software behind them."
                      if places > 1 else "in the same building."))
    if "same jump" in g.why:
        drops = [round(-m.nights[-1].kwh, 1) for m in ms if "R1" in m.rules and m.nights and m.nights[-1].kwh < 0]
        top = max(set(drops), key=drops.count)
        out.append(f"The running total fell by exactly {top:.1f} kWh on {drops.count(top)} of the {len(ms)} meters on the same night.")
    if "new installs" in g.why:
        dead = all(m.readings and m.readings[-1]["cooling_kwh"] == 0 for m in ms)
        out.append(f"All were installed in the last {config.NEW_INSTALL_DAYS} days"
                   + (" and none has counted any energy since." if dead else "."))
    if "catch-up" in g.why:
        out.append(f"Each meter missed {spread([m.nights[-1].gap - 1 for m in ms])} night(s) of readings just before tonight, "
                   f"so tonight's figure covers more than one night. The average per night is normal.")
    if "visit list" in g.why:
        out.append("These are separate meters with the same kind of flag. No shared cause was found; "
                   "they are listed together so one visit can cover them.")
    if g.kind == "delayed":
        out.append(f"No fresh reading for {spread([judged[m.id].nights for m in ms])} night(s): all six values are unchanged.")
    if g.kind in ("low", "high"):
        nights = [n for m in ms for n in m.nights[-3:]]
        water = sum(n.m3 for n in nights)
        if water > 0:
            out.append(f"Over the last 3 readings the meter(s) recorded {sum(n.kwh for n in nights) / water:.2f} kWh per m3 "
                       f"of water. Typical is {data.tariff['typical_kwh_per_m3']}.")
    jumped = [m for m in ms if "U1" in m.rules and m.nights]
    if jumped and g.kind == "high":
        tonight = sum(m.nights[-1].m3 for m in jumped)
        usual_m3 = sum(sum(x.m3 for x in m.nights[:-1]) / max(sum(x.gap for x in m.nights[:-1]), 1) for m in jumped)
        missed = "No nights were missed before tonight. " if all(m.nights[-1].gap == 1 for m in jumped) else ""
        out.append(f"{missed}Water passed tonight was {tonight:.1f} m3; a usual night is {usual_m3:.1f} m3.")
    return out


def money_line(g, judged):
    how = judged[g.meters[0].id].how
    if g.kind in ("none", "unknown"):
        return f"Money: {KINDS[g.kind]}. {how[0].upper() + how[1:]}."
    since = "at least " if g.at_least else ""
    return (f"Money: {KINDS[g.kind]}. About AED {g.per_night:.2f} a night, {since}AED {g.so_far:.2f} so far "
            f"(up to {g.nights} night(s)). Worked out as: {how}.")


def card(g, data, judged):
    return {
        "group": g.id,
        "building": sorted({m.building_name for m in g.meters}),
        "owners_allowed": owners(g),
        "usual_causes": {r: RULES.get(r, OTHER)[1] for r in g.rules},
        "start_not_known": g.at_least,
        "facts": {str(n): text for n, text in enumerate(facts(g, data, judged), 1)},
        "meters": [{"meter": m.id, "unit": m.unit, "type": m.unit_type, "floor": m.floor, "gateway": m.gateway,
                    "rules": m.rules, "rule_first_flagged": m.first().isoformat(),
                    "readings_changed": judged[m.id].since.isoformat() if judged[m.id].since else None,
                    "usual_kwh_a_night": m.usual,
                    "recent_kwh_a_night": judged[m.id].recent, "aed_a_night": judged[m.id].per_night,
                    "aed_so_far": judged[m.id].so_far} for m in g.meters],
    }
