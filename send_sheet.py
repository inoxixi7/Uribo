"""传到 iPod: the one sheet every way of sending opens.

It says what is about to happen (how many, about how large once converted, how much room is left after),
asks what to do with songs the iPod already has, which format lossless files go in and which iPod playlist
they also join, and offers 逐首检查… for the per-song preview. The App reads the files and finds the
duplicates first; the sheet only shows that and hands back the choices.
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


class SendSheet(tk.Toplevel):
    """on_close(None) when cancelled, ("review", Choices) for 逐首检查…, ("send", Choices) for 开始传输."""

    def __init__(self, parent, px, plan, *, on_close, duplicate="skip", fmt=DEFAULT_FORMAT):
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
        self.bind("<Return>", lambda _: self.start())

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
        if plan.duplicates:
            box = tk.LabelFrame(body, text=" " + tr("其中 {n} 首已经在 iPod 上", n=f"{plan.duplicates:,}") + " ",
                                bg=theme.CARD, fg=theme.NAVY, font=(theme.FONT, 10, "bold"), bd=1, relief="solid",
                                highlightthickness=0, padx=px(14), pady=px(8), labelanchor="nw")
            box.configure(highlightbackground=theme.LINE)
            box.grid(row=row, columnspan=2, sticky="ew", pady=px(18, 0))
            for key, label in DUPLICATE_CHOICES.items():
                ttk.Radiobutton(box, text=tr(label), value=key, variable=self.duplicate,
                                style="Card.TRadiobutton").pack(side="left", padx=px(0, 22))
            row += 1

        self.format = tk.StringVar(self, fmt if fmt in plan.formats else (plan.formats[0] if plan.formats else ""))
        self.format_box = self.target_box = None
        fields = [("format", tr("传输格式")), ("target", tr("同时加入 iPod 歌单"))]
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

        review = tk.Frame(body, bg=theme.BAR, padx=px(16), pady=px(11))
        review.grid(row=row, columnspan=2, sticky="ew", pady=px(18, 0))
        tk.Label(review, text=tr("要逐首改歌名、封面或格式？"), bg=theme.BAR, fg=theme.MUTED,
                 font=(theme.FONT, 10)).pack(side="left")
        self.review_link = theme.link(tk.Label(review, text=tr("逐首检查…"), bg=theme.BAR, fg=theme.BLUE,
                                               font=(theme.FONT, 10)))
        self.review_link.pack(side="right")
        self.review_link.bind("<Button-1>", lambda _: self.review())
        row += 1

        self.remember = tk.BooleanVar(self, False)
        ttk.Checkbutton(body, text=tr("以后直接按这些设置传，不再询问（可在设置里改回）"), variable=self.remember,
                        style="Card.TCheckbutton").grid(row=row, columnspan=2, sticky="w", pady=px(14, 0))
        row += 1

        buttons = tk.Frame(body, bg=theme.CARD)
        buttons.grid(row=row, columnspan=2, sticky="e", pady=px(18, 0))
        ttk.Button(buttons, text=tr("取消"), command=self.cancel).pack(side="left", padx=px(0, 10))
        self.start_button = ttk.Button(buttons, text=tr("开始传输"), style="Accent.TButton", command=self.start)
        self.start_button.pack(side="left")
        self._show_summary()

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

    def _show_summary(self):
        plan = self.plan
        parts = [plan.count_text]
        size = plan.sizes.get(self.format.get()) if plan.sizes else None
        if size is None and plan.sizes:
            size = next(iter(plan.sizes.values()))
        if size:
            parts.append(tr("约 {size}（转换后）", size=theme.size_text(size)) if plan.formats
                         else tr("约 {size}", size=theme.size_text(size)))
        if plan.free is not None:
            parts.append(tr("传完剩 {size}", size=theme.size_text(max(0, plan.free - (size or 0)))))
        self.summary.configure(text=" · ".join(parts))

    def choices(self):
        target = self.plan.targets[self.target_box.current()][0] if self.target_box is not None else self.plan.target
        return Choices(self.duplicate.get(), self.format.get() or DEFAULT_FORMAT, target, self.remember.get())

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
        if str(self.start_button.cget("state")) == "disabled":
            return
        self._close(("send", self.choices()))
