"""Deanscover Weekly: scan indie publications, update the shared Spotify playlist of music you don't know yet.

Usage:  python -m deanscover [--dry-run]
"""

import argparse
import json
import tomllib
from collections import Counter
from itertools import zip_longest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from . import step3_spotify as spotify
from .step2_extract import extract_picks
from .step1_feeds import fetch_articles

ROOT = Path(__file__).resolve().parent.parent
HISTORY_FILE = ROOT / "data" / "history.json"
REPORTS_DIR = ROOT / "reports"
ARCHIVE_FILE = REPORTS_DIR / "archive.md"
PLAYLIST_PREFIX = "Deanscover Weekly "
SHARED_PLAYLIST = "Deanscover Weekly"  # one public playlist friends follow; its tracks are replaced each week


def load_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def gather_picks(config: dict) -> list:
    """Fetch every source and ask Claude for picks; a failing source is reported and skipped."""
    settings = config["settings"]
    since = datetime.now(timezone.utc) - timedelta(days=settings["days_back"])
    client = anthropic.Anthropic()
    picks, tokens_in, tokens_out = [], 0, 0
    for source in config["sources"]:
        try:
            articles = [a for url in source["feeds"] for a in fetch_articles(source["name"], url, since)]
            found, used_in, used_out = extract_picks(client, settings["model"], articles) if articles else ([], 0, 0)
        except Exception as error:  # one broken source should not stop the run
            print(f"  ! {source['name']}: skipped ({error})")
            continue
        print(f"  {source['name']}: {len(articles)} articles -> {len(found)} picks")
        picks += found
        tokens_in, tokens_out = tokens_in + used_in, tokens_out + used_out
    print(f"Claude usage: {tokens_in:,} input / {tokens_out:,} output tokens")
    return picks


def days_since_last_report(history: dict[str, list[dict]], today: date) -> int | None:
    dates = [date.fromisoformat(name.removeprefix(PLAYLIST_PREFIX)) for name in history]
    return (today - max(dates)).days if dates else None


def earlier_songs(history: dict[str, list[dict]], name: str) -> set[str]:
    """Song keys on every report other than `name`, so re-running the same day doesn't exclude itself."""
    return {song["key"] for report, songs in history.items() if report != name for song in songs}


def take_turns(groups: list[list], limit: int) -> list:
    """Round-robin across groups (one from each, then a second from each...) up to `limit` items."""
    return [item for row in zip_longest(*groups) for item in row if item is not None][:limit]


def match_tracks(sp, picks: list, settings: dict, used: set[str]) -> list[dict]:
    """Look up each pick on Spotify, dropping panned releases, used songs and (optionally) known artists.
    If more than max_tracks remain, sources take turns so each loses tracks evenly. Prints why picks were dropped."""
    known = spotify.known_artist_ids(sp) if settings["skip_known_artists"] else set()
    used = set(used)
    by_source, dropped = {}, Counter()
    for article, pick in picks:
        if pick.panned:
            dropped["panned by the publication"] += 1
            continue
        track = spotify.find_track(sp, pick.artist, pick.track, pick.album)
        if not track:
            dropped["not found on Spotify"] += 1
        elif spotify.song_key(track) in used:
            dropped["duplicate, or on an earlier report"] += 1
        elif any(a["id"] in known for a in track["artists"]):
            dropped["artist you already follow or play"] += 1
        else:
            used.add(spotify.song_key(track))
            by_source.setdefault(article.source, []).append({"track": track, "article": article})
    eligible = sum(len(tracks) for tracks in by_source.values())
    chosen = take_turns(list(by_source.values()), settings["max_tracks"])
    if eligible > len(chosen):
        dropped["playlist full (max_tracks)"] = eligible - len(chosen)
    for reason, count in dropped.most_common():
        print(f"  dropped {count}: {reason}")
    return chosen


def describe(chosen: list[dict], day: date) -> str:
    counts = Counter(c["article"].source for c in chosen)
    sources = ", ".join(f"{name} ({n})" for name, n in counts.most_common())
    return f"New music found in indie press, week of {day:%b %d, %Y}. Sources: {sources}."


def song_entry(chosen: dict) -> dict:
    """What history.json keeps per song: enough to skip repeats and rebuild the archive."""
    track, article = chosen["track"], chosen["article"]
    return {
        "key": spotify.song_key(track),
        "artist": ", ".join(a["name"] for a in track["artists"]),
        "song": track["name"],
        "source": article.source,
        "title": article.title,
        "link": article.link,
    }


def markdown_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    def cell(value) -> str:
        return str(value).replace("|", "\\|")
    return [
        "| " + " | ".join(headers) + " |",
        "|" + "---|" * len(headers),
        *("| " + " | ".join(cell(v) for v in row) + " |" for row in rows),
    ]


def write_markdown(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


def write_report(songs: list[dict], name: str, url: str) -> Path:
    """This week's songs and the articles they came from."""
    rows = [[n, s["song"], s["artist"], s["source"], f"[{s['title']}]({s['link']})"] for n, s in enumerate(songs, 1)]
    table = markdown_table(["#", "Song", "Artist", "Publication", "Article"], rows)
    return write_markdown(REPORTS_DIR / f"{name}.md", [f"# {name}", "", f"Playlist: {url}", "", *table])


def write_archive(history: dict[str, list[dict]]) -> Path:
    """Every song ever added, newest week first, rebuilt from history.json on each run."""
    rows = [
        [report.removeprefix(PLAYLIST_PREFIX), f"[{s['source']}]({s['link']})", s["artist"], s["song"]]
        for report in sorted(history, reverse=True)
        for s in history[report]
    ]
    table = markdown_table(["Date added", "Publication", "Artist", "Song"], rows)
    return write_markdown(ARCHIVE_FILE, ["# Deanscover Weekly archive", "", f"{len(rows)} songs.", "", *table])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="find tracks and write the report, but don't create the playlist")
    parser.add_argument("--if-due", action="store_true", help="skip if a report was made in the last 6 days (used by the weekly schedule)")
    args = parser.parse_args()

    today = date.today()
    name = f"{PLAYLIST_PREFIX}{today.isoformat()}"
    history = load_json(HISTORY_FILE, {})
    print(f"--- {datetime.now():%Y-%m-%d %H:%M} ---")
    if args.if_due and (days := days_since_last_report(history, today)) is not None and days < 7:
        print(f"Skipped: last report was {days} day(s) ago.")
        return

    load_dotenv(ROOT / ".env")
    config = tomllib.loads((ROOT / "config.toml").read_text())

    print("Scanning publications...")
    picks = gather_picks(config)

    print("Matching on Spotify...")
    sp = spotify.connect()
    chosen = match_tracks(sp, picks, config["settings"], earlier_songs(history, name))
    if not chosen:
        print("No new tracks found.")
        return

    url = "(dry run: playlist not created)"
    if not args.dry_run:
        uris, description = [c["track"]["uri"] for c in chosen], describe(chosen, today)
        url = spotify.save_playlist(sp, SHARED_PLAYLIST, f"Updated every Friday. {description}", uris, public=True)
    history[name] = [song_entry(c) for c in chosen]
    save_json(HISTORY_FILE, history)
    write_archive(history)
    print(f"{len(chosen)} tracks. Report: {write_report(history[name], name, url)}\n{url}")


if __name__ == "__main__":
    main()
