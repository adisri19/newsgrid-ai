"""Openly licensed Wikipedia news source behind a swappable NewsSource interface."""

import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from .config import (
    CREATOR_MODEL,
    NEWS_CACHE_DIR,
    NEWS_DELAY_SECONDS,
    PAGEVIEW_MIN_DAILY_AVG,
    PAGEVIEW_WINDOW_DAYS,
    SUBTOPICS,
    TOPICS,
)
from .llm import generate_json

WIKI_API = "https://en.wikipedia.org/w/api.php"
PAGEVIEWS_API = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user"
WIKI_ROOT = "https://en.wikipedia.org/wiki/"
USER_AGENT = "NewsGridAI/2.0 (https://github.com/newsgrid-ai; educational-crossword)"

_LAST_REQ_TS = 0.0

# Map Portal:Current_events section headings to (topic, subtopic, is_disaster).
PORTAL_SECTIONS = {
    "sports": ("sports", "sport", False),
    "arts and culture": ("entertainment", "film", False),
    "business and economy": ("current_affairs", "business", False),
    "science and technology": ("current_affairs", "technology", False),
    "politics and elections": ("current_affairs", "politics", False),
    "international relations": ("current_affairs", "politics", False),
    "law and crime": ("current_affairs", "politics", False),
    "health and environment": ("current_affairs", "politics", False),
    "armed conflicts and attacks": ("current_affairs", "politics", True),
    "armed attacks and conflicts": ("current_affairs", "politics", True),
    "disasters and accidents": ("current_affairs", "politics", True),
}

def _topic_pages_for_day(day_obj: date) -> list[tuple[str, str, str]]:
    y = day_obj.year
    season = f"{y}–{str(y + 1)[-2:]}" if day_obj.month >= 7 else f"{y - 1}–{str(y)[-2:]}"
    half = "July–December" if day_obj.month >= 7 else "January–June"
    return [
        (f"{y}_in_sports", "sports", "sport"),
        (f"{y}_in_association_football", "sports", "football"),
        (f"{season}_Premier_League", "sports", "football"),
        (f"{season}_La_Liga", "sports", "football"),
        (f"{season}_Serie_A", "sports", "football"),
        (f"{season}_Ligue_1", "sports", "football"),
        (f"{season}_EFL_Cup", "sports", "football"),
        (f"{season}_Eredivisie", "sports", "football"),
        (f"{season}_Scottish_Premiership", "sports", "football"),
        (f"{season}_EFL_Championship", "sports", "football"),
        (f"{season}_UEFA_Champions_League", "sports", "football"),
        (f"{season}_Indian_Super_League", "sports", "football"),
        (f"International_cricket_in_{season}", "sports", "cricket"),
        (f"{season}_Big_Bash_League_season", "sports", "cricket"),
        (f"{season}_Vijay_Hazare_Trophy", "sports", "cricket"),
        (f"{season}_NBA_season", "sports", "sport"),
        (f"{season}_NHL_season", "sports", "sport"),
        (f"{season}_EuroLeague", "sports", "sport"),
        (f"{season}_FIS_Alpine_Ski_World_Cup", "sports", "sport"),
        (f"{season}_FIS_Cross-Country_World_Cup", "sports", "sport"),
        (f"{season}_FIS_Ski_Jumping_World_Cup", "sports", "sport"),
        (f"{season}_Biathlon_World_Cup", "sports", "sport"),
        (f"{season}_Four_Hills_Tournament", "sports", "sport"),
        (f"{y}_Tour_de_Ski", "sports", "sport"),
        (f"{y}_BWF_World_Tour", "sports", "sport"),
        (f"{y}_NFL_season", "sports", "sport"),
        (f"{y}_PDC_World_Darts_Championship", "sports", "sport"),
        (f"{y}_World_Junior_Ice_Hockey_Championships", "sports", "sport"),
        (f"{y}_United_Cup", "sports", "sport"),
        (f"{y}_Dakar_Rally", "sports", "sport"),
        (f"{y}_in_film", "entertainment", "film"),
        (f"List_of_American_films_of_{y}", "entertainment", "film"),
        (f"List_of_Hindi_films_of_{y}", "entertainment", "film"),
        (f"List_of_Tamil_films_of_{y}", "entertainment", "film"),
        (f"List_of_{y}_albums_({half})", "entertainment", "music"),
        (f"{y}_in_American_music", "entertainment", "music"),
        (f"{y}_in_British_music", "entertainment", "music"),
        (f"{y}_in_South_Korean_music", "entertainment", "music"),
        (f"{y}_in_Japanese_music", "entertainment", "music"),
        (f"{y}_in_country_music", "entertainment", "music"),
        (f"{y}_in_American_television", "entertainment", "celebrity"),
        (f"{y}_in_British_television", "entertainment", "celebrity"),
        (f"{y}_in_anime", "entertainment", "film"),
        (f"{y}_in_video_games", "entertainment", "celebrity"),
        (f"{y}_in_India", "current_affairs", "politics"),
        (f"{y}_in_the_United_States", "current_affairs", "politics"),
        (f"{y}_in_the_United_Kingdom", "current_affairs", "politics"),
        (f"{y}_in_Canada", "current_affairs", "politics"),
        (f"{y}_in_Australia", "current_affairs", "politics"),
        (f"{y}_in_Japan", "current_affairs", "politics"),
        (f"{y}_in_science", "current_affairs", "technology"),
        (f"{y}_in_spaceflight", "current_affairs", "technology"),
    ]


