"""Colour themes, DPI scaling and ttk styles shared by the main window and the import preview.

The colour names below are module attributes that use() replaces. Read them as theme.NAVY at the moment of
drawing, and avoid importing them by name, so that a theme change reaches every widget.
"""

import ctypes
import re
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from PIL import Image, ImageColor, ImageDraw, ImageTk

FONT = "PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI"
# Page titles and album names: a humanist sans with some character for Latin text (Chinese falls back to FONT).
DISPLAY = "Avenir Next" if sys.platform == "darwin" else "Segoe UI Semibold" if sys.platform == "win32" else FONT
THEMES = {"light": "浅色", "dark": "深色"}
# "Click Wheel": the colours of the player itself. A silver sidebar like the anodised back, paper-white pages,
# graphite text, and the blue bar the iPod's own menus use for the chosen row: one blue, kept for what is
# chosen and for the one main action. Dark is the black iPod classic.
PALETTES = {
    "light": dict(
        NAVY="#23272c", BLUE="#2f6fd8", MUTED="#6b737c", LINE="#d7dbe0", SIDE="#e4e7ea", SURFACE="#fbfbfc",
        BAR="#eef0f2", STRIPE="#f3f4f6", HOVER="#eceef0", FIELD_LINE="#c3c9cf", FAINT="#9aa1a9", HOVER_LINE="#9aa1a9",
        NAV_HOVER="#d9dde1", SELECTED="#2f6fd8", SELECTED_TEXT="#ffffff", PRESSED="#285fbb", ACCENT_TEXT="#ffffff",
        ACCENT_HOVER="#2a64c4", ACCENT_PRESSED="#2559ad", OFF_FILL="#e7e9ec", OFF_TEXT="#9aa1a9", THUMB="#c5cad0",
        THUMB_HOVER="#a9b0b8", THUMB_PRESSED="#8f97a0", OK_FILL="#dcefe2", OK_TEXT="#1f6a3b", WARN_FILL="#f8edd2",
        WARN_TEXT="#7a5300", FLOW="#eceef1", FLOW_TITLE="#23272c", FLOW_DETAIL="#6b737c", FLOW_MIRROR=0.42,
        FLOW_SHADE=0.16, ALERT="#c62828", FIELD="#ffffff", CARD="#ffffff", TONAL="#ffffff", TONAL_TEXT="#23272c",
        OUTLINE="#c9ced4", AUDIO="#3f7fe0", VIDEO="#9a5bd3", OTHER="#e5ad32",
        DOCK="#2b2f36", DOCK_TEXT="#ffffff", DOCK_MUTED="#b4bac3", DOCK_EDGE="#565c66", ALERT_FILL="#fbeaea", DANGER="#b3261e"),
    "dark": dict(
        NAVY="#eceef0", BLUE="#4a8bea", MUTED="#9aa1aa", LINE="#36393e", SIDE="#1d1e20", SURFACE="#26272a",
        BAR="#1a1b1d", STRIPE="#2b2c30", HOVER="#303135", FIELD_LINE="#4a4d52", FAINT="#6f757d", HOVER_LINE="#6f757d",
        NAV_HOVER="#2a2b2e", SELECTED="#3b7be0", SELECTED_TEXT="#ffffff", PRESSED="#3470cf", ACCENT_TEXT="#ffffff",
        ACCENT_HOVER="#5592ec", ACCENT_PRESSED="#3f80e0", OFF_FILL="#2e2f33", OFF_TEXT="#6f757d", THUMB="#45484d",
        THUMB_HOVER="#575a60", THUMB_PRESSED="#6a6e74", OK_FILL="#1d3a28", OK_TEXT="#8fd8a8", WARN_FILL="#3d321a",
        WARN_TEXT="#e8c27c", FLOW="#1d1e20", FLOW_TITLE="#ffffff", FLOW_DETAIL="#9aa1aa", FLOW_MIRROR=0.5,
        FLOW_SHADE=0.22, ALERT="#ff8a80", FIELD="#1f2023", CARD="#2e2f33", TONAL="#34363a", TONAL_TEXT="#eceef0",
        OUTLINE="#45484d", AUDIO="#4f8ff0", VIDEO="#ad72e3", OTHER="#e9b544",
        DOCK="#3a3c42", DOCK_TEXT="#ffffff", DOCK_MUTED="#b4bac3", DOCK_EDGE="#5e626a", ALERT_FILL="#3d2223", DANGER="#c0443a"),
}
CURRENT = "light"
ICON = None  # path of the .ico file, set by the application

# The colour names, declared so that they exist for readers and for the linter. use() fills them in.
NAVY = BLUE = MUTED = LINE = SIDE = SURFACE = BAR = STRIPE = HOVER = FIELD_LINE = FAINT = HOVER_LINE = ""
NAV_HOVER = SELECTED = SELECTED_TEXT = PRESSED = ACCENT_TEXT = ACCENT_HOVER = ACCENT_PRESSED = OFF_FILL = ""
OFF_TEXT = THUMB = THUMB_HOVER = THUMB_PRESSED = OK_FILL = OK_TEXT = WARN_FILL = WARN_TEXT = ALERT = ""
FLOW = FLOW_TITLE = FLOW_DETAIL = FIELD = CARD = TONAL = TONAL_TEXT = OUTLINE = AUDIO = VIDEO = OTHER = ""
DOCK = DOCK_TEXT = DOCK_MUTED = DOCK_EDGE = ""  # the dark bar of actions that appears with a selection
ALERT_FILL = ""  # behind a song that failed to go in, and the failures in the transfer summary
DANGER = ""  # the fill of a button that deletes from the iPod
FLOW_MIRROR = FLOW_SHADE = 0.0


def use(name):
    """Switch the colours that later drawing reads. Widgets already on screen keep theirs until rebuilt."""
    global CURRENT
    CURRENT = name if name in PALETTES else "light"
    globals().update(PALETTES[CURRENT])
    # Rows answer the pointer with the same state layer as buttons (see HOVER_LAYER).
    globals().update(HOVER=mix(SURFACE, NAVY, HOVER_LAYER * 0.6), NAV_HOVER=mix(SIDE, NAVY, HOVER_LAYER * 0.8))


PLAYERS = {  # body top, body bottom, edge, screen, wheel, wheel edge, centre button
    "Silver": ("#f3f5f7", "#c6ccd4", "#a3acb7", "#1d2733", "#fbfcfd", "#c3cad3", "#d5dae1"),
    "White": ("#ffffff", "#e2e6ec", "#b6bfca", "#1d2733", "#eef1f5", "#c8cfd8", "#dde2e8"),
    "Black": ("#45484e", "#191b1f", "#0c0d0f", "#07080a", "#2c2e33", "#4a4d53", "#121316"),
    "Graphite": ("#5c6068", "#2d3036", "#1a1c20", "#0e1116", "#3a3d44", "#555962", "#22252a"),
    "Space Gray": ("#727780", "#42464e", "#2b2e34", "#0e1116", "#4a4e56", "#666b74", "#32353b"),
    "Slate": ("#4e5663", "#272c35", "#16191f", "#0a0d12", "#353b45", "#515968", "#20242b"),
    "U2": ("#3a3c40", "#17181b", "#090a0c", "#07080a", "#c8232c", "#7e161b", "#141518"),
}
ANODISED = {"Blue": "#4a86c8", "Green": "#78b856", "Red": "#c2313b", "Pink": "#e0679b", "Purple": "#8559b8",
            "Orange": "#ea8730", "Yellow": "#eac53a", "Gold": "#c9a857"}
