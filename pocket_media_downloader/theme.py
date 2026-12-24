"""The dark look, and the few building blocks every screen is made of.

ttk's built-in "clam" theme is the base because Tk draws it itself, so every colour can be set.
Labels, cards and text are classic Tk widgets, which take their colours directly.
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont
from typing import Any, Callable

BACKGROUND = "#1e1f22"
SURFACE = "#2b2d31"  # cards, lists and input fields
RAISED = "#3a3d43"  # buttons and column headings
HOVER = "#474b52"
BORDER = "#4a4d54"
TEXT = "#e3e5e8"
MUTED = "#9da3ab"
DISABLED = "#6b7078"
SELECTION = "#2d5a8c"
ACCENT = "#2563d9"
GREEN = "#3fb950"
RED = "#ff7b72"
BLUE = "#58a6ff"

_scale = 1.0
_fonts: dict[str, tkfont.Font] = {}


def px(value: float) -> int:
    """Scale a size given for a 96-DPI screen to this screen."""
    return round(value * _scale)


def apply(root: tk.Tk) -> None:
    """Set the fonts and style the ttk widgets. Call once, before building anything."""
    global _scale
    _scale = root.winfo_fpixels("1i") / 96 if sys.platform == "win32" else 1.0
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkFixedFont"):
        tkfont.nametofont(name).configure(size=-px(13), weight="normal")
    family = tkfont.nametofont("TkDefaultFont").actual("family")
    for name, size, weight in (
        ("small", 12, "normal"),
        ("normal", 13, "normal"),
        ("bold", 14, "bold"),
        ("title", 18, "bold"),
    ):
        _fonts[name] = tkfont.Font(root, family=family, size=-px(size), weight=weight)

    root.configure(background=BACKGROUND)
    style = ttk.Style(root)
    style.theme_use("clam")
    # clam draws 3D edges with lightcolor and darkcolor, so matching them to the fill looks flat.
    style.configure(".", background=BACKGROUND, foreground=TEXT, focuscolor=BLUE)
    for name, fill, hover in (("TButton", RAISED, HOVER), ("Accent.TButton", ACCENT, "#3b76e6")):
        edges = [("disabled", SURFACE), ("active", hover)]
        style.configure(
            name,
            background=fill,
            lightcolor=fill,
            darkcolor=fill,
            bordercolor=BORDER,
            foreground="#ffffff" if fill == ACCENT else TEXT,
            padding=(px(12), px(5)),
        )
        style.map(
            name,
            background=edges,
            lightcolor=edges,
            darkcolor=edges,
            foreground=[("disabled", DISABLED)],
            bordercolor=[("disabled", RAISED), ("focus", BLUE)],
        )
    style.configure(
        "TEntry",
        fieldbackground=SURFACE,
        lightcolor=SURFACE,
        darkcolor=SURFACE,
        bordercolor=BORDER,
        insertcolor=TEXT,
        selectbackground=SELECTION,
        selectforeground="#ffffff",
        padding=px(6),
    )
    style.map(
        "TEntry",
        fieldbackground=[("disabled", SURFACE)],
        foreground=[("disabled", DISABLED)],
        bordercolor=[("focus", BLUE)],
        lightcolor=[("focus", SURFACE)],
    )
    style.configure(
        "Treeview",
        background=SURFACE,
        fieldbackground=SURFACE,
        bordercolor=BORDER,
        lightcolor=SURFACE,
        darkcolor=SURFACE,
        rowheight=px(30),
    )
    style.map(
        "Treeview", background=[("selected", SELECTION)], foreground=[("selected", "#ffffff")]
    )
    style.configure(
        "Treeview.Heading",
        background=RAISED,
        foreground=MUTED,
        lightcolor=RAISED,
        darkcolor=RAISED,
        relief="flat",
        padding=px(5),
    )
    style.map("Treeview.Heading", background=[("active", RAISED)])
    style.configure(
        "TScrollbar",
        background=RAISED,
        troughcolor=SURFACE,
        bordercolor=SURFACE,
        lightcolor=RAISED,
        darkcolor=RAISED,
        arrowcolor=MUTED,
        gripcount=0,
    )
    style.map("TScrollbar", background=[("disabled", SURFACE), ("active", HOVER)])
    style.configure(
        "TProgressbar",
        background=BLUE,
        troughcolor=BACKGROUND,
        bordercolor=BACKGROUND,
        lightcolor=BLUE,
        darkcolor=BLUE,
        thickness=px(8),
    )


def label(
    parent: tk.Misc, text: str, font: str = "normal", color: str = TEXT, wrap: bool = False
) -> tk.Label:
    """A label on its parent's background. With wrap, it breaks lines at whatever width it gets."""
    widget = tk.Label(
        parent, text=text, font=_fonts[font], fg=color, bg=parent["bg"], anchor="w", justify="left"
    )
    if wrap:
        widget.bind("<Configure>", lambda event: widget.configure(wraplength=event.width))
    return widget


