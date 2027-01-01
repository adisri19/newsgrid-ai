"""Openly licensed Wikipedia news source behind a swappable NewsSource interface."""

import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from .config import NEWS_CACHE_DIR, NEWS_DELAY_SECONDS, SUBTOPICS, TOPICS

WIKI_API = "https://en.wikipedia.org/w/api.php"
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
        (f"{season}_UEFA_Champions_League", "sports", "football"),
        (f"{season}_Indian_Super_League", "sports", "football"),
        (f"International_cricket_in_{season}", "sports", "cricket"),
        (f"{season}_Big_Bash_League_season", "sports", "cricket"),
        (f"{season}_Vijay_Hazare_Trophy", "sports", "cricket"),
        (f"{season}_NBA_season", "sports", "sport"),
        (f"{season}_NHL_season", "sports", "sport"),
        (f"{season}_EuroLeague", "sports", "sport"),
        (f"{season}_FIS_Alpine_Ski_World_Cup", "sports", "sport"),
        (f"{y}_BWF_World_Tour", "sports", "sport"),
        (f"{y}_NFL_season", "sports", "sport"),
        (f"{y}_in_professional_wrestling", "sports", "sport"),
        (f"{y}_in_film", "entertainment", "film"),
        (f"List_of_American_films_of_{y}", "entertainment", "film"),
        (f"List_of_Hindi_films_of_{y}", "entertainment", "film"),
        (f"List_of_Tamil_films_of_{y}", "entertainment", "film"),
        (f"List_of_{y}_albums_({half})", "entertainment", "music"),
        (f"{y}_in_American_music", "entertainment", "music"),
        (f"{y}_in_British_music", "entertainment", "music"),
        (f"{y}_in_South_Korean_music", "entertainment", "music"),
        (f"{y}_in_Japanese_music", "entertainment", "music"),
        (f"{y}_in_American_television", "entertainment", "celebrity"),
        (f"{y}_in_British_television", "entertainment", "celebrity"),
        (f"{y}_in_anime", "entertainment", "film"),
        (f"{y}_in_video_games", "entertainment", "celebrity"),
        (f"{y}_in_India", "current_affairs", "politics"),
        (f"{y}_in_the_United_States", "current_affairs", "politics"),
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


def _clean_wikitext(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^/]*/>", "", text)
    text = _strip_templates(text)
    # Strip wikitable cell attributes like style="text-align:left" | or colspan=4 |
    text = re.sub(r'\b(?:style|class|scope|colspan|rowspan|align|width)\s*=\s*(?:"[^"]*"|\S+)\s*\|?', "", text, flags=re.IGNORECASE)
    # Strip external links [https://... label] -> label, [https://...] -> ""
    text = re.sub(r"\[https?://\S+\s+([^\]]+)\]", r"\1", text)
    text = re.sub(r"\[https?://\S+\]", "", text)
    # Replace [[Target|Label]] -> Label, [[Target]] -> Target
    text = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"'{2,}", "", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip(" *–—:-|")
    return text.strip()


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
        if len(clean) < 35 or not links:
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


def _parse_topic_page_day(page: str, day_obj: date, topic: str, subtopic: str) -> list[dict]:
    wt = _fetch_wikitext_cached(page)
    if not wt:
        return []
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
                if len(clean) >= 25 and links:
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

    # Also parse wikitable rows (handling rowspan on date cells and <br> in dates).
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
            if len(clean) < 25 or not links:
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


def _fetch_revision_as_of(title: str, day: str) -> dict | None:
    """Fetch a Wikipedia article's revision as of the end of `day` (YYYY-MM-DDT23:59:59Z)."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", title)[:120]
    cache_path = NEWS_CACHE_DIR / "revs" / day / f"{safe}.json"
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
    lead = raw_wt.split("\n==", 1)[0]
    cleaned_paras = []
    for block in lead.split("\n\n"):
        c = _clean_wikitext(block)
        if len(c) >= 60 and not c.startswith(("{|", "|", "!", "File:", "Image:")):
            cleaned_paras.append(c)
    info = {
        "title": page.get("title", title),
        "url": page.get("fullurl") or (WIKI_ROOT + urllib.parse.quote(page.get("title", title).replace(" ", "_"))),
        "revid": rev["revid"],
        "timestamp": rev["timestamp"],
        "paragraphs": cleaned_paras[:5],
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, cache_path)
    return info


class WikipediaNewsSource(NewsSource):
    """Fetches dated news from Wikipedia Portal:Current_events and 2026/2027 topic pages."""

    def fetch_day(self, day: str) -> list[dict]:
        day_obj = date.fromisoformat(day)
        raw_entries = _parse_portal_day(day_obj)
        for page, topic, subtopic in _topic_pages_for_day(day_obj):
            raw_entries.extend(_parse_topic_page_day(page, day_obj, topic, subtopic))

        # Deduplicate by event_text and balance across topics (non-disaster first).
        seen_events = set()
        by_topic: dict[str, list[dict]] = {t: [] for t in TOPICS}
        for entry in raw_entries:
            key = entry["event_text"][:100].lower()
            if key in seen_events:
                continue
            seen_events.add(key)
            by_topic[entry["topic"]].append(entry)
        candidates = []
        for t in TOPICS:
            t_list = sorted(by_topic[t], key=lambda e: e.get("is_disaster", False))
            candidates.extend(t_list[:14])

        docs = []
        used_urls = set()
        for entry in candidates:
            page_info = None
            for lnk in entry["links"][:2]:
                cand_info = _fetch_revision_as_of(lnk, day)
                if not cand_info or not cand_info["paragraphs"]:
                    continue
                if cand_info["url"] not in used_urls:
                    page_info = cand_info
                    break
            if not page_info:
                continue
            url = page_info["url"]
            used_urls.add(url)
            docs.append(
                {
                    "title": entry["event_text"],
                    "url": url,
                    "published_date": day,
                    "revision_id": page_info["revid"],
                    "revision_timestamp": page_info["timestamp"],
                    "topic": entry["topic"],
                    "subtopic": entry["subtopic"],
                    "is_disaster": entry["is_disaster"],
                    "article_title": page_info["title"],
                    "body": [entry["event_text"]] + page_info["paragraphs"],
                }
            )

        counts = {t: sum(1 for d in docs if d["topic"] == t) for t in TOPICS}
        if min(counts.values()) < 3 or len(docs) < 12:
            raise ValueError(f"Insufficient verified coverage on {day}: {counts} (total={len(docs)})")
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