class NewsSource:
    """Swappable interface for fetching verified, dated news documents."""

    def fetch_day(self, day: str) -> list[dict]:
        raise NotImplementedError


def _wp_get(params: dict) -> dict:
    global _LAST_REQ_TS
    url = WIKI_API + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        elapsed = time.monotonic() - _LAST_REQ_TS
        if elapsed < NEWS_DELAY_SECONDS:
            time.sleep(NEWS_DELAY_SECONDS - elapsed)
        _LAST_REQ_TS = time.monotonic()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(1.5 * (2**attempt))
                continue
            raise
        except urllib.error.URLError:
            if attempt < 3:
                time.sleep(1.5 * (2**attempt))
                continue
            raise
    return {}


def _strip_templates(text: str) -> str:
    """Remove balanced {{...}} templates (including multiline infoboxes)."""
    out = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        if i + 1 < n and text[i : i + 2] == "{{":
            depth += 1
            i += 2
        elif i + 1 < n and text[i : i + 2] == "}}" and depth > 0:
            depth -= 1
            i += 2
        else:
            if depth == 0:
                out.append(text[i])
            i += 1
    return "".join(out)


def _strip_tables(text: str) -> str:
    """Remove wikitable {| ... |} blocks cleanly."""
    out = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        if i + 1 < n and text[i : i + 2] == "{|":
            depth += 1
            i += 2
        elif i + 1 < n and text[i : i + 2] == "|}" and depth > 0:
            depth -= 1
            i += 2
        else:
            if depth == 0:
                out.append(text[i])
            i += 1
    return "".join(out)


def _has_field_value(text: str) -> bool:
    """Detect template/infobox 'field = value' syntax."""
    return bool(re.search(r"(?:^|[|\s])[A-Za-z_][A-Za-z0-9_-]{1,}\s*=\s*[^=\s]", text))


def _clean_wikitext(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^/]*/>", "", text)
    text = _strip_templates(text)
    text = _strip_tables(text)
    # Strip wikitable cell attributes and HTML tags before extracting text.
    text = re.sub(r'\b(?:style|class|scope|colspan|rowspan|align|width|bgcolor|data-sort-value)\s*=\s*(?:"[^"]*"|\S+)\s*\|?', "", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    # Strip external links [https://... label] -> label, [https://...] -> ""
    text = re.sub(r"\[https?://\S+\s+([^\]]+)\]", r"\1", text)
    text = re.sub(r"\[https?://\S+\]", "", text)
    # Replace [[Target|Label]] -> Label, [[Target]] -> Target
    text = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"'{2,}", "", text)
    text = html.unescape(text)
    text = re.sub(r"(?:\s*[—–]\s*){2,}", " — ", text)
    text = re.sub(r"\s+", " ", text).strip(" *–—:-|!{}")
    return text.strip()


