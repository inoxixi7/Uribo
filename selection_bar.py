"""The dark bar of actions that appears at the foot of a page while something is selected.

Nothing selected, nothing to send: the bar is the only place the actions on a selection live (传到 iPod,
加入歌单, 试听 on the library; 加入 iPod 歌单, 拷回电脑, 改信息 / 封面, 从 iPod 删除 on the iPod). It says what is selected on the left and holds the
actions on the right, the main one in blue, and ✕ to clear the selection.
"""

import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

import theme


class SelectionBar(tk.Canvas):
    def __init__(self, master, px, *, background, on_clear):
        super().__init__(master, height=px(60), bg=background, highlightthickness=0, bd=0)
        self.px, self.background, self.on_clear = px, background, on_clear
        self.picture = None
        self.inner = tk.Frame(self, bg=theme.DOCK)
        self.window = self.create_window(0, 0, anchor="nw", window=self.inner)
        self.title = tk.Label(self.inner, bg=theme.DOCK, fg=theme.DOCK_TEXT, font=(theme.FONT, 11, "bold"))
        self.title.pack(side="left", padx=px(4, 10))
        self.detail = tk.Label(self.inner, bg=theme.DOCK, fg=theme.DOCK_MUTED, font=(theme.FONT, 9))
        self.detail.pack(side="left")
        self.close_button = ttk.Button(self.inner, text="✕", width=2, style="Dock.TButton", command=on_clear)
        self.close_button.pack(side="right", padx=px(10, 0))
        self.buttons = {}
        self.labels = ()
        self.bind("<Configure>", self._paint)

    def _paint(self, _=None):
        if not self.winfo_exists():
            return
        px = self.px
        width, height = max(self.winfo_width(), px(40)), max(self.winfo_height(), px(40))
        image = theme.rounded(width, height, px(12), theme.DOCK, self.background)
        self.picture = ImageTk.PhotoImage(image, master=self)
        self.delete("back")
        self.create_image(0, 0, anchor="nw", image=self.picture, tags=("back",))
        self.tag_lower("back")
        inset = px(16)
        self.coords(self.window, inset, (height - self.inner.winfo_reqheight()) // 2)
        self.itemconfigure(self.window, width=width - 2 * inset)

    def show(self, title, detail, actions):
        """actions: (label, command, accent, enabled) from left to right; accent is True for the main action
        (blue) or "danger" for one that deletes (red)."""
        self.title.configure(text=title)
        self.detail.configure(text=detail)
        labels = tuple(label for label, *_ in actions)
        if labels != self.labels:
            for button in self.buttons.values():
                button.destroy()
            self.buttons = {}
            for label, _, accent, _ in reversed(actions):  # the style is set once: on its first <Map> it is
                # redrawn for the dark bar (theme._fit_button), and setting it again would undo that
                style = "Danger.TButton" if accent == "danger" else "Accent.TButton" if accent else "Dock.TButton"
                button = ttk.Button(self.inner, text=label, style=style)
                button.pack(side="right", padx=self.px(8, 0))  # left of ✕, packed first, in reverse order
                self.buttons[label] = button
            self.labels = labels
        for label, command, accent, enabled in actions:
            self.buttons[label].configure(command=command, state="normal" if enabled else "disabled")
        if not self.winfo_ismapped():
            self.grid()
        self.winfo_toplevel().after_idle(self._paint)  # held by the window, which cancels it if it closes first

    def hide(self):
        self.grid_remove()
