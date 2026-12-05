# The money rules, all in code. For one meter: is the bill too low, too high, delayed, not to be trusted,
# lower because less cooling was delivered, unaffected, or unknown; and the AED per night and so far.
from dataclasses import dataclass
from datetime import date

from . import config

KINDS = {
    "low": "bill too low (lost revenue)",
    "high": "bill too high (credit risk)",
    "delayed": "billing delayed",
    "hold": "bill cannot be trusted",
    "delivered": "less cooling delivered",
    "none": "no effect on the bill",
    "unknown": "cannot tell from this data",
}


@dataclass
class Money:
    kind: str
    per_night: float = 0.0   # AED
    so_far: float = 0.0      # AED
    nights: int = 0
    at_least: bool = False   # the fault started before the readings we have
    how: str = ""
    recent: float | None = None  # kWh a night over the nights counted
    since: date | None = None    # first night of the fault in the readings; None when the readings cannot show it


def tail(nights, test):
    run = []
    for n in reversed(nights):
        if not test(n):
            break
        run.append(n)
    return run[::-1]


def expected(m, n, tariff, by_water):
    if by_water and n.m3 > 0:
        return n.m3 * tariff["typical_kwh_per_m3"]
    return m.usual * n.gap


def priced(kind, kwh, run, m, tariff, how, count=None):
    rate = tariff["cooling_tariff_per_kwh"]
    span = sum(n.gap for n in run)
    per_night = kwh / span * rate
    so_far = per_night * count if count else kwh * rate
    older = len(run) == len(m.nights) and not count   # the fault runs back to the first reading we have
    return Money(kind, round(per_night, 2), round(so_far, 2), count or span, older,
                 how, round(sum(n.kwh for n in run) / span, 1), None if older or count else run[0].night)


def low(m, tariff, night):
    run = tail(m.nights, lambda n: n.kwh < config.SHORT * expected(m, n, tariff, True))
    if not run:
        return None
    lost = sum(expected(m, n, tariff, True) - max(n.kwh, 0) for n in run)   # a fall in the total is not extra loss
    how = "expected use (water passed x typical kWh per m3) minus recorded use, x tariff"
    since = (night - m.installed).days if m.installed else 0
    if m.readings[-1]["cooling_kwh"] == 0 and since > 0:
        # never counted: the same shortfall for every night since install
        return priced("low", lost, run, m, tariff, how + "; so far = that nightly figure x nights since install", since)
    return priced("low", lost, run, m, tariff, how)


def high(m, tariff):
    run = tail(m.nights, lambda n: n.kwh > config.HIGH * m.usual * n.gap)
    if not run:
        return None
    extra = sum(n.kwh - m.usual * n.gap for n in run)
    return priced("high", extra, run, m, tariff, "recorded use minus usual use, x tariff")


def delayed(m, tariff):
    run = tail(m.nights, lambda n: n.stale)
    if not run:
        return None
    kwh = m.usual * sum(n.gap for n in run)
    return priced("delayed", kwh, run, m, tariff, "usual night x tariff for each night with no fresh reading; "
                  "recovers when reading resumes, if the meter itself kept counting")


def hold(m, tariff):
    count = max(f.nights for f in m.flags if f.rule in ("R1", "R2", "R3"))
    rate = tariff["cooling_tariff_per_kwh"]
    return Money("hold", round(m.usual * rate, 2), round(m.usual * rate * count, 2), count, False,
                 "one usual night's bill is held for each night until the running total is fixed")


def delivered(m, tariff):
    count = max(f.nights for f in m.flags if f.rule == "T3")
    run = m.nights[-count:]
    less = sum(max(m.usual * n.gap - n.kwh, 0) for n in run)
    found = priced("delivered", less, run, m, tariff, "usual use minus recorded use, x tariff; the meter is right, "
                   "the unit got less cooling, so this is lower sales and a complaint risk, not a billing error")
    found.since = None   # these nights come from the flag, not from a change seen in the readings
    return found


def jump(m, tariff):
    n = m.nights[-1]
    if n.gap > 1 and n.kwh / n.gap < config.CATCH_UP * m.usual:
        return Money("none", nights=n.gap, recent=round(n.kwh / n.gap, 1),
                     how=f"catch-up: {n.gap - 1} nights were not read, so tonight's figure covers {n.gap} nights; "
                         f"the average per night is normal")
    extra = n.kwh - m.usual * n.gap
    return priced("high", extra, [n], m, tariff, "tonight's use minus the usual night, x tariff; no missed nights, "
                  "so this is real heavy use or a meter error")


def judge(m, tariff, night):
    rules = set(m.rules)
    if not m.nights or not m.usual:
        return Money("unknown", how="no earlier readings or no usual use on file for this meter")
    found = None
    if rules & {"R1", "R2", "R3"}:
        found = hold(m, tariff)
    elif "U2" in rules:
        found = delayed(m, tariff)
    elif rules & {"E1", "E2", "E3", "T2"}:
        found = low(m, tariff, night)
    elif "E4" in rules:
        found = high(m, tariff)
    elif "U1" in rules:
        found = jump(m, tariff)
    elif "T3" in rules:
        found = delivered(m, tariff)
    elif rules <= {"F2"}:
        found = Money("none", how="water flows but no cooling is taken, so little is billed and that is correct; "
                                  "it wastes pump energy at the plant")
    if found:
        return found
    last = [n for n in m.nights[-3:]]
    recent = round(sum(n.kwh for n in last) / sum(n.gap for n in last), 1)
    return Money("unknown", recent=recent, how="the reading is flagged, but energy is still being counted at about the "
                 "usual rate, so the data cannot show whether the bill is wrong")