def _is_year_article_mismatch(title: str, day_obj: date) -> bool:
    """Reject articles specifically about another year's event (such as 2024_*)."""
    m = re.match(r"^(?:19|20)\d{2}(?!\d)", title.strip())
    return bool(m and not title.strip().startswith(str(day_obj.year)))


def _is_clean_dated_sentence(sent: str, day_str: str) -> bool:
    """True iff sentence is clean prose (no infobox/table field=value), matches `day_str`, and carries the news year."""
    if len(sent) < 25 or _has_field_value(sent):
        return False
    if sent.startswith(("{|", "|", "!", "File:", "Image:", "==", "http", "Archived ", "Retrieved ")):
        return False
    day_obj = date.fromisoformat(day_str)
    mon = day_obj.strftime("%B")
    abbr = day_obj.strftime("%b")
    d = day_obj.day
    pat = re.compile(
        rf"(?:(?<!\d)\b(?:{mon}|{abbr})\s+{d}(?!\d)|(?<!\d)\b{d}\s+(?:{mon}|{abbr})\b|\b{re.escape(day_str)}\b)",
        re.IGNORECASE,
    )
    matches = list(pat.finditer(sent))
    if not matches:
        return False
    # Require the news year (e.g. 2026) in the sentence and reject conflicting years near the date.
    if str(day_obj.year) not in sent:
        return False
    for m in matches:
        window = sent[max(0, m.start() - 12) : min(len(sent), m.end() + 12)]
        years = re.findall(r"\b(?:19|20)\d{2}\b", window)
        if any(y != str(day_obj.year) for y in years):
            return False
    return True


def _extract_links(wikitext_line: str, day_obj: date) -> list[str]:
    month_name = day_obj.strftime("%B")
    skip_prefixes = ("File:", "Image:", "Category:", "Template:", "Portal:", "Wikipedia:")
    skip_exact = {
        f"{month_name} {day_obj.day}",
        f"{day_obj.day} {month_name}",
        str(day_obj.year),
        month_name,
    }
    links = []
    for raw in re.findall(r"\[\[([^|\]]+)(?:\|[^\]]+)?\]\]", wikitext_line):
        title = raw.split("#", 1)[0].strip()
        if not title or title.startswith(skip_prefixes) or title in skip_exact:
            continue
        if re.fullmatch(r"\d{4}", title) or re.fullmatch(r"[A-Za-z]+ \d{1,2}", title):
            continue
        if title not in links:
            links.append(title)
    return links


def _infer_subtopic(text: str, default_topic: str, default_subtopic: str, locked_topic: bool = False) -> tuple[str, str]:
    low = text.lower()
    checks = [
        ("sports", "cricket", r"\b(cricket|test match|odi|t20|ipl|wicket|bcci|icc)\b"),
        ("sports", "football", r"\b(football|soccer|premier league|fifa|uefa|champions league|la liga|bundesliga)\b"),
        ("sports", "sport", r"\b(olympic|tennis|formula one|golf|nba|nfl|boxing|athletics|marathon|baseball|mlb)\b"),
        ("entertainment", "film", r"\b(film|movie|cinema|box office|oscar|director|actor|actress)\b"),
        ("entertainment", "music", r"\b(album|song|grammy|billboard|concert|singer|band|tour|rapper|musician)\b"),
        ("entertainment", "celebrity", r"\b(celebrity|red carpet|reality tv|influencer)\b"),
        ("current_affairs", "technology", r"\b(artificial intelligence|software|semiconductor|spacecraft|rocket|robot|cyber|tech|aviation)\b"),
        ("current_affairs", "business", r"\b(market|stock|bank|inflation|gdp|merger|acquisition|tariff|company|billion|economy)\b"),
    ]
    for t, st, pat in checks:
        if re.search(pat, low):
            if locked_topic and t != default_topic:
                continue
            return t, st
    return default_topic, default_subtopic


