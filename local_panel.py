"""本机音乐库: the music on this computer, browsed by album, artist, song or playlist, with playlists made here.

The panel sits in the main window in place of the iPod song list. It only reads music files; sending songs or
a playlist to the iPod goes through the main window's import preview, as any other transfer does.
"""

import colorsys
import hashlib
from queue import Empty, Queue
import sys
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageTk

from cover_dialog import _bind_mousewheel
import diagnostics
from i18n import tr, tr_types
import local_library
from playlist_files import PLAYLIST_TYPES
import system
import theme

MODES = (("albums", "专辑"), ("artists", "艺人"), ("songs", "歌曲"), ("playlists", "歌单"))
CARD, COVER, GAP = 172, 152, 22


def _clock(seconds):
    seconds = int(round(seconds or 0))
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds < 3600 else \
        f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def _rounded(image, radius, background):
    """image with rounded corners on an opaque background (Tk draws canvas images without blending edges)."""
    fine = 3
    w, h = image.size
    mask = Image.new("L", (w * fine, h * fine), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * fine - 1, h * fine - 1), radius=radius * fine, fill=255)
    mask = mask.resize((w, h), Image.Resampling.LANCZOS)
    out = Image.new("RGB", (w, h), background)
    out.paste(image.convert("RGB"), mask=mask)
    return out


def _layered(image, radius, colour, amount):
    """A rounded cover with a state layer of colour at amount over it, the corners left as they are."""
    fine = 3
    w, h = image.size
    mask = Image.new("L", (w * fine, h * fine), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * fine - 1, h * fine - 1), radius=radius * fine,
                                           fill=round(255 * amount))
    mask = mask.resize((w, h), Image.Resampling.LANCZOS)
    return Image.composite(Image.new("RGB", (w, h), colour), image, mask)


def _placeholder(side, radius, title):
    """A soft diagonal gradient picked from the album title, with its first character large and faint in the
    corner, in place of a missing cover (as Fushi's shelf does for books without one)."""
    seed = int(hashlib.md5(title.encode("utf-8")).hexdigest()[:6], 16)
    hue = (seed % 360) / 360
    dark = theme.CURRENT == "dark"
    top = colorsys.hls_to_rgb(hue, 0.42 if dark else 0.62, 0.38)
    bottom = colorsys.hls_to_rgb((hue + 0.08) % 1, 0.30 if dark else 0.48, 0.42)
    ramp = ImageChops.add(Image.linear_gradient("L"), Image.linear_gradient("L").rotate(90), scale=2).resize((side, side))
    base = Image.composite(Image.new("RGB", (side, side), tuple(round(v * 255) for v in bottom)),
                           Image.new("RGB", (side, side), tuple(round(v * 255) for v in top)), ramp)
    letter = title.strip()[:1] or "♪"
    font = None
    for candidate in _font_files():
        try:
            font = ImageFont.truetype(candidate, round(side * 0.55))
            break
        except OSError:
            continue
    if font is not None:
        layer = Image.new("RGBA", (side, side))
        pen = ImageDraw.Draw(layer)
        box = pen.textbbox((0, 0), letter, font=font)
        pen.text((side - (box[2] - box[0]) - box[0] + round(side * 0.06), side - (box[3] - box[1]) - box[1] + round(side * 0.08)),
                 letter, fill=(255, 255, 255, 60), font=font)
        base = Image.alpha_composite(base.convert("RGBA"), layer).convert("RGB")
    return _rounded(base, radius, theme.SURFACE)


def _font_files():
    if sys.platform == "darwin":
        return ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
                "/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
    if sys.platform == "win32":
        return ("C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/segoeui.ttf")
    return ("NotoSansCJK-Bold.ttc", "DejaVuSans-Bold.ttf")


