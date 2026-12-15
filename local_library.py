"""The music library on this computer: folders the user adds, scanned into songs, albums and artists, plus
playlists made here. Nothing here writes to the music files or to the iPod.

The library is kept in one JSON file next to the settings. A rescan reads only files whose size or time
changed, so a large collection rescans quickly. Playlist files (.m3u, .m3u8, .pls) found in the folders are
taken in as playlists the first time they are seen; after that the playlist here is the user's own and the
file is not read again.
"""

from dataclasses import asdict, dataclass, field, replace
import json
import os
from pathlib import Path
import tempfile
import time
import uuid

from mutagen import MutagenError
from PIL import Image

from audio_convert import READERS, source_audio, source_tags, tag_text
import diagnostics
from i18n import tr
from music_import import _folder_cover, _folder_tags, _track_numbers, picture_data, thumbnail
from playlist_files import PLAYLIST_SUFFIXES, read_playlist, unique_playlist_name
import system

VERSION = 1
AUDIO_SUFFIXES = frozenset(s for s in READERS if s not in (".cue", ".m4b"))
SKIP_DIRS = frozenset({"$recycle.bin", "system volume information", ".trash", ".trashes", "ipod_control"})


@dataclass(frozen=True)
class LocalTrack:
    path: str
    title: str
    artist: str = ""
    album: str = ""
    album_artist: str = ""
    track: int = 0
    disc: int = 0
    year: str = ""
    genre: str = ""
    duration: float = 0.0
    size: int = 0
    mtime: int = 0
    added: int = 0

    @property
    def album_key(self):
        """Songs with the same album title and album artist (or artist) are one album."""
        return ((self.album or "").casefold(), (self.album_artist or self.artist or "").casefold())

    @property
    def shown_artist(self):
        return self.artist or self.album_artist or tr("未知艺人")

    @property
    def shown_album(self):
        return self.album or tr("未知专辑")

    def matches(self, words):
        text = " ".join((self.title, self.artist, self.album, self.album_artist)).casefold()
        return all(w in text for w in words)


@dataclass(frozen=True)
class LocalAlbum:
    key: tuple
    title: str
    artist: str
    year: str
    tracks: tuple  # LocalTrack in disc and track order

    @property
    def cover_source(self):
        return self.tracks[0].path if self.tracks else None


@dataclass
class LocalPlaylist:
    uid: str
    name: str
    paths: list = field(default_factory=list)  # local files in order; a file may occur twice
    source: str = ""                           # the playlist file it was taken from, if any
    updated: int = 0


