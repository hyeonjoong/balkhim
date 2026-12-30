"""Build invented session records. Every name and text here is made up."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

START = datetime(2026, 11, 3, 12, 0).astimezone(UTC)  # noon in the local zone, because balkhim prints local days


class Session:
    def __init__(self, store: Path, project: Path, name: str = "s1", model: str = "claude-opus-5-5", start: datetime = START, cwd: Path | None = None):
        slug = "".join(c if c.isascii() and c.isalnum() else "-" for c in str(cwd or project))
        self.file = store / slug / f"{name}.jsonl"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.project, self.name, self.model, self.at, self.cwd, self.n = project, name, model, start, cwd or project, 0

    def _add(self, kind: str, message: dict, **extra) -> None:
        self.n += 1
        row = {
            "type": kind,
            "uuid": f"{self.name}-{self.n}",
            "sessionId": self.name,
            "timestamp": self.at.isoformat().replace("+00:00", "Z"),
            "cwd": str(self.cwd),
            "version": "3.1.0",
            "message": message,
        }
        with self.file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row | extra, ensure_ascii=False) + "\n")
        self.at += timedelta(minutes=1)

    def says(self, text: str) -> None:
        self._add("user", {"role": "user", "content": text})

    def call(self, tool: str, given: dict, result: dict | None = None, text: str = "ok", error: bool = False, server: str | None = None) -> None:
        key = f"{self.name}-call-{self.n}"
        extra = {"attributionMcpServer": server} if server else {}
        self._add("assistant", {"id": f"m-{key}", "model": self.model, "content": [{"type": "tool_use", "id": key, "name": tool, "input": given}]}, **extra)
        block = {"type": "tool_result", "tool_use_id": key, "content": text} | ({"is_error": True} if error else {})
        self._add("user", {"role": "user", "content": [block]}, **({"toolUseResult": result} if result is not None else {}))

    def write(self, path: str, text: str, old: str | None = None, disk: bool = True) -> None:
        full = self.project / path
        self.call("Write", {"file_path": str(full), "content": text}, {"type": "create" if old is None else "update", "content": text, "originalFile": old})
        if disk:
            put(full, text)

    def edit(self, path: str, old: str, new: str) -> None:
        full = self.project / path
        before = full.read_text(encoding="utf-8")
        assert before.count(old) == 1
        self.call("Edit", {"file_path": str(full), "old_string": old, "new_string": new}, {"originalFile": before, "oldString": old, "newString": new})
        put(full, before.replace(old, new))

    def shell(self, command: str, result: dict | None = None, error: bool = False) -> None:
        self.call("Bash", {"command": command}, result or {"stdout": "", "stderr": ""}, error=error)


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