class LocalLibraryPanel(tk.Frame):
    def __init__(self, master, px, *, store, on_send, on_queue, on_status, on_changed=None, segments=True,
                 actions_parent=None):
        """on_send(name, paths) sends paths (in order) to the iPod as playlist name, or as loose songs when name
        is None; on_queue(paths) puts songs in the import preview; on_status(text) shows a line in the status bar.
        segments=False leaves out the 专辑 · 艺人 · 歌曲 · 歌单 chips, for a window that picks the mode itself;
        actions_parent then holds 重新扫描 and 音乐文件夹 (self.action_bar, for the window to show and hide)."""
        super().__init__(master, bg=theme.SURFACE)
        self.px = px
        self.store = store
        self.with_segments = segments
        self.actions_parent = actions_parent
        self.on_send, self.on_queue, self.on_status, self.on_changed = on_send, on_queue, on_status, on_changed
        self.library = local_library.LocalLibrary.load(store) if store else local_library.LocalLibrary()
        self.mode = "albums"
        self.query = ""
        self.album = None          # LocalAlbum shown in detail, or None for the grid
        self.artist = None
        self.playlist_uid = None
        self.rows = {}             # table item -> (path, position in playlist or None)
        self.covers = {}           # album key -> PhotoImage
        self.cover_art = {}        # album key -> the rounded PIL image behind it, for its hover layer
        self.hovered = None        # (grid index, PhotoImage with the hover layer) of the card under the pointer
        self.cover_queue = Queue()
        self.cover_wanted = set()
        self.cover_gen = 0
        self.cards = []
        self.scanning = None       # Event to cancel a running scan
        self.messages = Queue()
        self.timer = None
        self.busy = False
        self._layout()
        self.bind("<Destroy>", self._on_destroy, add="+")

    # --- layout ---------------------------------------------------------------------------------------

    def _layout(self):
        px = self.px
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        bar = self.action_bar = tk.Frame(self.actions_parent or self, bg=theme.SURFACE)
        if self.actions_parent is None:
            bar.grid(row=0, sticky="ew", pady=px(14, 12))
        else:
            self.rowconfigure(0, minsize=px(14))  # the gap under the window's heading
        segments = tk.Frame(bar, bg=theme.SURFACE)
        segments.pack(side="left")
        self.segment_buttons = {}
        for mode, label in MODES if self.with_segments else ():
            button = ttk.Button(segments, text=tr(label), style="Chip.TButton", command=lambda m=mode: self.set_mode(m))
            button.pack(side="left", padx=px(0, 6))
            self.segment_buttons[mode] = button
        self.folders_button = ttk.Button(bar, text=tr("音乐文件夹 ▾"), command=self.folders_menu)
        self.folders_button.pack(side="right")
        self.scan_button = ttk.Button(bar, text=tr("重新扫描"), command=self.rescan)
        self.scan_button.pack(side="right", padx=px(0, 6))
        self.body = tk.Frame(self, bg=theme.SURFACE)
        self.body.grid(row=1, sticky="nsew")
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)

        # Album grid.
        self.grid_box = tk.Frame(self.body, bg=theme.SURFACE)
        self.grid_box.columnconfigure(0, weight=1)
        self.grid_box.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self.grid_box, bg=theme.SURFACE, highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        grid_scroll = ttk.Scrollbar(self.grid_box, orient="vertical", command=self.canvas.yview)
        grid_scroll.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=lambda a, b: (grid_scroll.set(a, b), self._want_visible_covers()))
        self.canvas.bind("<Configure>", lambda _: self._draw_grid())
        _bind_mousewheel(self.canvas, self.canvas)

        # Detail header (album, artist or playlist) over a song table, with an optional list on the left.
        self.list_box = tk.Frame(self.body, bg=theme.SURFACE)
        self.list_box.columnconfigure(1, weight=1)
        self.list_box.rowconfigure(0, weight=1)
        self.side_pane = tk.Frame(self.list_box, bg=theme.SURFACE, width=px(230))
        self.side_pane.grid_propagate(False)
        self.side_pane.columnconfigure(0, weight=1)
        self.side_pane.rowconfigure(0, weight=1)
        tk.Frame(self.side_pane, bg=theme.LINE, width=1).grid(row=0, column=2, rowspan=2, sticky="ns")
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
        self.side_actions = tk.Frame(self.side_pane, bg=theme.SURFACE)
        self.side_actions.grid(row=1, columnspan=2, sticky="ew", padx=px(0, 14), pady=px(0, 2))
        self.side_actions.columnconfigure((0, 1), weight=1)
        ttk.Button(self.side_actions, text=tr("＋ 新建歌单"), command=self.new_playlist).grid(
            row=0, column=0, sticky="ew", padx=px(0, 3))
        ttk.Button(self.side_actions, text=tr("导入文件"), command=self.import_playlist).grid(
            row=0, column=1, sticky="ew", padx=px(3, 0))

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
        self.send_button = ttk.Button(self.head_actions, style="Accent.TButton", text=tr("传入 iPod"), command=self.send)
        self.send_button.pack(side="left")
        self.add_button = ttk.Button(self.head_actions, text=tr("加入歌单 ▾"), command=self.add_menu)
        self.add_button.pack(side="left", padx=px(8, 0))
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
        self.tree = ttk.Treeview(table, columns=("n", "title", "artist", "album", "time"), show="headings",
                                 selectmode="extended")
        for column, label, width, anchor, stretch in (("n", "#", 40, "e", False), ("title", tr("歌名"), 200, "w", True),
                                                      ("artist", tr("歌手"), 120, "w", True),
                                                      ("album", tr("专辑"), 130, "w", True),
                                                      ("time", tr("时长"), 58, "e", False)):
            self.tree.heading(column, text=label, anchor=anchor)
            self.tree.column(column, width=px(width), anchor=anchor, stretch=stretch, minwidth=px(36))
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.bind("<Button-2>" if system.MAC else "<Button-3>", self._context)
        if system.MAC:
            self.tree.bind("<Control-Button-1>", self._context)
        self.tree.bind("<Double-1>", lambda _: self.queue_selected())
        theme.hover_rows(self.tree, theme.HOVER)
        theme.cell_tips(self.tree, px)

        # Nothing added yet.
        self.empty = tk.Frame(self.body, bg=theme.SURFACE)
        card = tk.Frame(self.empty, bg=theme.CARD, padx=px(34), pady=px(30), highlightthickness=1,
                        highlightbackground=theme.LINE)
        card.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(card, text=tr("把电脑上的音乐整理成曲库"), bg=theme.CARD, fg=theme.NAVY,
                 font=(theme.FONT, 16, "bold")).pack(anchor="w")
        tk.Label(card, text=tr("添加存放音乐的文件夹，按专辑、艺人和歌曲浏览，在电脑上编排歌单，\n再连同顺序一起传进 iPod。文件夹里的 .m3u / .m3u8 歌单会自动收进来。"),
                 bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 10), justify="left").pack(
            anchor="w", pady=px(8, 18))
        buttons = tk.Frame(card, bg=theme.CARD)
        buttons.pack(anchor="w")
        ttk.Button(buttons, text=tr("＋ 添加音乐文件夹"), style="Accent.TButton", command=self.add_folder).pack(side="left")
        ttk.Button(buttons, text=tr("导入播放列表文件"), command=self.import_playlist).pack(side="left", padx=px(8, 0))

    # --- lifecycle ------------------------------------------------------------------------------------

    def _on_destroy(self, event):
        if event.widget is self:
            if self.scanning is not None:
                self.scanning.set()
            self.cover_gen += 1
            if self.timer is not None:
                try:
                    self.after_cancel(self.timer)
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
        """What the current page lists, counted: albums, artists, songs or playlists."""
        if self.mode == "albums":  # inside an album too: the page title stays 专辑; its songs are in the detail
            return tr("{n} 张专辑", n=len(self.library.albums()))
        if self.mode == "artists":
            return tr("{n} 位艺人", n=len(self.library.artists()))
        if self.mode == "playlists":
            return tr("{n} 个歌单", n=len(self.library.playlists))
        return tr("{n} 首", n=len(self.library.tracks))

    def counts(self):
        """{mode: count} for a sidebar: songs and playlists (albums and artists would mean grouping every time)."""
        return {"albums": "", "artists": "", "songs": len(self.library.tracks) or "",
                "playlists": len(self.library.playlists) or ""}

    def set_query(self, query):
        if query != self.query:
            self.query = query
            self.refresh()

    def set_busy(self, busy):
        self.busy = busy
        self._buttons()

    def show(self):
        """Called when the panel comes into view: build it, and scan once per session if folders are set."""
        if not self.library.scanned and self.library.roots and self.scanning is None:
            self.rescan()
        self.refresh()

    # --- mode and content -----------------------------------------------------------------------------

    def set_mode(self, mode):
        if mode != self.mode or self.album is not None:
            self.mode, self.album = mode, None
            self.refresh()

    def refresh(self):
        for mode, button in self.segment_buttons.items():
            button.configure(style="ChipOn.TButton" if mode == self.mode else "Chip.TButton")
        for frame in (self.grid_box, self.list_box, self.empty):
            frame.grid_remove()
        if not self.library.roots and not self.library.playlists and self.mode != "playlists":
            self.empty.grid(row=0, column=0, sticky="nsew")
            self._buttons()
            return
        if self.mode == "albums":  # inside an album too: the page title stays 专辑; its songs are in the detail
            self.grid_box.grid(row=0, column=0, sticky="nsew")
            self._draw_grid(reset=True)
        else:
            self.list_box.grid(row=0, column=0, sticky="nsew")
            self._fill_detail()
        self._buttons()

    def _buttons(self):
        state = "disabled" if self.busy or self.scanning is not None else "normal"
        self.scan_button.configure(state=state if self.library.roots else "disabled",
                                   text=tr("扫描中…") if self.scanning is not None else tr("重新扫描"))
        has_rows = bool(self.tree.get_children())
        self.send_button.configure(state="disabled" if self.busy or not has_rows else "normal")
        self.add_button.configure(state="normal" if has_rows else "disabled")

    # --- album grid -----------------------------------------------------------------------------------

    def _draw_grid(self, reset=False):
        if not self.grid_box.winfo_ismapped() and not reset:
            return
        px = self.px
        canvas = self.canvas
        canvas.delete("all")
        self.cover_gen += 1
        self.cover_wanted.clear()
        albums = self.library.albums(self.query)
        width = max(canvas.winfo_width(), px(CARD))
        card, gap = px(CARD), px(GAP)
        columns = max(1, (width + gap) // (card + gap))
        self.cards = []
        if not albums:
            canvas.create_text(width // 2, px(120), text=tr("没有找到专辑。") if self.query else tr("文件夹里还没有扫描到音乐。"),
                               fill=theme.MUTED, font=(theme.FONT, 11))
            canvas.configure(scrollregion=(0, 0, width, px(200)))
            return
        title_font, detail_font = (theme.DISPLAY, 11, "bold"), (theme.FONT, 9)
        measure = theme.measurer(canvas, title_font)
        measure_detail = theme.measurer(canvas, detail_font)
        cover = px(COVER)
        row_height = cover + px(62)
        for index, album in enumerate(albums):
            r, c = divmod(index, columns)
            x, y = c * (card + gap), r * row_height
            tag = f"card{index}"
            image = self.covers.get(album.key)
            canvas.create_image(x, y, anchor="nw", image=image or self._blank(album.title), tags=(tag, f"img{index}"))
            canvas.create_text(x, y + cover + px(10), anchor="nw", fill=theme.NAVY, font=title_font,
                               text=theme.ellipsize(album.title, measure, cover), tags=(tag,))
            canvas.create_text(x, y + cover + px(30), anchor="nw", fill=theme.MUTED, font=detail_font, tags=(tag,),
                               text=theme.ellipsize(tr("{artist} · {n} 首", artist=album.artist, n=len(album.tracks)),
                                                    measure_detail, cover))
            canvas.tag_bind(tag, "<ButtonPress-1>", lambda _, i=index, a=album: self._hover(i, a, theme.PRESS_LAYER))
            canvas.tag_bind(tag, "<ButtonRelease-1>", lambda _, a=album: self.open_album(a))
            canvas.tag_bind(tag, "<Enter>", lambda _, i=index, a=album: self._hover(i, a, theme.HOVER_LAYER))
            canvas.tag_bind(tag, "<Leave>", lambda _, i=index, a=album: self._hover(i, a, 0))
            self.cards.append((album, y))
        rows = (len(albums) + columns - 1) // columns
        canvas.configure(scrollregion=(0, 0, width, rows * row_height + px(10)))
        if reset:
            canvas.yview_moveto(0)
        self._want_visible_covers()

    def _blank(self, title):
        key = ("blank", title, theme.CURRENT)
        if key not in self.covers:
            self.cover_art[key] = _placeholder(self.px(COVER), self.px(14), title)
            self.covers[key] = ImageTk.PhotoImage(self.cover_art[key], master=self)
        return self.covers[key]

    def _hover(self, index, album, amount):
        """Lay the state layer over a card's cover (amount 0 takes it off): cards answer the pointer like buttons."""
        key = album.key if self.covers.get(album.key) is not None else ("blank", album.title, theme.CURRENT)
        art = self.cover_art.get(key)
        if art is None or not self.canvas.find_withtag(f"img{index}"):
            return
        if not amount:
            self.hovered = None
            self.canvas.itemconfigure(f"img{index}", image=self.covers[key])
            return
        picture = ImageTk.PhotoImage(_layered(art, self.px(14), theme.NAVY, amount), master=self)
        self.hovered = (index, picture)  # kept alive while shown
        self.canvas.itemconfigure(f"img{index}", image=picture)

    def _want_visible_covers(self):
        if not self.cards or not self.grid_box.winfo_ismapped():
            return
        top = self.canvas.canvasy(0)
        bottom = top + self.canvas.winfo_height()
        margin = self.px(COVER) * 2
        self._load_covers([(i, album) for i, (album, y) in enumerate(self.cards)
                           if y + self.px(COVER) >= top - margin and y <= bottom + margin])

    def _load_covers(self, albums):
        """Read the covers of (grid index, album) pairs in the background; index -1 for one not in the grid."""
        wanted = [(i, a) for i, a in albums if a.key not in self.covers and a.key not in self.cover_wanted]
        if not wanted:
            return
        for _, album in wanted:
            self.cover_wanted.add(album.key)
        generation, side, radius, background = self.cover_gen, self.px(COVER), self.px(14), theme.SURFACE
        jobs = [(i, album.key, album.cover_source) for i, album in wanted]

        def work():
            for index, key, source in jobs:
                if generation != self.cover_gen:
                    return
                image = local_library.album_cover(source, side) if source else None
                self.cover_queue.put((generation, index, key, _rounded(image, radius, background) if image else None))

        Thread(target=work, daemon=True).start()
        self._poll()

    def _poll(self):
        if self.timer is not None:
            return

        def tick():
            self.timer = None
            changed = False
            try:
                while True:
                    generation, index, key, image = self.cover_queue.get_nowait()
                    if image is None:  # no artwork: remembered, so the placeholder stays and it is not read again
                        self.covers[key] = None
                        continue
                    self.cover_art[key] = image
                    self.covers[key] = ImageTk.PhotoImage(image, master=self)
                    if generation == self.cover_gen and index >= 0:
                        self.canvas.itemconfigure(f"img{index}", image=self.covers[key])
                    if self.album is not None and self.album.key == key:
                        changed = True
            except Empty:
                pass
            if changed:
                self._fill_detail()
            if self.cover_wanted - set(self.covers) or self.scanning is not None or not self.messages.empty():
                self._drain_messages()
                self.timer = self.after(60, tick)

        self.timer = self.after(60, tick)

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
        elif self.mode == "playlists":
            self.playlist_uid = chosen[0][2:]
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
        else:
            uids = [p.uid for p in self.library.playlists]
            if self.playlist_uid not in uids:
                self.playlist_uid = uids[0] if uids else None
            for playlist in self.library.playlists:
                side.insert("", "end", iid="p:" + playlist.uid, text=playlist.name, values=(len(playlist.paths),))
            if self.playlist_uid is not None:
                side.selection_set("p:" + self.playlist_uid)
                side.see("p:" + self.playlist_uid)

    def _fill_detail(self, keep_side=False):
        px = self.px
        with_side = self.mode in ("artists", "playlists") and self.album is None
        if with_side:
            self.side_pane.grid(row=0, column=0, sticky="nsew", padx=px(0, 16))
            if self.mode == "playlists":
                self.side_actions.grid()
            else:
                self.side_actions.grid_remove()
            if not keep_side:
                self._fill_side()
        else:
            self.side_pane.grid_remove()
        for widget in (self.back_button, self.list_tools):
            widget.pack_forget()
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
            cover = self.covers.get(self.album.key)
            self.head_cover.configure(image=cover or self._blank(self.album.title))
            if cover is None:
                self._load_covers([(-1, self.album)])
            self.head_cover.grid()
            self.back_button.pack(side="left", padx=px(8, 0))
        elif self.mode == "artists":
            songs = self.library.artist_songs(self.artist) if self.artist else []
            self.head_kicker.configure(text=tr("艺人"))
            self.head_title.configure(text=self.artist or tr("还没有艺人"))
            albums = len({t.album_key for t in songs})
            self.head_detail.configure(text=tr("{a} 张专辑 · {n} 首", a=albums, n=len(songs)) if songs else "")
        elif self.mode == "playlists":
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
                self.list_tools.pack(side="left", padx=px(14, 0))
            else:
                self.head_detail.configure(text=tr("点左下角「新建歌单」，或导入 .m3u / .m3u8 文件。"))
        else:
            songs = self.library.songs(self.query)
            self.head_kicker.configure(text=tr("歌曲"))
            self.head_title.configure(text=tr("全部歌曲"))
            self.head_detail.configure(text=tr("{n} 首", n=len(songs)))
        words = self.query.casefold().split()
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        for position, track in enumerate(songs):
            if words and playlist is not None and not track.matches(words):
                continue
            number = (f"{track.disc}-{track.track}" if track.disc > 1 else str(track.track or "")) \
                if self.album is not None else str(position + 1)
            item = self.tree.insert("", "end", values=(number, track.title, track.shown_artist, track.shown_album,
                                                       _clock(track.duration) if track.duration else ""))
            self.rows[item] = (track.path, position if playlist is not None else None)
        self.tree.selection_set([i for i in selected if self.tree.exists(i)])
        theme.stripe(self.tree)
        self._buttons()

    def _selected_paths(self, all_if_none=True):
        items = self.tree.selection() or (self.tree.get_children() if all_if_none else ())
        return [self.rows[i][0] for i in items if i in self.rows]

    # --- actions --------------------------------------------------------------------------------------

    def send(self):
        if self.busy:
            return
        playlist = self.library.playlist(self.playlist_uid) if self.mode == "playlists" and self.album is None else None
        if playlist is not None and not self.tree.selection():
            self.on_send(playlist.name, list(playlist.paths))
        elif self.album is not None and not self.tree.selection():
            self.on_send(None, [t.path for t in self.album.tracks])
        else:
            self.on_send(None, self._selected_paths())

    def queue_selected(self):
        paths = self._selected_paths(all_if_none=False)
        if paths and not self.busy:
            self.on_queue(paths)

    def add_menu(self, widget=None):
        paths = self._selected_paths()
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
        widget = widget or self.add_button
        menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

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
        menu.add_command(label=tr("传入 iPod…"), command=lambda: self.on_send(None, paths),
                         state="disabled" if self.busy else "normal")
        if self.mode == "playlists" and self.album is None:
            menu.add_separator()
            menu.add_command(label=tr("移出歌单"), command=self.remove_entries)
        menu.add_separator()
        menu.add_command(label=tr("在文件夹中显示"), command=lambda: system.reveal(paths[0]))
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
        path = filedialog.askopenfilename(parent=self, title=tr("选择电脑上的播放列表文件"),
                                          filetypes=tr_types(PLAYLIST_TYPES))
        if not path:
            return
        try:
            playlist, missing = self.library.import_playlist_file(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror(tr("导入播放列表"), diagnostics.friendly_error(exc), parent=self)
            return
        self.save()
        note = tr("，{n} 项在这台电脑上找不到，已跳过", n=len(missing)) if missing else ""
        self.on_status(tr("已导入歌单「{name}」，共 {count} 首{note}。", name=playlist.name, count=len(playlist.paths), note=note))
        self.mode, self.album, self.playlist_uid = "playlists", None, playlist.uid
        self.refresh()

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
                                            filetypes=[(tr("M3U8 播放列表"), "*.m3u8")])
        if path:
            try:
                self.library.export_playlist(playlist.uid, path)
            except OSError as exc:
                messagebox.showerror(tr("导出歌单"), diagnostics.friendly_error(exc), parent=self)
                return
            self.on_status(tr("歌单已导出到 {path}", path=path))

    # --- folders and scanning -------------------------------------------------------------------------

    def folders_menu(self):
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label=tr("添加音乐文件夹…"), command=self.add_folder)
        if self.library.roots:
            remove = tk.Menu(menu, tearoff=False)
            for root in self.library.roots:
                remove.add_command(label=root, command=lambda r=root: self.remove_folder(r))
            menu.add_cascade(label=tr("移除文件夹"), menu=remove)
            menu.add_separator()
            for root in self.library.roots:
                menu.add_command(label=root, command=lambda r=root: system.open_folder(local_library.Path(r)))
        button = self.folders_button
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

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
        if self.scanning is not None or not self.library.roots:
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