@dataclass
class LocalLibrary:
    roots: list = field(default_factory=list)
    files: list = field(default_factory=list)           # single files added outside the folders
    tracks: dict = field(default_factory=dict)          # path -> LocalTrack
    playlists: list = field(default_factory=list)       # LocalPlaylist
    seen_playlist_files: list = field(default_factory=list)
    scanned: int = 0

    # --- persistence -----------------------------------------------------------------------------------

    @classmethod
    def load(cls, path):
        try:
            raw = json.loads(Path(path).read_text("utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as exc:
            diagnostics.log.warning("读取本机音乐库失败，已从空库开始：%s", exc)
            return cls()
        if raw.get("version") != VERSION:
            return cls()
        known = set(LocalTrack.__dataclass_fields__)
        tracks = {}
        for item in raw.get("tracks", ()):
            try:
                track = LocalTrack(**{k: v for k, v in item.items() if k in known})
            except TypeError:
                continue
            tracks[track.path] = track
        playlists = [LocalPlaylist(uid=str(p.get("uid") or uuid.uuid4().hex), name=str(p.get("name") or ""),
                                   paths=[str(x) for x in p.get("paths", ())], source=str(p.get("source") or ""),
                                   updated=int(p.get("updated") or 0))
                     for p in raw.get("playlists", ()) if isinstance(p, dict)]
        return cls(roots=[str(r) for r in raw.get("roots", ())], files=[str(f) for f in raw.get("files", ())],
                   tracks=tracks, playlists=playlists,
                   seen_playlist_files=[str(s) for s in raw.get("seen_playlist_files", ())],
                   scanned=int(raw.get("scanned") or 0))

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = dict(version=VERSION, roots=self.roots, files=self.files, scanned=self.scanned,
                    tracks=[asdict(t) for t in sorted(self.tracks.values(), key=lambda t: t.path)],
                    playlists=[asdict(p) for p in self.playlists], seen_playlist_files=self.seen_playlist_files)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".local-library-",
                                         suffix=".json", delete=False) as out:
            json.dump(data, out, ensure_ascii=False, indent=0)
            temp = Path(out.name)
        os.replace(temp, path)

    # --- folders ---------------------------------------------------------------------------------------

    def add_root(self, folder):
        folder = str(Path(folder).expanduser().resolve())
        if any(_inside(folder, r) for r in self.roots):
            return False
        self.roots = [r for r in self.roots if not _inside(r, folder)] + [folder]
        return True

    def add_file(self, path):
        """A single audio file to keep in 音乐, read at the next scan. False when it is in already."""
        path = str(Path(path).expanduser().resolve())
        if path in self.files or any(_inside(path, r) for r in self.roots):
            return False
        self.files.append(path)
        return True

    def remove_root(self, folder):
        self.roots = [r for r in self.roots if r != folder]
        self.tracks = {p: t for p, t in self.tracks.items() if not _inside(p, folder) or p in self.files}

    @property
    def has_sources(self):
        """Whether there is anything to scan: a folder or a single file."""
        return bool(self.roots or self.files)

    # --- browsing --------------------------------------------------------------------------------------

    def songs(self, query=""):
        words = query.casefold().split()
        found = (t for t in self.tracks.values() if not words or t.matches(words))
        return sorted(found, key=lambda t: (t.title.casefold(), t.shown_artist.casefold()))

    def albums(self, query="", artist=None):
        words = query.casefold().split()
        groups = {}
        for track in self.tracks.values():
            groups.setdefault(track.album_key, []).append(track)
        found = []
        for key, tracks in groups.items():
            tracks.sort(key=lambda t: (t.disc or 1, t.track or 9999, t.title.casefold(), t.path))
            first = tracks[0]
            album = LocalAlbum(key, first.shown_album, first.album_artist or first.artist or tr("未知艺人"),
                               next((t.year for t in tracks if t.year), ""), tuple(tracks))
            if artist is not None and artist.casefold() not in {
                    (t.album_artist or t.artist or "").casefold() for t in tracks} | {
                    (t.artist or "").casefold() for t in tracks}:
                continue
            if words and not all(any(w in f"{t.title} {t.artist} {t.album} {t.album_artist}".casefold() for t in tracks)
                                 for w in words):
                continue
            found.append(album)
        return sorted(found, key=lambda a: (a.artist.casefold(), a.year, a.title.casefold()))

    def artists(self, query=""):
        words = query.casefold().split()
        counts = {}
        for track in self.tracks.values():
            name = track.album_artist or track.artist or tr("未知艺人")
            if words and not all(w in name.casefold() for w in words):
                continue
            counts[name] = counts.get(name, 0) + 1
        return sorted(counts.items(), key=lambda item: item[0].casefold())

    def artist_songs(self, artist):
        name = artist.casefold()
        return sorted((t for t in self.tracks.values()
                       if (t.album_artist or t.artist or tr("未知艺人")).casefold() == name),
                      key=lambda t: (t.album.casefold(), t.disc or 1, t.track or 9999, t.title.casefold()))

    # --- playlists -------------------------------------------------------------------------------------

    def playlist(self, uid):
        return next((p for p in self.playlists if p.uid == uid), None)

    def new_playlist(self, name, paths=(), source=""):
        name = _playlist_name(name)
        playlist = LocalPlaylist(uuid.uuid4().hex, unique_playlist_name(name, [p.name for p in self.playlists]),
                                 [str(p) for p in paths], source, int(time.time()))
        self.playlists.append(playlist)
        return playlist

    def rename_playlist(self, uid, name):
        playlist = self.playlist(uid)
        name = _playlist_name(name)
        if any(p.uid != uid and p.name.casefold() == name.casefold() for p in self.playlists):
            raise ValueError(tr("同名歌单已存在，请选择其他名称。"))
        playlist.name, playlist.updated = name, int(time.time())

    def delete_playlist(self, uid):
        self.playlists = [p for p in self.playlists if p.uid != uid]

    def add_to_playlist(self, uid, paths):
        playlist = self.playlist(uid)
        playlist.paths.extend(str(p) for p in paths)
        playlist.updated = int(time.time())

    def remove_from_playlist(self, uid, positions):
        playlist = self.playlist(uid)
        drop = set(positions)
        playlist.paths = [p for i, p in enumerate(playlist.paths) if i not in drop]
        playlist.updated = int(time.time())

    def move_in_playlist(self, uid, positions, step):
        """Move the entries at positions one place up (step -1) or down (+1). Returns their new positions."""
        playlist = self.playlist(uid)
        items = playlist.paths
        chosen = set(positions)
        order = range(1, len(items)) if step < 0 else range(len(items) - 2, -1, -1)
        for i in order:
            j = i + step
            if i in chosen and j not in chosen:
                items[i], items[j] = items[j], items[i]
                chosen.discard(i)
                chosen.add(j)
        playlist.updated = int(time.time())
        return sorted(chosen)

    def import_playlist_file(self, path):
        """Take in a playlist file as a new playlist. Returns (playlist, lines that named no file here)."""
        found = read_playlist(path)
        playlist = self.new_playlist(found.name, [str(p) for p in found.entries], source=str(Path(path).resolve()))
        return playlist, found.missing

    def export_playlist(self, uid, destination):
        """Write the playlist as UTF-8 M3U8 with paths relative to the file where possible."""
        playlist = self.playlist(uid)
        destination = Path(destination)
        lines = ["#EXTM3U", f"#PLAYLIST:{playlist.name}"]
        for entry in playlist.paths:
            track = self.tracks.get(entry)
            if track is not None:
                lines.append(f"#EXTINF:{round(track.duration)},{track.shown_artist} - {track.title}")
            try:
                lines.append(os.path.relpath(entry, destination.parent))
            except ValueError:  # another drive on Windows
                lines.append(entry)
        destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _inside(path, root):
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(root)]) == os.path.normcase(root)
    except ValueError:
        return False


