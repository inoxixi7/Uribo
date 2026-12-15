"""传到 iPod: the one sheet every way of sending opens.

It says what is about to happen (how many, about how large once converted, how much room is left after),
asks what to do with songs the iPod already has, which format lossless files go in and which iPod playlist
they also join, and offers 逐首检查… for the per-song preview. The App reads the files and finds the
duplicates first; the sheet only shows that and hands back the choices.

When something stands in the way the sheet keeps its shape and puts a block under the summary: yellow for a
model not yet tried on a real iPod (the main button becomes 我了解，开始传输), red when the batch does not fit
(the main button is off until it does), and for a read-only iPod the reason with 知道了 alone.
"""

import gc
import tkinter as tk
from dataclasses import dataclass, replace
from tkinter import ttk

import theme
from audio_convert import ALAC_MODES
from dialogs import center_dialog
from i18n import tr

# How lossless files are sent. auto and cd are the two lossless presets (LOSSLESS_MODES); aac trades them for
# room. Lossy files (MP3, AAC) are copied as they are whichever is chosen.
FORMATS = {
    "auto": "自动（无损 → ALAC）",
    "cd": "无损 → ALAC 16 位 / 44.1 kHz",
    "aac": "无损 → AAC（省空间）",
}
DEFAULT_FORMAT = "auto"
# What to do with a song the iPod already has: the concrete choices of DUPLICATE_MODES.
DUPLICATE_CHOICES = {
    "skip": "跳过",
    "replace": "替换原曲（保留星级和播放次数）",
    "keep_both": "保留两份",
}
SEND_CONFIRM = {"ask": "每次先确认", "direct": "直接按上次的设置传"}
DEFAULT_SEND_CONFIRM = "ask"


def apply_format(song, fmt, *, allow_alac):
    """song as it is sent in format fmt (one of FORMATS)."""
    from import_dialog import fit_audio

    if getattr(song, "is_video", False):
        return song
    song = fit_audio(song, allow_alac=allow_alac, lossless_mode="cd" if fmt == "cd" else "auto")
    if fmt == "aac" and _lossless(song) and "aac" in song.choices:
        song = replace(song, mode="aac")
    return song


def _lossless(song):
    """A lossless source: converted to ALAC, or ALAC already and copied as it is."""
    return song.mode in ALAC_MODES or getattr(song, "copy_requires_alac", False) or "alac-cd" in song.choices


def has_lossless(songs):
    """Whether the format choice changes anything for these songs."""
    return any(not getattr(s, "is_video", False) and _lossless(s) for s in songs)


@dataclass
class Choices:
    duplicate: str
    format: str
    target: object
    remember: bool
    quiet: bool = False  # 这一代机型以后不再提醒, ticked on the yellow block of an unverified model
    playlist: str = ""  # overwrite / append / new, when the iPod already has a playlist of the same name
    same_remember: bool = False  # 以后同名歌单都这样处理


@dataclass
class Plan:
    """What the sheet shows: filled in by the App after reading the files and checking the iPod."""
    title: str
    count_text: str  # 3 首
    sizes: dict  # format -> bytes on the iPod, about
    free: object  # bytes free on the iPod now, or None when unknown
    duplicates: int  # songs of the batch the iPod already has
    formats: tuple  # the FORMATS keys worth offering; empty when the choice changes nothing
    targets: tuple  # (key, label) for 同时加入 iPod 歌单; the first is 不加入
    target: object = None
    notes: tuple = ()  # lines shown under the summary, such as files that could not be read
    dup_sizes: dict = None  # format -> bytes of the songs the iPod already has: not written unless kept twice
    unverified: str = ""  # the name of a model not yet tried on a real iPod, the first time it is written
    readonly: tuple = ()  # (why, what still works) when the iPod cannot be written: nothing to choose then
    # (name, songs it holds, songs overwriting takes out, songs appending adds, the name a new one gets) when
    # a library playlist goes to an iPod that already has one called the same
    same_name: tuple = ()


