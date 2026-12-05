# Hard cases for Part B that need no AI: awkward files, traps in the grouping, facts that must stay true,
# and AI answers the checker must not let through. The made-up night comes from part_b/scenarios.py.
import json
from datetime import timedelta

import pytest
from part_b_helpers import FakeAI, good

from part_b import check, config, review, scenarios, triage
from part_b.explain import Orders
from part_b.scenarios import NIGHT, spec

TOWER = [("TW-1", "Tower 1", 12, 80), ("TW-2", "Tower 2", 12, 80)]


def run(tmp_path, specs, buildings=TOWER, ai=None, change=None):
    paths = scenarios.files(tmp_path / "night", specs, buildings)
    if change:
        change(paths)
    out, used, wording = triage.run(paths, tmp_path / "run", ai or FakeAI())
    orders = json.loads((out / "work_orders.json").read_text())
    log = json.loads((out / "run_log.json").read_text())
    return {m: o for o in orders for m in o["where"]["meters"]}, orders, log, (out / "summary.md").read_text()


def facts_of(log, meter):
    return next(" ".join(c["facts"].values()) for c in log["cards"].values()
                if any(m["meter"] == meter for m in c["meters"]))


def rewrite(path, edit):
    path.write_text(edit(path.read_text()))


# ---- the made-up hard night, grouping only ----

def test_hard_night_groups(tmp_path):
    by, orders, log, summary = run(tmp_path, *scenarios.hard())
    shape = {k: {x: v[x] for x in ("meters", "order") if x in v} for k, v in scenarios.EXPECT["hard"].items()}
    wording = {o["group"]: (None, "ai", []) for o in orders}
    assert scenarios.grade(orders, wording, shape) == []
    outage = by["T1-0201"]
    assert outage["where"]["building"] == ["Tower 1", "Tower 2", "Tower 3"] and outage["owner"] == "developer"
    assert "3 gateways in 3 buildings" in facts_of(log, "T1-0201")
    assert by["T5-0101"]["money"]["kind"] == "less cooling delivered" and "plant operator" in log["cards"][by["T5-0101"]["group"]]["owners_allowed"]
    assert by["T8-0305"]["where"]["meters"] == ["T8-0305", "T9-0711"]
    assert by["T13-0204"]["money"]["aed_per_night"] == 60.0     # (150 - 30) kWh x AED 0.50
    assert by["T6-0602"]["money"]["aed_per_night"] == 13.5      # 30 expected by water - 3 recorded, x AED 0.50


def test_same_install_date_alone_does_not_link(tmp_path):
    """A whole building is often installed in one week. That is not a reason to join two far-apart meters."""
    by, *_ = run(tmp_path, [spec("T1-0204", "TW-1", 2, [("E3", 2)], [3.0] * 2, gateway="HUB-A"),
                            spec("T1-0908", "TW-1", 9, [("E3", 2)], [3.0] * 2, gateway="HUB-C")])
    assert by["T1-0204"]["where"]["meters"] == ["T1-0204"]


# ---- awkward files ----

def test_no_flags_tonight(tmp_path):
    by, orders, log, summary = run(tmp_path, [])
    assert orders == [] and "No flags" in summary


def test_missing_column_is_named(tmp_path):
    with pytest.raises(SystemExit) as e:
        run(tmp_path, [spec("T1-0204", "TW-1", 2, [("E3", 2)], [3.0] * 2)],
            change=lambda p: rewrite(p["flags"], lambda t: t.replace("meter_id", "meter")))
    assert "meter_id" in str(e.value) and "reading_flag.csv" in str(e.value)


def test_missing_file_is_named(tmp_path):
    with pytest.raises(SystemExit) as e:
        run(tmp_path, [spec("T1-0204", "TW-1", 2, [("E3", 2)], [3.0] * 2)], change=lambda p: p["readings"].unlink())
    assert "readings_last14.csv" in str(e.value)


def test_excel_style_file_reads_the_same(tmp_path):
    """A byte-order mark, spaces round the values and a lower-case rule code must not change the result."""
    specs = [spec(f"T1-030{u}", "TW-1", 3, [("U2", 3)], ["same"] * 3, 30.0, "HUB-A") for u in (1, 2, 3)]
    clean, *_ = run(tmp_path / "a", specs)

    def messy(paths):
        rewrite(paths["flags"], lambda t: "﻿" + t.replace(",U2,", ", u2 ,").replace("T1-0301,", " T1-0301 ,"))
        rewrite(paths["readings"], lambda t: "﻿" + t)
    by, *_ = run(tmp_path / "b", specs, change=messy)
    assert by["T1-0301"]["money"] == clean["T1-0301"]["money"] and by["T1-0301"]["where"] == clean["T1-0301"]["where"]