def _playlist_name(value):
    name = (value or "").strip()
    if not name or len(name) > 128 or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError(tr("请输入 1 至 128 个字符的歌单名称。"))
    return name


def _number(text):
    head = (text or "").split("/")[0].strip()
    return int(head) if head.isdecimal() and len(head) <= 4 else 0


def read_track(path, stamp):
    """A LocalTrack from the file's tags, the folder name standing in for a missing artist or album."""
    audio = source_audio(path)
    tags = source_tags(audio)
    _, folder_artist, folder_album = _folder_tags(path)
    number = _track_numbers(tags)
    return LocalTrack(
        path=str(path), title=tag_text(tags, "title") or path.stem,
        artist=tag_text(tags, "artist") or tag_text(tags, "albumartist") or folder_artist,
        album=tag_text(tags, "album") or folder_album, album_artist=tag_text(tags, "albumartist"),
        track=number[0], disc=_number(tag_text(tags, "discnumber")), year=(tag_text(tags, "date") or "")[:4],
        genre=tag_text(tags, "genre"), duration=float(getattr(audio.info, "length", 0) or 0),
        size=stamp[0], mtime=stamp[1], added=int(time.time()))


def _walk(root, cancelled):
    audio, lists = [], []
    for folder, dirs, files in os.walk(root):
        if cancelled():
            break
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.casefold() not in SKIP_DIRS)
        for name in sorted(files):
            if name.startswith(".") or system.junk_file(name):
                continue
            suffix = os.path.splitext(name)[1].lower()
            if suffix in AUDIO_SUFFIXES:
                audio.append(Path(folder, name))
            elif suffix in PLAYLIST_SUFFIXES:
                lists.append(Path(folder, name))
    return audio, lists


def scan(library, report=lambda _: None, cancelled=lambda: False):
    """Bring library.tracks up to date with its folders and take in new playlist files.

    Returns (added, updated, removed, errors). The library is changed in place; a cancelled scan keeps
    what it read so far and drops nothing.
    """
    found, playlist_files = [], []
    for root in library.roots:
        if not Path(root).is_dir():
            continue
        report(tr("正在查找音乐文件 · {name}", name=Path(root).name))
        audio, lists = _walk(root, cancelled)
        found += audio
        playlist_files += lists
    found += [Path(f) for f in library.files if Path(f).is_file() and not any(_inside(f, r) for r in library.roots)]
    added = updated = 0
    errors = []
    present = set()
    for index, path in enumerate(found, 1):
        if cancelled():
            return added, updated, 0, errors
        key = str(path)
        present.add(key)
        try:
            stat = path.stat()
        except OSError:
            continue
        stamp = (stat.st_size, stat.st_mtime_ns // 1_000_000)
        old = library.tracks.get(key)
        if old is not None and (old.size, old.mtime) == stamp:
            continue
        if index == 1 or index % 20 == 0 or index == len(found):
            report(tr("正在读取 {i}/{n} · {name}", i=index, n=len(found), name=path.name))
        try:
            track = read_track(path, stamp)
        except (OSError, ValueError, MutagenError) as exc:
            errors.append(tr("{path}　{value}", path=path, value=diagnostics.friendly_error(exc)))
            continue
        if old is not None:
            library.tracks[key] = replace(track, added=old.added)
            updated += 1
        else:
            library.tracks[key] = track
            added += 1
    gone = [p for p in library.tracks if p not in present and any(_inside(p, r) for r in library.roots)
            and Path(next(r for r in library.roots if _inside(p, r))).is_dir()]
    for p in gone:
        del library.tracks[p]
    seen = set(library.seen_playlist_files)
    for path in playlist_files:
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        library.seen_playlist_files.append(key)
        try:
            playlist, _ = library.import_playlist_file(path)
        except (OSError, ValueError) as exc:
            errors.append(tr("{path}　{value}", path=path, value=diagnostics.friendly_error(exc)))
            continue
        if not playlist.paths:
            library.delete_playlist(playlist.uid)
    library.scanned = int(time.time())
    return added, updated, len(gone), errors


def album_cover(track_path, side):
    """A square RGB thumbnail for the album of track_path: the folder's cover image, else the embedded one."""
    path = Path(track_path)
    try:
        cover = _folder_cover(path.parent)
        if cover is not None:
            return _square(thumbnail(cover.read(), side * 2), side)
    except (OSError, ValueError, Image.DecompressionBombError):
        pass
    try:
        for data in picture_data(path):
            try:
                return _square(thumbnail(data, side * 2), side)
            except (OSError, ValueError, Image.DecompressionBombError):
                continue
    except (OSError, ValueError, MutagenError):
        pass
    return None


def _square(image, side):
    w, h = image.size
    edge = min(w, h)
    left, top = (w - edge) // 2, (h - edge) // 2
    return image.crop((left, top, left + edge, top + edge)).resize((side, side), Image.Resampling.LANCZOS)
