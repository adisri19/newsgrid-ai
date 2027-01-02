"""Central configuration for dates, models, topics, and game limits."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT_DIR / ".cache"
LLM_CACHE_DIR = CACHE_DIR / "llm"
COMMITTED_LLM_CACHE_DIR = ROOT_DIR / "artifacts" / "llm_cache"
NEWS_CACHE_DIR = CACHE_DIR / "news"

# v2 eval dates (chosen on verified counts only from fresh Dec 24, 25, 28, 29):
# Dec 24 (3/8/15), Dec 25 (4/6/15), Dec 28 (6/15/15); Dec 29 dropped (only 1 entertainment < 3).
# v1 replaced thin dev (Dec 1, 2, 5) -> Dec 6, 14, 16; v1 eval ran Dec 17-18;
# final replaced Dec 30 (1 ent) and Jan 1 (2 sports) -> Dec 26 (4/7/22), Dec 27 (5/9/25), Jan 2.
DATES = {
    "dev": ["2026-12-03", "2026-12-04", "2026-12-06", "2026-12-14", "2026-12-16"],
    "eval": ["2026-12-24", "2026-12-25", "2026-12-28"],
    "train": ["2026-12-19", "2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"],
    "final": ["2026-12-26", "2026-12-27", "2027-01-02"],
}
SUBMISSION_DATE = "2027-01-03"

TOPICS = ("sports", "entertainment", "current_affairs")
SUBTOPICS = {
    "sports": ("sport", "football", "cricket"),
    "entertainment": ("film", "music", "celebrity"),
    "current_affairs": ("politics", "business", "technology"),
}

LIMIT = {
    "sports_fan": 3,
    "entertainment_fan": 4,
    "current_affairs_fan": 6,
}
TARGET_BAND = (5, 6)

# Model IDs (overridable via environment or policy if needed, but player is fixed/hashed).
CREATOR_MODEL = "gemini-3.1-flash-lite"
JUDGE_MODEL = "gemini-3.1-flash-lite"
PLAYER_MODEL = "gemini-3.1-flash-lite"
LEARNER_MODEL = "gemini-3.1-flash-lite"

LLM_RPM_LIMIT = 14
LLM_MAX_RETRIES = 4
NEWS_DELAY_SECONDS = 0.25
PAGEVIEW_MIN_DAILY_AVG = 200
PAGEVIEW_WINDOW_DAYS = 30
