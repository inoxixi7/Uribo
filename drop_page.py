"""The page an iPod's audiobooks, podcasts, videos or photos show while it has none: all of it is a drop zone.

A dashed frame round the whole page, a drawn icon, what to do in a line, and the buttons to choose files (and,
on the podcasts page, to subscribe to a feed). Files dropped anywhere on it go where the buttons send them.
"""

import tkinter as tk
from tkinter import ttk

import theme


class DropPage(tk.Frame):
    def __init__(self, master, px, *, on_drop):
        """on_drop(event): files dropped on the page (a tkdnd <<Drop>> event)."""
        super().__init__(master, bg=theme.SURFACE)
        self.px = px
        self.kind = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=theme.SURFACE, highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew", pady=px(14, 0))
        self.inner = tk.Frame(self.canvas, bg=theme.SURFACE)
        self.window = self.canvas.create_window(0, 0, anchor="center", window=self.inner)
        self.icon = tk.Canvas(self.inner, width=px(56), height=px(56), bg=theme.SURFACE, highlightthickness=0, bd=0)
        self.icon.pack()
        self.title = tk.Label(self.inner, bg=theme.SURFACE, fg=theme.NAVY, font=(theme.FONT, 16, "bold"))
        self.title.pack(pady=px(10, 8))
        self.body = tk.Label(self.inner, bg=theme.SURFACE, fg=theme.MUTED, font=(theme.FONT, 10), justify="center",
                             wraplength=px(520))
        self.body.pack()
        self.buttons = tk.Frame(self.inner, bg=theme.SURFACE)
        self.buttons.pack(pady=px(20, 12))
        self.formats = tk.Label(self.inner, bg=theme.SURFACE, fg=theme.FAINT, font=(theme.FONT, 9))
        self.formats.pack()
        self.canvas.bind("<Configure>", self._paint)
        theme.enable_file_drop((self, self.canvas, self.inner, self.icon, self.title, self.body, self.formats), on_drop)

    def show(self, kind, title, body, formats, actions):
        """kind: "audiobooks", "podcasts", "videos" or "photos" (the icon); actions: (label, command, accent,
        enabled) from left to right."""
        self.kind = kind
        self.title.configure(text=title)
        self.body.configure(text=body)
        self.formats.configure(text=formats)
        for child in self.buttons.winfo_children():
            child.destroy()
        for index, (label, command, accent, enabled) in enumerate(actions):
            ttk.Button(self.buttons, text=label, command=command, style="Accent.TButton" if accent else "TButton",
                       state="normal" if enabled else "disabled").pack(side="left", padx=self.px(0 if not index else 10, 0))
        self._draw_icon()
        self._paint()

    def _paint(self, _=None):
        """The dashed frame round the page, its corners rounded, and the words in the middle of it."""
        canvas, px = self.canvas, self.px
        canvas.delete("frame")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < px(40) or height < px(40):
            return
        inset, radius, dash = px(1), px(14), (px(6), px(5))
        left, top, right, bottom = inset, inset, width - inset - 1, height - inset - 1
        line = dict(fill=theme.FIELD_LINE, width=max(1, px(1.5)), dash=dash, tags=("frame",))
        canvas.create_line(left + radius, top, right - radius, top, **line)
        canvas.create_line(left + radius, bottom, right - radius, bottom, **line)
        canvas.create_line(left, top + radius, left, bottom - radius, **line)
        canvas.create_line(right, top + radius, right, bottom - radius, **line)
        corner = dict(style="arc", outline=theme.FIELD_LINE, width=max(1, px(1.5)), tags=("frame",))
        size = 2 * radius
        canvas.create_arc(left, top, left + size, top + size, start=90, extent=90, **corner)
        canvas.create_arc(right - size, top, right, top + size, start=0, extent=90, **corner)
        canvas.create_arc(left, bottom - size, left + size, bottom, start=180, extent=90, **corner)
        canvas.create_arc(right - size, bottom - size, right, bottom, start=270, extent=90, **corner)
        canvas.coords(self.window, width // 2, height * 0.46)

    def _draw_icon(self):
        """A plain line drawing of what the page holds: a microphone, a book, a film frame or a picture."""
        icon, px = self.icon, self.px
        icon.delete("all")
        icon.configure(bg=theme.SURFACE)
        s = px(56)
        pen = dict(fill="", outline=theme.MUTED, width=max(2, px(2.2)))
        stroke = dict(fill=theme.MUTED, width=max(2, px(2.2)), capstyle="round")
        if self.kind == "podcasts":
            icon.create_oval(s * .36, s * .08, s * .64, s * .60, **pen)
            icon.create_arc(s * .24, s * .26, s * .76, s * .74, start=180, extent=180, style="arc",
                            outline=theme.MUTED, width=max(2, px(2.2)))
            icon.create_line(s * .5, s * .74, s * .5, s * .90, **stroke)
            icon.create_line(s * .36, s * .90, s * .64, s * .90, **stroke)
        elif self.kind == "audiobooks":
            icon.create_line(s * .5, s * .22, s * .5, s * .84, **stroke)
            icon.create_polygon(s * .5, s * .22, s * .14, s * .14, s * .14, s * .76, s * .5, s * .84, **pen)
            icon.create_polygon(s * .5, s * .22, s * .86, s * .14, s * .86, s * .76, s * .5, s * .84, **pen)
        elif self.kind == "videos":
            icon.create_rectangle(s * .10, s * .20, s * .90, s * .80, **pen)
            icon.create_polygon(s * .42, s * .36, s * .64, s * .50, s * .42, s * .64, fill=theme.MUTED, outline="")
        else:
            icon.create_rectangle(s * .10, s * .18, s * .90, s * .82, **pen)
            icon.create_oval(s * .62, s * .28, s * .76, s * .42, **pen)
            icon.create_line(s * .14, s * .76, s * .40, s * .48, s * .58, s * .66, s * .70, s * .56, s * .88, s * .74,
                             **stroke, joinstyle="round")