def frame(parent: tk.Misc) -> tk.Frame:
    return tk.Frame(parent, bg=parent["bg"])


def card(parent: tk.Misc, padx: int = 16, pady: int = 12) -> tk.Frame:
    return tk.Frame(
        parent,
        bg=SURFACE,
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=BLUE,
        padx=px(padx),
        pady=px(pady),
    )


def clickable(widget: tk.Frame, command: Callable[[], object]) -> None:
    """Make a whole card act as one button, for the mouse and the keyboard."""
    widget.configure(takefocus=True)
    widget.bind("<Return>", lambda event: command())
    widget.bind("<space>", lambda event: command())
    widget.bind("<Enter>", lambda event: widget.configure(highlightbackground=BLUE))
    widget.bind("<Leave>", lambda event: widget.configure(highlightbackground=BORDER))
    parts: list[Any] = [widget]
    for part in parts:  # grows while it is walked, so it reaches every descendant
        part.configure(cursor="hand2")
        part.bind("<ButtonRelease-1>", lambda event: command())
        parts += part.winfo_children()


def text_box(parent: tk.Misc, text: str, font: str = "TkDefaultFont") -> tk.Frame:
    """Read-only text that scrolls, and can be selected and copied."""
    outer = tk.Frame(parent, bg=BACKGROUND, highlightthickness=1, highlightbackground=BORDER)
    box = tk.Text(
        outer,
        wrap="word",
        font=font,
        bg=BACKGROUND,
        fg=TEXT,
        selectbackground=SELECTION,
        selectforeground="#ffffff",
        highlightthickness=0,
        borderwidth=0,
        padx=px(10),
        pady=px(8),
        width=1,
        height=1,
    )
    scroll = ttk.Scrollbar(outer, command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    box.pack(side="left", fill="both", expand=True)
    box.insert("1.0", text)
    box.configure(state="disabled")
    return outer


def scroll_area(parent: tk.Misc) -> tk.Frame:
    """A frame that scrolls once its content is taller than the space it has."""
    canvas = tk.Canvas(parent, bg=parent["bg"], highlightthickness=0)
    scroll = ttk.Scrollbar(parent, command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    inner = frame(canvas)
    window = canvas.create_window(0, 0, anchor="nw", window=inner)

    def resize(event: object) -> None:
        canvas.itemconfigure(window, width=canvas.winfo_width())
        height = max(inner.winfo_reqheight(), canvas.winfo_height())
        canvas.configure(scrollregion=(0, 0, 0, height))

    def wheel(event: tk.Event) -> None:
        canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    inner.bind("<Configure>", resize)
    canvas.bind("<Configure>", resize)
    canvas.bind("<Enter>", lambda event: canvas.bind_all("<MouseWheel>", wheel))
    canvas.bind("<Leave>", lambda event: canvas.unbind_all("<MouseWheel>"))
    canvas.bind("<Destroy>", lambda event: canvas.unbind_all("<MouseWheel>"))
    return inner


def dot(color: str, filled: bool) -> tk.PhotoImage:
    """The green or red mark in the Library. Red is hollow, so they differ by more than colour."""
    size = px(11)
    image = tk.PhotoImage(width=size, height=size)
    middle = (size - 1) / 2
    for x in range(size):
        for y in range(size):
            distance = ((x - middle) ** 2 + (y - middle) ** 2) ** 0.5
            if distance <= middle and (filled or distance > middle - px(2)):
                image.put(color, (x, y))
    return image


def dark_title_bar(window: tk.Misc) -> None:
    """Ask Windows 10 (20H1 and later) and 11 to draw this window's title bar dark."""
    if sys.platform != "win32":
        return
    import ctypes

    window.update_idletasks()
    handle = ctypes.windll.user32.GetParent(window.winfo_id())
    on = ctypes.c_int(1)
    dark_mode = 20  # DWMWA_USE_IMMERSIVE_DARK_MODE
    ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, dark_mode, ctypes.byref(on), 4)
    # Redraw the frame now: keep the size, place, order and focus, and mark the frame as changed.
    ctypes.windll.user32.SetWindowPos(
        handle, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
    )