SHAPES = {  # width of an 800 tall drawing, corner radius, then optional boxes of screen, wheel and centre button
    "classic": (480, 58, (52, 54, 427, 356), (84, 426, 395, 738), (186, 528, 293, 636)),
    "mini": (450, 72, (74, 62, 376, 314), (82, 414, 368, 700), (176, 508, 274, 606)),
    "nano1": (360, 44, (50, 52, 310, 276), (62, 412, 298, 648), (140, 490, 220, 570)),
    "nano3": (600, 64, (58, 58, 541, 404), (162, 460, 438, 736), (250, 548, 350, 648)),
    "nano4": (344, 60, (38, 46, 305, 410), (54, 486, 290, 722), (130, 562, 214, 646)),
    "nano6": (760, 92, (56, 56, 704, 744), None, None),
    "nano7": (416, 62, (34, 46, 382, 650), None, (166, 686, 250, 770)),
    "shuffle1": (272, 36, None, (36, 336, 236, 536), (98, 398, 174, 474)),
    "shuffle2": (720, 80, None, (130, 170, 590, 630), (275, 315, 445, 485)),
    "shuffle3": (316, 46, None, None, None),
}


def _mix(colour, other, share):
    return tuple(round(a + (b - a) * share) for a, b in zip(ImageColor.getrgb(colour), ImageColor.getrgb(other)))


def _player_colours(finish):
    if finish in PLAYERS:
        return PLAYERS[finish]
    if finish in ANODISED:
        body = ANODISED[finish]
        return (_mix(body, "white", 0.2), _mix(body, "black", 0.14), _mix(body, "black", 0.34), "#1d2733", "#fbfcfd",
                _mix(body, "white", 0.5), _mix(body, "white", 0.72))
    return None


def player_image(height, finish=None, shape="classic"):
    """An iPod drawn in the given finish. An unknown finish gives a neutral outline, as for an absent device."""
    colours = _player_colours(finish)
    top, bottom, edge, screen, wheel, wheel_edge, centre = colours or (
        BAR, SIDE, FIELD_LINE, FIELD_LINE, SURFACE, FIELD_LINE, SIDE)
    w, radius, glass, ring, button = SHAPES.get(shape, SHAPES["classic"])
    h = 800
    ramp = Image.linear_gradient("L").resize((w, h))
    body = Image.composite(Image.new("RGBA", (w, h), bottom), Image.new("RGBA", (w, h), top), ramp)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((6, 6, w - 7, h - 7), radius=radius, fill=255)
    image = Image.new("RGBA", (w, h))
    image.paste(body, mask=mask)
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((6, 6, w - 7, h - 7), radius=radius, outline=edge, width=12)
    if glass is not None:
        pen.rounded_rectangle(glass, radius=16, fill=screen)
        if colours:
            # A soft reflection across the glass.
            left, upper, right, lower = glass
            gloss = Image.new("RGBA", (w, h))
            ImageDraw.Draw(gloss).polygon(((left, upper), (left + round((right - left) * 0.66), upper),
                                           (left + round((right - left) * 0.18), lower), (left, lower)), fill=(255, 255, 255, 22))
            image.alpha_composite(gloss)
    if ring is not None:
        pen.ellipse(ring, fill=wheel, outline=wheel_edge, width=8)
    if button is not None:
        pen.ellipse(button, fill=centre, outline=wheel_edge, width=6)
    return image.resize((round(height * w / h), height), Image.Resampling.LANCZOS)


def blank_cover(side):
    """Stand-in for a song or album without artwork."""
    image = Image.new("RGB", (side * 4, side * 4), SIDE)
    pen = ImageDraw.Draw(image)
    unit = side / 10
    pen.ellipse([round(v * unit * 4) for v in (2.6, 5.6, 5, 8)], fill=FIELD_LINE)
    pen.rectangle([round(v * unit * 4) for v in (4.4, 2.4, 5, 6.8)], fill=FIELD_LINE)
    pen.polygon([round(v * unit * 4) for v in (4.4, 2.4, 7.4, 1.6, 7.4, 3.2, 4.4, 4)], fill=FIELD_LINE)
    return image.resize((side, side), Image.Resampling.LANCZOS)


def wrap_lines(text, measure, width):
    """Break text into lines no wider than width, as measured by measure.

    Tk only breaks a line at a space, which leaves Chinese text ragged. Here a line may also end between two
    Chinese characters, but never inside a Latin word or just before closing punctuation. The later lines of
    a bullet are indented to sit under its text.
    """
    lines = []
    for paragraph in text.split("\n"):
        bullet = re.match(r"\s*· ", paragraph)
        hang = " " * round(measure(bullet[0]) / measure(" ")) if bullet else ""
        line, wrapped = "", False
        for piece in re.findall(r"(?:[!-~]+|[^\s!-~])[，。、；：！？）」』》]*|\s+", paragraph):
            if piece.isspace():
                if not (wrapped and line == hang):  # a space that fell on the break is dropped
                    line += piece
            elif line.strip() and measure(line + piece) > width:
                lines.append(line.rstrip())
                line, wrapped = hang + piece, True
            else:
                line += piece
        lines.append(line.rstrip())
    return "\n".join(lines)


def wrap_to_width(label, start):
    """Let a label's text wrap to the width the layout gives it, instead of pushing past the window edge.

    start is the wrap width until the label has been placed (pixels); keep it below the narrowest layout.
    """
    label.configure(wraplength=start)
    label.bind("<Configure>", lambda e: label.configure(wraplength=max(e.width - 4, 40)), add="+")
    return label


def measurer(widget, font):
    """A function giving the pixel width of a text in font on widget's display.

    It asks Tk directly, so no tkinter Font object is left for a background thread to collect.
    """
    return lambda text: int(widget.tk.call("font", "measure", font, "-displayof", widget, text))


def ellipsize(text, measure, width):
    """text cut to fit width as measured by measure, with an ellipsis where it was cut."""
    if width <= 0 or measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(text[:middle].rstrip() + "…") <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…"