class SendSheet(tk.Toplevel):
    """on_close(None) when cancelled, ("review", Choices) for 逐首检查…, ("send", Choices) for 开始传输."""

    def __init__(self, parent, px, plan, *, on_close, duplicate="skip", fmt=DEFAULT_FORMAT, on_help=None,
                 on_settings=None, same="overwrite"):
        super().__init__(parent)
        self.withdraw()
        self.px, self.plan, self.on_close = px, plan, on_close
        self.result = None
        self.title(plan.title)
        self.configure(bg=theme.CARD)
        self.resizable(False, False)
        if parent.winfo_viewable():
            self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda _: self.cancel())
        self.bind("<Return>", lambda _: self.cancel() if plan.readonly else self.start())

        body = tk.Frame(self, bg=theme.CARD, padx=px(28), pady=px(24))
        body.pack(fill="both", expand=True)
        body.columnconfigure((0, 1), weight=1, uniform="half")
        row = 0
        tk.Label(body, text=plan.title, bg=theme.CARD, fg=theme.NAVY, font=(theme.FONT, 17, "bold"),
                 anchor="w").grid(row=row, columnspan=2, sticky="w")
        row += 1
        self.summary = tk.Label(body, bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 10), anchor="w")
        self.summary.grid(row=row, columnspan=2, sticky="w", pady=px(4, 0))
        row += 1
        for note in plan.notes:
            tk.Label(body, text=note, bg=theme.CARD, fg=theme.WARN_TEXT, font=(theme.FONT, 9), anchor="w",
                     justify="left", wraplength=px(520)).grid(row=row, columnspan=2, sticky="w", pady=px(6, 0))
            row += 1

        self.duplicate = tk.StringVar(self, duplicate if duplicate in DUPLICATE_CHOICES else "skip")
        self.format = tk.StringVar(self, fmt if fmt in plan.formats else (plan.formats[0] if plan.formats else ""))
        self.quiet = tk.BooleanVar(self, False)
        self.same = tk.StringVar(self, same if same in ("overwrite", "append", "new") else "overwrite")
        self.same_remember = tk.BooleanVar(self, False)
        self.remember = tk.BooleanVar(self, False)
        self.format_box = self.target_box = self.room = None
        if plan.readonly:
            self._readonly_block(body, row, on_help)
            buttons = tk.Frame(body, bg=theme.CARD)
            buttons.grid(row=row + 1, columnspan=2, sticky="e", pady=px(18, 0))
            self.start_button = ttk.Button(buttons, text=tr("知道了"), style="Accent.TButton", command=self.cancel)
            self.start_button.pack(side="left")
            self._show_summary()
            self._present(parent)
            return
        if plan.unverified:
            row = self._unverified_block(body, row)
        self.room_row = row  # the red block of a batch that does not fit, shown by _show_summary when it applies
        row += 1
        if plan.same_name:
            row = self._same_name_block(body, row, on_settings)
        if plan.duplicates:
            box = ttk.Labelframe(body, text=" " + tr("其中 {n} 首已经在 iPod 上", n=f"{plan.duplicates:,}") + " ",
                                 style="Card.TLabelframe", padding=px(14, 8), labelanchor="nw")
            box.grid(row=row, columnspan=2, sticky="ew", pady=px(18, 0))
            for key, label in DUPLICATE_CHOICES.items():
                ttk.Radiobutton(box, text=tr(label), value=key, variable=self.duplicate, command=self._show_summary,
                                style="Card.TRadiobutton").pack(side="left", padx=px(0, 22))
            row += 1

        fields = [("format", tr("传输格式"))]
        if not plan.same_name:  # the playlist it goes into is the choice above
            fields.append(("target", tr("同时加入 iPod 歌单")))
        for column, (name, label) in enumerate(fields):
            tk.Label(body, text=label, bg=theme.CARD, fg=theme.NAVY, font=(theme.FONT, 10, "bold"),
                     anchor="w").grid(row=row, column=column, sticky="w", pady=px(18, 6),
                                      padx=px(0, 8) if column == 0 else px(8, 0))
        if fields:
            row += 1
        for column, (name, _) in enumerate(fields):
            box = ttk.Combobox(body, state="readonly", width=24)
            box.grid(row=row, column=column, sticky="ew", padx=px(0, 8) if column == 0 else px(8, 0))
            if name == "format" and plan.formats:
                box.configure(values=[tr(FORMATS[k]) for k in plan.formats])
                box.current(plan.formats.index(self.format.get()))
                box.bind("<<ComboboxSelected>>", self._pick_format)
                self.format_box = box
            elif name == "format":  # nothing lossless: every file is copied as it is
                box.configure(values=[tr("原格式（直接复制）")])
                box.current(0)
                box.configure(state="disabled")
            else:
                keys = [key for key, _ in plan.targets]
                box.configure(values=[label for _, label in plan.targets])
                box.current(keys.index(plan.target) if plan.target in keys else 0)
                self.target_box = box
        if fields:
            row += 1

        review = ttk.Frame(body, style=theme.round_box(body, theme.BAR, theme.BAR, radius=10), padding=(px(16), px(11)))
        review.grid(row=row, columnspan=2, sticky="ew", pady=px(18, 0))
        tk.Label(review, text=tr("要逐首改歌名、封面或格式？"), bg=theme.BAR, fg=theme.MUTED,
                 font=(theme.FONT, 10)).pack(side="left")
        self.review_link = theme.link(tk.Label(review, text=tr("逐首检查…"), bg=theme.BAR, fg=theme.BLUE,
                                               font=(theme.FONT, 10)))
        self.review_link.pack(side="right")
        self.review_link.bind("<Button-1>", lambda _: self.review())
        row += 1

        ttk.Checkbutton(body, text=tr("以后直接按这些设置传，不再询问（可在设置里改回）"), variable=self.remember,
                        style="Card.TCheckbutton").grid(row=row, columnspan=2, sticky="w", pady=px(14, 0))
        row += 1

        buttons = tk.Frame(body, bg=theme.CARD)
        buttons.grid(row=row, columnspan=2, sticky="e", pady=px(18, 0))
        ttk.Button(buttons, text=tr("取消"), command=self.cancel).pack(side="left", padx=px(0, 10))
        self.start_button = ttk.Button(buttons, text=tr("我了解，开始传输") if plan.unverified else tr("开始传输"),
                                       style="Accent.TButton", command=self.start)
        self.start_button.pack(side="left")
        self._show_summary()
        self._present(parent)

    def _present(self, parent):
        center_dialog(parent, self)
        self.deiconify()
        parent.after(60, theme.title_bar, self)
        self.grab_set()
        self.start_button.focus_set()

    def _pick_format(self, _=None):
        if self.format_box is None:
            return
        self.format.set(self.plan.formats[self.format_box.current()])
        self._show_summary()

    def _size(self, fmt, *, written=True):
        """Bytes the batch takes on the iPod in format fmt; written leaves out the songs it already has, which
        are skipped or take the place of their old copies, unless both are kept."""
        sizes, dups = self.plan.sizes or {}, self.plan.dup_sizes or {}
        size = sizes.get(fmt, next(iter(sizes.values()), 0))
        if written and self.duplicate.get() != "keep_both":
            size -= dups.get(fmt, next(iter(dups.values()), 0))
        return max(0, size or 0)

    def short(self):
        """Bytes the iPod lacks for the batch as chosen now: 0 when it fits or the room is not known."""
        if self.plan.free is None or self.plan.readonly:
            return 0
        return max(0, self._size(self.format.get()) - self.plan.free)

    def _show_summary(self):
        plan = self.plan
        parts = [plan.count_text]
        size = self._size(self.format.get(), written=False)
        if size and not plan.readonly:
            parts.append(tr("约 {size}（转换后）", size=theme.size_text(size)) if plan.formats
                         else tr("约 {size}", size=theme.size_text(size)))
        short = self.short()
        if plan.free is not None and not plan.readonly and not short:
            parts.append(tr("传完剩 {size}", size=theme.size_text(plan.free - self._size(self.format.get()))))
        self.summary.configure(text=" · ".join(parts))
        if plan.readonly:
            return
        if short:
            self._room_block(short)
        elif self.room is not None:
            self.room.grid_remove()
        self.start_button.configure(state="disabled" if short else "normal")

    def _block(self, body, row, fill, edge):
        """A tinted box under the summary that holds a warning."""
        px = self.px
        # Round corners and a faint edge of the block's own colour.
        style = theme.round_box(body, fill, theme.mix(fill, edge, 0.35), radius=10)
        box = ttk.Frame(body, style=style, padding=(px(16), px(12)))
        box.grid(row=row, columnspan=2, sticky="ew", pady=px(16, 0))
        return box

    def _lines(self, box, fill, color, title, text):
        px = self.px
        tk.Label(box, text=title, bg=fill, fg=color, font=(theme.FONT, 10, "bold"), anchor="w", justify="left",
                 wraplength=px(500)).pack(anchor="w")
        label = tk.Label(box, text=text, bg=fill, fg=color, font=(theme.FONT, 10), anchor="w", justify="left",
                         wraplength=px(500))
        label.pack(anchor="w", pady=px(6, 0))
        return label

    def _unverified_block(self, body, row):
        """Yellow: the first write to a model nobody has tried on a real iPod yet."""
        box = self._block(body, row, theme.WARN_FILL, theme.WARN_TEXT)
        self._lines(box, theme.WARN_FILL, theme.WARN_TEXT,
                    tr("{model} 还没有在真机上验证过", model=self.plan.unverified),
                    tr("建议先传 1–2 首，在 iPod 上确认能看到、能播放再大量传。改动前的曲库索引会自动备份到电脑。"))
        ttk.Checkbutton(body, text=tr("这一代机型以后不再提醒"), variable=self.quiet,
                        style="Card.TCheckbutton").grid(row=row + 1, columnspan=2, sticky="w", pady=self.px(10, 0))
        return row + 2

    def _room_block(self, short):
        """Red: the batch does not fit, and nothing is written until it does."""
        px = self.px
        if self.room is None:
            body = self.summary.master
            self.room = self._block(body, self.room_row, theme.ALERT_FILL, theme.DANGER)
            self.room_title = tk.Label(self.room, bg=theme.ALERT_FILL, fg=theme.DANGER, anchor="w",
                                       font=(theme.FONT, 10, "bold"))
            self.room_title.pack(anchor="w")
            self.room_bar = tk.Canvas(self.room, height=px(8), bg=theme.ALERT_FILL, highlightthickness=0)
            self.room_bar.pack(fill="x", pady=px(8, 0))
            self.room_bar.bind("<Configure>", lambda _: self._paint_room())
            self.room_tip = tk.Label(self.room, bg=theme.ALERT_FILL, fg=theme.DANGER, anchor="w", justify="left",
                                     font=(theme.FONT, 10), wraplength=px(500))
            self.room_tip.pack(anchor="w", pady=px(8, 0))
        self.room.grid()
        self.room_title.configure(text=tr("还差 {size}，一首都不会写入", size=theme.size_text(short)))
        fmt, free = self.format.get(), self.plan.free
        if "aac" in self.plan.formats and fmt != "aac" and self._size("aac") < self._size(fmt):
            saved = theme.size_text(self._size(fmt) - self._size("aac"))
            tip = (tr("可以少选一些，或把格式改成 AAC（预计省 {size}，够了）。", size=saved)
                   if self._size("aac") <= free else
                   tr("可以少选一些，或把格式改成 AAC（预计省 {size}，还不够）。", size=saved))
        else:
            tip = tr("可以少选一些，或先删掉 iPod 上用不到的歌。")
        self.room_tip.configure(text=tip)
        self._paint_room()

    def _paint_room(self):
        """The room there is (blue) against what the batch needs (the red rest)."""
        bar = self.room_bar
        bar.delete("all")
        width, height = bar.winfo_width() if bar.winfo_width() > 1 else self.px(400), self.px(8)
        need = self._size(self.format.get()) or 1
        middle, ends = height / 2, height / 2  # round ends: lines as thick as the bar, capped round
        split = max(ends, min(width - ends, width * min(1.0, (self.plan.free or 0) / need)))
        bar.create_line(ends, middle, width - ends, middle, fill=theme.DANGER, width=height, capstyle="round")
        bar.create_line(ends, middle, split, middle, fill=theme.BLUE, width=height, capstyle="round")

    def _same_name_block(self, body, row, on_settings):
        """The iPod has a playlist of the name already: make it the library's, add the new songs, or another."""
        px = self.px
        name, held, leaving, added, other = self.plan.same_name
        box = ttk.Labelframe(body, text=" " + tr("iPod 上已经有同名歌单「{name}」（{n} 首）", name=name, n=held) + " ",
                             style="Card.TLabelframe", padding=px(14, 8), labelanchor="nw")
        box.grid(row=row, columnspan=2, sticky="ew", pady=px(18, 0))
        choices = (
            ("overwrite", tr("覆盖，和资料库保持一致"),
             tr("顺序照资料库排；资料库里已经删掉的 {n} 首会移出这个歌单，歌本身留在 iPod 上。", n=leaving) if leaving
             else tr("顺序照资料库排；资料库里删掉的歌会移出这个歌单，歌本身留在 iPod 上。")),
            ("append", tr("只补上新歌"),
             tr("iPod 歌单里原有的歌和顺序都不动，{n} 首新歌加在末尾。", n=added) if added
             else tr("iPod 歌单里原有的歌和顺序都不动；资料库里没有新歌要补。")),
            ("new", tr("另建一个「{name}」", name=other), ""),
        )
        self.same_buttons = {}
        for key, title, detail in choices:
            button = ttk.Radiobutton(box, text=title, value=key, variable=self.same, style="Card.TRadiobutton")
            button.pack(anchor="w", pady=px(6, 0))
            self.same_buttons[key] = button
            if detail:
                tk.Label(box, text=detail, bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 9), anchor="w",
                         justify="left", wraplength=px(470)).pack(anchor="w", padx=px(26, 0))
        foot = tk.Frame(body, bg=theme.CARD)
        foot.grid(row=row + 1, columnspan=2, sticky="ew", pady=px(10, 0))
        ttk.Checkbutton(foot, text=tr("以后同名歌单都这样处理"), variable=self.same_remember,
                        style="Card.TCheckbutton").pack(side="left")
        if on_settings is not None:
            self.settings_link = theme.link(tk.Label(foot, text=tr("默认做法：设置 › 传输"), bg=theme.CARD,
                                                     fg=theme.BLUE, font=(theme.FONT, 10)))
            self.settings_link.pack(side="right")
            self.settings_link.bind("<Button-1>", lambda _: on_settings(self))
        return row + 2

    def _readonly_block(self, body, row, on_help):
        """Gray: the iPod cannot be written, why, and the way to the fix."""
        why, still = self.plan.readonly
        box = self._block(body, row, theme.BAR, theme.LINE)
        tk.Label(box, text=why, bg=theme.BAR, fg=theme.NAVY, font=(theme.FONT, 10, "bold"), anchor="w",
                 justify="left", wraplength=self.px(500)).pack(anchor="w")
        tk.Label(box, text=still, bg=theme.BAR, fg=theme.MUTED, font=(theme.FONT, 10), anchor="w", justify="left",
                 wraplength=self.px(500)).pack(anchor="w", pady=self.px(6, 0))
        if on_help is not None:
            self.help_link = theme.link(tk.Label(box, text=tr("了解怎么解决"), bg=theme.BAR, fg=theme.BLUE,
                                                 font=(theme.FONT, 10)))
            self.help_link.pack(anchor="w", pady=self.px(8, 0))
            self.help_link.bind("<Button-1>", lambda _: on_help(self))

    def choices(self):
        target = self.plan.targets[self.target_box.current()][0] if self.target_box is not None else self.plan.target
        return Choices(self.duplicate.get(), self.format.get() or DEFAULT_FORMAT, target, self.remember.get(),
                       self.quiet.get(), self.same.get() if self.plan.same_name else "",
                       self.same_remember.get() if self.plan.same_name else False)

    def _close(self, result):
        self.result = result
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        # Collect the sheet's variables here, on the interface thread: the transfer that follows runs in a worker
        # thread, and a collection there would delete them from the wrong thread, which crashes Tcl.
        gc.collect()
        self.on_close(result)

    def cancel(self):
        self._close(None)

    def review(self):
        self._close(("review", self.choices()))

    def start(self):
        if self.plan.readonly:
            self.cancel()
            return
        if str(self.start_button.cget("state")) == "disabled":
            return
        self._close(("send", self.choices()))
