"""Use Claude to turn free-form headlines into (artist, track/album) picks."""

import anthropic
from pydantic import BaseModel

from .step1_feeds import Article

SYSTEM_PROMPT = """You read headlines and blurbs from indie music publications and pick out new music for a discovery playlist.

For each article that features a specific new or recent release (single, album, EP, music video), return the artist and the track and/or album title, copied exactly as written.
An article may give several picks when it spotlights several new artists by name (for example a new-artist roundup); give those with just the artist if no title is named.
Skip articles that are not about a new release: business or legal news, tour or festival announcements, reissues and anniversary editions, obituaries, year-end or best-of lists, podcasts, live and concert reviews.
Pitchfork track reviews leave the artist out of the title: read it from the URL slug or the blurb.
Set panned to true only when the article clearly describes the release very negatively (a scathing review or a low score); mixed or lukewarm coverage is false.
article_index is the number in brackets before the article."""


class Pick(BaseModel):
    article_index: int
    artist: str
    track: str | None
    album: str | None
    panned: bool


class Picks(BaseModel):
    picks: list[Pick]


def extract_picks(client: anthropic.Anthropic, model: str, articles: list[Article]) -> tuple[list[tuple[Article, Pick]], int, int]:
    """One request per batch of articles. Returns (article, pick) pairs plus input/output token counts."""
    listing = "\n".join(f"[{i}] {a.title} | {a.summary} | {a.link}" for i, a in enumerate(articles))
    response = client.messages.parse(
        model=model,
        max_tokens=8000,
        system=SYSTEM_PROMPT,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": listing}],
        output_format=Picks,
    )
    usage = response.usage.input_tokens, response.usage.output_tokens
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise RuntimeError(f"Claude stopped early ({response.stop_reason})")
    pairs = [
        (articles[p.article_index], p)
        for p in response.parsed_output.picks
        if 0 <= p.article_index < len(articles)
    ]
    return pairs, *usage