def _fetch_wikitext_cached(page: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", page)
    cache_path = NEWS_CACHE_DIR / "pages" / f"{safe}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8")).get("wikitext", "")
    res = _wp_get({"action": "parse", "page": page, "prop": "wikitext", "format": "json"})
    wt = res.get("parse", {}).get("wikitext", {}).get("*", "")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"page": page, "wikitext": wt}), encoding="utf-8")
    os.replace(tmp, cache_path)
    return wt


def _parse_portal_day(day_obj: date) -> list[dict]:
    mon = day_obj.strftime("%B")
    page = f"Portal:Current_events/{day_obj.year}_{mon}_{day_obj.day}"
    wt = _fetch_wikitext_cached(page)
    if not wt:
        return []
    entries = []
    current_heading = ""
    for line in wt.splitlines():
        m = re.match(r"^'''([^']+)'''", line.strip())
        if m:
            current_heading = m.group(1).strip().lower()
            continue
        if not line.lstrip().startswith("*"):
            continue
        links = _extract_links(line, day_obj)
        clean = _clean_wikitext(line)
        if len(clean) < 35 or len(clean.split()) < 9 or _has_field_value(clean) or not links:
            continue
        topic, subtopic, is_dis = PORTAL_SECTIONS.get(
            current_heading, ("current_affairs", "politics", False)
        )
        topic, subtopic = _infer_subtopic(clean, topic, subtopic, locked_topic=True)
        entries.append(
            {
                "event_text": clean,
                "links": links,
                "topic": topic,
                "subtopic": subtopic,
                "is_disaster": is_dis,
            }
        )
    return entries


def _is_bare_listing(clean: str, topic: str) -> bool:
    """Dated film, album, and TV releases are allowed; filter only bare obituary/birth stubs."""
    return bool(re.search(r"\(\s*b\.\s*\d{4}\s*\)|,\s*\d{2,3},\s+", clean))


