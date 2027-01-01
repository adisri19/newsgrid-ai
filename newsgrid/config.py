"""Central configuration for dates, models, topics, and game limits."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT_DIR / ".cache"
LLM_CACHE_DIR = CACHE_DIR / "llm"
COMMITTED_LLM_CACHE_DIR = ROOT_DIR / "artifacts" / "llm_cache"
NEWS_CACHE_DIR = CACHE_DIR / "news"

DATES = {
    "dev": ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"],
    "eval": ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"],
    "train": ["2026-12-19", "2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"],
    "final": ["2026-12-30", "2027-01-01", "2027-01-02"],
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
CREATOR_MODEL = "gemini-3.5-flash-lite"
JUDGE_MODEL = "gemini-3.5-flash-lite"
PLAYER_MODEL = "gemini-3.5-flash-lite"
LEARNER_MODEL = "gemini-3.5-flash-lite"

LLM_RPM_LIMIT = 12
LLM_MAX_RETRIES = 3
NEWS_DELAY_SECONDS = 0.25
