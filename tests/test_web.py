# The web page's server: uploads reach the assistant, and only the dispatcher's action sends a time.
import base64
import json
import threading
import urllib.error
import urllib.request

import pytest

from part_a import config, store
from part_a.web import Desk, Problem, make_server

from conftest import turn

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()
COMPLETE = dict(serial_in_text="VRF-HD-4410", symptoms=["E4 on the display"], business_impact="rooms are hot")


def test_typed_text_and_an_uploaded_photo_reach_the_assistant_as_one_turn(make):
    bot, ai = make(turns=[turn(**COMPLETE)])
    desk = Desk(bot)
    chat = desk.start("+971500000101")
    out = desk.message(chat["chat_id"], text="E4 on the VRF", files=[{"name": "nameplate.PNG", "data": PNG}])
    assert out["reply"] and out["ticket"]["status"] == "pending_dispatcher_review"
    assert "[photo attached: image 1]" in ai.contexts[0] and "E4 on the VRF" in ai.contexts[0]
    assert len(list((config.RUNS / "uploads").glob("*.png"))) == 1


def test_a_file_that_is_not_a_photo_or_voice_note_is_refused(make):
    desk = Desk(make()[0])
    chat = desk.start("+971500000101")
    with pytest.raises(Problem) as refused:
        desk.message(chat["chat_id"], files=[{"name": "invoice.pdf", "data": PNG}])
    assert refused.value.status == 400 and not (config.RUNS / "uploads").exists()


def test_an_empty_message_an_unknown_chat_and_a_bad_number_are_refused(make):
    desk = Desk(make()[0])
    chat = desk.start("+971500000101")
    for call in (lambda: desk.message(chat["chat_id"], text="  "), lambda: desk.message("nope", text="hi"),
                 lambda: desk.start("not a number"), lambda: desk.confirm("TCK-1", "10am", "Asha")):
        with pytest.raises(Problem):
            call()


def test_only_the_dispatchers_confirm_sends_a_time_and_it_needs_a_time(make):
    bot, _ = make(turns=[turn(**COMPLETE, requested_time="3pm today")])
    desk = Desk(bot)
    chat = desk.start("+971500000101")
    desk.message(chat["chat_id"], text="E4, can you come at 3pm today?")
    row = desk.tickets()["tickets"][0]
    assert row["state"] == "pending_dispatcher_review" and row["dispatch"] is None
    with pytest.raises(Problem):
        desk.confirm(row["ticket_id"], " ", "Asha")
    sent = desk.confirm(row["ticket_id"], "8 Dec, 10:00 to 12:00", "Asha")
    assert "8 Dec, 10:00 to 12:00" in sent["sent"] and sent["chat_id"] == chat["chat_id"]
    senders = [json.loads(line)["sender"] for line in (config.RUNS / "outbox.jsonl").read_text().splitlines()]
    assert senders == ["assistant", "dispatcher"]
    assert desk.tickets()["tickets"][0]["state"] == "confirmed"


def test_rejecting_a_ticket_sends_nothing_to_the_customer(make):
    bot, _ = make(turns=[turn(**COMPLETE)])
    desk = Desk(bot)
    chat = desk.start("+971500000101")
    desk.message(chat["chat_id"], text="E4 on the VRF")
    ticket_id = desk.tickets()["tickets"][0]["ticket_id"]
    assert desk.reject(ticket_id, "duplicate of a phone call", "Asha") == {"sent": None}
    assert len((config.RUNS / "outbox.jsonl").read_text().splitlines()) == 1
    assert store.queue()[ticket_id]["dispatch"]["decision"] == "rejected"


def test_a_sample_file_outside_the_data_folder_is_refused(make):
    desk = Desk(make()[0])
    chat = desk.start("+971500000101")
    with pytest.raises(Problem):
        desk.message(chat["chat_id"], sample=[{"type": "image", "file": "../../.env"}])


@pytest.fixture
def site(make):
    server = make_server(Desk(make(turns=[turn(**COMPLETE)])[0]), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def call(url, body=None):
    request = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_the_page_loads_and_a_chat_works_over_http(site):
    status, page = call(site + "/")
    assert status == 200 and b"CHS Service" in page
    status, body = call(site + "/api/chats", {"phone": "+971500000101"})
    chat = json.loads(body)
    status, body = call(f"{site}/api/chats/{chat['chat_id']}/messages", {"text": "E4 on the VRF"})
    assert status == 200 and json.loads(body)["ticket"]["machine_serial"] == "VRF-HD-4410"
    status, body = call(site + "/api/tickets")
    assert [t["ticket_id"] for t in json.loads(body)["tickets"]] == [chat["ticket_id"]]


def test_http_errors_are_plain_messages_and_files_outside_the_media_folders_are_not_served(site):
    assert call(site + "/api/chats", {"phone": ""})[0] == 400
    assert call(site + "/api/tickets/TCK-1/confirm", {"when": "10am"})[0] == 404
    assert call(site + "/media/sample/../../../.env")[0] == 404
    assert call(site + "/media/sample/images/S4_controller_alarm.png")[0] == 200
