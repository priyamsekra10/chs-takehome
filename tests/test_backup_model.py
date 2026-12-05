import pytest

from part_a import config
from part_a.ai import AI, AIUnavailable, Check, image_block, openai_block


class Parsed:
    def __init__(self, parsed=None, content=None):
        self.choices = [type("Choice", (), {"message": type("Message", (), {"parsed": parsed, "content": content})})]


class FakeOpenAI:
    """Stands in for the OpenAI client and remembers what it was asked."""
    def __init__(self):
        self.asked = []
        self.chat = type("Chat", (), {"completions": self})

    def parse(self, **kw):
        self.asked.append(kw)
        return Parsed(parsed=Check(promises_time=False, mentions_price_or_cover=False, gives_repair_instructions=False, reason="ok"))

    def create(self, **kw):
        self.asked.append(kw)
        return Parsed(content="Your request is logged.")


def claude_down(*args):
    raise AIUnavailable("write: API error 529")


def test_backup_model_answers_when_claude_fails_and_the_log_shows_both(monkeypatch):
    ai = AI("off")
    ai.backup = FakeOpenAI()
    monkeypatch.setattr(ai, "_claude", claude_down)
    assert ai.write("en", ["Their request is logged."]) == "Your request is logged."
    assert ai.check("Your request is logged.").promises_time is False
    failed, answered = ai.calls[0], ai.calls[1]
    assert failed["retrying_on"] == config.BACKUP_MODEL and answered["model"] == config.BACKUP_MODEL
    assert ai.backup.asked[1]["response_format"] is Check and ai.backup.asked[0]["messages"][0]["role"] == "system"


def test_without_a_backup_key_a_claude_failure_goes_to_the_human_fallback(monkeypatch):
    ai = AI("off")
    ai.backup = None
    monkeypatch.setattr(ai, "_claude", claude_down)
    with pytest.raises(AIUnavailable):
        ai.write("en", ["Their request is logged."])


def test_photos_are_passed_to_the_backup_model_in_its_own_format():
    block = openai_block(image_block(config.DATA / "images" / "S4_controller_alarm.png"))
    assert block["type"] == "image_url" and block["image_url"]["url"].startswith("data:image/png;base64,")


class CutOffClaude:
    """Stands in for the Claude client when an answer stops half way through its JSON."""
    def __init__(self):
        self.messages = self

    def parse(self, output_format, **kw):
        return output_format.model_validate_json('{"language": "en", "message_en": "The AC is no')


def test_a_cut_off_answer_counts_as_the_ai_being_down_not_a_crash():
    ai = AI("off")
    ai.client, ai.backup = CutOffClaude(), None
    with pytest.raises(AIUnavailable, match="cut off"):
        ai.check("Your request is logged.")


def test_a_cut_off_answer_mid_conversation_still_gives_a_holding_reply_and_a_ticket(tmp_path, monkeypatch):
    from part_a import store, texts
    from part_a.assistant import Assistant
    monkeypatch.setattr(config, "RUNS", tmp_path / "runs")
    ai = AI("off")
    ai.client, ai.backup = CutOffClaude(), None
    bot = Assistant(ai=ai)
    conv = bot.start("+971500000101")
    reply = bot.handle(conv, [{"type": "text", "content": "The VRF is showing E4"}])
    assert reply == texts.fixed(texts.LOGGED, "en")
    assert "The VRF is showing E4" in store.queue()[conv.ticket_id]["ticket"]["original_messages"]