def test_repeated_rows_change_nothing(tmp_path):
    specs = [spec("T1-0204", "TW-1", 2, [("U1", 1)], [150.0], water=[150.0 / 2.326])]
    clean, _, clean_log, _ = run(tmp_path / "a", specs)

    def twice(paths):
        for name in ("flags", "readings"):
            rewrite(paths[name], lambda t: t + "\n".join(t.strip().split("\n")[1:]) + "\n")
    by, _, log, summary = run(tmp_path / "b", specs, change=twice)
    assert by["T1-0204"]["money"] == clean["T1-0204"]["money"] and "1 flags on 1 meters" in summary
    assert facts_of(log, "T1-0204") == facts_of(clean_log, "T1-0204")


def test_blank_cells_do_not_stop_the_run(tmp_path):
    def blank(paths):
        rewrite(paths["flags"], lambda t: t.replace(",2,T1-0204,E3,High,made up,2,", ",,T1-0204,E3,High,made up,,"))
    by, orders, log, summary = run(tmp_path, [spec("T1-0204", "TW-1", 2, [("E3", 2)], [3.0] * 2),
                                              spec("T1-0507", "TW-1", 5, [("E3", 4)], [3.0] * 4)], change=blank)
    assert len(orders) == 2 and by["T1-0507"]["money"]["aed_per_night"] == 13.5


def test_no_meter_file_still_finds_a_building_wide_problem(tmp_path):
    specs = [spec(f"T1-0{f}0{u}", "TW-1", f, [("T3", 2)], [18.0] * 2, temps=(17.8, 19.0), listed=False)
             for f in range(1, 8) for u in (1, 2)]
    by, orders, log, _ = run(tmp_path, specs)
    assert len(by["T1-0101"]["where"]["meters"]) == 14
    assert "plant operator" in log["cards"][by["T1-0101"]["group"]]["owners_allowed"]


def test_old_last_reading_is_not_called_tonight(tmp_path):
    """A meter that last reported four nights ago: the card must give that date, not call it tonight."""
    def cut(paths):
        days = [(NIGHT - timedelta(days=d)).isoformat() for d in range(4)]
        rewrite(paths["readings"], lambda t: "\n".join(x for x in t.split("\n") if not any(d in x for d in days)) + "\n")
    by, orders, log, _ = run(tmp_path, [spec("T1-0204", "TW-1", 2, [("T1", 1)], [30.0], temps=(7.0, 120.0))], change=cut)
    text = facts_of(log, "T1-0204")
    assert f"Tonight ({NIGHT.isoformat()})" not in text and (NIGHT - timedelta(days=4)).isoformat() in text


def test_odd_counts_and_dates_never_give_negative_money(tmp_path):
    def zero(paths):
        rewrite(paths["flags"], lambda t: t.replace(",made up,2,", ",made up,0,"))
    late = (NIGHT + timedelta(days=9)).isoformat()   # an install date after tonight: a typing mistake in the meter file
    by, orders, *_ = run(tmp_path, [spec("T1-0204", "TW-1", 2, [("T3", 2)], [18.0] * 2, temps=(17.8, 19.0)),
                                    spec("T1-0808", "TW-1", 8, [("E1", 2)], [("set", 0.0), 0.0], installed=late)], change=zero)
    assert all(o["money"]["aed_per_night"] >= 0 and o["money"]["aed_so_far"] >= 0 for o in orders)


# ---- facts on the card must stay true ----

def test_same_jump_fact_counts_only_the_meters_that_jumped(tmp_path):
    by, orders, log, _ = run(tmp_path, [spec("T1-0201", "TW-1", 2, [("R1", 1)], [-300.0], gateway="HUB-A"),
                                        spec("T1-0909", "TW-1", 9, [("R1", 1)], [-300.0], gateway="HUB-C"),
                                        spec("T1-0202", "TW-1", 2, [("R1", 1)], [-120.0], gateway="HUB-A")])
    assert len(by["T1-0201"]["where"]["meters"]) == 3
    text = facts_of(log, "T1-0201")
    assert "exactly 300.0 kWh on 2 of the 3 meters" in text


def test_catch_up_fact_with_different_gaps(tmp_path):
    by, orders, log, _ = run(tmp_path, [spec("T1-0201", "TW-1", 2, [("U1", 1)], [None] * 3 + [30.0]),
                                        spec("T1-0909", "TW-1", 9, [("U1", 1)], [None] * 5 + [30.0])])
    assert orders == [] and "3 to 5 night(s)" in facts_of(log, "T1-0201")


