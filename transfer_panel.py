"""The panel that opens at the bottom of the main window while songs go to the iPod.

While the batch runs it shows the step, the file, a bar, the speed and the time left, and a 取消 button that
works until the library is committed. Afterwards it shows what happened, with the failed files one click away,
until 完成 is pressed. It only displays; the App runs the work and decides what the buttons do.
"""

import time
import tkinter as tk
from tkinter import ttk

import theme
from i18n import tr

STATS_AFTER_S = 2.0  # no speed or time left before the step has run this long; early numbers jump about


def _clock(seconds):
    seconds = max(0, round(seconds))
    if seconds < 60:
        return tr("{value} 秒", value=max(1, seconds))
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return tr("{minutes} 分 {seconds} 秒", minutes=minutes, seconds=seconds) if minutes < 10 and seconds else tr("{minutes} 分", minutes=minutes)
    hours, minutes = divmod(minutes, 60)
    return tr("{hours} 小时 {minutes} 分", hours=hours, minutes=minutes)


def _series(line):
    """What tells one step of the work from the next: the words before the first digit, and the count.

    The batch of a send split into several ("第 2/8 批 · ") stands in front and counts as part of the step.
    """
    batch = getattr(line, "batch", None)
    text = getattr(line, "inner", None) if batch else None
    text = str(line) if text is None else text
    head = next((i for i, c in enumerate(text) if c.isdigit()), len(text))
    return batch, text[:head].strip(), getattr(line, "total", None)


