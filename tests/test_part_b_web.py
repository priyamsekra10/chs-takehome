# The review page's server: it shows the run, and approve / edit / reject follow the same rules as the command.
import json
import threading
import urllib.error
import urllib.request

import pytest
from part_b_helpers import FakeAI

from part_b import scenarios, triage
from part_b.scenarios import spec
from part_b.web import PAGE, Desk, Problem, make_server


@pytest.fixture
def desk(tmp_path):
    specs = [spec(f"T1-030{u}", "TW-1", 3, [("U2", 3)], ["same"] * 3, 30.0, "HUB-A") for u in (1, 2, 3)]
    specs += [spec("T2-0204", "TW-2", 2, [("E3", 2)], [3.0] * 2, gateway="HUB-K"),
              spec("T2-0909", "TW-2", 9, [("U1", 1)], [None] * 3 + [30.0])]          # a catch-up: no order
    paths = scenarios.files(tmp_path / "night", specs, [("TW-1", "Tower 1", 12, 80), ("TW-2", "Tower 2", 12, 80)])
    triage.run(paths, tmp_path / "runs" / "partB-one", FakeAI())
    return Desk(tmp_path / "runs", FakeAI())


def test_the_page_shows_the_run_ranked_with_its_money(desk):
    state = desk.state()
    assert state["run"] == "partB-one" and state["flags"] == 5 and state["meters"] == 5
    assert [o["id"] for o in state["orders"]] == ["WO-01", "WO-02"] and state["orders"][0]["where"]["meters"][0] == "T1-0301"
    # 12.9 m3 a night x 2.326 = 30.0054 kWh expected, 3 recorded: 27.0054 kWh short x AED 0.50, for 2 nights
    assert state["money"][0] == {"kind": "bill too low (lost revenue)", "groups": 1, "per_night": 13.5, "so_far": 27.01}
    assert state["no_action"][0]["meters"] == ["T2-0909"] and "Catch-up" in state["no_action"][0]["why"]
    assert state["no_action"][0]["title"] == "1 meter caught up after missed nights"
    assert state["summary"].startswith("# Morning summary") and state["reviewer"]


def test_approve_edit_and_reject_from_the_page(desk):
    state = desk.change("partB-one", "WO-01", "edit", {"by": "Asha", "field": "owner", "text": "site team"})
    assert state["orders"][0]["owner"] == "site team" and state["orders"][0]["status"] == "draft"
    state = desk.change("partB-one", "WO-01", "approve", {"by": "Asha"})
    assert [h["action"] for h in state["orders"][0]["history"]] == ["edited", "approved"]
    approved = json.loads((desk.runs / "partB-one" / "approved_orders.json").read_text())
    assert [o["id"] for o in approved] == ["WO-01"] and approved[0]["history"][-1]["by"] == "Asha"
    state = desk.change("partB-one", "WO-02", "reject", {"by": "Asha", "reason": "already fixed on site"})
    assert state["orders"][1]["status"] == "rejected" and state["orders"][1]["history"][0]["note"] == "already fixed on site"


@pytest.mark.parametrize("order, action, body, status", [
    ("WO-01", "reject", {"by": "Asha", "reason": " "}, 409),                           # no reason
    ("WO-01", "approve", {"by": ""}, 409),                                              # nobody named
    ("WO-01", "edit", {"by": "Asha", "field": "owner", "text": "the janitor"}, 409),    # not one of the three owners
    ("WO-01", "edit", {"by": "Asha", "field": "status", "text": "approved"}, 409),      # status is not editable
    ("WO-77", "approve", {"by": "Asha"}, 404),                                          # no such order
])
def test_the_page_refuses(desk, order, action, body, status):
    with pytest.raises(Problem) as refused:
        desk.change("partB-one", order, action, body)
    assert refused.value.status == status
    assert all(o["status"] == "draft" and not o["history"] for o in desk.state()["orders"])


def test_a_decided_order_cannot_be_changed_again_and_an_unknown_run_is_refused(desk):
    desk.change("partB-one", "WO-01", "approve", {"by": "Asha"})
    with pytest.raises(Problem) as again:
        desk.change("partB-one", "WO-01", "reject", {"by": "Omar", "reason": "changed my mind"})
    assert again.value.status == 409
    with pytest.raises(Problem) as lost:
        desk.state("partB-nope")
    assert lost.value.status == 404


def test_run_triage_button_makes_a_new_run_of_drafts(desk, monkeypatch):
    monkeypatch.setenv("CHS_NOW", "2027-03-11T07:00:00+04:00")
    state = desk.triage()
    assert state["run"] == "partB-20270311-070000" and state["runs"] == ["partB-20270311-070000", "partB-one"]
    assert state["orders"] and all(o["status"] == "draft" for o in state["orders"])


def test_no_run_yet_is_a_plain_empty_page(tmp_path):
    assert Desk(tmp_path, FakeAI()).state()["run"] is None


def test_over_http_and_the_page_never_builds_html_from_data(desk):
    server = make_server(desk, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"

    def post(path, body):
        request = urllib.request.Request(url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(request).read())
    try:
        page = urllib.request.urlopen(url + "/").read().decode()
        assert "CHS morning triage" in page and "innerHTML" not in page and "Nothing is sent" in page
        assert json.loads(urllib.request.urlopen(url + "/api/state?run=partB-one").read())["run"] == "partB-one"
        assert post("/api/runs/partB-one/orders/WO-01/approve", {"by": "Asha"})["orders"][0]["status"] == "approved"
        with pytest.raises(urllib.error.HTTPError) as refused:
            post("/api/runs/partB-one/orders/WO-01/approve", {"by": "Asha"})
        assert refused.value.code == 409 and "already approved" in json.loads(refused.value.read())["error"]
        with pytest.raises(urllib.error.HTTPError) as lost:
            urllib.request.urlopen(url + "/api/state?run=../../etc")
        assert lost.value.code == 404
    finally:
        server.shutdown()
    assert PAGE.exists()
