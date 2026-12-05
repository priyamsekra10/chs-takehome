# Shared test set-up: a stand-in AI, a temp folder for runs, and a fixed clock inside desk hours.
import pytest

from part_a import config, media
from part_a.ai import AIUnavailable, Check, Hazard, Turn
from part_a.assistant import Assistant

BLANK = dict(language="en", message_en="", caller_name=None, company=None, site=None, serial_in_text=None,
             serial_in_photo=None, photo_notes_en=None, machine_pick=None, machine_pick_basis=None, also_reported=[],
             confirms_machine=None, symptoms=[], error_codes=[], equipment_down=False, business_impact=None,
             safety_risk=False, customer_says_not_urgent=False, urgency="P3", urgency_reason="Reduced performance.", requested_time=None,
             enquiry_en=None, summary_en="Customer reports a fault.")


def turn(**fields):
    return Turn(**{**BLANK, **fields})


class FakeAI:
    """Plays the AI in tests. `turns` are the forms it will return, in order."""
    mode = "off"

    def __init__(self, turns=(), reply="Thank you, your request is logged.", check=None, down=False, hazard=True):
        self.turns, self.reply, self.down, self.second_opinion = list(turns), reply, down, hazard
        self.verdict = check or Check(promises_time=False, mentions_price_or_cover=False,
                                      gives_repair_instructions=False, reason="ok")
        self.calls, self.contexts, self.briefs = [], [], []

    def read(self, context, images=()):
        if self.down:
            raise AIUnavailable("read: network error")
        self.contexts.append(context)
        return self.turns.pop(0)

    def write(self, language, points, script=None):
        self.briefs.append((language, points))
        return self.reply(points) if callable(self.reply) else self.reply

    def check(self, reply):
        return self.verdict

    def hazard(self, message_en):
        if self.second_opinion is None:
            raise AIUnavailable("hazard: network error")
        return Hazard(reports_hazard=self.second_opinion, reason="test")


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNS", tmp_path / "runs")
    monkeypatch.setenv("CHS_NOW", "2026-12-01T10:00:00+04:00")


@pytest.fixture
def make():
    def _make(**kw):
        ai = FakeAI(**kw)
        return Assistant(ai=ai), ai
    return _make


@pytest.fixture
def voice(monkeypatch):
    def _set(result):
        monkeypatch.setattr(media, "transcribe", lambda path, mode=None: result)
    return _set