def _parse_topic_page_day(page: str, day_obj: date, topic: str, subtopic: str) -> list[dict]:
    wt = _fetch_wikitext_cached(page)
    if not wt:
        return []
    # Strip refs and HTML comments BEFORE date matching so citation dates never trigger false hits.
    wt = re.sub(r"<!--.*?-->", "", wt, flags=re.DOTALL)
    wt = re.sub(r"<ref[^>]*>.*?</ref>", "", wt, flags=re.DOTALL)
    wt = re.sub(r"<ref[^/]*/>", "", wt)
    mon = day_obj.strftime("%B")
    abbr = day_obj.strftime("%b")
    d = day_obj.day
    date_pat = re.compile(
        rf"(?:\b(?:{mon}|{abbr})\s+{d}\b|\b{d}\s+(?:{mon}|{abbr})\b)(?!\d)", re.IGNORECASE
    )
    heading_pat = re.compile(rf"^=+\s*(?:\[\[)?(?:{mon}\s+{d}|{d}\s+{mon})(?:\]\])?\s*=+$", re.IGNORECASE)
    entries = []
    in_day_heading = False
    for line in wt.splitlines():
        stripped = line.strip()
        if stripped.startswith("="):
            in_day_heading = bool(heading_pat.match(stripped))
            continue
        if stripped.startswith("*"):
            norm = re.sub(r"<br\s*/?>", " ", stripped, flags=re.IGNORECASE)
            if in_day_heading or date_pat.search(norm[:120]):
                links = _extract_links(stripped, day_obj)
                clean = _clean_wikitext(norm)
                if len(clean) >= 25 and not _has_field_value(clean) and not _is_bare_listing(clean, topic) and links:
                    inf_topic, inf_sub = _infer_subtopic(clean, topic, subtopic, locked_topic=True)
                    entries.append(
                        {
                            "event_text": f"{mon} {d}, {day_obj.year}: {clean}" if mon not in clean else clean,
                            "links": links,
                            "topic": inf_topic,
                            "subtopic": inf_sub,
                            "is_disaster": False,
                        }
                    )

    # Parse wikitable rows (handling rowspan on date cells), skipping bare entertainment listings.
    for table in re.findall(r"\{\|.*?\|\}", wt, flags=re.DOTALL):
        rowspan_left = 0
        for row in re.split(r"\n\|-", table):
            norm_row = re.sub(r"<br\s*/?>", " ", row, flags=re.IGNORECASE)
            first_part = norm_row[:220]
            has_date = bool(date_pat.search(first_part))
            if has_date:
                m_rs = re.search(r'rowspan\s*=\s*"?(\d+)"?', first_part, re.IGNORECASE)
                rowspan_left = int(m_rs.group(1)) if m_rs else 1
            elif rowspan_left > 0:
                pass
            else:
                continue
            rowspan_left = max(0, rowspan_left - 1)
            links = _extract_links(row, day_obj)
            clean = _clean_wikitext(norm_row.replace("\n|", " — ").replace("||", " — "))
            if len(clean) < 25 or _has_field_value(clean) or _is_bare_listing(clean, topic) or not links:
                continue
            inf_topic, inf_sub = _infer_subtopic(clean, topic, subtopic, locked_topic=True)
            entries.append(
                {
                    "event_text": f"{mon} {d}, {day_obj.year}: {clean}" if mon not in clean else clean,
                    "links": links,
                    "topic": inf_topic,
                    "subtopic": inf_sub,
                    "is_disaster": False,
                }
            )
    return entries


def _fetch_pageviews_before(title: str, day: str) -> float:
    """Average daily Wikipedia pageviews in the 30 days strictly BEFORE `day`."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", title)[:120]
    cache_path = NEWS_CACHE_DIR / "views" / day / f"{safe}.json"
    if cache_path.exists():
        return float(json.loads(cache_path.read_text(encoding="utf-8")).get("avg_daily_views", 0.0))

    day_obj = date.fromisoformat(day)
    end_dt = day_obj - timedelta(days=1)
    start_dt = day_obj - timedelta(days=PAGEVIEW_WINDOW_DAYS)
    q = urllib.parse.quote(title.replace(" ", "_"), safe="")
    url = f"{PAGEVIEWS_API}/{q}/daily/{start_dt:%Y%m%d}/{end_dt:%Y%m%d}"

    global _LAST_REQ_TS
    avg = 0.0
    for attempt in range(3):
        elapsed = time.monotonic() - _LAST_REQ_TS
        if elapsed < NEWS_DELAY_SECONDS:
            time.sleep(NEWS_DELAY_SECONDS - elapsed)
        _LAST_REQ_TS = time.monotonic()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            items = data.get("items", [])
            avg = sum(it.get("views", 0) for it in items) / max(1, PAGEVIEW_WINDOW_DAYS)
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                avg = 0.0
                break
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(1.5 * (2**attempt))
                continue
            avg = 0.0
            break
        except (urllib.error.URLError, OSError):
            if attempt < 2:
                time.sleep(1.0)
                continue
            avg = 0.0
            break

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"title": title, "avg_daily_views": round(avg, 2)}), encoding="utf-8")
    os.replace(tmp, cache_path)
    return avg


def _fetch_revision_as_of(title: str, day: str) -> dict | None:
    """Fetch a Wikipedia article's revision as of end of `day` and extract ONLY sentences dated to `day`."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", title)[:120]
    cache_path = NEWS_CACHE_DIR / "revs_dated" / day / f"{safe}.json"
    if cache_path.exists():
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if data.get("revid") else None

    res = _wp_get(
        {
            "action": "query",
            "titles": title,
            "prop": "revisions|info",
            "rvprop": "ids|timestamp|content",
            "rvslots": "main",
            "rvstart": f"{day}T23:59:59Z",
            "rvdir": "older",
            "rvlimit": 1,
            "inprop": "url",
            "redirects": 1,
            "format": "json",
        }
    )
    pages = res.get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    revs = page.get("revisions") or []
    if "missing" in page or not revs:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps({"revid": None}), encoding="utf-8")
        return None
    rev = revs[0]
    raw_wt = rev.get("slots", {}).get("main", {}).get("*", "")
    # Strip infoboxes, templates, and tables from the full revision BEFORE sentence extraction.
    stripped = _strip_tables(_strip_templates(re.sub(r"<ref[^>]*>.*?</ref>", "", re.sub(r"<!--.*?-->", "", raw_wt, flags=re.DOTALL), flags=re.DOTALL)))
    dated_sentences = []
    seen_s = set()
    for line in stripped.splitlines():
        s_line = line.strip()
        if not s_line or s_line.startswith(("=", "|", "!", "{", "}", "[[Category:", "[[File:", "[[Image:")):
            continue
        cleaned_line = _clean_wikitext(s_line)
        for sent in re.split(r"(?<=[.!?])\s+", cleaned_line):
            sent = sent.strip()
            if _is_clean_dated_sentence(sent, day) and sent.lower() not in seen_s:
                seen_s.add(sent.lower())
                dated_sentences.append(sent)
    info = {
        "title": page.get("title", title),
        "url": page.get("fullurl") or (WIKI_ROOT + urllib.parse.quote(page.get("title", title).replace(" ", "_"))),
        "revid": rev["revid"],
        "timestamp": rev["timestamp"],
        "dated_sentences": dated_sentences[:8],
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, cache_path)
    return info


