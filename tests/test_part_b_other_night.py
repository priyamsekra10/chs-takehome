# Another night, another site: made-up files with the same columns, different IDs and dates,
# and no dashboard file. Nothing in the tool may depend on the sample's meters, dates or buildings.
import csv
import json
from datetime import date, timedelta

from part_b_helpers import FakeAI

from part_b import triage

NIGHT = date(2027, 3, 10)
VALUES = ["cooling_kwh", "volume_m3", "flow_m3h", "power_kw", "supply_c", "return_c"]
#        meter      unit    floor gateway  usual  rule  flagged  kwh per night for the last 5 nights (None = not read)
METERS = [("Q-701", "7-01", 7, "HUB-7", 30.0, "U2", 3, [30, 30, 0, 0, 0]),
          ("Q-702", "7-02", 7, "HUB-7", 40.0, "U2", 3, [40, 40, 0, 0, 0]),
          ("Q-703", "7-03", 7, "HUB-7", 20.0, "U2", 3, [20, 20, 0, 0, 0]),
          ("Q-204", "2-04", 2, "HUB-2", 30.0, "E3", 2, [30, 30, 30, 3, 3]),
          ("Q-905", "9-05", 9, "HUB-9", 18.0, "U1", 1, [18, None, None, None, 80]),
          ("Q-000", "0-00", 0, "", None, "T1", 1, None)]   # flagged, but not in the meter or readings files


def write(path, header, rows):
    with open(path, "w", newline="") as f:
        csv.writer(f).writerows([header, *rows])


def files(folder):
    flags, meters, readings = [], [], []
    for n, (meter, unit, floor, gateway, usual, rule, flagged, use) in enumerate(METERS):
        first = NIGHT - timedelta(days=flagged - 1)
        flags.append([f"N{n}", NIGHT, "TWR-9", "Tower 9", unit, floor, meter, rule, "High", "made up", flagged, first,
                      7.0, 9.0, 0.5, 1.2, 5000.0, 2000.0])
        if use is None:
            continue
        meters.append([meter, "TWR-9", unit, floor, "apartment", gateway, "2026-01-15", usual])
        kwh, m3, last = 5000.0, 2000.0, None
        for back, used in zip(range(5, -1, -1), [0, *use]):
            if used is None:
                continue
            water = used / 2.326 if rule != "E3" else 13.0
            if used or last is None:
                kwh, m3 = round(kwh + used, 2), round(m3 + water, 2)
                last = [kwh, m3, round(0.4 + back / 100, 3), 1.2, 7.0, 9.0]
            readings.append([meter, NIGHT - timedelta(days=back), *last])
    paths = {name: folder / f"{name}.csv" for name in ("flags", "readings", "meters", "buildings", "callouts")}
    write(paths["flags"], ["flag_id", "night", "building_id", "building_name", "unit", "floor", "meter_id", "rule", "severity",
                           "message", "nights_in_a_row", "first_flagged_night", "supply_c", "return_c", "flow_m3h",
                           "power_kw", "cooling_kwh", "volume_m3"], flags)
    write(paths["readings"], ["meter_id", "night", *VALUES], readings)
    write(paths["meters"], ["meter_id", "building_id", "unit", "floor", "unit_type", "gateway_id", "installed",
                            "typical_kwh_per_night"], meters)
    write(paths["buildings"], ["building_id", "building_name", "floors", "meters_checked"], [["TWR-9", "Tower 9", 12, 100]])
    paths["tariff"] = folder / "tariff.json"   # a different tariff: AED 1.00 per kWh
    paths["tariff"].write_text(json.dumps({"cooling_tariff_per_kwh": 1.0, "typical_kwh_per_m3": 2.326}))
    return paths                               # callouts.csv is not written: the tool must cope


def test_runs_end_to_end_on_another_night(tmp_path):
    out, used, wording = triage.run(files(tmp_path), tmp_path / "run", FakeAI())
    orders = json.loads((out / "work_orders.json").read_text())
    by = {tuple(o["where"]["meters"]): o for o in orders}
    hub = by[("Q-701", "Q-702", "Q-703")]
    assert hub["money"] == {"kind": "billing delayed", "aed_per_night": 90.0, "aed_so_far": 270.0, "nights": 3,
                            "older_than_the_readings": False}      # (30 + 40 + 20) x AED 1.00 x 3 stale nights
    assert hub["owner"] == "developer" and hub["where"]["gateways"] == ["HUB-7"]
    low = by[("Q-204",)]
    assert low["money"]["aed_per_night"] == 27.24                   # 13 m3 x 2.326 - 3 = 27.238 kWh x AED 1.00
    assert by[("Q-000",)]["money"]["kind"] == "cannot tell from this data"
    assert ("Q-905",) not in by                                     # catch-up after 3 missed nights: no order
    summary = (out / "summary.md").read_text()
    assert "night of 2027-03-10" in summary and "6 flags on 6 meters in 1 buildings" in summary
    assert "No lines tonight." in summary and "MTR-" not in summary and "Block " not in summary
    assert orders[0] is not None and [o["id"] for o in orders] == [f"WO-{n:02d}" for n in range(1, len(orders) + 1)]
