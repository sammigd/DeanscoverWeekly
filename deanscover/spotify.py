"""Spotify helpers: sign-in, what you already know, track lookup, playlist creation."""

import re

import spotipy
from spotipy.oauth2 import SpotifyOAuth

SCOPES = "playlist-read-private playlist-modify-private playlist-modify-public user-follow-read user-top-read"


def connect() -> spotipy.Spotify:
    """Reads SPOTIPY_CLIENT_ID / SECRET / REDIRECT_URI from the environment; opens a browser the first time."""
    return spotipy.Spotify(auth_manager=SpotifyOAuth(scope=SCOPES, cache_path=".spotify_cache"))


def normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower().removeprefix("the "))


def song_key(track: dict) -> str:
    """Same song across releases (single vs. album version) gets the same key; Spotify IDs differ."""
    return f"{normalize(track['artists'][0]['name'])}:{normalize(track['name'])}"


def has_artist(item: dict, artist: str) -> bool:
    return any(normalize(a["name"]) == normalize(artist) for a in item["artists"])


def known_artist_ids(sp: spotipy.Spotify) -> set[str]:
    """IDs of artists you follow, plus your top artists across all time ranges."""
    ids: set[str] = set()
    page = sp.current_user_followed_artists(limit=50)["artists"]
    while page:
        ids |= {a["id"] for a in page["items"]}
        page = sp.next(page)["artists"] if page["next"] else None
    for term in ("short_term", "medium_term", "long_term"):
        ids |= {a["id"] for a in sp.current_user_top_artists(limit=50, time_range=term)["items"]}
    return ids


def search(sp: spotipy.Spotify, query: str, kind: str, artist: str) -> list[dict]:
    """Search results of `kind` (track/album/artist) that are credited to `artist`."""
    items = sp.search(q=query, type=kind, limit=5)[f"{kind}s"]["items"]
    if kind == "artist":
        return [i for i in items if normalize(i["name"]) == normalize(artist)]
    return [i for i in items if has_artist(i, artist)]


def first_track(sp: spotipy.Spotify, album_id: str) -> dict | None:
    tracks = sp.album_tracks(album_id, limit=1)["items"]
    return tracks[0] if tracks else None


def latest_release_track(sp: spotipy.Spotify, artist_id: str) -> dict | None:
    releases = sp.artist_albums(artist_id, include_groups="album,single", limit=10)["items"]
    newest = max(releases, key=lambda r: r["release_date"], default=None)
    return first_track(sp, newest["id"]) if newest else None


def find_track(sp: spotipy.Spotify, artist: str, track: str | None, album: str | None) -> dict | None:
    """Best Spotify track for a pick: the named track, else the album's opener, else the artist's newest release."""
    if track and (hits := search(sp, f'track:"{track}" artist:"{artist}"', "track", artist)):
        return hits[0]
    if album and (hits := search(sp, f'album:"{album}" artist:"{artist}"', "album", artist)):
        return first_track(sp, hits[0]["id"])
    if not track and not album and (hits := search(sp, f'artist:"{artist}"', "artist", artist)):
        return latest_release_track(sp, hits[0]["id"])
    return None


def find_own_playlist(sp: spotipy.Spotify, name: str) -> dict | None:
    me = sp.current_user()["id"]
    page = sp.current_user_playlists(limit=50)
    while page:
        for playlist in page["items"]:
            if playlist and playlist["name"] == name and playlist["owner"]["id"] == me:
                return playlist
        page = sp.next(page) if page["next"] else None
    return None


def save_playlist(sp: spotipy.Spotify, name: str, description: str, uris: list[str], public: bool) -> str:
    """Create the playlist, or overwrite your existing one of the same name. Returns its URL."""
    description = description[:300]
    playlist = find_own_playlist(sp, name)
    if playlist:
        sp.playlist_change_details(playlist["id"], description=description)
        sp.playlist_replace_items(playlist["id"], uris[:100])
    else:
        playlist = sp.current_user_playlist_create(name, public=public, description=description)
        sp.playlist_add_items(playlist["id"], uris[:100])
    for start in range(100, len(uris), 100):
        sp.playlist_add_items(playlist["id"], uris[start:start + 100])
    return playlist["external_urls"]["spotify"]
