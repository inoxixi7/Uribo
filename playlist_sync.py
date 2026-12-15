"""A library playlist sent to an iPod that already has one of the same name.

Three ways, chosen on the sheet or set once in 设置 › 传输 › 同名歌单:
  overwrite: the iPod's playlist becomes the library's, in its order; songs the library list no longer has
             leave the playlist (they stay on the iPod);
  append:    the iPod's playlist keeps what it has and its order; the library's songs it lacks go at the end;
  new:       another playlist, named 「name 2」, as before.
The songs are sent as any other batch; the playlist is then arranged in one more write, as for a playlist
file's order (transfer.apply_playlist_order).
"""

from dataclasses import dataclass

from library import editable_playlist, order_playlist, playlist_edit

# The default in 设置 › 传输 › 同名歌单. ask shows the choice on the sheet each time.
SAME_LIST = {
    "ask": "每次询问",
    "overwrite": "覆盖，和资料库保持一致",
    "append": "只补上新歌",
    "new": "另建一个新歌单",
}
DEFAULT_SAME_LIST = "ask"


@dataclass(frozen=True)
class SyncPlaylist:
    """The target of a send that ends in the iPod playlist playlist_id, as mode (overwrite or append) says."""
    playlist_id: int
    name: str
    mode: str


def same_name_playlist(snapshot, name):
    """The iPod's ordinary playlist called name (ignoring case and the spaces around it), or None."""
    if snapshot is None:
        return None
    wanted = name.strip().casefold()
    return next((p for p in snapshot.playlists
                 if editable_playlist(p) and (p.name or "").strip().casefold() == wanted), None)


def sent_track_ids(snapshot, order, locations, match_existing):
    """The iPod track of each source in order (repeats kept): the one it became, or the one the iPod
    already had (skipped or replaced). Sources that failed are left out."""
    by_location = {t.metadata.location: t.track_id for t in snapshot.tracks if t.metadata.location}
    known = {t.track_id for t in snapshot.tracks}
    ids = []
    for key in order:
        track = by_location.get(locations[key]) if key in locations else None
        if track is None and key in match_existing and match_existing[key] in known:
            track = match_existing[key]
        if track is not None:
            ids.append(track)
    return ids


def synced(snapshot, playlist_id, track_ids, mode):
    """snapshot with the playlist made as mode says from track_ids (the library list's songs, in order)."""
    playlist = next((p for p in snapshot.playlists if p.playlist_id == playlist_id), None)
    if playlist is None:
        return snapshot
    if mode == "append":
        have = set(playlist.track_ids)
        extra = [i for i in dict.fromkeys(track_ids) if i not in have]
        return playlist_edit(snapshot, extra, playlist_id=playlist_id) if extra else snapshot
    # overwrite: the listed songs first, in order, then whatever else it held goes
    arranged = order_playlist(snapshot, playlist_id, track_ids)
    playlist = next(p for p in arranged.playlists if p.playlist_id == playlist_id)
    known = {t.track_id for t in arranged.tracks}
    keep = len([i for i in track_ids if i in known])
    leaving = [e.entry_id for e in playlist.entries[keep:]]
    if not leaving:
        return arranged
    return playlist_edit(arranged, (), playlist_id=playlist_id, remove=True, entry_ids=leaving)


def preview(playlist, order, match_existing):
    """(songs that would leave the playlist on overwrite, songs append adds at its end) for the sheet, before
    anything is sent: a source whose song the iPod does not have, or has outside the playlist, is new to it."""
    held = set(playlist.track_ids)
    sources = list(dict.fromkeys(order))
    there = {match_existing.get(key) for key in sources}
    added = sum(1 for key in sources if match_existing.get(key) not in held)
    leaving = len([i for i in dict.fromkeys(playlist.track_ids) if i not in there])
    return leaving, added
