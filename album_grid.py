"""The grid of album covers both music pages browse by: the library on this computer and the music on the iPod.

The grid only draws albums and follows the pointer. What an album is, where its cover comes from and what a
badge on it says are the page's business: an album needs .key, .title, .artist and .tracks, and the page gives
read_cover(album, side), called on a worker thread, which returns a PIL image or None.
"""

import colorsys
import hashlib
from queue import Empty, Queue
import sys
from threading import Thread
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageTk

from cover_dialog import _bind_mousewheel
from i18n import tr
import system
import theme

CARD, COVER, GAP = 160, 140, 22
MIN_COLUMNS, SMALLEST = 3, 96  # a narrow window still shows three albums a row; covers never shrink below SMALLEST
KEEP = 240  # covers and placeholders held as Tk images at most: Windows gives a process 10,000 GDI handles


def rounded(image, radius, background):
    """image with rounded corners on an opaque background (Tk draws canvas images without blending edges)."""
    fine = 3
    w, h = image.size
    mask = Image.new("L", (w * fine, h * fine), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * fine - 1, h * fine - 1), radius=radius * fine, fill=255)
    mask = mask.resize((w, h), Image.Resampling.LANCZOS)
    out = Image.new("RGB", (w, h), background)
    out.paste(image.convert("RGB"), mask=mask)
    return out


def layered(image, radius, colour, amount):
    """A rounded cover with a state layer of colour at amount over it, the corners left as they are."""
    fine = 3
    w, h = image.size
    mask = Image.new("L", (w * fine, h * fine), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * fine - 1, h * fine - 1), radius=radius * fine,
                                           fill=round(255 * amount))
    mask = mask.resize((w, h), Image.Resampling.LANCZOS)
    return Image.composite(Image.new("RGB", (w, h), colour), image, mask)


def placeholder(side, radius, title):
    """A soft diagonal gradient picked from the album title, with its first character large and faint in the
    corner, in place of a missing cover."""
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
    for candidate in font_files():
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
    return rounded(base, radius, theme.SURFACE)


def font_files():
    if sys.platform == "darwin":
        return ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
                "/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
    if sys.platform == "win32":
        return ("C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/segoeui.ttf")
    return ("NotoSansCJK-Bold.ttc", "DejaVuSans-Bold.ttf")


