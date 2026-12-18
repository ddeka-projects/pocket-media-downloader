"""Small helpers for numbered terminal menus."""

from __future__ import annotations

from datetime import datetime
import shutil
import sys
from typing import Callable, Sequence

Option = tuple[str, str]


class Console:
    """Reads answers and prints text. Tests pass their own input and output functions."""

    def __init__(
        self,
        input_function: Callable[[str], str] = input,
        output_function: Callable[[str], None] | None = None,
    ):
        self._input = input_function
        self._output = output_function or self._print

    @staticmethod
    def _print(text: str) -> None:
        print(text, flush=True)

    @property
    def width(self) -> int:
        return max(60, min(shutil.get_terminal_size((100, 30)).columns, 160))

    def say(self, text: str = "") -> None:
        self._output(text)

    def heading(self, text: str) -> None:
        self.say()
        self.say(text)
        self.say("-" * min(len(text), self.width))

    def ask(self, prompt: str) -> str:
        return self._input(prompt).strip()

    def choose(self, options: Sequence[Option], prompt: str = "Choose a number: ") -> str:
        """Show numbered options and return the key the user picked."""
        self.show_options(options)
        keys = [key for key, _ in options]
        while True:
            answer = self.ask(prompt).lower()
            if answer in keys:
                return answer
            self.say(f"Please type {', '.join(keys[:-1])} or {keys[-1]}.")

    def show_options(self, options: Sequence[Option]) -> None:
        for key, label in options:
            self.say(f"  {key:>2}  {label}")

    def confirm(self, question: str, yes: str, no: str) -> bool:
        self.say(question)
        return self.choose([("1", yes), ("0", no)]) == "1"

    def pause(self) -> None:
        self.ask("Press Enter to continue...")


def shorten(text: str, width: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: max(width - 3, 0)] + "..."


def local_time(timestamp: str | None, *, seconds: bool = False) -> str:
    """Show a stored UTC timestamp in the computer's local time."""
    if not timestamp:
        return "-"
    moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone()
    return moment.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def duration_text(seconds: object) -> str:
    if not isinstance(seconds, (int, float)) or seconds < 0:
        return "-"
    minutes, second = divmod(int(round(seconds)), 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours}:{minute:02}:{second:02}" if hours else f"{minute}:{second:02}"


def enable_safe_output() -> None:
    """Never crash on a character the terminal cannot show (titles can contain anything)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
