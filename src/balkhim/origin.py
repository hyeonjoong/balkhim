"""Replay the recorded edits of every file in order and compare the outcome with the file as it is now."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .history import Git
from .lines import AGENT, EARLIER, OWN, UNCLEAR, Line, State, count, edit, see, write
from .shell import may_write
from .transcripts import Event

BIG = 5_000_000


@dataclass
class FileOrigin:
    path: str
    made_by_agent: bool = False
    created_in_period: bool = False  # made by the agent, and not before --since
    writes: int = 0  # whole-file writes inside the period
    edits: int = 0  # partial edits inside the period
    status: str = "present"  # present, gone, not text
    lines: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    text: list[Line] = field(default_factory=list, repr=False)

    @property
    def total(self) -> int:
        return sum(self.lines.values())


@dataclass
class _Track:
    file: FileOrigin
    state: State = field(default_factory=State)
    since_command: int = 0  # commands before this index are already accounted for
    started: bool = False
    known: datetime | None = None  # when the last known state was seen
    last: datetime | None = None  # the last recorded moment at which the file was changed or seen

    def settle(self, commands: int) -> None:
        self.since_command, self.known = commands, self.last

    def note(self, text: str) -> None:
        if text not in self.file.notes:
            self.file.notes.append(text)


def _apply_hunks(text: str, hunks: list[dict]) -> str | None:
    rows, shift = text.split("\n"), 0
    for h in hunks:
        body = [str(x) for x in h.get("lines") or [] if not str(x).startswith("\\")]
        old, new = [x[1:] for x in body if x[:1] in (" ", "-")], [x[1:] for x in body if x[:1] in (" ", "+")]
        at = int(h.get("oldStart") or 1) - 1 + shift
        if int(h.get("oldLines") or 0) == 0:
            at += 1
        if at < 0 or rows[at : at + len(old)] != old:
            return None
        rows[at : at + len(old)] = new
        shift += len(new) - len(old)
    return "\n".join(rows)


class Replay:
    def __init__(self, folder: Path, git: Git, since: datetime | None, wanted: Callable[[str], bool]):
        self.folder, self.git, self.since, self.wanted = folder, git, since, wanted
        self.tracks: dict[str, _Track] = {}
        self.commands: list[Event] = []
        self.lasting: list[tuple[int, Event]] = []  # commands that went on in the background, with their place in the list

    def stamp(self, e: Event) -> str:
        return EARLIER if self.since and e.at < self.since else AGENT

    def risky(self, t: _Track, until: datetime | None = None) -> datetime | None:
        """When the first command ran that may have written the file since the last known state, or None."""
        name = t.file.path.rsplit("/", 1)[-1]
        for i, e in self.lasting:
            if i < t.since_command and (t.known is None or e.data["end"] > t.known) and not (until and e.at > until) and may_write(e.data["command"], name):
                return e.at
        for e in self.commands[t.since_command :]:
            if until and e.at > until:
                break
            if e.kind == "tool":  # a connector may write files too. It counts when it was given the name of this one
                if name in json.dumps(e.data["input"], ensure_ascii=False):
                    return e.at
                continue
            d = e.data["diff"]
            if d and not e.data["lasting"] and t.file.path not in d["partial"] and (d["complete"] or t.file.path in d["exact"]):
                continue
            if (d and t.file.path in d["partial"]) or may_write(e.data["command"], name):
                return e.at
        return None

    def begin(self, t: _Track, e: Event, original: str | None, created: bool | None) -> None:
        """Find out what the file held before the first recorded change."""
        if t.started:
            return
        t.started = True
        command = self.risky(t)
        old = None if created else self.git.before(t.file.path, e.at)
        if command and (original is not None or old):
            # Only what was committed before that command is known not to come from it.
            if sure := self.git.before(t.file.path, command):
                see(t.state, sure[0], clear=not sure[1])
            see(t.state, old[0] if original is None else original, clear=False)
            t.note("a command that may have written this file ran before the first recorded change, so lines that git does not show to be older are unclear")
            if old and old[1]:
                t.state.lines = [Line(x.text, UNCLEAR) for x in t.state.lines or []]
        elif original is not None:
            see(t.state, original, clear=True)
            if old and old[1]:
                for x in t.state.lines or []:
                    x.origin = UNCLEAR
                t.note("commits that name an AI touched this file before the first recorded change, so the older lines are unclear")
        elif created:
            t.file.made_by_agent, t.file.created_in_period = True, self.stamp(e) == AGENT
        elif old:
            see(t.state, old[0], clear=not old[1])
            t.note("the version before the first recorded change was taken from git")
        elif e.kind == "write" and created is None:
            t.file.made_by_agent, t.file.created_in_period = True, self.stamp(e) == AGENT
            t.note("written by a shell command; if an older version was replaced, lines kept from it count as the agent's")
        elif e.kind == "write":
            t.note("the version that was replaced is not in the record, so all its lines are unclear")
        elif command:
            return  # nothing is known yet, so that command still counts
        t.settle(len(self.commands))

    def observe(self, t: _Track, text: str, until: datetime | None = None) -> None:
        if t.state.lines is not None and not t.state.pending and t.state.text == "".join(x + "\n" for x in text.replace("\r\n", "\n").removeprefix("\ufeff").removesuffix("\n").split("\n")):
            t.settle(len(self.commands))
            return
        see(t.state, text, clear=not self.risky(t, until))
        t.settle(len(self.commands))

    def run(self, events: list[Event]) -> list[FileOrigin]:
        for e in events:
            if e.kind == "shell":
                for path, change in ((e.data["diff"] or {}).get("exact") or {}).items():
                    if self.wanted(path):
                        self.command_change(path, change, e)
                for path in sorted((e.data["diff"] or {}).get("partial") or ()):
                    if self.wanted(path):
                        t = self.track(path)
                        t.last = e.at
                        self.begin(t, e, None, False)
                        self.tally(t, e, False)
                        t.note("a command changed this file and the record does not show the whole change")
                if e.data["lasting"]:
                    self.lasting.append((len(self.commands), e))
                self.commands.append(e)
            elif e.kind == "tool" and e.data["tool"].startswith("mcp__"):
                self.commands.append(e)
            elif e.kind in ("write", "edit", "read") and self.wanted(e.path):
                self.step(e)
        return [self.finish(t) for t in self.tracks.values() if t.file.writes + t.file.edits]

    def track(self, path: str) -> _Track:
        return self.tracks.setdefault(path, _Track(FileOrigin(path)))

    def tally(self, t: _Track, e: Event, whole: bool) -> None:
        if self.stamp(e) == AGENT:
            if whole:
                t.file.writes += 1
            else:
                t.file.edits += 1

    def step(self, e: Event) -> None:
        t, d = self.track(e.path), e.data
        t.last = e.at
        if e.kind == "read":
            if t.started:
                self.observe(t, d["text"])
            else:
                self.begin(t, e, d["text"], None)
            return
        original = d.get("original")
        if t.started and original is not None:
            self.observe(t, original)
        self.begin(t, e, original, d.get("created"))
        self.tally(t, e, e.kind == "write")
        if e.kind == "write":
            known = d["created"] is not False or t.state.lines is not None
            write(t.state, d["text"], self.stamp(e), known)
            t.settle(len(self.commands))
            if d.get("final") is not None and d["final"] != d["text"]:
                see(t.state, d["final"], clear=True)
            return
        if d.get("notebook"):
            t.note("notebook cells were edited; line origin is not worked out for those edits")
            t.state = State([Line(x.text, UNCLEAR) for x in t.state.lines or []])
            return
        for old, new, every in d["steps"]:
            if not edit(t.state, old, new, every, self.stamp(e)):
                t.note("some edits could not be placed step by step and were matched against a later state of the file")
        final, new = d.get("final"), d["steps"][-1][1] if d["steps"] else ""
        if final is not None and new and final != new and t.state.text and t.state.text.count(new) == 1:
            see(t.state, t.state.text.replace(new, final), clear=True)

    def command_change(self, path: str, change: dict, e: Event) -> None:
        t = self.track(path)
        t.last = e.at
        self.begin(t, e, None, change["created"])
        self.tally(t, e, change["created"])
        text = "" if change["created"] and t.state.lines is None else t.state.text
        after = None
        if change["created"]:
            after = "\n".join(str(x)[1:] for h in change["hunks"] for x in h.get("lines") or [] if str(x).startswith("+"))
        elif text is not None:
            after = _apply_hunks(text, change["hunks"])
        if after is not None:
            write(t.state, after, self.stamp(e))
            return
        for h in change["hunks"]:
            body = [str(x) for x in h.get("lines") or []]
            edit(t.state, "\n".join(x[1:] for x in body if x[:1] in (" ", "-")), "\n".join(x[1:] for x in body if x[:1] in (" ", "+")), False, self.stamp(e))

    def finish(self, t: _Track) -> FileOrigin:
        f = t.file
        p = self.folder / f.path
        try:
            if not p.is_file():
                f.status = "gone"
                return f
            data, changed = p.read_bytes(), datetime.fromtimestamp(p.stat().st_mtime, UTC)
            if len(data) > BIG or b"\0" in data:
                raise ValueError
            text = data.decode("utf-8")
        except (OSError, ValueError):
            f.status = "not text"
            f.notes = ["not readable as UTF-8 text, so line origin is not worked out"]
            return f
        if f.path.lower().endswith(".ipynb"):
            f.status = "not text"
            f.notes = ["a notebook, so line origin is not worked out"]
            return f
        before = Counter(x.origin for x in t.state.lines or [])
        if t.last and (committed := self.git.last_naming_ai(f.path, t.last)) is not None:
            see(t.state, committed, clear=False)
            t.note("a commit that names an AI touched this file after the last recorded change, so lines that were new in it are unclear")
        until = changed + timedelta(seconds=2)
        # A file time before the last recorded change was kept by a copy and says nothing about when the text came here.
        self.observe(t, text, until=until if t.last is None or until >= t.last else None)
        f.text = t.state.lines or []
        f.lines = count(f.text)
        if Counter(x.origin for x in f.text)[UNCLEAR] > before[UNCLEAR]:
            t.note("changed after the last recorded edit, while commands of the agent ran that may have written it")
        return f


__all__ = ["FileOrigin", "Replay", "OWN"]
