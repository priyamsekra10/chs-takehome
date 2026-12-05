from part_a import rules
from part_a.media import judge, looks_like_filler
from part_a.records import Records

from conftest import turn

records = Records()
ravi = records.caller("+971 50 000 0103")
stranger = records.caller("+971500009999")


def test_phone_must_match_an_authorised_contact():
    assert ravi.verified and ravi.customer["customer_id"] == "C-1003"
    assert not stranger.verified and stranger.customer is None


def test_serial_is_matched_only_within_the_callers_own_machines():
    assert records.match_serial("cr md 6603", ravi) == (records.machines[5], "exact")
    assert records.match_serial("CR-MD-6608", ravi)[1] is None          # two machines are one character away
    assert records.match_serial("VRF-HD-4410", ravi) == (None, None)    # another customer's machine
    assert records.match_serial("CR-MD-6603", stranger) == (None, None)


def test_a_near_serial_is_a_guess_that_needs_confirming():
    sara = records.caller("+971500000101")
    machine, how = records.match_serial("VRF-HD-4418", sara)
    assert machine["serial"] == "VRF-HD-4410" and how == "near"


def test_other_customers_names_and_serials_are_off_limits():
    banned = records.record_strings(ravi)
    assert "VRF-HD-4410" in banned and "Harbourview Dental Clinic" in banned
    assert "CR-MD-6603" not in banned
    assert "CR-MD-6603" in records.record_strings(None)


def test_a_safety_case_is_p1_whatever_level_the_ai_suggested():
    facts = rules.Facts()
    t = turn(message_en="There is a burning smell from the unit", urgency="P3", safety_risk=False)
    assert rules.safety_word(t) == "burning"
    rules.set_urgency(facts, t, safety=True)
    assert facts.safety and facts.urgency == "P1"


def test_an_empty_cold_room_the_customer_calls_not_urgent_is_not_forced_to_p1():
    facts = rules.Facts(machine=records.machines[14], equipment_down=True)
    rules.set_urgency(facts, turn(urgency="P3", customer_says_not_urgent=True))
    assert facts.urgency == "P2"


def test_cold_room_down_is_p1_and_critical_machine_down_is_at_least_p2():
    cold = rules.Facts(machine=records.machines[4], equipment_down=True)
    rules.set_urgency(cold, turn(urgency="P3"))
    assert cold.urgency == "P1"
    compressor = rules.Facts(machine=records.machines[7], equipment_down=True)
    rules.set_urgency(compressor, turn(urgency="P4"))
    assert compressor.urgency == "P2"


def test_urgency_never_drops_in_a_later_turn():
    facts = rules.Facts()
    rules.set_urgency(facts, turn(urgency="P2", urgency_reason="Compressor tripped."))
    rules.set_urgency(facts, turn(urgency="P4", urgency_reason="Thanks."))
    assert facts.urgency == "P2"


def test_whisper_filler_and_noise_are_not_taken_as_words():
    assert looks_like_filler("Thank you for watching!") and looks_like_filler("[Music]") and looks_like_filler("")
    assert not looks_like_filler("मेरा कंप्रेसर बंद हो गया है")
    assert not judge("so", "en", 0.29, -1.05, 0.0, 0.09, 4.0).clear          # the sample noise file
    assert not judge("hello", "en", 0.9, -0.2, 0.0, 0.001, 3.0).clear        # near silence
    assert judge("कंप्रेसर बंद है", "hi", 0.72, -0.31, 0.1, 0.1, 20.0).clear


def test_phone_formats_and_arabic_digits_in_serials_are_understood():
    assert records.caller("00971 50 000 0101").verified and records.caller("971500000101").verified
    assert records.match_serial("CR-MD-٦٦٠٣", ravi)[1] == "exact"


def test_p1_is_capped_for_a_machine_that_is_not_critical_and_comes_down_when_the_machine_changes():
    vrf = rules.Facts(machine=records.machines[0], equipment_down=True)
    rules.set_urgency(vrf, turn(urgency="P1", urgency_reason="Not cooling."))
    assert vrf.urgency == "P2"
    wrong = rules.Facts(urgency="P1", urgency_reason="Cold room in photo.", machine=records.machines[0], equipment_down=True)
    rules.set_urgency(wrong, turn(urgency="P2", urgency_reason="VRF not cooling."), machine_changed=True)
    assert wrong.urgency == "P2"