class AlbumGrid(tk.Frame):
    def __init__(self, master, px, *, read_cover, on_open, on_pick=None, on_context=None, badge=None,
                 empty=None, on_cover=None):
        """read_cover(album, side): a PIL image or None, on a worker thread. on_open(album): a double click.
        on_pick(): the albums picked changed. on_context(event, album): a right click, after picking it.
        badge(album): the text of the badge on its cover, or None. empty(): what to say with no albums.
        on_cover(key): a cover came in (the page may show it large too)."""
        super().__init__(master, bg=theme.SURFACE)
        self.px = px
        self.side = px(COVER)      # the side of a cover as drawn now: they grow and shrink to fill the width
        self.read_cover, self.on_open, self.on_pick = read_cover, on_open, on_pick
        self.on_context, self.badge, self.empty, self.on_cover = on_context, badge, empty, on_cover
        self.albums = []
        self.picked = []           # keys of the albums picked, in the order they were picked
        self.cards = []            # (album, y) as drawn
        self.ring = None           # the PhotoImage of the ring drawn round a picked album
        self.badges = {}           # badge key -> the PhotoImage of its pill
        self.covers = {}           # album key -> PhotoImage of its cover, for the albums near the view only
        self.cover_art = {}        # album key -> the rounded PIL image behind it, for its hover layer
        self.no_cover = set()      # keys of the albums known to have no cover
        self.blanks = {}           # title -> (PIL image, PhotoImage) of the placeholder drawn for it
        self.plain = None          # the plain tile every card shows until it comes into view
        self.hovered = None        # (grid index, PhotoImage with the hover layer) of the card under the pointer
        self.cover_queue = Queue()
        self.cover_wanted = set()
        self.cover_gen = 0
        self.timer = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=theme.SURFACE, highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=lambda a, b: (scroll.set(a, b), self._want_visible_covers()))
        self.canvas.bind("<Configure>", lambda _: self.draw())
        _bind_mousewheel(self.canvas, self.canvas)
        self.canvas.bind("<ButtonRelease-1>", self._grid_click, add="+")
        self.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, event):
        if event.widget is self:
            self.cover_gen += 1
            if self.timer is not None:
                try:
                    self.winfo_toplevel().after_cancel(self.timer)
                except tk.TclError:
                    pass

    # --- what is shown ----------------------------------------------------------------------------------

    def show(self, albums, *, reset=False):
        """Draw albums; reset scrolls back to the top (a new page, not the same one again)."""
        self.albums = list(albums)
        shown = {a.key for a in self.albums}
        self.picked = [k for k in self.picked if k in shown]
        self.draw(reset=reset)

    def forget_covers(self):
        """Read every cover again (the device's artwork changed)."""
        self.cover_gen += 1
        self.covers.clear()
        self.cover_art.clear()
        self.no_cover.clear()
        self.cover_wanted.clear()

    def picked_albums(self):
        by_key = {a.key: a for a in self.albums}
        return [by_key[k] for k in self.picked if k in by_key]

    def clear_picks(self):
        if self.picked:
            self.picked = []
            self._draw_rings()

    def pick(self, keys):
        self.picked = list(keys)
        self._draw_rings()

    def draw(self, reset=False):
        if not self.winfo_ismapped() and not reset:
            return
        px = self.px
        canvas = self.canvas
        canvas.delete("all")
        self.cover_gen += 1
        self.cover_wanted.clear()
        albums = self.albums
        inset = px(5)  # room for the ring round a picked album in the first column and row
        width = max(canvas.winfo_width() - 2 * inset, px(CARD))
        gap = px(GAP)
        # As many columns as keep the covers nearest their own size, three at least; the covers then grow or
        # shrink to fill the width, with the gaps between them kept, as the drawings have it.
        columns = max(MIN_COLUMNS, round((width + gap) / (px(COVER) + gap)))
        columns = max(1, min(columns, (width + gap) // (px(SMALLEST) + gap)))
        side = (width - (columns - 1) * gap) // columns
        side -= side % 4  # fewer sizes to read the covers again at while the window is dragged wider
        if side != self.side:
            self._resize(side)
        step = (width - side) / (columns - 1) if columns > 1 else side + gap
        self.cards = []
        if not albums:
            canvas.create_text(width // 2, px(120), text=self.empty() if self.empty else "",
                               fill=theme.MUTED, font=(theme.FONT, 11))
            canvas.configure(scrollregion=(0, 0, width, px(200)))
            return
        title_font, detail_font = (theme.DISPLAY, 11, "bold"), (theme.FONT, 9)
        measure = theme.measurer(canvas, title_font)
        measure_detail = theme.measurer(canvas, detail_font)
        cover = side
        row_height = cover + px(62)
        for index, album in enumerate(albums):
            r, c = divmod(index, columns)
            x, y = inset + round(c * step), inset + r * row_height
            tag = f"card{index}"
            canvas.create_image(x, y, anchor="nw", image=self.covers.get(album.key) or self._plain(),
                                tags=(tag, f"img{index}"))
            canvas.create_text(x, y + cover + px(10), anchor="nw", fill=theme.NAVY, font=title_font,
                               text=theme.ellipsize(album.title or tr("未知专辑"), measure, cover), tags=(tag,))
            canvas.create_text(x, y + cover + px(30), anchor="nw", fill=theme.MUTED, font=detail_font, tags=(tag,),
                               text=theme.ellipsize(tr("{artist} · {n} 首", artist=album.artist or tr("未知艺人"),
                                                       n=len(album.tracks)), measure_detail, cover))
            canvas.tag_bind(tag, "<ButtonPress-1>", lambda _, i=index, a=album: self._hover(i, a, theme.PRESS_LAYER))
            canvas.tag_bind(tag, "<ButtonRelease-1>", lambda e, a=album: self._pick_album(e, a))
            canvas.tag_bind(tag, "<Double-1>", lambda _, a=album: self.on_open(a))
            canvas.tag_bind(tag, "<Button-2>" if system.MAC else "<Button-3>", lambda e, a=album: self._context(e, a))
            if system.MAC:
                canvas.tag_bind(tag, "<Control-Button-1>", lambda e, a=album: self._context(e, a))
            canvas.tag_bind(tag, "<Enter>", lambda _, i=index, a=album: self._hover(i, a, theme.HOVER_LAYER))
            canvas.tag_bind(tag, "<Leave>", lambda _, i=index, a=album: self._hover(i, a, 0))
            self.cards.append((album, y))
        rows = (len(albums) + columns - 1) // columns
        canvas.configure(scrollregion=(0, 0, width + 2 * inset, rows * row_height + px(10)))
        self.draw_badges()
        self._draw_rings()
        if reset:
            canvas.yview_moveto(0)
        self._want_visible_covers()

    def _resize(self, side):
        """Covers are drawn side across from now on: the images made at the old size are let go."""
        self.side = side
        self.covers.clear()
        self.cover_art.clear()
        self.blanks.clear()
        self.plain = self.hovered = None

    def cover(self, album):
        """The PhotoImage of album's cover, read now if it is not in (for a cover shown outside the grid);
        its placeholder until then, and without one."""
        image = self.covers.get(album.key)
        if image is None and album.key not in self.no_cover:
            self._load_covers([(-1, album)])
        return image or self._blank(album.title or tr("未知专辑"))[1]

    def _blank(self, title):
        """(PIL image, PhotoImage) of the placeholder for an album called title."""
        if title not in self.blanks:
            art = placeholder(self.side, self.px(14), title)
            self.blanks[title] = art, ImageTk.PhotoImage(art, master=self)
        return self.blanks[title]

    def _plain(self):
        if self.plain is None:
            side = self.side
            self.plain = ImageTk.PhotoImage(rounded(Image.new("RGB", (side, side), theme.STRIPE), self.px(14),
                                                    theme.SURFACE), master=self)
        return self.plain

    def _face(self, album):
        """(PIL image, PhotoImage) shown on album's card now: its cover, or its placeholder."""
        if album.key in self.covers:
            return self.cover_art[album.key], self.covers[album.key]
        return self._blank(album.title or tr("未知专辑"))

    # --- picking ----------------------------------------------------------------------------------------

    def _picked_changed(self):
        if self.on_pick:
            self.on_pick()

    def _pick_album(self, event, album):
        """A click picks an album (⌘ / Ctrl-click adds or takes it away); a double click opens it."""
        toggle = event.state & (0x0008 if system.MAC else 0x0004)
        if toggle:
            if album.key in self.picked:
                self.picked.remove(album.key)
            else:
                self.picked.append(album.key)
        else:
            self.picked = [album.key]
        self._draw_rings()
        self._picked_changed()
        return "break"

    def _context(self, event, album):
        if album.key not in self.picked:
            self.picked = [album.key]
            self._draw_rings()
            self._picked_changed()
        if self.on_context:
            self.on_context(event, album)
        return "break"

    def _grid_click(self, event):
        """A click between the cards clears the albums picked."""
        if self.canvas.find_withtag("current") and any(t.startswith("card") for t in
                                                         self.canvas.gettags("current")):
            return
        if self.picked:
            self.picked = []
            self._draw_rings()
            self._picked_changed()

    def _draw_rings(self):
        canvas, px = self.canvas, self.px
        canvas.delete("ring")
        if not self.picked:
            return
        side = self.side + px(8)
        if self.ring is None or self.ring.width() != side:
            image = Image.new("RGBA", (side * 4, side * 4), (0, 0, 0, 0))
            ImageDraw.Draw(image).rounded_rectangle((2, 2, side * 4 - 3, side * 4 - 3), radius=px(17) * 4,
                                                    outline=theme.BLUE, width=px(3) * 4)
            self.ring = ImageTk.PhotoImage(image.resize((side, side), Image.Resampling.LANCZOS), master=self)
        for index, (album, _) in enumerate(self.cards):
            if album.key in self.picked:
                x, y = canvas.coords(f"img{index}")[:2]
                canvas.create_image(x - px(4), y - px(4), anchor="nw", image=self.ring, tags=("ring",))

    # --- badges -----------------------------------------------------------------------------------------

    def _badge_image(self, text):
        """The pill a badge is drawn on: white with a soft edge, sized for text."""
        px = self.px
        font = (theme.FONT, 9, "bold")
        width = theme.measurer(self.canvas, font)(text) + px(18)
        height = px(22)
        key = (text, width, theme.CURRENT)
        if key not in self.badges:
            fine = 4
            image = Image.new("RGBA", (width * fine, height * fine), (0, 0, 0, 0))
            ImageDraw.Draw(image).rounded_rectangle((0, 0, width * fine - 1, height * fine - 1),
                                                    radius=height * fine // 2, fill=theme.CARD,
                                                    outline=theme.LINE, width=fine)
            self.badges[key] = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.LANCZOS),
                                                  master=self)
        return self.badges[key]

    def draw_badges(self):
        """The badge text badge(album) gives, at the bottom right of each cover."""
        canvas, px = self.canvas, self.px
        canvas.delete("badge")
        if self.badge is None or not self.cards:
            return
        cover = self.side
        for index, (album, _) in enumerate(self.cards):
            text = self.badge(album)
            if text is None or not canvas.find_withtag(f"img{index}"):
                continue
            x, y = canvas.coords(f"img{index}")[:2]
            right, bottom = x + cover - px(8), y + cover - px(8)
            image = self._badge_image(text)
            tags = ("badge", f"card{index}")
            canvas.create_image(right, bottom, anchor="se", image=image, tags=tags)
            canvas.create_text(right - image.width() // 2, bottom - image.height() // 2, text=text,
                               fill=theme.OK_TEXT, font=(theme.FONT, 9, "bold"), tags=tags)
        canvas.tag_raise("ring")

    # --- the pointer ------------------------------------------------------------------------------------

    def _hover(self, index, album, amount):
        """Lay the state layer over a card's cover (amount 0 takes it off): cards answer the pointer like buttons."""
        if not self.canvas.find_withtag(f"img{index}"):
            return
        art, photo = self._face(album)
        if not amount:
            self.hovered = None
            self.canvas.itemconfigure(f"img{index}", image=photo)
            return
        picture = ImageTk.PhotoImage(layered(art, self.px(14), theme.NAVY, amount), master=self)
        self.hovered = (index, picture)  # kept alive while shown
        self.canvas.itemconfigure(f"img{index}", image=picture)

    # --- covers -----------------------------------------------------------------------------------------

    def _want_visible_covers(self):
        if not self.cards or not self.winfo_ismapped():
            return
        top = self.canvas.canvasy(0)
        bottom = top + self.canvas.winfo_height()
        margin = self.side * 2
        near = [(i, album) for i, (album, y) in enumerate(self.cards)
                if y + self.side >= top - margin and y <= bottom + margin]
        self._forget_far({album.key for _, album in near}, {album.title or tr("未知专辑") for _, album in near})
        for index, album in near:
            if album.key in self.covers or album.key in self.no_cover:
                self.canvas.itemconfigure(f"img{index}", image=self._face(album)[1])
        self._load_covers(near)

    def _forget_far(self, keys, titles):
        """Let go of the Tk images of covers and placeholders far from the view, keeping KEEP of each at most;
        the cards that showed them go back to the plain tile."""
        dropped = set()
        for kept, wanted in ((self.covers, keys), (self.blanks, titles)):
            extra = len(kept) - KEEP
            if extra <= 0:
                continue
            for name in [n for n in kept if n not in wanted][:extra]:
                del kept[name]
                self.cover_art.pop(name, None)
                dropped.add(name)
        if not dropped:
            return
        for index, (album, _) in enumerate(self.cards):
            if album.key in dropped or (album.key not in self.covers and (album.title or tr("未知专辑")) in dropped):
                self.canvas.itemconfigure(f"img{index}", image=self._plain())

    def _load_covers(self, albums):
        """Read the covers of (grid index, album) pairs in the background; index -1 for one not in the grid."""
        wanted = [(i, a) for i, a in albums
                  if a.key not in self.covers and a.key not in self.no_cover and a.key not in self.cover_wanted]
        if not wanted:
            return
        for _, album in wanted:
            self.cover_wanted.add(album.key)
        generation, side, radius, background = self.cover_gen, self.side, self.px(14), theme.SURFACE
        read = self.read_cover

        def work():
            for index, album in wanted:
                if generation != self.cover_gen:
                    return
                try:
                    image = read(album, side)
                except Exception:  # an unreadable cover leaves the placeholder
                    image = None
                if image is not None:
                    image = rounded(ImageOps.fit(image.convert("RGB"), (side, side), Image.Resampling.LANCZOS),
                                    radius, background)
                self.cover_queue.put((generation, index, album.key, image))

        Thread(target=work, daemon=True).start()
        self._poll()

    def _poll(self):
        if self.timer is not None:
            return

        def tick():
            self.timer = None
            try:
                while True:
                    generation, index, key, image = self.cover_queue.get_nowait()
                    self.cover_wanted.discard(key)
                    if image is not None and image.width != self.side:
                        continue  # read before the window changed size: read again at the new one when wanted
                    if image is None:  # no artwork: remembered, so the placeholder stays and it is not read again
                        self.no_cover.add(key)
                        if generation == self.cover_gen and index >= 0 and index < len(self.cards):
                            self.canvas.itemconfigure(f"img{index}", image=self._face(self.cards[index][0])[1])
                        continue
                    self.cover_art[key] = image
                    self.covers[key] = ImageTk.PhotoImage(image, master=self)
                    if generation == self.cover_gen and index >= 0:
                        self.canvas.itemconfigure(f"img{index}", image=self.covers[key])
                    if self.on_cover:
                        self.on_cover(key)
            except Empty:
                pass
            if self.cover_wanted:
                self.timer = self.winfo_toplevel().after(60, tick)

        # Held by the window, which cancels it if it closes first.
        self.timer = self.winfo_toplevel().after(60, tick)