HEADLINE_SCHEMA = {
    "type": "object",
    "properties": {
        "headlines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "idx": {"type": "integer"},
                    "headline": {"type": "string"},
                },
                "required": ["idx", "headline"],
            },
        }
    },
    "required": ["headlines"],
}


def _generate_headlines(entries: list[str], day: str) -> list[str]:
    """Generate a short headline (max 10 words) from each dated entry alone (cached via llm.generate_json)."""
    if not entries:
        return []
    items = "\n".join(f"{i}: {txt}" for i, txt in enumerate(entries))
    prompt = (
        f"Write a short journalistic headline (STRICTLY 4 to 10 words) for each {day} news entry below.\n"
        f"Rules:\n"
        f"- ALWAYS name the primary subject (person, country, team, artist, or title word) from the entry so the headline is specific and informative.\n"
        f"- Summarize ONLY the core event; omit secondary details (numbers, venues, studios, directors, record labels, or secondary names) so those stay exclusive to the full article.\n"
        f"- Max 10 words per headline.\n\n"
        + items
    )
    res = generate_json(prompt, HEADLINE_SCHEMA, model=CREATOR_MODEL, temperature=0.1, repeat=0)
    by_idx = {h["idx"]: h["headline"] for h in res.get("headlines", [])}
    out = []
    for i, txt in enumerate(entries):
        raw_h = re.sub(r"\s+", " ", by_idx.get(i, "")).strip()
        if not raw_h:
            raw_h = txt
        words = raw_h.split()[:10]
        out.append(" ".join(words))
    return out


