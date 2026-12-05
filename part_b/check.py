# Checks the AI's wording against the evidence card. Every meter, gateway, unit or rule ID and every
# number in the text must already be on the card. Anything else and the text is thrown away.
import json
import re

ID = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b|\b[A-Z]\d\b")
LOOSE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+\b")   # an ID typed in lower case, such as mtr-a0101
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
WORDS = {w: float(n) for n, w in enumerate(["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"], 2)}
COUNT = re.compile(rf"\b({'|'.join(WORDS)})\b", re.IGNORECASE)
MARKUP = re.compile(r"[{}\[\]<>|`*#\\^~]")   # characters plain wording never needs: a sign the answer came out broken
FIELDS = ("title", "cause", "check", "why")


def tidy(text):
    """Small spacing repairs that change no fact: 'it.(AED 5)' becomes 'it. (AED 5)'."""
    text = re.sub(r"(?<=[\w.,;:!?])\((?=\S)", " (", str(text))
    text = re.sub(r"(?<=[.!?])[}\]\s]+(</?\w+ ?/?>)?\s*$", "", text)   # form closers the model left after the last sentence
    return re.sub(r" {2,}", " ", text).strip()


def flag_dates_as_change(text, card):
    """A date the rule first flagged, used as if it were the date the readings changed."""
    flagged = {m.get("rule_first_flagged") for m in card["meters"]} - {None}
    changed = {m.get("readings_changed") for m in card["meters"]} - {None}
    if not changed and not card.get("start_not_known"):
        return []
    out = []
    for day in sorted(flagged - changed):
        for found in re.finditer(re.escape(day), text):
            near = text[max(0, found.start() - 60):found.end() + 25].lower()
            if "flag" not in near:
                out.append(f"gives {day} as the date something changed; that is only when the rule first flagged it")
                break
    return out


def loose(text):
    return [x for x in LOOSE.findall(text) if any(c.isdigit() for c in x)]


def ids(text):
    return set(ID.findall(text)) | {x.upper() for x in loose(text)}


def numbers(text):
    for x in loose(text):
        text = text.replace(x, " ")
    bare = ID.sub(" ", DATE.sub(" ", text)).replace("-", " ")
    return {float(n.replace(",", "")) for n in NUMBER.findall(bare)} | {WORDS[w.lower()] for w in COUNT.findall(bare)}


def unit_numbers(text):
    """The number part of each ID on the card, so 'apartment 708' is accepted when unit D-708 is on the card."""
    return {float(d) for x in ids(text) for d in re.findall(r"\d{3,}", x)}


def named(place, text):
    return re.search(rf"(?<![\w-]){re.escape(place)}(?![\w-])", text, re.IGNORECASE)


def problems(answer, card, elsewhere=()):
    """Reasons to reject one AI answer (a dict in the Order form). Empty list = accepted.
    `elsewhere` holds the buildings in tonight's file that are not on this card."""
    on_card = json.dumps(card, ensure_ascii=False)
    text = " ".join(str(answer.get(f, "")) for f in FIELDS)
    out = [f"ID not on the card: {x}" for x in sorted(ids(text) - ids(on_card))]
    out += [f"date not on the card: {x}" for x in sorted(set(DATE.findall(text)) - set(DATE.findall(on_card)))]
    out += [f"number not on the card: {x:g}" for x in sorted(numbers(text) - numbers(on_card) - unit_numbers(on_card))]
    out += [f"names a building that is not on the card: {x}" for x in sorted(elsewhere) if named(x, text) and not named(x, on_card)]
    out += [f"stray character in the text: {x}" for x in sorted(set(MARKUP.findall(text)))]
    out += flag_dates_as_change(text, card)
    if answer.get("owner") not in card["owners_allowed"]:
        out.append(f"owner not allowed for these rules: {answer.get('owner')}")
    based = [str(n) for n in answer.get("based_on", [])]
    if not based and answer.get("confidence") != "cannot tell":
        out.append("no facts given for the cause")
    out += [f"cites a fact that is not on the card: {n}" for n in based if n not in card["facts"]]
    return out
