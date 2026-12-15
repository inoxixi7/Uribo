"""The two places files dragged into the window can go: 放到资料库 and 直接传到 iPod.

While files are dragged over the window, the page is covered by two zones side by side. The one under the
pointer fills with blue; letting go there hands the paths to its callback. The zones are drawn on canvases, so
their corners are round and the edge of the library zone is dashed, as in the wireframe.
"""

import tkinter as tk

from i18n import tr
import theme

LIBRARY, IPOD = "library", "ipod"


def dropped_paths(widget, event):
    """The paths of a tkdnd <<Drop>> event, braces and spaces dealt with."""
    return list(widget.tk.splitlist(event.data))


class DropOverlay(tk.Frame):
    def __init__(self, master, px, *, on_library, on_ipod, on_hide=None):
        """on_library(paths), on_ipod(paths): what a drop on each zone does. on_hide(): the zones went away,
        dropped on or not (the sidebar's card stops glowing then)."""
        super().__init__(master, bg=theme.SURFACE)
        self.px, self.on_library, self.on_ipod, self.on_hide = px, on_library, on_ipod, on_hide
        self.hovered, self.ipod_ready, self.ipod_note = None, True, ""
        self.timer = None
        self.pictures = {}
        self.columnconfigure((0, 1), weight=1, uniform="zones")
        self.rowconfigure(0, weight=1)
        self.zones = {}
        for column, zone in enumerate((LIBRARY, IPOD)):
            canvas = tk.Canvas(self, bg=theme.SURFACE, highlightthickness=0, bd=0)
            canvas.grid(row=0, column=column, sticky="nsew", padx=px(0, 12) if column == 0 else px(12, 0))
            canvas.bind("<Configure>", lambda _, z=zone: self._draw(z))
            self.zones[zone] = canvas
        # The gap between the zones is part of the overlay: crossing it must not close it.
        theme.enable_drop_events((self,), enter=self._enter_gap, position=self._enter_gap, leave=self._leave,
                                 drop=lambda _: self._refuse())
        for zone, canvas in self.zones.items():
            theme.enable_drop_events((canvas,), enter=lambda e, z=zone: self._enter(z), position=lambda e, z=zone:
                                     self._enter(z), leave=self._leave, drop=lambda e, z=zone: self._drop(z, e))

    # --- showing ----------------------------------------------------------------------------------------

    @property
    def shown(self):
        return bool(self.winfo_manager())

    def show(self, *, ipod_ready=True, ipod_note=""):
        """Cover the page. ipod_ready: an iPod is open (read-only counts: the sheet then says why). ipod_note:
        the line the iPod zone shows instead of its hint when it cannot take the files."""
        self._cancel()
        changed = (ipod_ready, ipod_note) != (self.ipod_ready, self.ipod_note)
        self.ipod_ready, self.ipod_note = ipod_ready, ipod_note
        if not self.shown:
            self.hovered = None
            self.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.lift()
            changed = True
        if changed:
            for zone in self.zones:
                self._draw(zone)

    def hide(self):
        self._cancel()
        if self.shown:
            self.place_forget()
            self.hovered = None
            if self.on_hide:
                self.on_hide()

    def keep(self):
        """Something else in the window took the drag (the sidebar): stay up."""
        self._cancel()

    def leave_soon(self):
        """The drag left a drop target. If it does not come back to one in a moment, it left the window."""
        self._cancel()
        self.timer = self.winfo_toplevel().after(150, self.hide)

    def _cancel(self):
        if self.timer is not None:
            self.winfo_toplevel().after_cancel(self.timer)
            self.timer = None

    # --- the drag ---------------------------------------------------------------------------------------

    def _enter(self, zone):
        self._cancel()
        if self.hovered != zone:
            self.hovered = zone
            for name in self.zones:
                self._draw(name)
        return "copy" if zone == LIBRARY or self.ipod_ready else "refuse_drop"

    def _enter_gap(self, _=None):
        self._cancel()
        if self.hovered is not None:
            self.hovered = None
            for name in self.zones:
                self._draw(name)
        return "refuse_drop"

    def _leave(self, _=None):
        self.leave_soon()

    def _refuse(self):
        self.hide()
        return "refuse_drop"

    def _drop(self, zone, event):
        paths = dropped_paths(self, event)
        self.hide()
        if zone == IPOD and not self.ipod_ready:
            return "refuse_drop"
        callback = self.on_library if zone == LIBRARY else self.on_ipod
        # tkdnd runs idle callbacks inside the drop. A timer lets the file manager finish the drag first.
        self.winfo_toplevel().after(0, callback, paths)
        return "copy"

    # --- drawing ----------------------------------------------------------------------------------------

    def _box(self, width, height, fill, edge, dashed):
        key = (width, height, fill, edge, dashed, theme.CURRENT)
        if key not in self.pictures:
            from PIL import ImageTk
            image = theme.rounded(width, height, self.px(14), fill, theme.SURFACE, edge, dashed)
            self.pictures[key] = ImageTk.PhotoImage(image, master=self)
        return self.pictures[key]

    def _draw(self, zone):
        canvas, px = self.zones[zone], self.px
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < px(60) or height < px(60):
            return
        hot = self.hovered == zone and (zone == LIBRARY or self.ipod_ready)
        off = zone == IPOD and not self.ipod_ready
        fill = theme.mix(theme.SURFACE, theme.BLUE, 0.09) if hot else theme.CARD
        edge = theme.BLUE if hot else theme.FIELD_LINE
        canvas.create_image(0, 0, anchor="nw", image=self._box(width, height, fill, edge, dashed=not hot))
        ink = theme.FAINT if off else theme.BLUE if hot and zone == IPOD else theme.NAVY
        middle, top = width // 2, height * 0.42
        if zone == LIBRARY:
            self._folder(canvas, middle, top - px(46), ink)
        else:
            self._ipod(canvas, middle, top - px(46), ink, fill)
        if zone == LIBRARY:
            title = tr("放到资料库")
            body = tr("文件夹会成为一个音乐文件夹，以后自动扫描；单个文件加进「音乐」。不碰 iPod。")
            hint = ""
        else:
            title = tr("直接传到 iPod")
            body = tr("松手后打开同一张「传到 iPod」确认表。CUE 整轨、歌单文件 .m3u8 也在这里处理。")
            hint = self.ipod_note if off else tr("也可以直接拖到左边的 iPod 卡片上")
        wrap = min(width - px(60), px(380))
        canvas.create_text(middle, top + px(6), text=title, fill=ink, font=(theme.FONT, 16, "bold"), anchor="n")
        body_id = canvas.create_text(middle, top + px(40), text=body, fill=theme.FAINT if off else theme.MUTED,
                                     font=(theme.FONT, 10), anchor="n", justify="center", width=wrap)
        if hint:
            bottom = canvas.bbox(body_id)[3]
            canvas.create_text(middle, bottom + px(16), text=hint, fill=theme.DANGER if off else theme.MUTED,
                               font=(theme.FONT, 9), anchor="n", justify="center", width=wrap, tags="hint")

    def _folder(self, canvas, x, y, ink):
        """A folder with a plus in it."""
        px = self.px
        w, h, line = px(34), px(26), max(1, px(2))
        left, top = x - w // 2, y - h // 2
        canvas.create_line(left, top + px(4), left, top + h, left + w, top + h, left + w, top + px(8),
                           left + px(15), top + px(8), left + px(11), top + px(4), left, top + px(4),
                           fill=ink, width=line, joinstyle="round")
        canvas.create_line(x, top + px(12), x, top + h - px(4), fill=ink, width=line)
        canvas.create_line(x - px(6), top + px(17), x + px(6), top + px(17), fill=ink, width=line)

    def _ipod(self, canvas, x, y, ink, fill):
        """A small iPod: the body, its screen and its wheel."""
        px = self.px
        w, h, line = px(24), px(36), max(1, px(2))
        left, top = x - w // 2, y - h // 2
        key = ("ipod", w, h, ink, fill, theme.CURRENT)
        if key not in self.pictures:
            from PIL import ImageTk
            self.pictures[key] = ImageTk.PhotoImage(theme.rounded(w, h, px(5), fill, fill, ink), master=self)
        canvas.create_image(left, top, anchor="nw", image=self.pictures[key])
        canvas.create_rectangle(left + px(5), top + px(5), left + w - px(5), top + px(15), outline=ink, width=line)
        canvas.create_oval(x - px(6), top + px(19), x + px(6), top + px(31), outline=ink, width=line)
