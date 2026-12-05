# Voice notes: transcribed on this machine with Whisper, then checked before anyone trusts the words.
# Whisper invents sentences over noise or silence, so a quiet, filler-only or low-confidence result is "unclear".
import hashlib
import json
import re
from dataclasses import asdict, dataclass

from . import config

SILENCE_RMS = 0.004
MIN_LANGUAGE_PROB = 0.5
MIN_AVG_LOGPROB = -1.0
MAX_NO_SPEECH = 0.6

FILLER = [
    r"^(thank you|thanks) (so much )?(for|4) watching",
    r"^thank you\.?$",
    r"^(please )?(like (and|&) )?subscribe",
    r"^subtitles? (by|made by|created by)",
    r"amara\.org",
    r"^[\[(](music|silence|blank_audio|no speech|inaudible|applause)[\])]$",
    r"^(you|bye\.?|\.+|♪+)$",
]


@dataclass
class Voice:
    clear: bool
    text: str | None
    language: str | None
    seconds: float
    reason: str


def looks_like_filler(text):
    t = re.sub(r"\s+", " ", text.strip().lower()).rstrip("!. ")
    return not t or any(re.search(p, t) for p in FILLER)


def judge(text, language, language_prob, avg_logprob, no_speech, rms, seconds):
    if rms < SILENCE_RMS:
        return Voice(False, None, None, seconds, "near silence")
    if looks_like_filler(text):
        return Voice(False, None, None, seconds, "no words heard")
    if no_speech > MAX_NO_SPEECH or avg_logprob < MIN_AVG_LOGPROB or language_prob < MIN_LANGUAGE_PROB:
        return Voice(False, None, None, seconds, "low confidence")
    return Voice(True, text, language, seconds, "ok")


_model = None


IMAGE_STARTS = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"RIFF")  # png, jpeg, gif, webp
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def readable_image(path):
    """A real image file, small enough to send. A cut-off upload should not take the whole turn down."""
    if not path.is_file() or path.stat().st_size > MAX_IMAGE_BYTES:
        return False
    return path.read_bytes()[:4].startswith(IMAGE_STARTS)


def _whisper():
    global _model
    if _model is None:
        import ctranslate2
        from faster_whisper import WhisperModel
        ctranslate2.set_log_level(40)  # errors only; hides a start-up tip about Apple GPUs
        _model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
    return _model


def transcribe(path, mode=None):
    mode = mode or config.REPLAY
    if not path.exists():
        return Voice(False, None, None, 0, "file not found")
    key = hashlib.sha256(path.read_bytes()).hexdigest()[:24]
    saved = config.REPLAY_DIR / f"voice-{key}.json"
    if mode == "replay":
        if not saved.exists():
            return Voice(False, None, None, 0, "no saved transcript (replay mode)")
        return Voice(**json.loads(saved.read_text()))
    try:
        voice = _transcribe(path)
    except Exception as e:
        voice = Voice(False, None, None, 0, f"could not read audio: {type(e).__name__}")
    if mode == "record":
        config.REPLAY_DIR.mkdir(exist_ok=True)
        saved.write_text(json.dumps(asdict(voice), ensure_ascii=False, indent=1))
    return voice


def _transcribe(path):
    import numpy as np
    from faster_whisper import decode_audio

    audio = decode_audio(str(path))
    seconds = round(len(audio) / 16000, 1)
    rms = float(np.sqrt((audio ** 2).mean())) if len(audio) else 0.0
    if rms < SILENCE_RMS:
        return judge("", None, 0, 0, 1, rms, seconds)
    segments, info = _whisper().transcribe(audio, beam_size=5)
    segments = list(segments)
    text = " ".join(s.text.strip() for s in segments).strip()
    if not segments:
        return judge("", None, 0, 0, 1, rms, seconds)
    avg_logprob = sum(s.avg_logprob for s in segments) / len(segments)
    no_speech = max(s.no_speech_prob for s in segments)
    return judge(text, info.language, info.language_probability, avg_logprob, no_speech, rms, seconds)
