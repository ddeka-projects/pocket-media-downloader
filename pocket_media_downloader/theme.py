"""Dark colours for the window.

ttk's built-in "clam" theme is the base because Tk draws it itself, so every colour can be set.
The native Windows and macOS themes ignore most colours. Native dialogs (message boxes and the
folder picker) keep the system look.
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk
from typing import Callable

BACKGROUND = "#1e1f22"  # the window
SURFACE = "#2b2d31"  # lists, text and input fields
RAISED = "#3a3d43"  # buttons and column headings
HOVER = "#474b52"
PRESSED = "#303338"
BORDER = "#4a4d54"
TEXT = "#e3e5e8"
MUTED = "#9da3ab"
DISABLED = "#6b7078"
ACCENT = "#4c8bf5"
SELECTION = "#2d5a8c"
SELECTED_TEXT = "#ffffff"

GREEN = "#3fb950"
RED = "#f85149"
BLUE = "#58a6ff"
YELLOW = "#d29922"
PURPLE = "#d2a8ff"
GREY = "#8b949e"


def apply(root: tk.Misc, px: Callable[[float], int]) -> None:
    """Style every ttk widget in the app. Call before building the window."""
    root.configure(background=BACKGROUND)
    style = ttk.Style(root)
    style.theme_use("clam")
    # Flat look: clam draws 3D edges with lightcolor/darkcolor, so they match the fill.
    style.configure(
        ".",
        background=BACKGROUND,
        foreground=TEXT,
        fieldbackground=SURFACE,
        troughcolor=SURFACE,
        bordercolor=BORDER,
        lightcolor=BACKGROUND,
        darkcolor=BACKGROUND,
        selectbackground=SELECTION,
        selectforeground=SELECTED_TEXT,
        insertcolor=TEXT,
        arrowcolor=TEXT,
        focuscolor=ACCENT,
    )
    style.map(
        ".",
        background=[("disabled", BACKGROUND), ("active", HOVER)],
        foreground=[("disabled", DISABLED)],
        selectbackground=[("!focus", SELECTION)],
        selectforeground=[("!focus", SELECTED_TEXT)],
    )

    style.configure("TLabelframe", relief="solid", borderwidth=1, bordercolor=BORDER)
    style.configure("TLabelframe.Label", foreground=MUTED)

    style.configure(
        "TButton",
        background=RAISED,
        lightcolor=RAISED,
        darkcolor=RAISED,
        padding=(px(10), px(4)),
    )
    style.map(
        "TButton",
        background=[("disabled", BACKGROUND), ("pressed", PRESSED), ("active", HOVER)],
        lightcolor=[("disabled", BACKGROUND), ("pressed", PRESSED), ("active", HOVER)],
        darkcolor=[("disabled", BACKGROUND), ("pressed", PRESSED), ("active", HOVER)],
        bordercolor=[("focus", ACCENT)],
    )

    field = {"lightcolor": SURFACE, "darkcolor": SURFACE, "padding": px(4)}
    style.configure("TEntry", **field)
    style.map(
        "TEntry",
        background=[("readonly", SURFACE)],
        bordercolor=[("focus", ACCENT)],
        lightcolor=[("focus", SURFACE)],
        darkcolor=[("focus", SURFACE)],
    )
    style.configure("TCombobox", background=RAISED, **field)
    style.map(
        "TCombobox",
        background=[("pressed", HOVER), ("active", HOVER)],
        fieldbackground=[("readonly", SURFACE)],
        foreground=[("disabled", DISABLED), ("readonly", TEXT)],
        selectbackground=[("readonly", SURFACE)],
        selectforeground=[("readonly", TEXT)],
        bordercolor=[("focus", ACCENT)],
        arrowcolor=[("disabled", DISABLED)],
    )
    # The combobox's drop-down list is a classic Tk widget, styled through the option database.
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECTION)
    root.option_add("*TCombobox*Listbox.selectForeground", SELECTED_TEXT)

    style.configure(
        "Treeview",
        background=SURFACE,
        fieldbackground=SURFACE,
        lightcolor=SURFACE,
        darkcolor=SURFACE,
        rowheight=px(24),
    )
    style.map(
        "Treeview",
        background=[("selected", SELECTION)],
        foreground=[("disabled", DISABLED), ("selected", SELECTED_TEXT)],
        bordercolor=[("focus", BORDER)],
    )
    style.configure(
        "Treeview.Heading",
        background=RAISED,
        lightcolor=RAISED,
        darkcolor=RAISED,
        relief="flat",
        padding=px(4),
    )
    style.map("Treeview.Heading", background=[("active", HOVER)])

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
        background=ACCENT,
        troughcolor=SURFACE,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
    )
    style.configure("Sash", gripcount=0, sashthickness=px(8))


def style_text(widget: tk.Text) -> None:
    """Text widgets are classic Tk widgets that ttk styles don't reach."""
    widget.configure(
        background=SURFACE,
        foreground=TEXT,
        insertbackground=TEXT,
        selectbackground=SELECTION,
        selectforeground=SELECTED_TEXT,
        inactiveselectbackground=SELECTION,
        highlightthickness=0,
        borderwidth=0,
    )


def dark_title_bar(window: tk.Misc) -> None:
    """Ask Windows 10 (20H1 and later) and 11 to draw this window's title bar dark."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        on = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE is 20; Windows 10 builds before 20H1 used 19.
        for attribute in (20, 19):
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(on), ctypes.sizeof(on)
            )
            if result == 0:
                break
        # Redraw the frame now rather than at the next focus change.
        flags = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # no size/move/z-order/activate, frame
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flags)
    except Exception:
        pass  # an older Windows keeps its light title bar
