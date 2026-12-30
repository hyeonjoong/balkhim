"""What git knows: older versions of a file and commits that name an AI. Read-only commands only."""

from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

NAMES_AI = re.compile(
    r"^(co-authored-by|assisted-by|generated-by):.*\b(claude|anthropic|copilot|cursor|codex|gemini|chatgpt|openai|devin|aider)\b|generated with .{0,3}\b(claude|codex|cursor|copilot)\b", re.I | re.M
)


@dataclass
class Commit:
    id: str
    at: datetime
    names_ai: bool
    files: set[str]


class Git:
    def __init__(self, folder: Path):
        self.folder = folder
        self.commits: list[Commit] = []  # newest first
        self.tracked: set[str] = set()
        self.prefix = ""
        self.there = False
        if shutil.which("git") is None:
            return
        prefix = self._run("rev-parse", "--show-prefix")
        if prefix is None:
            return
        self.there, self.prefix = True, prefix.decode("utf-8", "replace").strip()
        self.tracked = {self._nfc(x) for x in (self._run("ls-files", "-z") or b"").decode("utf-8", "replace").split("\0") if x}
        log = self._run("-c", "log.showSignature=false", "log", "--no-color", "--relative", "--name-only", "--no-renames", "--format=%x1e%H%x1f%cI%x1f%B%x1f") or b""
        for part in log.decode("utf-8", "replace").split("\x1e")[1:]:
            bits = part.split("\x1f")
            if len(bits) != 4:
                continue
            files = {self._nfc(x) for x in bits[3].splitlines() if x.strip()}
            self.commits.append(Commit(bits[0], datetime.fromisoformat(bits[1]), bool(NAMES_AI.search(bits[2])), files))

    @staticmethod
    def _nfc(s: str) -> str:
        return unicodedata.normalize("NFC", s)

    def _run(self, *args: str) -> bytes | None:
        try:
            r = subprocess.run(["git", "-c", "core.quotePath=false", "-c", "core.fsmonitor=false", *args], cwd=self.folder, capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None

    def last_naming_ai(self, path: str, after: datetime) -> str | None:
        """The text of a file in the newest commit after a moment that names an AI, for work whose session is not in the record."""
        c = next((c for c in self.commits if c.names_ai and c.at > after and path in c.files), None)
        blob = self._run("cat-file", "blob", f"{c.id}:{self.prefix}{path}") if c else None
        try:
            return blob.decode("utf-8") if blob is not None else None
        except UnicodeDecodeError:
            return None

    def before(self, path: str, at: datetime) -> tuple[str, bool] | None:
        """The committed text of a file just before a moment, and whether any commit up to then that touched it names an AI."""
        past = [c for c in self.commits if c.at < at and path in c.files]
        if not past:
            return None
        blob = self._run("cat-file", "blob", f"{past[0].id}:{self.prefix}{path}")
        if blob is None:
            return None
        try:
            return blob.decode("utf-8"), any(c.names_ai for c in past)
        except UnicodeDecodeError:
            return None
