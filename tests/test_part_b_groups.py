# Grouping and totals on the sample night: the clusters a good analyst would find, and nothing lost.
import pytest
from part_b_helpers import group_of, sample

from part_b import cards


@pytest.fixture(scope="module")
def night():
    return sample()


def ids(g):
    return [m.id for m in g.meters]


def test_one_gateway_is_one_group_and_the_other_stale_meter_stays_out(night):
    data, judged, found = night
    g = group_of(found, "MTR-E0302")
    assert len(g.meters) == 12 and {m.gateway for m in g.meters} == {"GW-E3"}
    assert "MTR-E0605" not in ids(g)
    assert ids(group_of(found, "MTR-E0605")) == ["MTR-E0605"]
    assert g.kind == "delayed" and judged["MTR-E0302"].nights == 4


def test_block_b_nine_are_one_group_the_dashboard_misses(night):
    data, judged, found = night
    g = group_of(found, "MTR-B0304")
    assert len(g.meters) == 9 and {m.floor for m in g.meters} == {3, 4}
    assert g.rules == ["E5", "F2", "T2"] and g.kind == "low"
    facts = " ".join(cards.card(g, data, judged)["facts"].values())
    assert "9 of 150 meters" in facts and "does not show this group" in facts


def test_identical_drop_is_one_group(night):
    _, _, found = night
    g = group_of(found, "MTR-A0404")
    assert ids(g) == ["MTR-A0404", "MTR-A1209"] and "same jump" in g.why
    assert ids(group_of(found, "MTR-A0702")) == ["MTR-A0702"]   # reset to zero: a different fault


def test_catch_ups_cost_nothing_and_real_jumps_do(night):
    _, judged, found = night
    g = group_of(found, "MTR-A0205")
    assert ids(g) == ["MTR-A0205", "MTR-B0505", "MTR-D0102"]
    assert g.kind == "none" and g.per_night == 0 and "catch-up" in g.why
    assert judged["MTR-A0110"].kind == "high" and len(group_of(found, "MTR-A0110").meters) == 1


def test_warm_supply_across_a_building_is_one_group(night):
    data, judged, found = night
    g = group_of(found, "MTR-D0108")
    assert len(g.meters) == 20 and "building-wide" in g.why and g.kind == "delivered"
    assert "plant operator" in cards.owners(g)
    assert len(group_of(found, "MTR-C1512").meters) == 1   # one meter in another building is not the plant


def test_new_meters_that_never_counted_are_one_job(night):
    _, _, found = night
    g = group_of(found, "MTR-CR01")
    assert ids(g) == ["MTR-C0405", "MTR-C1008", "MTR-C1310", "MTR-CR01"] and "new installs" in g.why


def test_ranked_by_money_with_no_money_items_last(night):
    _, _, found = night
    paid = [g for g in found if g.kind not in ("none", "unknown")]
    assert [g.per_night for g in paid] == sorted((g.per_night for g in paid), reverse=True)
    assert found[:len(paid)] == paid
    single = [g for g in paid if len(g.meters) == 1]
    assert ids(single[0]) == ["MTR-AR02"]     # the biggest single-meter item
    assert "MTR-CR01" in ids(found[0])        # the biggest item of all


def test_nothing_is_lost_and_totals_add_up(night):
    data, judged, found = night
    grouped = [m.id for g in found for m in g.meters]
    assert sorted(grouped) == sorted(data.meters) and len(grouped) == 93
    assert sum(len(m.flags) for g in found for m in g.meters) == len(data.flags) == 113
    assert round(sum(g.per_night for g in found), 2) == round(sum(x.per_night for x in judged.values()), 2)
    assert round(sum(g.so_far for g in found), 2) == round(sum(x.so_far for x in judged.values()), 2)
    for g in found:
        assert g.per_night == round(sum(judged[m.id].per_night for m in g.meters), 2)


def test_two_flats_on_one_riser_are_one_group(night):
    data, judged, found = night
    g = group_of(found, "MTR-A0505")
    assert ids(g) == ["MTR-A0505", "MTR-A0605"] and g.why == {"riser"}
    assert "plant operator" in cards.owners(g) and "building-wide" not in g.why


def test_card_says_when_a_fault_began_long_after_install_and_who_else_broke_the_rule(night):
    data, judged, found = night
    facts = " ".join(cards.card(group_of(found, "MTR-B0304"), data, judged)["facts"].values())
    assert "The fault began 66 days after the latest install date in the group." in facts   # 16 Sep to 21 Nov
    assert "recorded 303.6 kWh a night against a usual 307.4" in facts   # each meter's average before its first short night
    alone = " ".join(cards.card(group_of(found, "MTR-A0204"), data, judged)["facts"].values())
    assert "Other meters in Block A that broke rule E3 tonight and are not in this group: 2." in alone


def test_urgency_follows_the_money(night):
    from part_b.explain import urgency
    _, _, found = night
    assert urgency(group_of(found, "MTR-AR02")) == "today"            # AED 170 a night, on-going
    assert urgency(group_of(found, "MTR-A0110")) == "this week"       # one night only
    assert urgency(group_of(found, "MTR-A0802")) == "this week"       # AED 5 a night
    assert urgency(group_of(found, "MTR-A0406")) == "when convenient"  # no bill effect
