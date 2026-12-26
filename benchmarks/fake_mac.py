"""A simulated Mac for benchmarks with a real model: it draws what each step would
show, takes a set time per step, and knows whether the task was done. Needs Pillow."""

import asyncio
import base64
import io
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image, ImageDraw, ImageFont

from groot.servers.computer.helper import HelperReply, Screenshot

WIDTH, HEIGHT = 1568, 980
VIDEOS = {
    "veritasium": (
        "Why Gravity Is Not A Force",
        "The Surprising Secret of Synchronization",
        "This Paradox Splits Smart People",
        "The Most Misunderstood Concept in Physics",
    ),
    "": (
        "lofi hip hop radio - beats to relax/study to",
        "1 A.M Study Session - lofi hip hop",
        "Lo-fi beats for rainy days",
        "Deep focus lofi mix",
    ),
}
ROW, TOP = 190, 150


class FakeMac:
    def __init__(self, step_seconds: float) -> None:
        self.step_seconds = step_seconds
        self.steps = 0
        self.reset()

    def reset(self, *, showing: str | None = None) -> None:
        self.app, self.page, self.query = "Finder", "desktop", ""
        self.playing: int | None = None
        self.notes: list[str] = []
        self.typed = ""
        self.focused = False
        self.steps = 0
        if showing is not None:
            self._go(f"https://www.youtube.com/results?search_query={showing}")

    @property
    def videos(self) -> tuple[str, ...]:
        return next(v for k, v in VIDEOS.items() if k in self.query.lower())

    async def send(self, command: dict[str, Any]) -> HelperReply:
        self.steps += 1
        await asyncio.sleep(self.step_seconds)
        note = self._do(command)
        if command.get("observe") is False:
            return HelperReply(note)
        return HelperReply(note, Screenshot(self._draw(), WIDTH, HEIGHT, self.app))

    def _do(self, command: dict[str, Any]) -> str:
        act: Callable[[dict[str, Any]], str] | None = getattr(self, f"_{command['action']}", None)
        return act(command) if act is not None else "Done."

    def _go(self, url: str) -> None:
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        self.app, self.focused = "Google Chrome", False
        if "youtube" in (parts.hostname or "") and "search_query" in query:
            self.page, self.query = "results", query["search_query"][0]
        elif "youtube" in (parts.hostname or ""):
            self.page, self.query = "home", ""
        else:
            self.page = "other"

    def _screenshot(self, command: dict[str, Any]) -> str:
        return ""

    def _confirm(self, command: dict[str, Any]) -> str:
        return "The user said yes."

    def _open_url(self, command: dict[str, Any]) -> str:
        self._go(command["url"])
        return "Opened."

    def _open_app(self, command: dict[str, Any]) -> str:
        self.app, self.focused = command["name"], False
        if self.app == "Notes":
            self.page = "notes"
        return f"Opened {self.app}."

    def _wait_for(self, command: dict[str, Any]) -> str:
        if self.page in ("results", "home", "watch") and "search" in command["element"].lower():
            return "It is there."
        if self.page == "notes":
            return "It is there."
        raise ToolError(f"No control labelled “{command['element']}” appeared.")

    def _key(self, command: dict[str, Any]) -> str:
        key, held = command["key"].lower(), command["modifiers"]
        if self.page == "notes" and key == "n" and held:
            self.notes.append("")
            self.focused = True
        elif key == "return" and self.focused and self.page in ("results", "home"):
            self.page, self.query, self.typed = "results", self.typed, ""
        elif self.page == "notes" and key == "return" and self.notes:
            self.notes[-1] += "\n"
        return "Pressed."

    def _type(self, command: dict[str, Any]) -> str:
        if self.page == "notes" and self.notes:
            self.notes[-1] += command["text"]
            return f"Typed. The field now holds “{self.notes[-1]}”."
        if self.page in ("results", "home"):
            self.typed, self.focused = command["text"], True
            return f"Typed. The field now holds “{self.typed}”."
        raise ToolError("No field has the keyboard.")

    def _click(self, command: dict[str, Any]) -> str:
        named, y = (command.get("element") or "").lower(), command.get("y")
        if self.page == "notes" and "new" in named:
            self.notes.append("")
            self.focused = True
            return "Clicked."
        if self.page in ("results", "home") and ("search" in named or (y or 999) < 110):
            self.focused = True
            return "Clicked."
        if self.page == "results":
            titled = [i for i, t in enumerate(self.videos) if named and named[:20] in t.lower()]
            row = titled[0] if titled else (y - TOP) // ROW if y is not None else -1
            if 0 <= row < len(self.videos):
                self.page, self.playing = "watch", row
                return "Clicked."
        return "Clicked. Nothing changed on screen."

    def _draw(self) -> str:
        image = Image.new("RGB", (WIDTH, HEIGHT), "#dfe6ee")
        draw = ImageDraw.Draw(image)

        def text(x: int, y: int, words: str, size: int = 22, fill: str = "#111") -> None:
            draw.text((x, y), words, fill=fill, font=ImageFont.load_default(size))

        draw.rectangle((0, 0, WIDTH, 28), fill="#f4f4f4")
        text(12, 2, f"{self.app}   File   Edit   View   Window   Help", 18)
        if self.page == "notes":
            draw.rectangle((200, 60, 1360, 900), fill="white", outline="#999")
            draw.rectangle((200, 60, 500, 900), fill="#f3efe4")
            text(520, 72, "New Note", 18)
            for row, note in enumerate(self.notes):
                text(216, 120 + row * 60, note.split("\n")[0][:24] or "New Note")
            if self.notes:
                text(540, 130, self.notes[-1])
        elif self.page in ("results", "home", "watch", "other"):
            draw.rectangle((0, 28, WIDTH, HEIGHT), fill="white")
            text(20, 40, f"youtube.com/{self.page}", 18, "#555")
            draw.rectangle((420, 70, 1040, 108), outline="#888")
            text(432, 76, self.typed or self.query or "Search")
            if self.page == "results":
                for row, title in enumerate(self.videos):
                    y = TOP + row * ROW
                    draw.rectangle((60, y, 360, y + 168), fill="#345")
                    text(390, y + 10, title, 28)
                    text(390, y + 54, f"{row + 1} month ago - 1.{row}M views", 20, "#666")
            elif self.page == "watch" and self.playing is not None:
                draw.rectangle((60, 130, 1060, 720), fill="#123")
                text(80, 660, "Pause   0:03 / 12:40   (playing)", 24, "white")
                text(60, 740, self.videos[self.playing], 32)
        else:
            text(600, 480, "Desktop", 30, "#567")
        out = io.BytesIO()
        image.save(out, "JPEG", quality=70)
        return base64.b64encode(out.getvalue()).decode()