class WikipediaNewsSource(NewsSource):
    """Fetches dated news from Wikipedia Portal:Current_events and 2026/2027 topic pages."""

    def fetch_day(self, day: str) -> list[dict]:
        day_obj = date.fromisoformat(day)
        raw_entries = _parse_portal_day(day_obj)
        for page, topic, subtopic in _topic_pages_for_day(day_obj):
            raw_entries.extend(_parse_topic_page_day(page, day_obj, topic, subtopic))

        # Deduplicate by event_text; keep wrestling out unless sports has < 5 entries.
        seen_events = set()
        by_topic: dict[str, list[dict]] = {t: [] for t in TOPICS}
        for entry in raw_entries:
            key = entry["event_text"][:100].lower()
            if key in seen_events:
                continue
            seen_events.add(key)
            by_topic[entry["topic"]].append(entry)
        if len(by_topic["sports"]) < 5:
            for entry in _parse_topic_page_day(f"{day_obj.year}_in_professional_wrestling", day_obj, "sports", "sport"):
                key = entry["event_text"][:100].lower()
                if key not in seen_events:
                    seen_events.add(key)
                    by_topic[entry["topic"]].append(entry)

        candidates = []
        for t in TOPICS:
            t_list = sorted(by_topic[t], key=lambda e: e.get("is_disaster", False))
            candidates.extend(t_list[:30])

        docs = []
        used_urls = set()
        ranked_views = []
        for entry in candidates:
            best_info = None
            best_avg = -1.0
            for lnk in entry["links"][:3]:
                if _is_year_article_mismatch(lnk, day_obj):
                    continue
                cand_info = _fetch_revision_as_of(lnk, day)
                if not cand_info or _is_year_article_mismatch(cand_info["title"], day_obj):
                    continue
                if cand_info["url"] in used_urls:
                    continue
                avg = _fetch_pageviews_before(cand_info["title"], day)
                if avg > best_avg:
                    best_avg = avg
                    best_info = cand_info
            if not best_info:
                continue
            url = best_info["url"]
            used_urls.add(url)
            ranked_views.append(
                {
                    "topic": entry["topic"],
                    "title": best_info["title"],
                    "avg_daily_views": round(best_avg, 1),
                }
            )
            docs.append(
                {
                    "title": "",
                    "event_text": entry["event_text"],
                    "url": url,
                    "published_date": day,
                    "revision_id": best_info["revid"],
                    "revision_timestamp": best_info["timestamp"],
                    "avg_daily_views": round(best_avg, 1),
                    "topic": entry["topic"],
                    "subtopic": entry["subtopic"],
                    "is_disaster": entry["is_disaster"],
                    "article_title": best_info["title"],
                    "body": [entry["event_text"]] + best_info["dated_sentences"],
                }
            )

        # Rank by non-disaster, then highest pre-date Wikimedia pageviews; drop nothing for low views.
        final_docs = []
        for t in TOPICS:
            t_docs = [d for d in docs if d["topic"] == t]
            t_docs.sort(key=lambda d: (d["is_disaster"], -d["avg_daily_views"]))
            final_docs.extend(t_docs[:15])
        docs = final_docs

        filter_path = NEWS_CACHE_DIR / f"{day}_pageviews.json"
        filter_path.parent.mkdir(parents=True, exist_ok=True)
        filter_path.write_text(
            json.dumps(
                {"mode": "ranking_only", "preferred_threshold": PAGEVIEW_MIN_DAILY_AVG, "ranked": sorted(ranked_views, key=lambda x: -x["avg_daily_views"])},
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        counts = {t: sum(1 for d in docs if d["topic"] == t) for t in TOPICS}
        if min(counts.values()) < 3 or len(docs) < 12:
            raise ValueError(
                f"Insufficient eligible coverage on {day}: {counts} (total={len(docs)})"
            )

        headlines = _generate_headlines([d["event_text"] for d in docs], day)
        for doc, hl in zip(docs, headlines):
            doc["title"] = hl
        return docs


def get_news_source() -> NewsSource:
    return WikipediaNewsSource()


def load(day: str, source: NewsSource | None = None) -> list[dict]:
    """Load cached dated news for `day` or fetch via `source`."""
    path = NEWS_CACHE_DIR / f"{day}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    src = source or get_news_source()
    docs = src.fetch_day(day)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(docs, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return docs
