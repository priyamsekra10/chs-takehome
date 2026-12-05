# The money rules, each checked against numbers worked out by hand (tariff AED 0.50, 2.326 kWh per m3).
from datetime import timedelta

from part_b_helpers import NIGHT, TARIFF, meter

from part_b import money

NORMAL = [(30, 13)] * 4


def judge(m):
    return money.judge(m, TARIFF, NIGHT)


def test_bill_too_low_uses_water_passed():
    # 3 short nights: 13 m3 x 2.326 = 30.238 expected, 3 recorded, so 27.238 kWh lost a night
    got = judge(meter(["E3"], 30, NORMAL + [(3, 13)] * 3))
    assert (got.kind, got.nights, got.at_least) == ("low", 3, False)
    assert got.per_night == 13.62      # 27.238 x 0.5
    assert got.so_far == 40.86         # 3 nights
    assert got.recent == 3.0


def test_short_since_the_first_reading_is_marked_at_least():
    got = judge(meter(["E3"], 30, [(3, 13)] * 5))
    assert got.at_least and got.nights == 5


def test_never_counted_goes_back_to_the_install_date():
    # 0 kWh from the start; 10 m3 a night = 23.26 kWh = AED 11.63 a night; installed 10 nights ago
    m = meter(["E1"], 25, [(0, 10)] * 4, installed=NIGHT - timedelta(days=10), start=(0.0, 60.0))
    got = judge(m)
    assert (got.kind, got.per_night, got.nights, got.so_far) == ("low", 11.63, 10, 116.3)


def test_bill_too_high_is_recorded_minus_usual():
    # 2 nights at 100 against a usual 20: 80 extra a night = AED 40
    got = judge(meter(["E4"], 20, NORMAL[:2] + [(100, 9)] * 2))
    assert (got.kind, got.per_night, got.so_far, got.nights) == ("high", 40.0, 80.0, 2)


def test_stale_readings_are_delayed_not_lost():
    # 4 nights with nothing new, usual 40: AED 20 a night, 80 so far
    got = judge(meter(["U2"], 40, NORMAL + [(0, 0)] * 4))
    assert (got.kind, got.per_night, got.so_far, got.nights) == ("delayed", 20.0, 80.0, 4)
    assert "recovers" in got.how


def test_running_total_went_down_holds_one_usual_night():
    got = judge(meter(["R1"], 32.1, NORMAL + [(-450, 14)]))
    assert (got.kind, got.per_night, got.so_far) == ("hold", 16.05, 16.05)


def test_warm_supply_is_lower_sales_over_the_flagged_nights():
    # usual 40, flagged 2 nights at 25 and 27: (15 + 13) / 2 = 14 kWh a night = AED 7
    got = judge(meter(["T3"], 40, NORMAL + [(25, 17), (27, 17)], flag_nights=2))
    assert (got.kind, got.per_night, got.so_far) == ("delivered", 7.0, 14.0)


def test_jump_after_missed_nights_is_a_catch_up():
    # 3 nights missed, then 80 kWh covering 4 nights = 20 a night against a usual 18
    got = judge(meter(["U1"], 18, NORMAL + [(80, 34, 4)]))
    assert (got.kind, got.per_night, got.nights) == ("none", 0.0, 4)
    assert "catch-up" in got.how


def test_jump_with_no_missed_nights_is_a_credit_risk():
    # 165.3 kWh in one night against a usual 33.7: 131.6 extra = AED 65.80
    got = judge(meter(["U1"], 33.7, NORMAL + [(165.3, 65)]))
    assert (got.kind, got.per_night, got.so_far) == ("high", 65.8, 65.8)


def test_stuck_valve_alone_does_not_change_the_bill():
    assert judge(meter(["F2"], 28, NORMAL + [(1, 4)] * 3)).kind == "none"


def test_bad_sensor_with_normal_use_is_unknown():
    got = judge(meter(["T1"], 30, NORMAL + [(31, 13)] * 3))
    assert (got.kind, got.per_night, got.recent) == ("unknown", 0.0, 31.0)


def test_swapped_sensors_count_as_too_low_only_when_use_fell():
    assert judge(meter(["T2", "F2"], 30, NORMAL + [(12, 13)] * 2)).kind == "low"
    assert judge(meter(["T2"], 30, NORMAL + [(29, 13)] * 2)).kind == "unknown"


def test_no_readings_or_no_usual_use_is_unknown():
    m = meter(["E3"], None, NORMAL)
    assert judge(m).kind == "unknown"