def test_new_meters_that_do_count_are_not_called_dead(tmp_path):
    new = (NIGHT - timedelta(days=10)).isoformat()
    by, orders, log, _ = run(tmp_path, [spec("T1-0201", "TW-1", 2, [("F2", 2)], [30.0] * 2, installed=new, temps=(7.0, 7.0)),
                                        spec("T1-0909", "TW-1", 9, [("F2", 2)], [30.0] * 2, installed=new, temps=(7.0, 7.0))])
    assert "none has counted any energy" not in facts_of(log, "T1-0201")


# ---- AI answers the checker must not let through ----

def card_for(tmp_path, ai):
    specs = [spec(f"T1-030{u}", "TW-1", 3, [("U2", 3)], ["same"] * 3, 30.0, "HUB-A") for u in (1, 2, 3)]
    specs.append(spec("T2-0204", "TW-2", 2, [("E3", 2)], [3.0] * 2, gateway="HUB-K"))
    return run(tmp_path, specs, ai=ai)


@pytest.mark.parametrize("bad", [
    "The readings stopped on 2027-03-03.",                # a date put together from numbers that are on the card
    "The same fault is in Tower 2.",                      # a building that is in tonight's file but not on this card
    "It began on meter t1-0399.",                         # an invented meter, typed in lower case
    "Gateway hub-z9 went down.",                          # an invented gateway, typed in lower case
    "Nineteen meters stopped sending readings.",          # a wrong count written as a word (the card says 3)
])
def test_checker_rejects(tmp_path, bad):
    def answer(card):
        return good(card) | ({"cause": bad} if card["building"] == ["Tower 1"] else {})
    by, orders, log, _ = card_for(tmp_path, FakeAI(answer))
    assert by["T1-0301"]["wording_by"] == "template" and by["T2-0204"]["wording_by"] == "ai"


def test_checker_still_accepts_plain_true_text(tmp_path):
    def answer(card):
        own = card["building"] == ["Tower 1"]
        return good(card) | ({"cause": "All 3 meters on HUB-A sent the same values from 2027-03-08. A catch-up or a "
                                       "re-send is likely. Apartment 301 was first.",
                                       "check": "Check the building-wide data feed for the three meters."} if own else {})
    by, *_ = card_for(tmp_path, FakeAI(answer))
    assert by["T1-0301"]["wording_by"] == "ai"


def test_answers_for_the_wrong_group_are_ignored(tmp_path):
    def answer(card):
        return good(card) | {"group": "G99"}
    by, orders, *_ = card_for(tmp_path, FakeAI(answer))
    assert {o["wording_by"] for o in orders} == {"template"}


def test_cut_off_answer_is_tried_again_in_halves(tmp_path):
    """A long answer can hit the token cap and come back as broken JSON. That must not stop the run."""
    class Cut(FakeAI):
        def form(self, kind, model, system, content, form):
            cards = json.loads(content[0]["text"].split("\n", 1)[1])
            if len(cards) > 1:
                self.calls.append({"kind": kind, "usage": None})
                Orders.model_validate_json('{"orders":[{"group":"G01","title":"cut')
            return super().form(kind, model, system, content, form)
    ai = Cut()
    by, orders, *_ = card_for(tmp_path, ai)
    assert {o["wording_by"] for o in orders} == {"ai"} and len(ai.calls) == 3   # one cut call, then one per half


# ---- cost and review ----

def test_big_night_keeps_the_ai_bill_small(tmp_path, monkeypatch):
    """300 separate faults must not mean 50 AI calls: the AI words the biggest, the template the rest."""
    monkeypatch.setattr(config, "MAX_AI_CARDS", 12)
    towers = [(f"TW-{n}", f"Tower {n}", 12, 80) for n in range(1, 151)]   # one fault in each of 150 buildings
    specs = [spec(f"T{n}-0204", f"TW-{n}", 2, [("E3", 2 + n % 5)], [3.0] * (2 + n % 5), 20.0 + n / 10, f"HUB-{n}")
             for n in range(1, 151)]
    ai = FakeAI()
    by, orders, log, summary = run(tmp_path, specs, towers, ai=ai)
    assert len(orders) == 150 and len(ai.calls) == 2
    worded = [o for o in orders if o["wording_by"] == "ai"]
    assert len(worded) == 12 and worded == orders[:12]          # the twelve with the most money
    assert "only the 12 biggest" in summary


