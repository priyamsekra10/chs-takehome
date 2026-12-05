# Settings in one place: file paths, model names, desk hours and the fictional emergency number.
import os
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "sample_data" / "partA"
RUNS = Path(os.getenv("CHS_RUNS_DIR", ROOT / "runs"))
REPLAY_DIR = ROOT / "replay"

READ_MODEL = os.getenv("CHS_READ_MODEL", "claude-opus-5-5")
WRITE_MODEL = os.getenv("CHS_WRITE_MODEL", "claude-opus-5-5")
CHECK_MODEL = os.getenv("CHS_CHECK_MODEL", "claude-haiku-5-5")
BACKUP_MODEL = os.getenv("CHS_BACKUP_MODEL", "gpt-6.2-sol")  # OpenAI, used only if Claude fails and OPENAI_API_KEY is set
WHISPER_MODEL = os.getenv("CHS_WHISPER_MODEL", "small")
REPLAY = os.getenv("CHS_REPLAY", "off")  # off | record | replay

DUBAI = ZoneInfo("Asia/Dubai")
DESK_OPEN, DESK_CLOSE = time(8, 0), time(17, 0)
EMERGENCY_LINE = "+971 4 000 0000"
MAX_FOLLOW_UPS = 3


def now():
    fixed = os.getenv("CHS_NOW")
    if fixed:
        return datetime.fromisoformat(fixed).astimezone(DUBAI)
    return datetime.now(DUBAI)


def desk_open(at=None):
    at = at or now()
    return at.weekday() < 5 and DESK_OPEN <= at.time() < DESK_CLOSE
