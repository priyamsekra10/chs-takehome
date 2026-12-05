# The guard on the AI's wording, the fallback when the AI is down, and the human review step.
import json

import pytest
from part_b_helpers import FakeAI, good, group_of, sample

from part_b import cards, check, review, triage
from part_b.config import DATA
from part_b.facts import FILES

PATHS = {name: DATA / file for name, file in FILES.items()}


@pytest.fixture(scope="module")
def card():
    data, judged, found = sample()
    return cards.card(group_of(found, "MTR-B0304"), data, judged)


def test_wording_that_sticks_to_the_card_passes(card):
    answer = good(card) | {"cause": "All 9 meters were installed between 2026-09-14 and 2026-09-16 and broke rule T2.",
                           "why": "About AED 78.59 a night is not billed. Gateway GW-B3 carries 4 of them."}
    assert check.problems(answer, card) == []


def test_a_meter_that_is_not_on_the_card_is_rejected(card):
    answer = good(card) | {"check": "Also look at MTR-B0999 next door."}
    assert check.problems(answer, card) == ["ID not on the card: MTR-B0999"]


def test_a_number_that_is_not_on_the_card_is_rejected(card):
    answer = good(card) | {"why": "We lose about AED 2,500 a month."}
    assert check.problems(answer, card) == ["number not on the card: 2500"]


def test_a_rule_or_gateway_from_another_group_is_rejected(card):
    assert check.problems(good(card) | {"cause": "Gateway GW-E3 is resending old values (U2)."}, card) == \
        ["ID not on the card: GW-E3", "ID not on the card: U2"]


def test_an_owner_the_rule_table_does_not_allow_is_rejected(card):
    assert "plant operator" not in card["owners_allowed"]
    assert check.problems(good(card) | {"owner": "plant operator"}, card) == ["owner not allowed for these rules: plant operator"]


def test_a_cause_must_point_at_facts_on_the_card(card):
    assert check.problems(good(card) | {"based_on": []}, card) == ["no facts given for the cause"]
    assert check.problems(good(card) | {"based_on": [99]}, card) == ["cites a fact that is not on the card: 99"]
    assert check.problems(good(card) | {"based_on": [], "confidence": "cannot tell"}, card) == []


def run(tmp_path, ai):
    out, used, wording = triage.run(PATHS, tmp_path / "run", ai)
    return out, wording, json.loads((out / "work_orders.json").read_text())


def test_one_bad_answer_falls_back_to_the_template_for_that_group_only(tmp_path):
    def answer(card):
        bad = any(m["meter"] == "MTR-AR02" for m in card["meters"])
        return good(card) | ({"why": "Also check MTR-ZZ99, about AED 999 a night."} if bad else {})
    out, wording, orders = run(tmp_path, FakeAI(answer))
    by = {o["where"]["meters"][0]: o for o in orders}
    assert by["MTR-AR02"]["wording_by"] == "template" and "MTR-ZZ99" not in json.dumps(orders)
    assert sum(o["wording_by"] == "ai" for o in orders) == len(orders) - 1
    summary = (out / "summary.md").read_text()
    assert "A plain template wrote 1." in summary and "ID not on the card: MTR-ZZ99" in summary


def test_ai_down_still_finishes_with_templates_and_says_so(tmp_path):
    out, wording, orders = run(tmp_path, FakeAI(down=True))
    assert orders and all(o["wording_by"] == "template" and o["status"] == "draft" for o in orders)
    assert "triage: network error" in (out / "summary.md").read_text()
    assert json.loads((out / "run_log.json").read_text())["orders"] == len(orders)


def test_every_order_is_a_draft_with_owner_evidence_and_money(tmp_path):
    out, wording, orders = run(tmp_path, FakeAI())
    assert len(orders) == 39 and not (out / "approved_orders.json").exists()
    for o in orders:
        assert o["status"] == "draft" and o["history"] == []
        assert o["owner"] in ("site team", "developer", "plant operator")
        assert o["where"]["meters"] and o["evidence"] and o["money"]["kind"]
    assert not any("MTR-A0205" in o["where"]["meters"] for o in orders)   # catch-up: no action, no order


def test_review_approve_edit_reject(tmp_path, capsys):
    out, _, orders = run(tmp_path, FakeAI())
    go = lambda *words: review.main(["--run", str(out), "--by", "asha", *words])
    go("edit", "WO-02", "owner", "site team")
    go("approve", "WO-02")
    go("reject", "WO-03", "duplicate of last week")
    after = {o["id"]: o for o in json.loads((out / "work_orders.json").read_text())}
    assert after["WO-02"]["status"] == "approved" and after["WO-02"]["owner"] == "site team"
    assert [h["action"] for h in after["WO-02"]["history"]] == ["edited", "approved"]
    assert after["WO-02"]["history"][1]["by"] == "asha" and after["WO-02"]["history"][1]["at"]
    assert after["WO-03"]["status"] == "rejected" and after["WO-03"]["history"][0]["note"] == "duplicate of last week"
    assert after["WO-01"]["status"] == "draft"
    approved = json.loads((out / "approved_orders.json").read_text())
    assert [o["id"] for o in approved] == ["WO-02"]
    with pytest.raises(SystemExit):
        go("approve", "WO-03")          # already rejected
    with pytest.raises(SystemExit):
        go("edit", "WO-01", "owner", "the janitor")
    go("show", "WO-02")
    shown = capsys.readouterr().out
    assert "[APPROVED]" in shown and "Evidence (worked out by code):" in shown and "approved by asha" in shown