def cell_tips(tree, px, text=None, font=None):
    """Show a cell's complete text in a tip while the pointer rests on a cell that cuts it off.

    Tk's Treeview clips text at the column edge without an ellipsis. text(row, column) returns what to show,
    or "" for nothing; left out, the cell's own value is shown when it is wider than the cell.
    """
    measure = measurer(tree, font or (FONT, 10))
    state = {"cell": None, "timer": None, "tip": None}

    def cut_value(row, column):
        if column == "#0":
            return ""
        value, box = str(tree.set(row, column)), tree.bbox(row, column)
        return value if value and box and measure(value) > box[2] - px(12) else ""

    def hide(_=None):
        if state["timer"] is not None:
            try:
                tree.after_cancel(state["timer"])
            except tk.TclError:
                pass
            state["timer"] = None
        if state["tip"] is not None:
            try:
                state["tip"].destroy()
            except tk.TclError:
                pass
            state["tip"] = None

    def show(row, column, x, y):
        state["timer"] = None
        if not tree.winfo_exists() or state["cell"] != (row, column) or not tree.exists(row):
            return
        shown = (text or cut_value)(row, column)
        if not shown:
            return
        tip = state["tip"] = tk.Toplevel(tree)
        tip.wm_overrideredirect(True)
        try:
            tip.wm_attributes("-topmost", True)
        except tk.TclError:
            pass
        tip.configure(bg=FIELD_LINE)
        tk.Label(tip, text=shown, bg=BAR, fg=NAVY, font=(FONT, 9), justify="left", padx=px(7), pady=px(4),
                 wraplength=px(420)).pack(padx=1, pady=1)
        tip.update_idletasks()
        left = min(x + px(12), tip.winfo_screenwidth() - tip.winfo_reqwidth() - px(4))
        tip.wm_geometry(f"+{max(0, left)}+{y + px(18)}")

    def move(event):
        row, column = tree.identify_row(event.y), tree.identify_column(event.x)
        if (row, column) == state["cell"]:
            return
        hide()
        state["cell"] = (row, column)
        if row and column:
            state["timer"] = tree.after(450, show, row, column, event.x_root, event.y_root)

    def leave(_=None):
        hide()
        state["cell"] = None

    tree.bind("<Motion>", move, add="+")
    for sequence in ("<Leave>", "<Button-1>", "<Button-2>", "<Button-3>", "<MouseWheel>", "<KeyPress>", "<Destroy>"):
        tree.bind(sequence, leave, add="+")


def scaler(widget):
    # Tk on macOS reports 72 points per inch; Windows is designed at 96 dpi.
    zoom = widget.winfo_fpixels("1i") / (72 if sys.platform == "darwin" else 96)
    def px(*units):
        scaled = tuple(round(u * zoom) for u in units)
        return scaled[0] if len(scaled) == 1 else scaled
    return px


def title_bar(window):
    """Give a window sharp icons and a title bar that matches the theme. Older systems ignore the colour request."""
    if sys.platform == "darwin":
        # The title bar, and the menus and panels the window opens, follow the theme rather than the system.
        try:
            window.update_idletasks()  # Tk sets the appearance only on a window it has made
            window.tk.call("::tk::unsupported::MacWindowStyle", "appearance", window,
                           "darkaqua" if CURRENT == "dark" else "aqua")
        except tk.TclError:
            pass
        return
    if sys.platform != "win32":
        return
    try:
        handle = int(window.wm_frame(), 16)
        user = ctypes.windll.user32
        if ICON:
            # Tk only ever picks the 16 and 32 pixel frames and lets Windows stretch them. Load the exact sizes.
            user.LoadImageW.restype = ctypes.c_void_p
            user.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            user.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
            for kind, metric in ((0, 49), (1, 11)):  # small for the title bar, large for the taskbar and Alt+Tab
                size = user.GetSystemMetrics(metric)
                icon = user.LoadImageW(None, str(ICON), 1, size, size, 0x10)
                if icon:
                    user.SendMessageW(handle, 0x80, kind, icon)
        dark = ctypes.c_int(CURRENT == "dark")
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(dark), ctypes.sizeof(dark))
    except (AttributeError, OSError, ValueError, tk.TclError):
        pass


# How controls answer the pointer, one rule for all of them:
# - The pointer stays an arrow. A control shows it can be used by how it looks, not by a hand cursor.
# - Hovering lays the control's own label colour over its fill at 8 %, pressing at 12 %. Outlines and
#   text never change colour on hover, and nothing grows a ring.
# - Disabled controls fade: the label to 38 % and a filled control's container to 12 % of the text colour.
# - Kinds of button, by weight: Accent (a blue key) for the one main action of a view, the key cap (TButton)
#   for everything else, and text buttons (Tool) in blue for quiet actions in a row.
HOVER_LAYER, PRESS_LAYER = 0.08, 0.12


def mix(base, top, amount):
    """base with top laid over it at amount (0-1), as #rrggbb."""
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (base, top))
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def state_layers(fill, label):
    """{"": fill, "active": hover fill, "pressed": pressed fill} for a control whose text is label."""
    return {"": fill, "active": mix(fill, label, HOVER_LAYER), "pressed": mix(fill, label, PRESS_LAYER)}


use(CURRENT)


# Buttons are drawn as images so they can be round. Tk paints a ttk widget's own background under its image,
# so the corners are mixed with the colour of whatever the button sits on: every style exists once per
# background, made the first time a button appears on it (see _fit_button).
BUTTON_KINDS = {  # style: (corner, bold, padding)
    "TButton": ("key", False, (13, 5)),
    "Tool.TButton": ("key", False, (9, 5)),
    "Small.Tool.TButton": ("key", False, (6, 2)),
    "Picked.Tool.TButton": ("key", False, (9, 5)),
    "Accent.TButton": ("key", True, (16, 5)),
    "Chip.TButton": ("key", False, (11, 4)),
    "ChipOn.TButton": ("key", False, (11, 4)),
    "Flat.TButton": ("key", False, (8, 4)),  # plain dark words on the surface, as in the sidebar's foot
    "Dock.TButton": ("key", False, (14, 5)),  # outlined white words on the dark selection bar
    "Danger.TButton": ("key", True, (16, 5)),  # white words on red: deleting from the iPod
}


def _button_look(kind, background):
    """{state: (fill, edge)} and {state: text colour} for a button style drawn on background."""
    if kind == "Accent.TButton":
        fill, label, edge = BLUE, ACCENT_TEXT, None
    elif kind == "Danger.TButton":
        fill, label, edge = DANGER, ACCENT_TEXT, None
    elif kind in ("Picked.Tool.TButton", "ChipOn.TButton"):
        fill, label, edge = SELECTED, SELECTED_TEXT, None
    elif kind in ("Tool.TButton", "Small.Tool.TButton"):  # text buttons: blue words, no key cap
        fill, label, edge = background, BLUE, None
    elif kind == "Chip.TButton":
        fill, label, edge = background, NAVY, OUTLINE
    elif kind == "Flat.TButton":
        fill, label, edge = background, NAVY, None
    elif kind == "Dock.TButton":
        fill, label, edge = background, DOCK_TEXT, DOCK_EDGE
    else:  # a key cap: white (or raised grey in dark) with a hairline edge
        fill, label, edge = TONAL, TONAL_TEXT, OUTLINE
    layers = state_layers(fill, NAVY if label == BLUE and fill == background else label)
    fills = {state: (colour, edge or colour) for state, colour in layers.items()}
    quiet = fill == background  # text and chip buttons keep no container when disabled
    off_fill = background if quiet else mix(background, NAVY, 0.06)
    fills["disabled"] = (off_fill, edge and mix(background, NAVY, 0.10) or off_fill)
    return fills, {"": label, "disabled": mix(off_fill, NAVY, 0.38)}


