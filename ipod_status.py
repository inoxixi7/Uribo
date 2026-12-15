"""Where each song of the music library stands with the connected iPod.

A song counts as on the iPod when the iPod has a music track of the same title and artist, compared the way the
duplicate check before a send compares them. While a send runs, and until its summary is closed, the songs of
that batch carry what happened to them instead: waiting, being sent, just sent, skipped or failed.
"""

import os
from pathlib import Path

from duplicates import _norm
from i18n import tr
from library import is_music

ON = "on"  # already on the iPod
WAITING = "waiting"
SENDING = "sending"
SENT = "sent"
SKIPPED = "skipped"
FAILED = "failed"

LABELS = {
    ON: "✓ 已有",
    WAITING: "等待传输",
    SENDING: "↑ 传输中",
    SENT: "✓ 刚传入",
    SKIPPED: "已有 · 跳过",
    FAILED: "✕ 失败",
}
NOT_THERE = "—"
THERE = frozenset({ON, SENT, SKIPPED})  # what an album's badge counts


def path_key(path):
    """One spelling of a file's path, so a song read for a send and the same song in the library meet."""
    return os.path.normcase(os.path.realpath(str(path)))


def _song(title, artist):
    return _norm(title), _norm(artist)


class OnIpod:
    """The music on one iPod, by title and artist."""

    def __init__(self, snapshot):
        self.keys = {_song(t.title, t.artist) for t in snapshot.tracks if t.title and is_music(t)}

    def has(self, track):
        """Whether a LocalTrack of the library is on the iPod (its artist, or failing that its album artist)."""
        title = track.title
        return any(_song(title, artist) in self.keys for artist in {track.artist, track.album_artist} if artist) \
            or (not track.artist and not track.album_artist and _song(title, "") in self.keys)


def state(track, on_ipod, live):
    """Where a LocalTrack stands: one of the states above, or None when the iPod does not have it.

    live maps path_key() of the songs in the running (or just finished) send to their state."""
    if live:
        now = live.get(path_key(track.path))
        if now is not None:
            return now
    if on_ipod is not None and on_ipod.has(track):
        return ON
    return None


def label(value):
    return tr(LABELS[value]) if value else NOT_THERE


def badge(tracks, on_ipod, live):
    """The text on an album's cover: ✓ 在 iPod when all its songs are there, ✓ n/total when some are, else None."""
    if on_ipod is None or not tracks:
        return None
    there = sum(1 for t in tracks if state(t, on_ipod, live) in THERE)
    if not there:
        return None
    return tr("✓ 在 iPod") if there == len(tracks) else f"✓ {there}/{len(tracks)}"


def keys_of(batch):
    """path_key() of each song key of a batch that is a file (a CUE track is not one)."""
    return {key: path_key(key) for key in batch if isinstance(key, (str, Path))}
