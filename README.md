# Deanscover Weekly

Reads indie music publications, picks out new releases. Each run replaces the tracks of one public playlist, [Deanscover Weekly](https://open.spotify.com/playlist/3kp5XkL5x0ZS4uWYwW3m0l), for friends to follow.

## How it works

1. **step1_feeds.py** reads each publication's RSS feed (sources live in `config.toml`).
2. **step2_extract.py** sends each publication's headlines to Claude Haiku in one request, which returns the artist and track or album for each new release.
3. **step3_spotify.py** finds each track on Spotify. It skips releases the publication panned and any song that was on an earlier week's report (artists can repeat). Songs per report are kept in `data/history.json`.
4. The playlist description lists how many tracks came from each publication. `reports/archive.md` lists every song ever added (date, publication, artist, song).

## Setup (once)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
```

- **Spotify:** create an app at https://developer.spotify.com/dashboard. Add the redirect URI `http://127.0.0.1:8888/callback`, then put the client ID and secret in `.env`.
- **Claude:** put an API key in `.env`, or run `ant auth login`.

## Run

```bash
.venv/bin/python -m deanscover            # create this week's playlist
.venv/bin/python -m deanscover --dry-run  # preview only: writes the report, no playlist
```

The first run opens a browser so you can approve Spotify access.

## Customize

Edit `config.toml`: add or remove sources, change the time window, the track limits, or the model.

## Weekly schedule

Runs every Friday at 10:00 (or on wake, if the Mac was asleep) and skips itself if a playlist was made in the last 6 days. Output goes to `logs/weekly.log`.

```bash
# install
cp com.deanscover.weekly.plist ~/Library/LaunchAgents/ && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.deanscover.weekly.plist
# uninstall
launchctl bootout gui/$(id -u)/com.deanscover.weekly && rm ~/Library/LaunchAgents/com.deanscover.weekly.plist
```