def test_reject_needs_a_reason(tmp_path):
    card_for(tmp_path, FakeAI())
    with pytest.raises(SystemExit):
        review.main(["--run", str(tmp_path / "run"), "reject", "WO-01", "  "])
    assert json.loads((tmp_path / "run" / "work_orders.json").read_text())[0]["status"] == "draft"


# ---- found in review by the Part A session ----

def sample_card(meter):
    from part_b import cards
    from part_b_helpers import group_of, sample
    data, judged, found = sample()
    return cards.card(group_of(found, meter), data, judged)


@pytest.mark.parametrize("meter, starts, flagged", [
    ("MTR-B0701", "the fault starts on 2026-11-17", "first flagged it on 2026-11-23"),       # kWh jumps from 23.0 to 178.6 on 17 Nov
    ("MTR-E0302", "stopped changing on 2026-11-23. The last fresh reading is from 2026-11-22", "first flagged it on 2026-11-24"),
    ("MTR-E0605", "stopped changing on 2026-11-21. The last fresh reading is from 2026-11-20", "first flagged it on 2026-11-22"),
])
def test_card_gives_the_date_the_readings_changed_not_only_the_flag_date(meter, starts, flagged):
    card = sample_card(meter)
    text = " ".join(card["facts"].values())
    assert starts in text and flagged in text
    assert next(m for m in card["meters"] if m["meter"] == meter)["readings_changed"] == starts[-10:] or "last fresh" in starts


def test_a_fault_older_than_the_file_gets_no_start_date():
    card = sample_card("MTR-AR02")
    assert card["start_not_known"] and card["meters"][0]["readings_changed"] is None
    assert "the fault starts on" not in " ".join(card["facts"].values())


@pytest.mark.parametrize("cause, kept", [
    ("Something changed on 2026-11-23. Ask what work was done.", False),                    # the flag date as the change date
    ("Something changed on 2026-11-17. Ask what work was done.", True),
    ("The readings changed on 2026-11-17. The rule first flagged it on 2026-11-23.", True),
])
def test_checker_knows_a_flag_date_from_a_change_date(cause, kept):
    card = sample_card("MTR-B0701")
    reasons = check.problems(good(card) | {"cause": cause}, card)
    assert (reasons == []) == kept, reasons
    older = sample_card("MTR-AR02")                                                          # start not known: 19 Nov is only the flag
    assert check.problems(good(older) | {"cause": "The fault began on 2026-11-19."}, older)


def test_the_printed_review_command_works_in_both_word_orders(tmp_path, capsys):
    import shlex
    card_for(tmp_path, FakeAI())
    printed = shlex.split(triage.review_command(tmp_path / "run"))
    assert printed[:3] == ["python", "-m", "part_b.review"]
    review.main(printed[3:])
    review.main(["list", "--run", str(tmp_path / "run")])
    review.main(["approve", "WO-01", "--by", "Asha", "--run", str(tmp_path / "run")])
    out = capsys.readouterr().out
    assert out.count("still to review") == 2 and "WO-01 is now approved" in out
    assert json.loads((tmp_path / "run" / "work_orders.json").read_text())[0]["history"][0]["by"] == "Asha"


@pytest.mark.parametrize("why, by", [
    ("The bills are too low, so money is lost.} More text.", "template"),                    # a stray brace inside the text
    ("The bills are {too} low.", "template"),
    ("**The bills are too low.**", "template"),                                              # markdown
    ("The bills are too low.(AED 13.50 a night).", "ai"),                                    # only a missing space: repaired
])
def test_stray_characters_are_rejected_and_a_missing_space_is_repaired(tmp_path, why, by):
    def answer(card):
        return good(card) | ({"why": why} if card["building"] == ["Tower 2"] else {})
    orders = card_for(tmp_path, FakeAI(answer))[0]
    assert orders["T2-0204"]["wording_by"] == by
    if by == "ai":
        assert orders["T2-0204"]["why_it_matters"] == "The bills are too low. (AED 13.50 a night)."


@pytest.mark.parametrize("tail", ["}", "}]}</br>", " }\n"])
def test_form_closers_left_after_the_last_sentence_are_cut_off(tail):
    assert check.tidy("AED 756.00 so far. The money comes back." + tail) == "AED 756.00 so far. The money comes back."


def test_a_group_with_nothing_to_do_gets_a_plain_title(tmp_path):
    summary = run(tmp_path, [spec("T1-0201", "TW-1", 2, [("U1", 1)], [None] * 3 + [30.0]),
                             spec("T1-0909", "TW-1", 9, [("U1", 1)], [None] * 3 + [30.0])])[3]
    assert "### G01: 2 meters caught up after missed nights (Tower 1, floor 2 to 9)" in summary
