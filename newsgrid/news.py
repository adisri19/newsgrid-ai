"""Public Guardian archive reader. Cache is private to the local run."""

import html
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = "https://www.theguardian.com"
SECTIONS = {
    "sports": ["sport", "football"],
    "entertainment": ["film", "music"],
    "current_affairs": ["business", "technology"],
}


def fetch(url):
    for delay in (0, 1):
        time.sleep(delay)
        result = subprocess.run(
            ["curl", "-fsSL", "--max-time", "18", url], check=False, capture_output=True
        )
        if not result.returncode:
            return result.stdout.decode("utf8", "replace")
    print("Unavailable", url, result.stderr.decode().strip(), file=sys.stderr)
    return ""


def article(pair):
    url, topic = pair
    page = fetch(url)
    try:
        canonical = re.search(r'<link rel="canonical" href="([^"]+)"', page)[1]
        stamp = re.search(r'"datePublished":"([^"]+)"', page)[1]
        title = html.unescape(
            re.search(r'property="og:title" content="([^"]+)"', page)[1]
        )
        body = page.split("article-body-viewer-selector", 1)[1].split("</article>")[0]
    except (IndexError, TypeError):
        return
    paragraphs = [
        html.unescape(re.sub("<[^>]+>", "", p)).strip()
        for p in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.DOTALL)
    ]
    paragraphs = [
        p
        for p in paragraphs
        if p and not p.startswith(("Sign up", "Explore more", "Share"))
    ]
    if canonical != url or len(" ".join(paragraphs)) < 450 or len(paragraphs) < 3:
        return
    day = datetime.fromisoformat(stamp).astimezone(ZoneInfo("Europe/London")).date()
    return {
        "title": title,
        "url": url,
        "published_date": str(day),
        "timestamp": stamp,
        "topic": topic,
        "body": paragraphs,
    }


def load(day):
    path = Path(".cache") / (day + ".json")
    if path.exists():
        return json.loads(path.read_text())
    slug = date.fromisoformat(day).strftime("%Y/%b/%d").lower()
    with ThreadPoolExecutor(5) as pool:
        pairs = []
        for topic, sections in SECTIONS.items():
            urls = [f"{ROOT}/{s}/{slug}/all" for s in sections]
            groups = []
            for section, page in zip(sections, pool.map(fetch, urls)):
                links = re.findall(f'href="({ROOT}/{section}/{slug}/[a-z0-9-]+)"', page)
                groups.append(
                    list(
                        dict.fromkeys(
                            u
                            for u in links
                            if not re.search(
                                "obituary|letters-|dead-at|dies-|quiz-|picture[s]?-", u
                            )
                        )
                    )
                )
            choices = [g[i] for i in range(9) for g in groups if i < len(g)]
            pairs.extend((u, topic) for u in choices[:9])
        docs = [d for d in pool.map(article, pairs) if d and d["published_date"] == day]
    counts = [sum(d["topic"] == t for d in docs) for t in SECTIONS]
    print(day, counts, flush=True)
    if min(counts) < 1 or len(docs) < 10:
        raise ValueError(f"Insufficient verified coverage on {day}: {counts}")
    path.parent.mkdir(exist_ok=True)
    path.with_suffix(".tmp").write_text(json.dumps(docs))
    path.with_suffix(".tmp").replace(path)
    return docs


if __name__ == "__main__":
    for day in sys.argv[1:]:
        load(day)
