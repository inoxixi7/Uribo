"""Playlist files made on the computer (M3U, M3U8, PLS), read into an ordered list of local media files.

Players and tools write these in many dialects: absolute or relative paths, file:// URLs, Windows paths with
backslashes, a UTF-8 byte-order mark or a legacy code page. read_playlist() accepts all of those and returns
the entries in playlist order, a song that occurs twice included, plus the lines that point at nothing on
this computer.
"""

from dataclasses import dataclass
import re
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote, urlparse

from i18n import tr

PLAYLIST_SUFFIXES = (".m3u", ".m3u8", ".pls")
PLAYLIST_TYPES = [("歌单", " ".join("*" + s for s in PLAYLIST_SUFFIXES))]
MAX_PLAYLIST_BYTES = 8 * 1024 * 1024
_ENCODINGS = ("utf-8-sig", "gb18030", "cp1252")


@dataclass(frozen=True)
class PlaylistFile:
    name: str            # suggested playlist name: the #PLAYLIST title, else the file name
    entries: tuple       # resolved local Paths in playlist order; a file listed twice appears twice
    missing: tuple       # the lines that name no file on this computer, as written


def is_playlist_file(path):
    return Path(path).suffix.lower() in PLAYLIST_SUFFIXES


def _decode(data, suffix):
    if suffix == ".m3u8":
        return data.decode("utf-8-sig", errors="replace")
    for encoding in _ENCODINGS:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _locations(text, suffix):
    """(title, the raw location lines in order)."""
    title, found = None, []
    if suffix == ".pls":
        numbered = []
        for line in text.splitlines():
            match = re.match(r"\s*File(\d+)\s*=\s*(.+?)\s*$", line, re.IGNORECASE)
            if match:
                numbered.append((int(match[1]), match[2]))
        return None, [value for _, value in sorted(numbered, key=lambda item: item[0])]
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.upper().startswith("#PLAYLIST:") and line[10:].strip():
                title = line[10:].strip()
            continue
        found.append(line)
    return title, found


def _candidates(raw, base):
    """The local paths a playlist line may name, best guess first; none for streams and other URLs."""
    value = raw.strip().strip('"')
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]+://", value):
        url = urlparse(value)
        if url.scheme.lower() != "file":
            return []
        value = unquote(url.path)
        if url.netloc and url.netloc.lower() != "localhost":
            value = f"//{url.netloc}{value}"
        elif re.match(r"^/[a-zA-Z]:[/\\]", value):  # file:///C:/Music/...
            value = value[1:]
    windows = re.match(r"^[a-zA-Z]:[/\\]", value) or "\\" in value
    if windows:
        # A playlist written on Windows: the path itself when this computer can read it, then the path under
        # the playlist's folder with its drive dropped, then with each leading folder dropped in turn
        # (C:\Users\x\Music\Album\01.mp3 also tries Music/Album/01.mp3, Album/01.mp3 and 01.mp3), so a
        # library copied here, from another Mac or another Windows computer, still resolves.
        own = [Path(value)] if Path(value).is_absolute() else []
        parts = PureWindowsPath(value).parts
        if PureWindowsPath(value).anchor:
            parts = parts[1:]
        return own + [Path(base, *parts[i:]) for i in range(len(parts))]
    path = Path(value).expanduser()
    return [path if path.is_absolute() else base / path]


def read_playlist(path):
    """Read a playlist file into a PlaylistFile. Raises ValueError when it is not one we can read."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in PLAYLIST_SUFFIXES:
        raise ValueError(tr("只支持 .m3u、.m3u8 和 .pls 歌单文件。"))
    if path.stat().st_size > MAX_PLAYLIST_BYTES:
        raise ValueError(tr("歌单文件过大，无法读取。"))
    title, lines = _locations(_decode(path.read_bytes(), suffix), suffix)
    base = path.parent
    entries, missing = [], []
    for raw in lines:
        for candidate in _candidates(raw, base):
            try:
                resolved = candidate.resolve(strict=True)
            except (OSError, RuntimeError, ValueError):
                continue
            if resolved.is_file() and not is_playlist_file(resolved):
                entries.append(resolved)
                break
        else:
            missing.append(raw)
    name = (title or path.stem).strip() or tr("导入的歌单")
    return PlaylistFile(name=name[:128], entries=tuple(entries), missing=tuple(missing))


def unique_playlist_name(name, taken):
    """name, or name followed by a number, so that it differs (ignoring case) from every name in taken."""
    used = {t.casefold() for t in taken}
    if name.casefold() not in used:
        return name
    n = 2
    while f"{name} {n}".casefold() in used:
        n += 1
    return f"{name} {n}"