def _button_art(px, corner, fill, edge, background, radius=None):
    # A nine-slice picture: round corners of radius, and a plain middle that Tk stretches to the button's size.
    if radius is None:
        radius = px(15) if corner == "pill" else px(6) if corner == "key" else px(8)
    border, middle, fine = radius + 1, 8, 4
    side = border * 2 + middle
    image = Image.new("RGB", (side * fine, side * fine), background)
    ImageDraw.Draw(image).rounded_rectangle((0, 0, side * fine - 1, side * fine - 1), radius=radius * fine,
                                            fill=fill, outline=edge, width=max(fine, px(1) * fine))
    return image.resize((side, side), Image.Resampling.LANCZOS), border


def round_box(widget, fill, edge, radius=8):
    """The name of a ttk.Frame style for a box of fill with a thin edge and round corners of radius, set on
    widget's background: a nine-slice picture, made once for each set of colours. Labels inside it take fill as
    their background, so nothing square shows through."""
    root = widget._root()
    px = getattr(root, "px_for_theme", None) or (lambda value: round(value))  # a dialog opened on its own
    background = background_of(widget)
    key = "_".join(c.lstrip("#").lower() for c in (fill, edge, background)) + f"_{radius}"
    name = f"r{key}.Round.TFrame"
    pictures = root.__dict__.setdefault("box_pictures", {})
    if name not in pictures:
        image, border = _button_art(px, None, fill, edge, background, radius=px(radius))
        pictures[name] = ImageTk.PhotoImage(image, master=root)
        style = ttk.Style(root)
        element = name.replace(".", "_") + ".border"
        style.element_create(element, "image", pictures[name], border=border, sticky="nsew")
        style.layout(name, [(element, {"sticky": "nsew"})])
        style.configure(name, background=fill)  # what ttk widgets inside it take as their own background
    return name


def background_of(widget):
    """The colour a widget is filled with, for a Tk widget or a ttk one alike."""
    try:
        return str(widget.cget("bg"))
    except tk.TclError:
        style = str(widget.cget("style")) or widget.winfo_class()
        return str(ttk.Style(widget).lookup(style, "background")) or SURFACE


def round_frame(master, fill, edge, padding=0, radius=8):
    """A ttk.Frame of fill with a thin edge and round corners, standing in for a tk.Frame with a 1px highlight
    border. Put Tk labels in it with bg=fill."""
    return ttk.Frame(master, style=round_box(master, fill, edge, radius), padding=padding)


def restyle_round(frame, fill, edge, radius=8):
    """Recolour a round_frame, as when it is chosen."""
    frame.configure(style=round_box(frame.master, fill, edge, radius))


def _button_variant(root, style, base, background):
    """The name of base drawn on background, creating it on first use."""
    if background.lower() == SURFACE.lower():
        return base
    name = f"{background.lstrip('#').lower()}{CURRENT}.{base}"
    made = root.__dict__.setdefault("button_variants", set())
    if name not in made:
        made.add(name)
        _round_button(root, style, name, base, background)
    return name


def _round_button(root, style, name, kind, background):
    px = root.px_for_theme
    corner, bold, padding = BUTTON_KINDS[kind]
    fills, texts = _button_look(kind, background)
    pictures = root.__dict__.setdefault("button_pictures", {})
    art = {state: _button_art(px, corner, *colours, background) for state, colours in fills.items()}
    border = art[""][1]
    element = name.replace(".", "_") + ".border"
    if element in pictures:
        for state, (image, _) in art.items():
            pictures[element][state].paste(image)
    else:
        pictures[element] = {state: ImageTk.PhotoImage(image, master=root) for state, (image, _) in art.items()}
        made = pictures[element]
        style.element_create(element, "image", made[""], ("disabled", made["disabled"]), ("pressed", made["pressed"]),
                             ("active", made["active"]), border=border, padding=px(2), sticky="nsew")
    style.layout(name, [(element, {"sticky": "nsew", "children": [("Button.padding", {"sticky": "nsew", "children": [
        ("Button.label", {"sticky": "nsew"})]})]})])
    style.configure(name, padding=px(*padding), background=background, foreground=texts[""], anchor="center",
                    font=(FONT, 10, "bold") if bold else (FONT, 10), focuscolor=background, width=0)
    style.map(name, foreground=[("disabled", texts["disabled"])], background=[("disabled", background)])


def _fit_button(event):
    """Give a button the variant of its style drawn on its parent's colour, the first time it is shown."""
    button = event.widget
    try:
        current = str(button.cget("style")) or "TButton"
        base = current.split(".", 1)[1] if current.split(".", 1)[0].endswith(("light", "dark")) else current
        if base not in BUTTON_KINDS:
            return
        parent = button.nametowidget(button.winfo_parent())
        try:
            background = str(parent.cget("background"))
        except tk.TclError:  # a ttk frame
            background = ttk.Style(button).lookup(str(parent.cget("style")) or parent.winfo_class(), "background") or SURFACE
        if not background.startswith("#"):
            red, green, blue = button.winfo_rgb(background)
            background = f"#{red >> 8:02x}{green >> 8:02x}{blue >> 8:02x}"
        wanted = _button_variant(button._root(), ttk.Style(button), base, background)
        if wanted != current:
            button.configure(style=wanted)
    except (tk.TclError, KeyError, ValueError):
        pass


