"""The sidebar: where things are. 资料库 (the music on this computer and its playlists) above, the iPod (its card,
its kinds of content and its playlists) below, and 设置与备份 at the foot.

It is drawn on one canvas, so that the rows, the chosen row's blue pill and the iPod card look the same on every
system. It knows nothing of the library or the device: the window hands it what to show (Sidebar.show) and is
called back with the key of a row when one is clicked."""

import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

import system
import theme
from i18n import tr

WIDTH = 210  # before scaling


def count_text(count):
    """A count as the sidebar shows it: 1,204; nothing for an empty count."""
    if count in (None, ""):
        return ""
    return f"{count:,}" if isinstance(count, int) else str(count)


class Sidebar(tk.Frame):
    def __init__(self, master, px, *, on_select, on_new_playlist, on_eject, on_pick_device, on_rename_device,
                 on_explain_readonly, on_settings, on_drag=None, on_drop_device=None):
        """on_drag(what): files are being dragged over the sidebar ("enter") or left it ("leave"), so the window
        shows its drop zones. on_drop_device(paths): files dropped on the iPod card."""
        super().__init__(master, bg=theme.SIDE, width=px(WIDTH))
        self.px = px
        self.on_drag, self.on_drop_device = on_drag, on_drop_device
        self.drop_state = None  # None, or the card glows while files are dragged: "ready", "hover" (under them)
        self.on_select, self.on_new_playlist = on_select, on_new_playlist
        self.on_pick_device, self.on_rename_device = on_pick_device, on_rename_device
        self.on_explain_readonly = on_explain_readonly
        self.grid_propagate(False)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=theme.SIDE, highlightthickness=0, bd=0, width=px(WIDTH))
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scroll = ttk.Scrollbar(self, orient="vertical", style="Side.Vertical.TScrollbar",
                                    command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.canvas.bind("<Configure>", lambda _: self._draw())
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.canvas.bind(sequence, self._wheel)
        # Real buttons for what is pressed rather than chosen: they take the keyboard and say when they can't act.
        self.eject_button = ttk.Button(self.canvas, text="⏏", style="Flat.TButton", command=on_eject, width=2)
        foot = tk.Frame(self, bg=theme.SIDE)
        foot.grid(row=1, column=0, columnspan=2, sticky="ew", padx=px(8), pady=px(6, 10))
        self.gear = ImageTk.PhotoImage(theme.gear_icon(px(15), theme.NAVY, theme.SIDE), master=self)
        self.tools_button = ttk.Button(foot, text=tr("设置与备份"), image=self.gear, compound="left",
                                       style="Flat.TButton", command=lambda: on_settings(self.tools_button))
        self.tools_button.pack(side="left")
        self.measure = theme.measurer(self.canvas, (theme.FONT, 10))
        theme.enable_drop_events((self.canvas,), enter=self._drag_over, position=self._drag_over,
                                 leave=self._drag_leave, drop=self._dropped)
        self.data = None
        self.keys = {}        # canvas tag -> row key
        self.pictures = {}

    # --- what to show ---------------------------------------------------------------------------------

    def show(self, *, music, local_lists, device, device_rows, device_lists, selected):
        """music: the count of songs on this computer. local_lists and device_lists: (key, name, count).
        device: None while no iPod is open, else a dict with name, model, note (a line under the model or
        ""), picture (a PhotoImage), parts (for theme.storage_bar), caption, readonly. device_rows: (key, label,
        count) for 音乐, 有声书, 播客 … selected: the key of the chosen row."""
        device_key = None if device is None else tuple(
            (k, v) for k, v in sorted(device.items()) if k != "picture") + (id(device.get("picture")),)
        data = (music, tuple(local_lists), device_key, tuple(device_rows), tuple(device_lists), selected)
        self.device = device
        if data != self.data:
            self.data = data
            self._draw()

    @property
    def selected(self):
        return self.data[-1] if self.data else None

    # --- drawing --------------------------------------------------------------------------------------

    def _pill(self, width, height, fill, background=None, outline=None, dashed=False, radius=6):
        key = (width, height, fill, background, outline, dashed, radius)
        if key not in self.pictures:
            image = theme.rounded(width, height, self.px(radius), fill, background or theme.SIDE, outline, dashed)
            self.pictures[key] = ImageTk.PhotoImage(image, master=self)
        return self.pictures[key]

    def _draw(self):
        if self.data is None:
            return
        music, local_lists, _, device_rows, device_lists, selected = self.data
        px, canvas = self.px, self.canvas
        top = canvas.yview()[0]
        canvas.delete("all")
        self.keys = {}
        self.width = width = max(canvas.winfo_width(), px(WIDTH))
        self.y = px(14)
        self._heading(tr("资料库"), right=tr("本机"))
        self._row(("local", None), tr("音乐"), music, selected, icon="♫")
        self._subheading(tr("歌单"))
        for key, name, count in local_lists:
            self._row(("local-list", key), name, count, selected)
        self._row(("new-list", None), tr("＋ 新建歌单"), "", selected, link=True)
        self.y += px(8)
        canvas.create_line(px(16), self.y, width - px(16), self.y, fill=theme.LINE)
        self.y += px(8)
        self._heading("iPod", eject=self.device is not None)
        if self.device is None:
            self._no_device()
        else:
            self._card(selected)
            for key, label, count in device_rows:
                self._row(("ipod", key), label, count, selected)
            if device_lists:
                self._subheading(tr("iPod 上的歌单"))
                for key, name, count in device_lists:
                    self._row(("ipod", key), name, count, selected)
        self.y += px(10)
        canvas.configure(scrollregion=(0, 0, width, self.y))
        canvas.yview_moveto(top)

    def _heading(self, text, right=None, eject=False):
        px, canvas = self.px, self.canvas
        mid = self.y + px(12)
        canvas.create_text(px(16), mid, text=text, anchor="w", fill=theme.MUTED, font=(theme.FONT, 9, "bold"))
        if right:
            canvas.create_text(self.width - px(16), mid, text=right, anchor="e", fill=theme.MUTED,
                               font=(theme.FONT, 9))
        if eject:
            canvas.create_window(self.width - px(8), mid, window=self.eject_button, anchor="e")
        self.y += px(26)

    def _subheading(self, text):
        px = self.px
        self.canvas.create_text(px(16), self.y + px(14), text=text, anchor="w", fill=theme.MUTED,
                                font=(theme.FONT, 9))
        self.y += px(26)

    def _row(self, key, label, count, selected, icon=None, link=False):
        px, canvas = self.px, self.canvas
        height, inset = px(30), px(8)
        tag = f"row{len(self.keys)}"
        self.keys[tag] = key
        chosen = key == selected
        # A box the colour of the sidebar, so the whole row answers the pointer; over it the hover pill (shown
        # while the pointer is on the row) or the blue pill of the chosen row.
        canvas.create_rectangle(inset, self.y, self.width - inset, self.y + height, fill=theme.SIDE,
                                outline="", tags=tag)
        pill = self._pill(self.width - 2 * inset, height, theme.SELECTED if chosen else theme.NAV_HOVER)
        canvas.create_image(inset, self.y, anchor="nw", image=pill, tags=(tag, tag + "-pill"),
                            state="normal" if chosen else "hidden")
        mid = self.y + height // 2
        text = theme.SELECTED_TEXT if chosen else theme.BLUE if link else theme.NAVY
        x = px(16)
        if icon:
            canvas.create_text(x, mid, text=icon, anchor="w", fill=text, font=(theme.FONT, 11), tags=tag)
            x += px(20)
        counted = count_text(count)
        room = self.width - x - px(16) - (self.measure(counted) + px(10) if counted else 0)
        shown = theme.ellipsize(label, self.measure, room)
        canvas.create_text(x, mid, text=shown, anchor="w", fill=text, font=(theme.FONT, 10), tags=tag)
        if counted:
            canvas.create_text(self.width - px(16), mid, text=counted, anchor="e", tags=tag, font=(theme.FONT, 9),
                               fill=theme.SELECTED_TEXT if chosen else theme.MUTED)
        self._bind(tag, key)
        self.y += height + px(2)

    def _card(self, selected):
        """The iPod: its picture, name and model, a thin storage bar and how much is used and left."""
        px, canvas, dev = self.px, self.canvas, self.device
        inset, pad = px(10), px(10)
        width = self.width - 2 * inset
        note = dev.get("note") or ""
        height = px(92) + (px(16) if note else 0)
        tag = "card"
        self.keys[tag] = ("ipod", "library")
        fill, edge, dashed = theme.CARD, theme.LINE, False
        if self.drop_state is not None:  # files are being dragged: the card is a place to drop them too
            fill = theme.mix(theme.CARD, theme.BLUE, 0.12 if self.drop_state == "hover" else 0.06)
            edge, dashed = theme.BLUE, self.drop_state == "ready"
        canvas.create_image(inset, self.y, anchor="nw", tags=tag,
                            image=self._pill(width, height, fill, outline=edge, dashed=dashed, radius=8))
        picture = dev.get("picture")
        if picture is not None:
            canvas.create_image(inset + pad, self.y + pad, anchor="nw", image=picture, tags=tag)
        x = inset + pad + px(36)
        room = self.width - inset - pad - x
        bold = theme.measurer(canvas, (theme.FONT, 11, "bold"))
        name = canvas.create_text(x, self.y + px(12), anchor="nw", tags=(tag, "name"), fill=theme.NAVY,
                                  font=(theme.FONT, 11, "bold"), text=theme.ellipsize(dev["name"], bold, room))
        canvas.tag_bind(name, "<Double-1>", lambda _: self.on_rename_device())
        small = theme.measurer(canvas, (theme.FONT, 9))
        canvas.create_text(x, self.y + px(32), anchor="nw", tags=tag, fill=theme.MUTED, font=(theme.FONT, 9),
                           text=theme.ellipsize(dev.get("model") or "", small, room))
        bar_y = self.y + px(58)
        parts = dev.get("parts")
        if parts is not None:
            bar = theme.storage_bar(width - 2 * pad, px(6), parts, theme.CARD)
            key = ("bar", parts, width, theme.CURRENT)
            self.pictures[key] = ImageTk.PhotoImage(bar, master=self)
            canvas.create_image(inset + pad, bar_y, anchor="nw", image=self.pictures[key], tags=tag)
        caption = dev.get("caption") or ""
        canvas.create_text(inset + pad, bar_y + px(12), anchor="nw", tags=tag, fill=theme.MUTED,
                           font=(theme.FONT, 8), text=theme.ellipsize(caption, small, width - 2 * pad))
        if dev.get("readonly"):
            # Read-only is said on the card; clicking it explains why.
            label = tr("只读")
            w = small(label) + px(12)
            right = inset + width - pad
            canvas.create_image(right - w, bar_y + px(10), anchor="nw", tags="readonly",
                                image=self._pill(w, px(18), theme.WARN_FILL, theme.CARD, radius=4))
            canvas.create_text(right - w // 2, bar_y + px(19), text=label, fill=theme.WARN_TEXT,
                               font=(theme.FONT, 8), tags="readonly")
            canvas.tag_bind("readonly", "<ButtonRelease-1>", lambda _: self.on_explain_readonly())
        if note:
            canvas.create_text(inset + pad, bar_y + px(28), anchor="nw", tags=tag, fill=theme.WARN_TEXT,
                               font=(theme.FONT, 8), text=note)
        canvas.tag_bind(tag, "<ButtonRelease-1>", lambda _: self._click(("ipod", "library")))
        self.y += height + px(8)

    def _no_device(self):
        """No iPod open: say so, that it will appear by itself, and the way to open a folder by hand."""
        px, canvas = self.px, self.canvas
        inset, pad = px(10), px(12)
        width, height = self.width - 2 * inset, px(78)
        canvas.create_image(inset, self.y, anchor="nw",
                            image=self._pill(width, height, theme.SIDE, outline=theme.FIELD_LINE, dashed=True,
                                             radius=8))
        canvas.create_text(inset + pad, self.y + px(12), anchor="nw", text=tr("没有连接 iPod"), fill=theme.NAVY,
                           font=(theme.FONT, 10, "bold"))
        canvas.create_text(inset + pad, self.y + px(33), anchor="nw", text=tr("插上后会自动出现在这里"),
                           fill=theme.MUTED, font=(theme.FONT, 9))
        pick = canvas.create_text(inset + pad, self.y + px(52), anchor="nw", text=tr("选择 iPod 文件夹…"),
                                  fill=theme.BLUE, font=(theme.FONT, 9), tags="pick")
        canvas.tag_bind(pick, "<ButtonRelease-1>", lambda _: self.on_pick_device())
        self.y += height + px(8)

    # --- files dragged over ----------------------------------------------------------------------------

    def set_drop_state(self, state):
        """None, "ready" (files are being dragged in the window) or "hover" (they are over the card)."""
        if state != self.drop_state:
            self.drop_state = state
            if self.device is not None:
                self._draw()

    def card_at(self, x_root, y_root):
        """Whether the screen point is on the iPod card."""
        if self.device is None:
            return False
        canvas = self.canvas
        x, y = canvas.canvasx(x_root - canvas.winfo_rootx()), canvas.canvasy(y_root - canvas.winfo_rooty())
        box = canvas.bbox("card")
        return box is not None and box[0] <= x <= box[2] and box[1] <= y <= box[3]

    def _drag_over(self, event):
        if self.on_drag:
            self.on_drag("enter")
        over = self.card_at(event.x_root, event.y_root)
        self.set_drop_state("hover" if over else "ready")
        return "copy" if over else "refuse_drop"

    def _drag_leave(self, _event):
        if self.drop_state == "hover":
            self.set_drop_state("ready")
        if self.on_drag:
            self.on_drag("leave")

    def _dropped(self, event):
        over = self.card_at(event.x_root, event.y_root)
        self.set_drop_state(None)
        if self.on_drag:
            self.on_drag("drop")
        if not over or self.on_drop_device is None:
            return "refuse_drop"
        # tkdnd runs idle callbacks inside the drop. A timer lets the file manager finish the drag first.
        self.winfo_toplevel().after(0, self.on_drop_device, list(self.tk.splitlist(event.data)))
        return "copy"

    # --- the pointer ----------------------------------------------------------------------------------

    def _bind(self, tag, key):
        canvas = self.canvas
        canvas.tag_bind(tag, "<Enter>", lambda _: self._hover(tag, key, True))
        canvas.tag_bind(tag, "<Leave>", lambda _: self._hover(tag, key, False))
        canvas.tag_bind(tag, "<ButtonRelease-1>", lambda _: self._click(key))

    def _hover(self, tag, key, inside):
        if key != self.selected:
            self.canvas.itemconfigure(tag + "-pill", state="normal" if inside else "hidden")

    def _click(self, key):
        if key == ("new-list", None):
            self.on_new_playlist()
        elif key != self.selected:
            self.on_select(key)

    def _on_scroll(self, first, last):
        """The scrollbar shows only while the list is longer than its room."""
        self.scroll.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.scroll.grid_remove()
        else:
            self.scroll.grid(row=0, column=1, sticky="ns")

    def _wheel(self, event):
        if self.canvas.yview() == (0.0, 1.0):
            return
        if event.num == 4 or event.delta > 0:
            step = -1
        else:
            step = 1
        if system.MAC and getattr(event, "delta", 0):
            step = -event.delta
        self.canvas.yview_scroll(step, "units")

    # --- for the tests --------------------------------------------------------------------------------

    def texts(self):
        """Every text the sidebar shows, top to bottom."""
        canvas = self.canvas
        items = sorted(canvas.find_withtag("all"), key=lambda item: canvas.coords(item)[1:2] or [0])
        return [canvas.itemcget(item, "text") for item in items if canvas.type(item) == "text"]
