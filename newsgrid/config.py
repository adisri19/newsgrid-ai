"""Central configuration for dates, models, topics, and game limits."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT_DIR / ".cache"
LLM_CACHE_DIR = CACHE_DIR / "llm"
COMMITTED_LLM_CACHE_DIR = ROOT_DIR / "artifacts" / "llm_cache"
NEWS_CACHE_DIR = CACHE_DIR / "news"

# Date splits: each usable date has >= 3 verified entries per topic.
# Replaced thin dev (Dec 1, 2, 5) and eval (Dec 8, 9) weekdays with Dec 6, 14, 16, 17, 18
# (avoiding Dec 12-13, train Dec 19-23, and final dates).
# Replaced final dates Dec 30 (only 1 entertainment) and Jan 1 (only 2 verified sports)
# with unused Dec 26 (4/7/22) and Dec 27 (5/9/25); kept Jan 2 (day before submission).
DATES = {
    "dev": ["2026-12-03", "2026-12-04", "2026-12-06", "2026-12-14", "2026-12-16"],
    "eval": ["2026-12-10", "2026-12-11", "2026-12-17", "2026-12-18"],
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

LLM_RPM_LIMIT = 12
LLM_MAX_RETRIES = 3
NEWS_DELAY_SECONDS = 0.25
PAGEVIEW_MIN_DAILY_AVG = 200
PAGEVIEW_WINDOW_DAYS = 30