class TransferPanel(tk.Frame):
    """Running: one line with what is being sent, the step and the speed, 取消 on the right, the bar under it and
    a hint that the page can still be used. Finished: 传完了 with the time taken and the counts as chips, a row per
    failed file (its reason, 在文件夹中显示, 重试), a closing sentence, and 弹出 iPod and 完成."""

    MAX_ROWS = 3  # failed files listed in the panel; the rest are behind 查看全部

    def __init__(self, parent, px, *, on_cancel, on_done, on_eject, on_failures, on_reveal=None, on_retry=None):
        super().__init__(parent, bg=theme.CARD, highlightthickness=1, highlightbackground=theme.LINE,
                         padx=px(16), pady=px(12))
        self.px = px
        self.on_cancel, self.on_done, self.on_eject, self.on_failures = on_cancel, on_done, on_eject, on_failures
        self.on_reveal, self.on_retry = on_reveal, on_retry
        self.state = "hidden"  # hidden, running, finished
        self.started = None
        self.columnconfigure(0, weight=1)
        card = theme.CARD
        head = self.head = tk.Frame(self, bg=card)
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.title = tk.Label(head, bg=card, fg=theme.NAVY, font=(theme.FONT, 11, "bold"), anchor="w")
        self.title.pack(side="left")
        self.buttons = tk.Frame(head, bg=card)
        self.buttons.pack(side="right")
        self.cancel_button = ttk.Button(self.buttons, text=tr("取消"), command=self._cancel)
        self.step = tk.Label(head, bg=card, fg=theme.MUTED, font=(theme.FONT, 9), anchor="w")
        self.step.pack(side="left", fill="x", expand=True, padx=px(10, 0))
        self.chips = tk.Frame(head, bg=card)
        self.stats = tk.Label(head, bg=card, fg=theme.MUTED, font=(theme.FONT, 9), anchor="e")
        self.bar_row = tk.Frame(self, bg=card)
        self.bar_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=px(9, 0))
        self.bar_row.columnconfigure(0, weight=1)
        self.bar = ttk.Progressbar(self.bar_row, mode="indeterminate", maximum=100)
        self.bar.grid(row=0, column=0, sticky="ew")
        self.rows = tk.Frame(self, bg=card)  # the failed files
        self.rows.columnconfigure(0, weight=1)
        self.detail = tk.Label(self, bg=card, fg=theme.MUTED, font=(theme.FONT, 9), anchor="w", justify="left")
        self.detail.grid(row=3, column=0, sticky="ew", pady=px(8, 0))
        self.foot = tk.Frame(self, bg=card)
        self.eject_button = ttk.Button(self.foot, text=tr("弹出 iPod"), command=self.on_eject)
        self.done_button = ttk.Button(self.foot, text=tr("完成"), style="Accent.TButton", command=self.on_done)
        self.failures = theme.link(tk.Label(self.rows, bg=card, fg=theme.BLUE, font=(theme.FONT, 9), anchor="w"))
        self.failures.bind("<Button-1>", lambda _: self.on_failures())
        self._series_key = None
        self._series_start = None
        self._series_bytes = None
        self._series_step = None
        self._cancelling = False
        self.grid_remove()

    # Running ------------------------------------------------------------------------------------------

    def start(self, title):
        self.state = "running"
        self.started = time.monotonic()
        self._cancelling = False
        self._series_key = None
        self.title.configure(text=title, fg=theme.NAVY)
        self.step.configure(text=tr("正在准备…"))
        self.step.pack(side="left", fill="x", expand=True, padx=self.px(10, 0))
        self.chips.pack_forget()
        self.stats.configure(text="")
        self.stats.pack(side="right", padx=self.px(12, 12), before=self.step)
        self.rows.grid_remove()
        self.foot.grid_remove()
        self.detail.configure(text=tr("可以继续浏览和选歌；再点「传到 iPod」会排在这一批后面。"), fg=theme.FAINT)
        self.bar_row.grid()
        self.bar.configure(mode="indeterminate", maximum=100, value=0)
        self.bar.start(18)
        self.cancel_button.configure(text=tr("取消"), state="normal")
        self.cancel_button.pack(side="right")
        self.grid()

    @property
    def running(self):
        return self.state == "running"

    def update_line(self, line):
        """Show one status line of the running batch."""
        if not self.running:
            return
        if getattr(line, "cancellable", False) and not self._cancelling:
            self.cancel_button.configure(text=tr("取消"), state="normal")
        if getattr(line, "committing", False):
            self.cancel_button.configure(text=tr("正在提交"), state="disabled")
            self.step.configure(text=getattr(line, "note", None) or tr("正在提交曲库，这一步不能取消。"))
            self._indeterminate()
            self.stats.configure(text="")
            return
        self.step.configure(text=self._fit(str(line)))
        if self._cancelling:
            self.step.configure(text=tr("正在取消，处理完当前这一项后停止…"))
        fraction, step, total = (getattr(line, name, None) for name in ("fraction", "step", "total"))
        if fraction is None and step and total:
            fraction = max(0.0, (step - 0.5) / total)
        if fraction is None:
            self._indeterminate()
            self.stats.configure(text="")
            return
        self.bar.stop()
        self.bar.configure(mode="determinate", maximum=100, value=round(fraction * 100))
        self.stats.configure(text=self._stats(line, fraction))

    def _indeterminate(self):
        if str(self.bar["mode"]) != "indeterminate":
            self.bar.configure(mode="indeterminate", maximum=100, value=0)
            self.bar.start(18)

    def _stats(self, line, fraction):
        now = time.monotonic()
        key = _series(line)
        done_bytes = getattr(line, "done_bytes", None)
        step = getattr(line, "step", None)
        if key != self._series_key:
            self._series_key, self._series_start = key, now
            self._series_bytes, self._series_step = done_bytes, step
        parts = [f"{round(fraction * 100)}%"]
        elapsed = now - self._series_start
        if elapsed < STATS_AFTER_S:
            return "  ·  ".join(parts)
        total_bytes = getattr(line, "total_bytes", None)
        left = None
        if done_bytes is not None and total_bytes and self._series_bytes is not None:
            rate = (done_bytes - self._series_bytes) / elapsed
            if rate > 0:
                parts.append(f"{rate / 2**20:.1f} MB/s")
                left = (total_bytes - done_bytes) / rate
        elif step and line.total and self._series_step is not None and step > self._series_step:
            per_item = elapsed / (step - self._series_step)
            left = per_item * (line.total - step + 0.5)
        if left is not None:
            parts.append(tr("剩余约 ") + _clock(left))
        return "  ·  ".join(parts)

    def _fit(self, text):
        width = self.step.winfo_width() or self.px(400)
        return theme.ellipsize(text, theme.measurer(self.step, (theme.FONT, 9)), max(self.px(160), width - 4))

    def _cancel(self):
        if not self.running or self._cancelling:
            return
        self._cancelling = True
        self.cancel_button.configure(text=tr("正在取消…"), state="disabled")
        self.step.configure(text=tr("正在取消，处理完当前这一项后停止…"))
        self.on_cancel()

    # Finished -----------------------------------------------------------------------------------------

    def finish(self, title, summary, *, failures=0, ok=True, can_eject=True, failures_text=None,
               counts=(), failed_rows=(), retry=()):
        """The outcome, which stays until 完成 is pressed. failures is how many files could not go in.

        counts are (text, kind) chips beside the title, kind one of "ok", "plain" and "fail"; failed_rows are
        (file name, reason, path or None) of the files that failed, shown up to MAX_ROWS with 在文件夹中显示;
        retry are the files 重试 sends again (none: no 重试)."""
        px = self.px
        self.state = "finished"
        self.bar.stop()
        self.bar_row.grid_remove()
        self.cancel_button.pack_forget()
        self.stats.pack_forget()
        self.title.configure(text=("✓ " if ok and not counts else "") + title,
                             fg=(theme.OK_TEXT if ok else theme.WARN_TEXT) if not counts else theme.NAVY)
        took = time.monotonic() - self.started if self.started else None
        self.step.configure(text=tr("用时 {value}", value=_clock(took)) if took and counts else "")
        self.step.pack_forget()
        self.step.pack(side="left", padx=px(10, 0))
        for chip in self.chips.winfo_children():
            chip.destroy()
        fills = {"ok": (theme.OK_FILL, theme.OK_TEXT), "fail": (theme.ALERT_FILL, theme.ALERT),
                 "plain": (theme.BAR, theme.NAVY)}
        for text, kind in counts:
            fill, colour = fills.get(kind, fills["plain"])
            tk.Label(self.chips, text=text, bg=fill, fg=colour, font=(theme.FONT, 9, "bold"),
                     padx=px(9), pady=px(2)).pack(side="left", padx=px(0, 6))
        if counts:
            self.chips.pack(side="left", padx=px(10, 0))
        else:
            self.chips.pack_forget()
        self._fill_rows(failures, failures_text, failed_rows, retry)
        self.detail.configure(text=summary, fg=theme.MUTED,
                              wraplength=max(px(300), self.winfo_width() - px(260)))
        self.foot.grid(row=3, column=1, sticky="se", pady=px(8, 0))
        self.done_button.pack(side="right")
        if can_eject:
            self.eject_button.pack(side="right", padx=px(0, 8))
        else:
            self.eject_button.pack_forget()
        self.grid()

    def _fill_rows(self, failures, failures_text, failed_rows, retry):
        px = self.px
        for child in self.rows.winfo_children():
            if child is not self.failures:
                child.destroy()
        self.failures.grid_remove()
        if not failures:
            self.rows.grid_remove()
            return
        fill = theme.ALERT_FILL
        shown = list(failed_rows)[:self.MAX_ROWS]
        for index, (name, reason, path) in enumerate(shown):
            row = tk.Frame(self.rows, bg=fill, padx=px(12), pady=px(7))
            row.grid(row=index, column=0, sticky="ew", pady=px(0, 4))
            row.columnconfigure(1, weight=1)
            tk.Label(row, text=name, bg=fill, fg=theme.NAVY, font=(theme.FONT, 10, "bold")).grid(row=0, column=0)
            tk.Label(row, text=reason, bg=fill, fg=theme.ALERT, font=(theme.FONT, 10), anchor="w",
                     justify="left", wraplength=px(420)).grid(row=0, column=1, sticky="ew", padx=px(14, 10))
            links = tk.Frame(row, bg=fill)
            links.grid(row=0, column=2, sticky="e")
            if path is not None and self.on_reveal:
                reveal = theme.link(tk.Label(links, text=tr("在文件夹中显示"), bg=fill, fg=theme.BLUE,
                                             font=(theme.FONT, 9)))
                reveal.bind("<Button-1>", lambda _, p=path: self.on_reveal(p))
                reveal.pack(side="left", padx=px(0, 14))
            if index == 0 and retry and self.on_retry:
                again = theme.link(tk.Label(links, text=tr("重试这 {n} 首", n=len(retry)), bg=fill, fg=theme.BLUE,
                                            font=(theme.FONT, 9)))
                again.bind("<Button-1>", lambda _, r=tuple(retry): self.on_retry(r))
                again.pack(side="left")
        if failures > len(shown) or not shown:
            self.failures.configure(text=failures_text or tr("查看 {failures} 项未能传入的文件及原因", failures=failures))
            self.failures.grid(row=len(shown), column=0, sticky="w", pady=px(2, 0))
        self.rows.grid(row=2, column=0, columnspan=2, sticky="ew", pady=px(10, 0))

    def set_eject_state(self, enabled):
        self.eject_button.configure(state="normal" if enabled else "disabled")

    def hide(self):
        self.state = "hidden"
        self.bar.stop()
        self.grid_remove()
