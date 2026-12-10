"""Read publication RSS/Atom feeds into plain Article records."""

import html
import re
from dataclasses import dataclass
from datetime import datetime, timezone

import feedparser

USER_AGENT = "Mozilla/5.0 (compatible; DeanscoverWeekly/1.0)"


@dataclass
class Article:
    source: str
    title: str
    summary: str
    link: str


def clean_text(raw: str | None, limit: int) -> str:
    """Strip HTML tags and entities, collapse whitespace, cut to `limit` characters."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def published_at(entry) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime(*parsed[:6], tzinfo=timezone.utc) if parsed else None


def fetch_articles(source: str, feed_url: str, since: datetime) -> list[Article]:
    """Return the feed's articles published after `since` (undated ones are kept)."""
    feed = feedparser.parse(feed_url, agent=USER_AGENT)
    if feed.get("status", 200) >= 400 or (feed.bozo and not feed.entries):
        raise RuntimeError(f"HTTP {feed.get('status', '?')}: {feed.get('bozo_exception', '')}")
    return [
        Article(
            source=source,
            title=clean_text(entry.get("title"), 200),
            summary=clean_text(entry.get("summary"), 400),
            link=entry.get("link", ""),
        )
        for entry in feed.entries
        if (published_at(entry) or since) >= since
    ]