def _search_field(root, style, px):
    """The search field (Search.TEntry): a white rounded box with a hairline edge that turns blue while typing."""
    pictures = root.__dict__.setdefault("button_pictures", {})
    plain, border = _button_art(px, "key", FIELD, OUTLINE, SURFACE)
    focused, _ = _button_art(px, "key", FIELD, BLUE, SURFACE)
    if "Search.field" in pictures:
        pictures["Search.field"][""].paste(plain)
        pictures["Search.field"]["focus"].paste(focused)
    else:
        made = pictures["Search.field"] = {"": ImageTk.PhotoImage(plain, master=root),
                                           "focus": ImageTk.PhotoImage(focused, master=root)}
        style.element_create("Search.field", "image", made[""], ("focus", made["focus"]), border=border,
                             padding=px(2), sticky="nsew")
    style.layout("Search.TEntry", [("Search.field", {"sticky": "nsew", "children": [("Entry.padding", {
        "sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
    style.configure("Search.TEntry", padding=px(10, 5), fieldbackground=FIELD, background=SURFACE, foreground=NAVY,
                    insertcolor=NAVY, selectbackground=BLUE, selectforeground=ACCENT_TEXT)


def _scale_art(px, background):
    """Pictures for a slider on the given background: the rail, then the knob at rest, under the pointer and off."""
    fine, height = 4, px(16)  # drawn large and shrunk, so the round edges stay smooth
    rail = Image.new("RGB", (height * fine, height * fine), background)
    thick = px(4) * fine
    ImageDraw.Draw(rail).rounded_rectangle(
        (0, (height * fine - thick) // 2, height * fine - 1, (height * fine + thick) // 2 - 1),
        radius=thick // 2, fill=LINE)
    art = [rail]
    for fill in (BLUE, ACCENT_HOVER, THUMB):
        knob = Image.new("RGB", (height * fine, height * fine), background)
        size = px(13) * fine
        edge = (height * fine - size) // 2
        ImageDraw.Draw(knob).ellipse((edge, edge, edge + size - 1, edge + size - 1), fill=fill)
        art.append(knob)
    return [image.resize((height, height), Image.Resampling.LANCZOS) for image in art]


def _flat_scales(root, style, px):
    """Sliders as a thin rail with a round knob, in place of clam's bevelled trough and ridged handle.

    Tk draws image elements opaque, so there is one set per background a slider sits on: the default style on
    the window's own colour and Bar.Horizontal.TScale on the bars. The pictures are repainted when the theme
    changes; elements cannot be created twice.
    """
    first = not hasattr(root, "scale_pictures")
    if first:
        root.scale_pictures = {}
    for prefix, background in (("", SURFACE), ("Bar.", BAR)):
        art = _scale_art(px, background)
        if first:
            rail, knob, hover, off = root.scale_pictures[prefix] = [ImageTk.PhotoImage(a, master=root) for a in art]
            style.element_create(prefix + "Flat.Scale.trough", "image", rail, border=(px(6), 0), sticky="we")
            style.element_create(prefix + "Flat.Scale.slider", "image", knob, ("disabled", off), ("active", hover),
                                 sticky="")
        else:
            for picture, image in zip(root.scale_pictures[prefix], art):
                picture.paste(image)
        style.layout(prefix + "Horizontal.TScale", [(prefix + "Flat.Scale.trough", {"sticky": "we", "children": [
            (prefix + "Flat.Scale.slider", {"side": "left", "sticky": ""})]})])
        style.configure(prefix + "Horizontal.TScale", background=background)


def _pill(width, height, radius, fill, edge=None, line=1):
    """A rounded box with see-through corners, as RGBA, drawn finely and scaled down. Tk lays an element's
    picture over the style's background, so one picture serves every colour the widget sits on."""
    fine = 4
    clear = ImageColor.getrgb(fill)[:3] + (0,)  # the fill's own colour, see-through, so the edge has no dark rim
    image = Image.new("RGBA", (width * fine, height * fine), clear)
    ImageDraw.Draw(image).rounded_rectangle((0, 0, width * fine - 1, height * fine - 1), radius=radius * fine,
                                            fill=fill, outline=edge, width=line * fine if edge else 0)
    return image.resize((width, height), Image.Resampling.LANCZOS)


def _chevron(side, colour):
    """A small downward chevron on a see-through square, for the dropdowns."""
    fine = 4
    image = Image.new("RGBA", (side * fine, side * fine), ImageColor.getrgb(colour)[:3] + (0,))
    s = side * fine
    ImageDraw.Draw(image).line(((s * 0.22, s * 0.38), (s * 0.5, s * 0.64), (s * 0.78, s * 0.38)), fill=colour,
                               width=max(fine, round(s * 0.11)), joint="curve")
    return image.resize((side, side), Image.Resampling.LANCZOS)


def _image_element(root, style, name, art, border=0, **options):
    """Create the image element name from art ({state spec: PIL image}, "" first), or repaint it when the theme
    changes: an element cannot be created twice."""
    pictures = root.__dict__.setdefault("round_pictures", {})
    if name in pictures:
        for state, image in art.items():
            pictures[name][state].paste(image)
        return
    made = pictures[name] = {state: ImageTk.PhotoImage(image, master=root) for state, image in art.items()}
    specs = [(state, made[state]) for state in art if state]
    style.element_create(name, "image", made[""], *specs, border=border, **options)


def _round_fields(root, style, px):
    """Entries and dropdowns as a rounded box with a hairline edge that turns blue while in use (as the search
    field), with a thin chevron in place of clam's arrow button."""
    radius, side = px(6), px(6) * 2 + 8
    art = {"": _pill(side, side, radius, FIELD, OUTLINE),
           "disabled": _pill(side, side, radius, BAR, OUTLINE),
           "focus": _pill(side, side, radius, FIELD, BLUE),
           "active": _pill(side, side, radius, FIELD, mix(OUTLINE, NAVY, 0.25))}
    _image_element(root, style, "Round.field", art, border=radius + 1, padding=(px(10), px(4), px(6), px(4)),
                   sticky="nsew")
    _image_element(root, style, "Round.arrow", {"": _chevron(px(14), MUTED), "disabled": _chevron(px(14), FAINT)},
                   padding=(px(4), 0, px(4), 0), sticky="")
    style.layout("TCombobox", [("Round.field", {"sticky": "nsew", "children": [
        ("Round.arrow", {"side": "right", "sticky": ""}),
        ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [
            ("Combobox.textarea", {"sticky": "nsew"})]})]})])
    style.layout("TEntry", [("Round.field", {"sticky": "nsew", "children": [("Entry.padding", {
        "sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])


def _round_bars(root, style, px):
    """Progress bars and scrollbar thumbs with round ends."""
    height = px(6)
    side = height * 2 + 8
    _image_element(root, style, "Round.Progressbar.trough", {"": _pill(side, height, height // 2, LINE)},
                   border=(height // 2 + 1, 0), sticky="ew")
    _image_element(root, style, "Round.Progressbar.pbar", {"": _pill(side, height, height // 2, BLUE)},
                   border=(height // 2 + 1, 0), sticky="ns")
    style.layout("Horizontal.TProgressbar", [("Round.Progressbar.trough", {"sticky": "nsew", "children": [
        ("Round.Progressbar.pbar", {"side": "left", "sticky": "ns"})]})])
    width = px(8)
    long = width * 2 + 8
    _image_element(root, style, "Round.Scrollbar.thumb", {
        "": _pill(width, long, width // 2, THUMB), "disabled": _pill(width, long, width // 2, THUMB),
        "pressed": _pill(width, long, width // 2, THUMB_PRESSED),
        "active": _pill(width, long, width // 2, THUMB_HOVER)}, border=(0, width // 2 + 1), sticky="ns")
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Round.Scrollbar.thumb", {"expand": "1", "sticky": "ns"})]})])


ROUND_CLASSES = ("TCombobox", "TEntry", "TProgressbar")


def _parent_background(widget):
    parent = widget.nametowidget(widget.winfo_parent())
    background = background_of(parent)
    if not background.startswith("#"):
        red, green, blue = widget.winfo_rgb(background)
        background = f"#{red >> 8:02x}{green >> 8:02x}{blue >> 8:02x}"
    return background.lower()


def _fit_round(event):
    """Give a dropdown, entry or progress bar a style whose background is its parent's colour, so the corners of
    its rounded picture show what is around it. Styles named on{rrggbb}.TCombobox share the base's layout."""
    widget = event.widget
    try:
        current = str(widget.cget("style")) or widget.winfo_class()
        if current not in ROUND_CLASSES and not current.startswith("on"):
            return  # a style of its own, such as the search field
        base = current.split(".", 1)[1] if current.startswith("on") else current
        if base not in ROUND_CLASSES:
            return
        name = f"on{_parent_background(widget).lstrip('#')}.{base}"
        style = ttk.Style(widget)
        style.configure(name, background="#" + name[2:8])
        style.map(name, background=[])
        if base == "TProgressbar":
            style.layout(name, style.layout("Horizontal.TProgressbar"))
        if name != current:
            widget.configure(style=name)
    except (tk.TclError, KeyError, ValueError):
        pass


def apply(root, px):
    """Configure every ttk style for the current theme. Safe to call again after use()."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), background=SURFACE, foreground=NAVY)
    root.px_for_theme = px
    for kind in BUTTON_KINDS:
        _round_button(root, style, kind, kind, SURFACE)
    _search_field(root, style, px)
    for field in ("TEntry", "TCombobox"):
        style.configure(field, padding=px(5, 3), fieldbackground=SURFACE, foreground=NAVY, bordercolor=FIELD_LINE,
                        lightcolor=SURFACE, darkcolor=SURFACE, insertcolor=NAVY, selectbackground=BLUE,
                        selectforeground=ACCENT_TEXT)
        style.map(field, bordercolor=[("focus", BLUE)], lightcolor=[("focus", SURFACE)],
                  fieldbackground=[("disabled", BAR)], foreground=[("disabled", FAINT)])
    style.configure("TCombobox", background=SURFACE, arrowcolor=MUTED, arrowsize=px(13), padding=0)
    style.configure("TEntry", background=SURFACE, padding=0)
    style.map("TCombobox", background=[], arrowcolor=[("disabled", FAINT)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", NAVY)])
    style.map("TEntry", background=[])
    _round_fields(root, style, px)
    _round_bars(root, style, px)
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", NAVY)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECTED)
    root.option_add("*TCombobox*Listbox.selectForeground", SELECTED_TEXT)
    style.configure("Vertical.TScrollbar", troughcolor=SURFACE, background=THUMB, bordercolor=SURFACE,
                    lightcolor=THUMB, darkcolor=THUMB, gripcount=0, arrowsize=px(9), relief="flat")
    thumb = [("disabled", SURFACE), ("pressed", THUMB_PRESSED), ("active", THUMB_HOVER)]
    style.map("Vertical.TScrollbar", background=thumb, lightcolor=thumb, darkcolor=thumb)
    # The same scrollbar on the sidebar's own colour.
    style.configure("Side.Vertical.TScrollbar", troughcolor=SIDE, bordercolor=SIDE)
    side_thumb = [("disabled", SIDE), ("pressed", THUMB_PRESSED), ("active", THUMB_HOVER)]
    style.map("Side.Vertical.TScrollbar", background=side_thumb, lightcolor=side_thumb, darkcolor=side_thumb)
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=NAVY,
                    rowheight=px(32), borderwidth=0, bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE)
    style.map("Treeview", background=[("selected", SELECTED)], foreground=[("selected", SELECTED_TEXT)],
              bordercolor=[("focus", FIELD_LINE)])
    # Tk fills an image element by tiling it, so a tiny image makes every repaint slow. Keep it large.
    if not hasattr(root, "heading_underline"):
        # Tk on macOS takes the image height as the heading's minimum height.
        root.heading_underline = tk.PhotoImage(master=root, width=512, height=4 if sys.platform == "darwin" else 64)
        style.element_create("Underline.heading", "image", root.heading_underline, border=(0, 0, 0, 1), sticky="nsew")
        root.bind_class("TButton", "<Map>", _fit_button, add="+")
        for name in ROUND_CLASSES:
            root.bind_class(name, "<Map>", _fit_round, add="+")
        if sys.platform == "darwin":  # every dialog's title bar follows the theme, as the main window's does
            root.bind_class("Toplevel", "<Map>", lambda e: title_bar(e.widget) if e.widget.winfo_class() == "Toplevel"
                            else None, add="+")
    height = root.heading_underline.height()
    root.heading_underline.put(SURFACE, to=(0, 0, 512, height - 1))
    root.heading_underline.put(LINE, to=(0, height - 1, 512, height))
    style.layout("Treeview.Heading", [("Underline.heading", {"sticky": "nswe"}), ("Treeheading.padding", {
        "sticky": "nswe", "children": [("Treeheading.text", {"sticky": "we"})]})])
    style.configure("Treeview.Heading", foreground=MUTED, font=(FONT, 9, "bold"), padding=px(7, 6))
    style.layout("Nav.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.layout("Nav.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.text", {"sticky": "we"})]})])
    style.configure("Nav.Treeview", background=SIDE, fieldbackground=SIDE, rowheight=px(34))
    style.configure("Nav.Treeview.Item", padding=px(9, 0))
    # The same list on a page (paper) rather than on the sidebar (silver).
    style.layout("Pane.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.layout("Pane.Treeview.Item", style.layout("Nav.Treeview.Item"))
    style.configure("Pane.Treeview", background=SURFACE, fieldbackground=SURFACE, rowheight=px(34))
    style.configure("Pane.Treeview.Item", padding=px(9, 0))
    style.layout("Group.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.layout("Group.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""}), ("Treeitem.text", {"sticky": "we"})]})])
    style.configure("Group.Treeview", background=SURFACE, fieldbackground=SURFACE, rowheight=px(52))
    style.configure("Group.Treeview.Item", padding=px(7, 0))
    style.configure("TProgressbar", background=SURFACE)
    style.configure("Horizontal.TProgressbar", background=SURFACE)
    style.configure("TSeparator", background=LINE, lightcolor=LINE, darkcolor=LINE, bordercolor=LINE)
    for check in ("TRadiobutton", "TCheckbutton"):
        style.configure(check, indicatorbackground=FIELD, indicatorforeground=BLUE, upperbordercolor=FIELD_LINE,
                        lowerbordercolor=FIELD_LINE, indicatormargin=px(0, 0, 6, 0), focuscolor=SURFACE)
        style.map(check, indicatorbackground=[("disabled", BAR), ("pressed", HOVER)],
                  background=[("active", SURFACE)])
        style.configure("Card." + check, background=CARD, focuscolor=CARD)
        style.map("Card." + check, background=[("active", CARD)])
    # A light outlined group on a card, its heading set into the line (the sheet's 其中 N 首已经在 iPod 上).
    style.configure("Card.TLabelframe", background=CARD, bordercolor=LINE, lightcolor=CARD, darkcolor=CARD,
                    relief="solid", borderwidth=1)
    # Its line has round corners: a nine-slice picture in place of clam's square border.
    art, border = _button_art(px, None, CARD, LINE, CARD, radius=px(10))
    pictures = root.__dict__.setdefault("box_pictures", {})
    if "Card.TLabelframe" in pictures:
        pictures["Card.TLabelframe"].paste(art)
    else:
        pictures["Card.TLabelframe"] = ImageTk.PhotoImage(art, master=root)
        style.element_create("CardRound.Labelframe.border", "image", pictures["Card.TLabelframe"], border=border,
                             sticky="nsew")
    style.layout("Card.TLabelframe", [("CardRound.Labelframe.border", {"sticky": "nsew"})])
    style.configure("Card.TLabelframe.Label", background=CARD, foreground=NAVY, font=(FONT, 10, "bold"))
    _flat_scales(root, style, px)
    return style


def storage_bar(width, height, parts, background):
    """The iTunes-style storage bar: (fraction, colour) parts from the left, the rest free (LINE), round ends."""
    fine = 4
    w, h = max(1, width) * fine, max(1, height) * fine
    image = Image.new("RGB", (w, h), LINE)
    pen = ImageDraw.Draw(image)
    x = 0.0
    for fraction, colour in parts:
        step = max(0.0, fraction) * w
        if step >= 1:
            pen.rectangle((round(x), 0, round(x + step) - 1, h), fill=colour)
            if x > 0:  # a hairline between parts, as on the device page in iTunes
                pen.rectangle((round(x), 0, round(x) + fine - 1, h), fill=background)
        x += step
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=255)
    out = Image.new("RGB", (w, h), background)
    out.paste(image, mask=mask)
    return out.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)


def rounded(width, height, radius, fill, background, outline=None, dashed=False):
    """A rounded rectangle as a PIL image, drawn finely and scaled down so its edge is smooth. dashed draws the
    outline in dashes along the straight sides, for a place things can be dropped on."""
    fine = 4
    w, h = max(2, width) * fine, max(2, height) * fine
    image = Image.new("RGB", (w, h), background)
    pen = ImageDraw.Draw(image)
    stroke = fine + fine // 2 if dashed else fine
    pen.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius * fine, fill=fill,
                          outline=outline, width=stroke if outline else 0)
    if outline and dashed:
        # Paint the gaps over with the fill, leaving dashes along the straight sides and the corners whole.
        dash, gap, inset = 5 * fine, 4 * fine, radius * fine + fine
        for along, across in ((w, h), (h, w)):
            for start in range(inset, along - inset, dash + gap):
                first, last = start + dash, min(start + dash + gap, along - inset) - 1
                if first > last:
                    continue
                for edge in (0, across - 1 - stroke):
                    box = (first, edge, last, edge + stroke) if along == w else (edge, first, edge + stroke, last)
                    pen.rectangle(box, fill=fill)
    return image.resize((max(2, width), max(2, height)), Image.Resampling.LANCZOS)


def gear_icon(side, colour, background):
    """A small gear, for 设置与备份: a ring with eight teeth and a hole, drawn finely and scaled down."""
    import math
    fine = 8
    size = side * fine
    clear = ImageColor.getrgb(colour)[:3] + (0,)  # see-through, so it sits on the button's hover fill too
    image = Image.new("RGBA", (size, size), clear)
    pen = ImageDraw.Draw(image)
    middle, outer, inner = size / 2, size * 0.47, size * 0.34
    points = []
    for i in range(16):  # eight teeth: alternate the outer and the inner radius, each held for a short arc
        radius = outer if i % 2 == 0 else inner
        for turn in (-1, 1):
            angle = (i + 0.5 * turn * 0.9) * math.pi / 8
            points.append((middle + radius * math.cos(angle), middle + radius * math.sin(angle)))
    pen.polygon(points, fill=colour)
    hole = size * 0.15
    pen.ellipse((middle - hole, middle - hole, middle + hole, middle + hole), fill=clear)
    return image.resize((side, side), Image.Resampling.LANCZOS)


class Segmented(tk.Canvas):
    """One choice of a few, such as 专辑 / 艺人 / 歌曲: a grey track with the chosen one raised in white."""

    def __init__(self, master, px, options, command, background=None):
        self.background = background or SURFACE
        super().__init__(master, bg=self.background, highlightthickness=0, bd=0, height=px(32))
        self.px, self.command = px, command
        self.options, self.value, self.hovered, self.pictures = (), None, None, {}
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda _: self._hover(None))
        self.bind("<ButtonRelease-1>", self._click)
        self.set_options(options)

    def set_options(self, options, value=None):
        """options: (key, label) pairs. The chosen key stays chosen when it is still offered."""
        options = tuple(options)
        value = value if value is not None else self.value
        if options == self.options and value == self.value:
            return
        self.options = options
        self.value = value if any(key == value for key, _ in options) else (options[0][0] if options else None)
        self._draw()

    def set(self, value):
        if value != self.value:
            self.value = value
            self._draw()

    def _spans(self):
        px = self.px
        font = tkfont.Font(root=self, font=(FONT, 10, "bold"))
        x, spans = px(3), []
        for key, label in self.options:
            width = font.measure(label) + px(32)
            spans.append((key, label, x, x + width))
            x += width
        return spans, x + px(3)

    def _picture(self, width, height, fill, outline=None, behind=None):
        """A rounded box of fill; behind is the colour around its corners (the track, for the pills on it)."""
        behind = behind or self.background
        key = (width, height, fill, outline, behind)
        if key not in self.pictures:
            image = rounded(width, height, self.px(7), fill, behind, outline)
            self.pictures[key] = ImageTk.PhotoImage(image, master=self)
        return self.pictures[key]

    def _draw(self):
        px = self.px
        self.delete("all")
        spans, width = self._spans()
        height = px(32)
        self.configure(width=width, height=height)
        track = mix(self.background, NAVY, 0.07)
        self.create_image(0, 0, anchor="nw", image=self._picture(width, height, track))
        for key, label, left, right in spans:
            chosen = key == self.value
            if chosen:
                self.create_image(left, px(3), anchor="nw",
                                  image=self._picture(right - left, height - px(6), CARD, mix(track, NAVY, 0.12),
                                                      behind=track))
            elif key == self.hovered:
                self.create_image(left, px(3), anchor="nw",
                                  image=self._picture(right - left, height - px(6), mix(track, NAVY, 0.06),
                                                      behind=track))
            self.create_text((left + right) // 2, height // 2, text=label, fill=NAVY if chosen else MUTED,
                             font=(FONT, 10, "bold") if chosen else (FONT, 10))

    def _at(self, x):
        return next((key for key, _, left, right in self._spans()[0] if left <= x < right), None)

    def _motion(self, event):
        self._hover(self._at(event.x))

    def _hover(self, key):
        if key != self.hovered:
            self.hovered = key
            self._draw()

    def _click(self, event):
        key = self._at(event.x)
        if key is not None and key != self.value:
            self.value = key
            self._draw()
            self.command(key)


def size_text(size):
    """A size in the GB / MB a person reads on a disk."""
    size = max(0, int(size or 0))
    return f"{size / 2**30:.1f} GB" if size >= 2**30 else f"{size / 2**20:.0f} MB" if size >= 2**20 else "0 MB"


def link(label, hover=None):
    """Make a text label answer the pointer like a link: underlined (and recoloured to hover) while under it."""
    def font(underline):
        current = tkfont.Font(root=label, font=label.cget("font")).actual()
        label.configure(font=(current["family"], current["size"], *([current["weight"]] if current["weight"] == "bold"
                                                                     else []), *(["underline"] if underline else [])))
    rest = label.cget("fg")
    def enter(_):
        font(True)
        if hover:
            label.configure(fg=hover)
    def leave(_):
        font(False)
        if hover:
            label.configure(fg=rest)
    label.bind("<Enter>", enter, add="+")
    label.bind("<Leave>", leave, add="+")
    return label


def hover_rows(tree, colour):
    """Tint the row under the pointer. Selected rows keep the selection colour."""
    tree.tag_configure("hover", background=colour)
    def move(event=None):
        row = tree.identify_row(event.y) if event else ""
        for item in tree.tag_has("hover"):
            if item != row:
                tree.item(item, tags=[t for t in tree.item(item, "tags") if t != "hover"])
        if row and not tree.tag_has("hover", row) and "group" not in tree.item(row, "tags"):
            tree.item(row, tags=(*tree.item(row, "tags"), "hover"))
    tree.bind("<Motion>", move, add="+")
    tree.bind("<Leave>", lambda _: move(), add="+")


def stripe(tree):
    tree.tag_configure("odd", background=STRIPE)
    for index, item in enumerate(tree.get_children()):
        tree.item(item, tags=("odd",) if index % 2 else ())


class Placeholder:
    """Hint text shown inside an empty, unfocused entry. The entry's own value stays empty."""

    def __init__(self, entry, variable, text, px, background=None, inset=7):
        self.variable, self.focused = variable, False
        self.label = ttk.Label(entry, text=text, foreground=FAINT, background=background or SURFACE, cursor="xterm")
        self.inset = px(inset)
        self.label.bind("<Button-1>", lambda _: entry.focus_set())
        entry.bind("<FocusIn>", lambda _: self.update(True), add="+")
        entry.bind("<FocusOut>", lambda _: self.update(False), add="+")
        watch = variable.trace_add("write", lambda *_: self.update())
        # The variable outlives the entry when the window is rebuilt for another theme.
        self.label.bind("<Destroy>", lambda _: variable.trace_remove("write", watch))
        self.update()

    def update(self, focused=None):
        if focused is not None:
            self.focused = focused
        if self.variable.get() or self.focused:
            self.label.place_forget()
        else:
            self.label.place(x=self.inset, rely=0.5, anchor="w")


def safe_photo(image, master, fallback=None):
    """Build an ImageTk.PhotoImage safely after validating dimensions so corrupt covers cannot crash Tk."""
    if image is None:
        return fallback
    try:
        w, h = image.size
        if not (1 <= w <= 4096 and 1 <= h <= 4096):
            return fallback
        if image.mode not in ("RGB", "RGBA", "L", "1"):
            image = image.convert("RGBA")
        return ImageTk.PhotoImage(image, master=master)
    except Exception:
        return fallback


def release_tk_vars(owner):
    """Unset Tk Variables synchronously on the UI thread so background-thread GC never hits _tkinter stalls."""
    seen = set()

    def _walk(obj):
        oid = id(obj)
        if oid in seen:
            return
        seen.add(oid)
        if isinstance(obj, tk.Variable):
            tk_app = getattr(obj, "_tk", None)
            if tk_app is not None:
                try:
                    if tk_app.getboolean(tk_app.call("info", "exists", obj._name)):
                        tk_app.globalunsetvar(obj._name)
                    if obj._tclCommands is not None:
                        for name in obj._tclCommands:
                            tk_app.deletecommand(name)
                        obj._tclCommands = None
                except tk.TclError:
                    pass
                obj._tk = None
        elif isinstance(obj, dict):
            for v in list(obj.values()):
                if isinstance(v, (tk.Variable, dict, list, tuple)):
                    _walk(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                if isinstance(v, (tk.Variable, dict, list, tuple)):
                    _walk(v)

    for v in list(getattr(owner, "__dict__", {}).values()):
        _walk(v)


def create_root_window():
    """Create a TkinterDnD root window, cleanly falling back to plain tk.Tk if tkdnd fails to load."""
    try:
        from tkinterdnd2 import TkinterDnD
        return TkinterDnD.Tk()
    except (ImportError, RuntimeError, OSError, tk.TclError) as exc:
        import diagnostics
        diagnostics.log.warning("拖拽插件 tkdnd 加载失败，已回退标准窗口模式（可正常使用添加按钮）：%s", exc)
        # Clean up any half-initialized root left behind when TkinterDnD._require() raises.
        stale = getattr(tk, "_default_root", None)
        if stale is not None:
            try:
                stale.destroy()
            except tk.TclError:
                pass
        return tk.Tk()


def enable_drop_events(widgets, *, enter=None, position=None, leave=None, drop=None):
    """Register widgets as file drop targets with handlers for the drag coming in, moving, going out and the
    drop itself; each handler gets the tkdnd event and returns the action ("copy" or "refuse_drop"). Returns
    False when tkdnd is not active (the tests' fallback windows), where it does nothing."""
    try:
        from tkinterdnd2 import DND_FILES
    except ImportError:
        return False
    ok = True
    for widget in widgets:
        try:
            root = widget._root()
        except Exception:
            return False
        if not getattr(root, "TkdndVersion", None) or not hasattr(widget, "drop_target_register"):
            return False
        try:
            widget.drop_target_register(DND_FILES)
            for sequence, handler in (("<<DropEnter>>", enter), ("<<DropPosition>>", position),
                                      ("<<DropLeave>>", leave), ("<<Drop>>", drop)):
                if handler is not None:
                    widget.dnd_bind(sequence, handler)
        except (RuntimeError, tk.TclError):
            ok = False
    return ok


def enable_file_drop(widgets, callback):
    """Register file drag-and-drop on widgets when tkdnd is active; safely no-op on fallback windows."""
    try:
        from tkinterdnd2 import DND_FILES
    except ImportError:
        return False
    ok = True
    for widget in widgets:
        try:
            root = widget._root()
        except Exception:
            return False
        if not getattr(root, "TkdndVersion", None) or not hasattr(widget, "drop_target_register"):
            return False
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", callback)
        except (RuntimeError, tk.TclError):
            ok = False
    return ok
