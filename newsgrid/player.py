"""Fixed, stateless LLM crossword player. Hashed config/prompt asserted unchanged."""

import hashlib
import json
import re

from .config import PLAYER_MODEL
from .llm import generate_json

PLAYER_TEMPERATURE = 0.0

PLAYER_SYSTEM_PROMPT = (
    "You are solving a 9x9 news crossword puzzle. "
    "Each turn, pick the SINGLE easiest unsolved clue from the eligible list that you are most confident about, "
    "and provide one uppercase A-Z guess matching the exact length and confirmed letter pattern. "
    "Use only the provided reading material (headlines and your area's articles) and confirmed crossing letters. "
    "If you cannot determine any eligible word with reasonable confidence, return an empty string \"\" for guess."
)

PLAYER_SCHEMA = {
    "type": "object",
    "properties": {
        "word_id": {"type": "string"},
        "guess": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["word_id", "guess", "reason"],
}


def current_config_hash() -> str:
    payload = {
        "model": PLAYER_MODEL,
        "temperature": PLAYER_TEMPERATURE,
        "system": PLAYER_SYSTEM_PROMPT,
        "schema": PLAYER_SCHEMA,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


# Frozen hash of the player's prompt, model, temperature, and output schema.
PLAYER_CONFIG_HASH = "1fa140ca23e786f853e2357b92f7669e4c3144b29dfbef603e687378de39b167"


def assert_player_unchanged() -> None:
    if current_config_hash() != PLAYER_CONFIG_HASH:
        raise RuntimeError("Player prompt or config hash changed!")


def index(packet: list[str]) -> list[str]:
    """Pass-through reading packet (kept for clean separation with game.packet)."""
    return list(packet)


def choose(eligible: list[dict], reading: list[str], persona: str = "", repeat: int = 0) -> tuple[str, str]:
    """Pick the easiest eligible clue and return (guess, word_id)."""
    assert_player_unchanged()
    if not eligible:
        raise ValueError("No eligible clues to choose from")

    clue_lines = [
        f"- {w['id']} ({w['direction']}, row {w['row']}, col {w['col']}, len={w['length']}, pattern={w['pattern']}): {w['clue']}"
        for w in eligible
    ]
    reading_block = "\n".join(f"- {line}" for line in reading)
    prompt = (
        f"Persona: {persona or 'reader'}\n\n"
        f"Eligible clues (choose ONE word_id, easiest first):\n"
        + "\n".join(clue_lines)
        + "\n\nReading material:\n"
        + reading_block
    )
    res = generate_json(
        prompt,
        PLAYER_SCHEMA,
        model=PLAYER_MODEL,
        temperature=PLAYER_TEMPERATURE,
        repeat=repeat,
        system=PLAYER_SYSTEM_PROMPT,
    )
    by_id = {w["id"]: w for w in eligible}
    word_id = res.get("word_id", "")
    if word_id not in by_id:
        word_id = eligible[0]["id"]
    target = by_id[word_id]
    guess = re.sub(r"[^A-Z]", "", str(res.get("guess", "")).upper())
    if len(guess) != target["length"] or not re.fullmatch(target["pattern"], guess):
        guess = ""
    return guess, word_id
