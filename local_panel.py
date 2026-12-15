"""本机音乐库: the music on this computer, browsed by album, artist, song or playlist, with playlists made here.

The panel sits in the main window in place of the iPod song list. It only reads music files; sending songs or
a playlist to the iPod goes through the main window's import preview, as any other transfer does.
"""

from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from album_grid import AlbumGrid
import diagnostics
from i18n import tr, tr_types
import ipod_status
import local_library
from playlist_files import PLAYLIST_TYPES, is_playlist_file
import system
import theme

MODES = (("albums", "专辑"), ("artists", "艺人"), ("songs", "歌曲"), ("playlists", "歌单"))


def _clock(seconds):
    seconds = int(round(seconds or 0))
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds < 3600 else \
        f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


class LocalLibraryPanel(tk.Frame):
    def __init__(self, master, px, *, store, on_send, on_status, on_changed=None, on_selection=None, on_play=None):
        """on_send(name, paths) sends paths (in order) to the iPod as playlist name, or as loose songs when name
        is None; on_status(text) shows a line in the status bar; on_selection() follows what is selected (the
        window shows its bar of actions, see selection()); on_play(path, label) plays a song.
        The window shows the page title, the 专辑 / 艺人 / 歌曲 choice (set_mode) and the ⋯ menu (fill_menu)."""
        super().__init__(master, bg=theme.SURFACE)
        self.px = px
        self.store = store
        self.on_send, self.on_status, self.on_changed = on_send, on_status, on_changed
        self.on_selection, self.on_play = on_selection, on_play
        self.on_ipod = None        # ipod_status.OnIpod of the connected iPod, or None without one
        self.live = {}             # path_key -> state of the songs in the running or just finished send
        self.library = local_library.LocalLibrary.load(store) if store else local_library.LocalLibrary()
        self.mode = "albums"
        self.query = ""
        self.album = None          # LocalAlbum shown in detail, or None for the grid
        self.artist = None
        self.playlist_uid = None
        self.rows = {}             # table item -> (path, position in playlist or None)
        self.row_tracks = {}       # table item -> its LocalTrack
        self.scanning = None       # Event to cancel a running scan
        self.messages = Queue()
        self.timer = None
        self.busy = False
        self.send_block = None  # why 传到 iPod is off (no iPod, read-only), or None while it works
        self._layout()
        self.bind("<Destroy>", self._on_destroy, add="+")

    # --- layout ---------------------------------------------------------------------------------------

    def _layout(self):
        px = self.px
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(0, minsize=px(14))  # the gap under the window's heading
        self.body = tk.Frame(self, bg=theme.SURFACE)
        self.body.grid(row=1, sticky="nsew")
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)

        # Album grid.
        self.grid_box = AlbumGrid(self.body, px, read_cover=lambda album, side: local_library.album_cover(
                                      album.cover_source, side) if album.cover_source else None,
                                  on_open=self.open_album, on_pick=self._selection_changed,
                                  on_context=self._album_context, badge=self._badge,
                                  empty=lambda: tr("没有找到专辑。") if self.query else tr("文件夹里还没有扫描到音乐。"),
                                  on_cover=self._cover_came)

        # Detail header (album, artist or playlist) over a song table, with an optional list on the left.
        self.list_box = tk.Frame(self.body, bg=theme.SURFACE)
        self.list_box.columnconfigure(1, weight=1)
        self.list_box.rowconfigure(0, weight=1)
        self.side_pane = tk.Frame(self.list_box, bg=theme.SURFACE, width=px(230))
        self.side_pane.grid_propagate(False)
        self.side_pane.columnconfigure(0, weight=1)
        self.side_pane.rowconfigure(0, weight=1)
        tk.Frame(self.side_pane, bg=theme.LINE, width=1).grid(row=0, column=2, sticky="ns")
        self.side = ttk.Treeview(self.side_pane, style="Pane.Treeview", show="tree", selectmode="browse",
                                 columns=("count",))
        self.side.column("#0", stretch=True)
        self.side.column("count", width=px(46), stretch=False, anchor="e")
        self.side.grid(row=0, column=0, sticky="nsew", padx=px(0, 6), pady=px(0, 6))
        self.side.bind("<<TreeviewSelect>>", self._side_selected)
        theme.hover_rows(self.side, theme.HOVER)
        side_scroll = ttk.Scrollbar(self.side_pane, orient="vertical",
                                    command=self.side.yview)
        side_scroll.grid(row=0, column=1, sticky="ns")
        self.side.configure(yscrollcommand=side_scroll.set)

        detail = self.detail = tk.Frame(self.list_box, bg=theme.SURFACE)
        detail.grid(row=0, column=1, sticky="nsew")
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(2, weight=1)
        head = self.head = tk.Frame(detail, bg=theme.SURFACE)
        head.grid(row=0, sticky="ew", pady=px(0, 12))
        head.columnconfigure(1, weight=1)
        self.head_cover = tk.Label(head, bg=theme.SURFACE, bd=0)
        self.head_cover.grid(row=0, column=0, rowspan=3, sticky="nw", padx=px(0, 18))
        self.head_kicker = tk.Label(head, bg=theme.SURFACE, fg=theme.BLUE, font=(theme.FONT, 9, "bold"), anchor="w")
        # (head_kicker is kept for the code that fills it, but not shown: the page title already says what it is.)
        self.head_title = tk.Label(head, bg=theme.SURFACE, fg=theme.NAVY, font=(theme.DISPLAY, 18, "bold"),
                                   anchor="w", justify="left")
        self.head_title.grid(row=1, column=1, sticky="w")
        self.head_detail = tk.Label(head, bg=theme.SURFACE, fg=theme.MUTED, font=(theme.FONT, 10), anchor="w")
        self.head_detail.grid(row=2, column=1, sticky="nw", pady=px(2, 0))
        self.head_actions = tk.Frame(head, bg=theme.SURFACE)
        self.head_actions.grid(row=3, column=1, sticky="w", pady=px(12, 0))
        # A playlist is sent whole from its page; songs and albums are sent from the bar a selection brings up.
        self.send_button = ttk.Button(self.head_actions, style="Accent.TButton", text=tr("传到 iPod"), command=self.send)
        self.send_note = tk.Label(self.head_actions, bg=theme.SURFACE, fg=theme.MUTED, font=(theme.FONT, 9))
        self.back_button = ttk.Button(self.head_actions, text=tr("← 返回专辑"), style="Tool.TButton", command=self.close_album)
        self.list_tools = tk.Frame(self.head_actions, bg=theme.SURFACE)
        for label, action in ((tr("上移"), lambda: self.move(-1)), (tr("下移"), lambda: self.move(1)),
                              (tr("移出"), self.remove_entries), (tr("改名"), self.rename_playlist),
                              (tr("导出 M3U8"), self.export_playlist), (tr("删除歌单"), self.delete_playlist)):
            ttk.Button(self.list_tools, text=label, style="Tool.TButton", command=action).pack(side="left", padx=px(0, 2))

        table = tk.Frame(detail, bg=theme.LINE, padx=1, pady=1)
        table.grid(row=2, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.base_widths = {}  # the stretching columns' widths before they share out the room left over
        self.tree = ttk.Treeview(table, columns=("n", "title", "artist", "album", "ipod", "time"), show="headings",
                                 selectmode="extended")
        for column, label, width, anchor, stretch in (("n", "#", 40, "e", False), ("title", tr("歌名"), 200, "w", True),
                                                      ("artist", tr("艺人"), 120, "w", True),
                                                      ("album", tr("专辑"), 130, "w", True),
                                                      ("ipod", "iPod", 104, "w", False),
                                                      ("time", tr("时长"), 58, "e", False)):
            self.tree.heading(column, text=label, anchor=anchor)
            self.tree.column(column, width=px(width), anchor=anchor, stretch=stretch, minwidth=px(36))
            if stretch:
                self.base_widths[column] = px(width)
        self.tree.tag_configure("failed", background=theme.ALERT_FILL)
        self._show_ipod_column()
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.bind("<Button-2>" if system.MAC else "<Button-3>", self._context)
        if system.MAC:
            self.tree.bind("<Control-Button-1>", self._context)
        self.tree.bind("<Double-1>", lambda _: self.play_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._selection_changed(), add="+")
        self.tree.bind("<Command-a>" if system.MAC else "<Control-a>", self._select_all)
        theme.hover_rows(self.tree, theme.HOVER)
        theme.cell_tips(self.tree, px)

        # Nothing added yet.
        self.empty = tk.Frame(self.body, bg=theme.SURFACE)
        card = theme.round_frame(self.empty, theme.CARD, theme.LINE, padding=(px(34), px(30)), radius=12)
        card.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(card, text=tr("把电脑上的音乐整理成曲库"), bg=theme.CARD, fg=theme.NAVY,
                 font=(theme.FONT, 16, "bold")).pack(anchor="w")
        tk.Label(card, text=tr("添加存放音乐的文件夹，按专辑、艺人和歌曲浏览，在电脑上编排歌单，\n再连同顺序一起传进 iPod。文件夹里的 .m3u / .m3u8 歌单会自动收进来。"),
                 bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 10), justify="left").pack(
            anchor="w", pady=px(8, 18))
        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(anchor="w")
        ttk.Button(buttons, text=tr("＋ 添加音乐文件夹"), style="Accent.TButton", command=self.add_folder).pack(side="left")
        ttk.Button(buttons, text=tr("导入歌单文件"), command=self.import_playlist).pack(side="left", padx=px(8, 0))

    # --- lifecycle ------------------------------------------------------------------------------------

    def _on_destroy(self, event):
        if event.widget is self:
            if self.scanning is not None:
                self.scanning.set()
            if self.timer is not None:
                try:
                    self.winfo_toplevel().after_cancel(self.timer)
                except tk.TclError:
                    pass

    def save(self):
        if self.store is None:  # a window without a settings file keeps nothing
            if self.on_changed:
                self.on_changed()
            return
        try:
            self.library.save(self.store)
        except OSError as exc:
            diagnostics.log.warning("保存本机音乐库失败：%s", exc)
            self.on_status(tr("保存本机音乐库失败：{value}", value=diagnostics.friendly_error(exc)))
        if self.on_changed:
            self.on_changed()

    def counter(self):
        """What the page lists, counted, beside its title: 28 张专辑 · 342 首, or a playlist's songs."""
        songs = tr("{n} 首", n=f"{len(self.library.tracks):,}")
        if self.mode == "albums":  # inside an album too: the page stays 音乐 · 专辑; its songs are in the detail
            return tr("{n} 张专辑", n=f"{len(self.library.albums()):,}") + " · " + songs
        if self.mode == "artists":
            return tr("{n} 位艺人", n=f"{len(self.library.artists()):,}") + " · " + songs
        if self.mode == "playlists":
            playlist = self.library.playlist(self.playlist_uid) if self.playlist_uid else None
            return tr("{n} 首", n=f"{len(playlist.paths):,}") if playlist else ""
        return songs

    def title(self):
        """The page title: 音乐, or the open playlist's name."""
        if self.mode == "playlists":
            playlist = self.library.playlist(self.playlist_uid) if self.playlist_uid else None
            return playlist.name if playlist else tr("歌单")
        return tr("音乐")

    def set_query(self, query):
        if query != self.query:
            self.query = query
            self.refresh()

    def set_send_block(self, reason):
        """reason 传到 iPod cannot be used now, shown beside the playlist page's button; None when it can."""
        if reason != self.send_block:
            self.send_block = reason
            self._buttons()

    def set_busy(self, busy):
        self.busy = busy
        self._buttons()

    def show(self):
        """Called when the panel comes into view: build it, and scan once per session if folders are set."""
        if not self.library.scanned and self.library.has_sources and self.scanning is None:
            self.rescan()
        self.refresh()

    # --- mode and content -----------------------------------------------------------------------------

    def set_mode(self, mode):
        if mode != self.mode or self.album is not None:
            self.mode, self.album = mode, None
            self.refresh()

    def open_playlist(self, uid):
        """Show one of this computer's playlists (chosen in the window's sidebar)."""
        if (self.mode, self.playlist_uid, self.album) != ("playlists", uid, None):
            self.mode, self.playlist_uid, self.album = "playlists", uid, None
            self.refresh()

    def refresh(self):
        for frame in (self.grid_box, self.list_box, self.empty):
            frame.grid_remove()
        if not self.library.has_sources and not self.library.playlists and self.mode != "playlists":
            self.empty.grid(row=0, column=0, sticky="nsew")
            self._buttons()
            return
        if self.mode == "albums":  # inside an album too: the page title stays 专辑; its songs are in the detail
            self.grid_box.grid(row=0, column=0, sticky="nsew")
            self.grid_box.show(self.library.albums(self.query), reset=True)
        else:
            self.list_box.grid(row=0, column=0, sticky="nsew")
            self._fill_detail()
        self._buttons()
        self._selection_changed()

    def _buttons(self):
        has_rows = bool(self.tree.get_children())
        self.send_button.configure(state="disabled" if self.busy or not has_rows or self.send_block else "normal")
        self.send_note.configure(text=self.send_block or "")
        if self.send_block and self.send_button.winfo_manager():
            self.send_note.pack(side="left", padx=self.px(10, 0), after=self.send_button)
        else:
            self.send_note.pack_forget()

    # --- selection ------------------------------------------------------------------------------------

    def selection(self):
        """(albums, paths): the albums picked in the grid (0 when songs are selected in a table) and the songs."""
        if self.grid_box.winfo_ismapped() and self.album is None:
            chosen = self.grid_box.picked_albums()
            return len(chosen), [t.path for a in chosen for t in a.tracks]
        if self.list_box.winfo_ismapped():
            return 0, self._selected_paths(all_if_none=False)
        return 0, []

    def clear_selection(self):
        self.grid_box.clear_picks()
        if self.tree.selection():
            self.tree.selection_set(())
        self._selection_changed()

    def _selection_changed(self):
        if self.on_selection:
            self.on_selection()

    def _select_all(self, _=None):
        self.tree.selection_set(self.tree.get_children())
        return "break"

    # --- where the songs stand with the iPod -------------------------------------------------------------

    def set_ipod(self, on_ipod):
        """The connected iPod's music (an ipod_status.OnIpod), or None: the table's iPod column and the badges
        on the album covers follow it."""
        if on_ipod is self.on_ipod:
            return
        self.on_ipod = on_ipod
        self._show_ipod_column()
        self._update_ipod()

    def set_live(self, live):
        """What the running send does to its songs (path_key -> state); {} when it is over."""
        if live == self.live:
            return
        self.live = dict(live)
        self._update_ipod()

    def _show_ipod_column(self):
        columns = ("n", "title", "artist", "album") + (("ipod",) if self.on_ipod is not None else ()) + ("time",)
        if tuple(self.tree["displaycolumns"]) == columns:
            return
        # The stretching columns grew to fill the room; back to their own widths, they share it out again with
        # the iPod column there or not, and 时长 is not pushed past the edge.
        for column, width in self.base_widths.items():
            self.tree.column(column, width=width)
        self.tree.configure(displaycolumns=columns)
        self.winfo_toplevel().after_idle(self._fill_columns)  # held by the window, which cancels it if it closes first

    def _fill_columns(self):
        """Share the room left at the right of the table among the stretching columns, as a resize would."""
        if not self.tree.winfo_exists():
            return
        shown = [c for c in self.tree["displaycolumns"]]
        room = self.tree.winfo_width() - 2 - sum(int(self.tree.column(c, "width")) for c in shown)
        stretching = [c for c in shown if c in self.base_widths]
        if room <= 0 or not stretching or self.tree.winfo_width() <= 1:
            return
        base = sum(self.base_widths[c] for c in stretching)
        for column in stretching:
            share = room * self.base_widths[column] // base
            self.tree.column(column, width=int(self.tree.column(column, "width")) + share)

    def _ipod_text(self, track):
        if self.on_ipod is None:
            return ""
        return ipod_status.label(ipod_status.state(track, self.on_ipod, self.live))

    def _update_ipod(self):
        """Refresh the iPod column and the badges in place, without rebuilding the page."""
        for item, track in self.row_tracks.items():
            if self.tree.exists(item):
                self.tree.set(item, "ipod", self._ipod_text(track))
        theme.stripe(self.tree)
        self._mark_failed()
        self.grid_box.draw_badges()

    def _mark_failed(self):
        if not self.live:
            return
        for item, track in self.row_tracks.items():
            if self.live.get(ipod_status.path_key(track.path)) == ipod_status.FAILED and self.tree.exists(item):
                self.tree.item(item, tags=("failed",))

    def _badge(self, album):
        """✓ 在 iPod on the cover of an album that is all on the iPod, ✓ n/total on one partly there."""
        if self.on_ipod is None:
            return None
        return ipod_status.badge(album.tracks, self.on_ipod, self.live)

    def _cover_came(self, key):
        if self.album is not None and self.album.key == key and self.list_box.winfo_ismapped():
            self.head_cover.configure(image=self.grid_box.cover(self.album))

    # The tests and the window look at the grid's picks and cards through the panel.
    picked = property(lambda self: self.grid_box.picked, lambda self, keys: self.grid_box.pick(keys))
    cards = property(lambda self: self.grid_box.cards)
    canvas = property(lambda self: self.grid_box.canvas)

    # --- detail views ---------------------------------------------------------------------------------

    def open_album(self, album):
        self.album = album
        self.refresh()

    def close_album(self):
        self.album = None
        self.refresh()

    def _side_selected(self, _=None):
        chosen = self.side.selection()
        if not chosen:
            return
        if self.mode == "artists":
            self.artist = chosen[0][2:]
        self._fill_detail(keep_side=True)

    def _fill_side(self):
        side = self.side
        side.delete(*side.get_children())
        if self.mode == "artists":
            artists = self.library.artists(self.query)
            names = [a for a, _ in artists]
            if self.artist not in names:
                self.artist = names[0] if names else None
            for name, count in artists:
                side.insert("", "end", iid="a:" + name, text=name, values=(count,))
            if self.artist is not None:
                side.selection_set("a:" + self.artist)
                side.see("a:" + self.artist)

    def _fill_detail(self, keep_side=False):
        px = self.px
        # Artists are listed beside their songs; playlists are listed in the window's sidebar.
        with_side = self.mode == "artists" and self.album is None
        if with_side:
            self.side_pane.grid(row=0, column=0, sticky="nsew", padx=px(0, 16))
            if not keep_side:
                self._fill_side()
        else:
            self.side_pane.grid_remove()
        for widget in (self.send_button, self.send_note, self.back_button, self.list_tools):
            widget.pack_forget()
        # The page title already names a playlist and the list of all songs; an album and an artist are named here.
        if self.album is not None or self.mode == "artists":
            self.head_title.grid()
        else:
            self.head_title.grid_remove()
        self.head_cover.configure(image="")
        self.head_cover.grid_remove()
        playlist = None
        if self.album is not None:
            songs = list(self.album.tracks)
            self.head_kicker.configure(text=tr("专辑"))
            self.head_title.configure(text=self.album.title)
            seconds = sum(t.duration for t in songs)
            self.head_detail.configure(text=" · ".join(
                x for x in (self.album.artist, self.album.year, tr("{n} 首", n=len(songs)), _clock(seconds)) if x))
            self.head_cover.configure(image=self.grid_box.cover(self.album))
            self.head_cover.grid()
            self.back_button.pack(side="left")
        elif self.mode == "artists":
            songs = self.library.artist_songs(self.artist) if self.artist else []
            self.head_kicker.configure(text=tr("艺人"))
            self.head_title.configure(text=self.artist or tr("还没有艺人"))
            albums = len({t.album_key for t in songs})
            self.head_detail.configure(text=tr("{a} 张专辑 · {n} 首", a=albums, n=len(songs)) if songs else "")
        elif self.mode == "playlists":
            uids = [p.uid for p in self.library.playlists]
            if self.playlist_uid not in uids:
                self.playlist_uid = uids[0] if uids else None
            playlist = self.library.playlist(self.playlist_uid) if self.playlist_uid else None
            self.head_kicker.configure(text=tr("本机歌单"))
            self.head_title.configure(text=playlist.name if playlist else tr("还没有歌单"))
            songs = []
            if playlist:
                missing = 0
                for entry in playlist.paths:
                    track = self.library.tracks.get(entry)
                    if track is None:
                        track = local_library.LocalTrack(path=entry, title=entry.rsplit("/", 1)[-1].rsplit("\\", 1)[-1])
                        missing += 1
                    songs.append(track)
                seconds = sum(t.duration for t in songs)
                detail = [tr("{n} 首", n=len(songs)), _clock(seconds)]
                if missing:
                    detail.append(tr("{n} 首不在曲库文件夹里", n=missing))
                self.head_detail.configure(text=" · ".join(detail))
                self.send_button.pack(side="left")
                self.list_tools.pack(side="left", padx=px(14, 0))
            else:
                self.head_detail.configure(text=tr("在左边点「＋ 新建歌单」，或从「⋯」导入 .m3u / .m3u8 文件。"))
        else:
            songs = self.library.songs(self.query)
            self.head_kicker.configure(text=tr("歌曲"))
            self.head_title.configure(text=tr("全部歌曲"))
            self.head_detail.configure(text="")  # the count is beside the page title
        if self.head_actions.pack_slaves():
            self.head_actions.grid()
        else:
            self.head_actions.grid_remove()
        words = self.query.casefold().split()
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        self.row_tracks = {}
        for position, track in enumerate(songs):
            if words and playlist is not None and not track.matches(words):
                continue
            number = (f"{track.disc}-{track.track}" if track.disc > 1 else str(track.track or "")) \
                if self.album is not None else str(position + 1)
            item = self.tree.insert("", "end", values=(number, track.title, track.shown_artist, track.shown_album,
                                                       self._ipod_text(track),
                                                       _clock(track.duration) if track.duration else ""))
            self.rows[item] = (track.path, position if playlist is not None else None)
            self.row_tracks[item] = track
        self.tree.selection_set([i for i in selected if self.tree.exists(i)])
        theme.stripe(self.tree)
        self._mark_failed()
        self._buttons()

    def _selected_paths(self, all_if_none=True):
        items = self.tree.selection() or (self.tree.get_children() if all_if_none else ())
        return [self.rows[i][0] for i in items if i in self.rows]

    # --- actions --------------------------------------------------------------------------------------

    def send(self):
        """传到 iPod at the head of a playlist: the whole playlist, by its name and in its order."""
        playlist = self.library.playlist(self.playlist_uid) if self.mode == "playlists" and self.album is None else None
        if playlist is not None and not self.busy:
            self.on_send(playlist.name, list(playlist.paths))

    def send_selected(self):
        """传到 iPod on the selection bar: the albums or songs selected."""
        paths = self.selection()[1]
        if paths:
            self.on_send(None, paths)

    def play_selected(self):
        paths = self.selection()[1]
        if paths and self.on_play:
            track = self.library.tracks.get(paths[0])
            label = (f"{track.title} · {track.shown_artist}" if track.shown_artist else track.title) if track \
                else str(paths[0])
            self.on_play(paths[0], label)

    def add_menu(self, widget=None):
        paths = self.selection()[1]
        if not paths:
            return
        menu = tk.Menu(self, tearoff=False)
        for playlist in self.library.playlists:
            if self.mode == "playlists" and playlist.uid == self.playlist_uid and self.album is None:
                continue
            menu.add_command(label=playlist.name, command=lambda u=playlist.uid: self._add_to(u, paths))
        if menu.index("end") is not None:
            menu.add_separator()
        menu.add_command(label=tr("新建歌单…"), command=lambda: self.new_playlist(paths))
        menu.update_idletasks()
        # From the bar at the foot of the window: the menu opens upward, over the page.
        menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() - menu.winfo_reqheight())

    def _add_to(self, uid, paths):
        self.library.add_to_playlist(uid, paths)
        self.save()
        playlist = self.library.playlist(uid)
        self.on_status(tr("已把 {n} 首加入歌单「{name}」。", n=len(paths), name=playlist.name))
        self.refresh()

    def _context(self, event):
        row = self.tree.identify_row(event.y)
        if row and row not in self.tree.selection():
            self.tree.selection_set(row)
        if not self.tree.selection():
            return
        paths = self._selected_paths(all_if_none=False)
        menu = tk.Menu(self, tearoff=False)
        add = tk.Menu(menu, tearoff=False)
        for playlist in self.library.playlists:
            add.add_command(label=playlist.name, command=lambda u=playlist.uid: self._add_to(u, paths))
        if self.library.playlists:
            add.add_separator()
        add.add_command(label=tr("新建歌单…"), command=lambda: self.new_playlist(paths))
        menu.add_cascade(label=tr("加入歌单"), menu=add)
        menu.add_command(label=tr("传到 iPod…"), command=lambda: self.on_send(None, paths),
                         state="disabled" if self.busy or self.send_block else "normal")
        if self.mode == "playlists" and self.album is None:
            menu.add_separator()
            menu.add_command(label=tr("移出歌单"), command=self.remove_entries)
        menu.add_separator()
        menu.add_command(label=tr("在文件夹中显示"), command=lambda: system.reveal(paths[0]))
        menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def _album_context(self, event, album):
        paths = self.selection()[1]
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label=tr("传到 iPod…"), command=lambda: self.on_send(None, paths),
                         state="disabled" if self.busy or self.send_block else "normal")
        add = tk.Menu(menu, tearoff=False)
        for playlist in self.library.playlists:
            add.add_command(label=playlist.name, command=lambda u=playlist.uid: self._add_to(u, paths))
        if self.library.playlists:
            add.add_separator()
        add.add_command(label=tr("新建歌单…"), command=lambda: self.new_playlist(paths))
        menu.add_cascade(label=tr("加入歌单"), menu=add)
        menu.add_separator()
        menu.add_command(label=tr("打开专辑"), command=lambda: self.open_album(album))
        menu.add_command(label=tr("在文件夹中显示"), command=lambda: system.reveal(album.tracks[0].path))
        menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def new_playlist(self, paths=()):
        name = simpledialog.askstring(tr("新建歌单"), tr("歌单名称"), parent=self)
        if not name:
            return
        try:
            playlist = self.library.new_playlist(name, paths)
        except ValueError as exc:
            messagebox.showerror(tr("新建歌单"), str(exc), parent=self)
            return
        self.save()
        self.on_status(tr("已新建歌单「{name}」。", name=playlist.name))
        if not paths:
            self.mode, self.album, self.playlist_uid = "playlists", None, playlist.uid
        self.refresh()

    def import_playlist(self):
        path = filedialog.askopenfilename(parent=self, title=tr("选择电脑上的歌单文件"),
                                          filetypes=tr_types(PLAYLIST_TYPES))
        if path:
            self._import_playlist_path(path)

    def _import_playlist_path(self, path):
        """Take a playlist file in as a playlist here, and open it. Returns it, or None when it could not be read."""
        try:
            playlist, missing = self.library.import_playlist_file(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror(tr("导入歌单"), diagnostics.friendly_error(exc), parent=self)
            return None
        self.save()
        note = tr("，{n} 项在这台电脑上找不到，已跳过", n=len(missing)) if missing else ""
        self.on_status(tr("已导入歌单「{name}」，共 {count} 首{note}。", name=playlist.name, count=len(playlist.paths), note=note))
        self.mode, self.album, self.playlist_uid = "playlists", None, playlist.uid
        self.refresh()
        return playlist

    def take_in(self, paths):
        """Files dropped on 放到资料库: a folder becomes a music folder, scanned now and later; an audio file joins
        音乐; a playlist file becomes a playlist here. A CUE sheet and anything else is left out, and the status
        bar says so. Never touches the iPod. Returns "music" when songs are coming, "playlist" when only a
        playlist came in (and is open), else None."""
        folders, files, lists, cues, others = [], [], [], [], []
        for path in map(Path, paths):
            suffix = path.suffix.lower()
            if path.is_dir():
                folders.append(path)
            elif is_playlist_file(path):
                lists.append(path)
            elif suffix == ".cue":
                cues.append(path)
            elif suffix in local_library.AUDIO_SUFFIXES and path.is_file():
                files.append(path)
            else:
                others.append(path)
        new_folders = [f for f in folders if self.library.add_root(f)]
        new_files = [f for f in files if self.library.add_file(f)]
        notes = []
        if cues:
            notes.append(tr("CUE 整轨要拖到「直接传到 iPod」，在那里分轨"))
        if others:
            notes.append(tr("{n} 个文件不是音乐，已跳过", n=len(others)))
        for path in lists:
            self._import_playlist_path(path)
        if new_folders or new_files:
            self.save()
            self.rescan()
            added = [tr("{n} 个文件夹", n=len(new_folders))] if new_folders else []
            added += [tr("{n} 首", n=len(new_files))] if new_files else []
            notes.insert(0, tr("已加入资料库：{what}，正在读取", what=tr("、").join(added)))
        elif (folders or files) and not lists:
            notes.insert(0, tr("这些已经在资料库里了"))
        if notes:
            self.on_status(tr("；").join(notes) + tr("。"))
        return "music" if new_folders or new_files else "playlist" if lists else None

    def _positions(self):
        return sorted(self.rows[i][1] for i in self.tree.selection() if i in self.rows and self.rows[i][1] is not None)

    def move(self, step):
        positions = self._positions()
        if not positions or not self.playlist_uid:
            return
        moved = self.library.move_in_playlist(self.playlist_uid, positions, step)
        self.save()
        self._fill_detail(keep_side=True)
        items = [i for i, (_, pos) in self.rows.items() if pos in set(moved)]
        self.tree.selection_set(items)
        if items:
            self.tree.see(items[0])

    def remove_entries(self):
        positions = self._positions()
        if positions and self.playlist_uid:
            self.library.remove_from_playlist(self.playlist_uid, positions)
            self.save()
            self.refresh()

    def rename_playlist(self):
        playlist = self.library.playlist(self.playlist_uid) if self.playlist_uid else None
        if playlist is None:
            return
        name = simpledialog.askstring(tr("歌单改名"), tr("新的歌单名称"), initialvalue=playlist.name, parent=self)
        if not name:
            return
        try:
            self.library.rename_playlist(playlist.uid, name)
        except ValueError as exc:
            messagebox.showerror(tr("歌单改名"), str(exc), parent=self)
            return
        self.save()
        self.refresh()

    def delete_playlist(self):
        playlist = self.library.playlist(self.playlist_uid) if self.playlist_uid else None
        if playlist and messagebox.askyesno(tr("删除歌单"), tr("删除本机歌单「{name}」？\n歌曲文件不会被删除。", name=playlist.name),
                                            default="no", parent=self):
            self.library.delete_playlist(playlist.uid)
            self.playlist_uid = None
            self.save()
            self.refresh()

    def export_playlist(self):
        playlist = self.library.playlist(self.playlist_uid) if self.playlist_uid else None
        if playlist is None:
            return
        path = filedialog.asksaveasfilename(parent=self, title=tr("导出歌单"), defaultextension=".m3u8",
                                            initialfile=playlist.name + ".m3u8",
                                            filetypes=[(tr("M3U8 歌单"), "*.m3u8")])
        if path:
            try:
                self.library.export_playlist(playlist.uid, path)
            except OSError as exc:
                messagebox.showerror(tr("导出歌单"), diagnostics.friendly_error(exc), parent=self)
                return
            self.on_status(tr("歌单已导出到 {path}", path=path))

    # --- folders and scanning -------------------------------------------------------------------------

    def fill_menu(self, menu):
        """The page's ⋯ menu: the music folders, 重新扫描 and importing a playlist file."""
        idle = not self.busy and self.scanning is None
        menu.add_command(label=tr("添加音乐文件夹…"), command=self.add_folder)
        if self.library.roots:
            opened = tk.Menu(menu, tearoff=False)
            remove = tk.Menu(menu, tearoff=False)
            for root in self.library.roots:
                opened.add_command(label=root, command=lambda r=root: system.open_folder(local_library.Path(r)))
                remove.add_command(label=root, command=lambda r=root: self.remove_folder(r))
            menu.add_cascade(label=tr("打开音乐文件夹"), menu=opened)
            menu.add_cascade(label=tr("移除文件夹"), menu=remove)
        menu.add_command(label=tr("扫描中…") if self.scanning is not None else tr("重新扫描"), command=self.rescan,
                         state="normal" if idle and self.library.has_sources else "disabled")
        menu.add_separator()
        menu.add_command(label=tr("导入歌单文件…"), command=self.import_playlist)

    def add_folder(self):
        folder = filedialog.askdirectory(parent=self, title=tr("选择存放音乐的文件夹（包含子文件夹）"), mustexist=True)
        if not folder:
            return
        if not self.library.add_root(folder):
            self.on_status(tr("这个文件夹已经在曲库里了。"))
            return
        self.save()
        self.rescan()

    def remove_folder(self, root):
        if messagebox.askyesno(tr("移除文件夹"), tr("从曲库移除「{root}」？\n只是不再显示其中的歌曲，文件不会被删除。", root=root),
                               default="no", parent=self):
            self.library.remove_root(root)
            self.save()
            self.refresh()

    def rescan(self):
        if self.scanning is not None or not self.library.has_sources:
            return
        cancel = self.scanning = Event()
        library, messages = self.library, self.messages

        def work():
            try:
                result = local_library.scan(library, lambda line: messages.put(("progress", line)), cancel.is_set)
            except Exception as exc:  # a scan must never take the window down
                diagnostics.log.warning("扫描本机音乐库失败：%s", exc)
                result = (0, 0, 0, [diagnostics.friendly_error(exc)])
            messages.put(("done", result))

        Thread(target=work, daemon=True).start()
        self._buttons()
        self._poll()

    def _poll(self):
        """Follow a running scan: its progress in the status bar, the page refreshed when it is done."""
        if self.timer is not None:
            return

        def tick():
            self.timer = None
            self._drain_messages()
            if self.scanning is not None or not self.messages.empty():
                self.timer = self.winfo_toplevel().after(60, tick)

        # Held by the window, which cancels it if it closes first.
        self.timer = self.winfo_toplevel().after(60, tick)

    def _drain_messages(self):
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "progress":
                    self.on_status(value)
                else:
                    self.scanning = None
                    added, updated, removed, errors = value
                    self.save()
                    parts = [tr("本机音乐库共 {n} 首", n=len(self.library.tracks))]
                    if added or updated or removed:
                        parts.append(tr("新增 {a}、更新 {u}、移除 {r}", a=added, u=updated, r=removed))
                    if errors:
                        parts.append(tr("{n} 个文件读不了", n=len(errors)))
                        diagnostics.log.warning("本机音乐库有 %d 个文件读不了：%s", len(errors), errors[:5])
                    self.on_status(tr("，").join(parts) + tr("。"))
                    self.refresh()
        except Empty:
            pass
