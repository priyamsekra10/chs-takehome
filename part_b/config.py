# Part B settings: where the night's files are, the model, and the thresholds the grouping and money rules use.
import os

from part_a import config as base

DATA = base.ROOT / "sample_data" / "partB"
RUNS = base.RUNS
MODEL = os.getenv("CHS_TRIAGE_MODEL", "claude-sonnet-5-5")
# USD per million tokens, list prices. Cache prices for Sonnet and Haiku are worked out at the usual ratios.
PRICES = {
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.10, "cache_write": 2.5},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
}
CARDS_PER_CALL = 6     # the shared AI helper caps one answer at 4,000 tokens, so cards go in small batches
MAX_AI_CARDS = 60      # on a very bad night only the biggest groups go to the AI; the rest get the plain template

SHORT = 0.7            # a night is "short" when recorded use is under 70% of expected
HIGH = 2.0             # a night is "high" when recorded use is over twice the usual
CATCH_UP = 1.5         # after missed nights, an average under 1.5 times usual is a normal catch-up
START_WINDOW = 1       # nights apart two meters may start and still be linked
INSTALL_WINDOW = 3     # days apart two installs may be and still count as one batch
NEW_INSTALL_DAYS = 30  # a meter this new is still being commissioned
BUILDING_SHARE = 0.10  # the dashboard's own line: more than 10% of a building on one rule
URGENT_AED = 50        # AED a night, on-going, that makes an order "today"
GATEWAY_SHARE = 0.5    # spread over the building only if no gateway holds more than half
PILE = 3               # this many meters failing together on one gateway is a pile, not a coincidence
