"""Read Claude Code session files. Nothing here writes, and nothing here is sent anywhere."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path

from .shell import heredocs, left_running

ENDED = re.compile(r"<tool-use-id>([\w-]+)</tool-use-id>.*?<status>\w+</status>", re.S)
FOREVER = datetime.max.replace(tzinfo=UTC)


@dataclass
class Event:
    at: datetime
    kind: str  # write, edit, read, shell, tool, prompt, model
    session: str
    path: str = ""  # relative to the project, with forward slashes
    data: dict = field(default_factory=dict)


@dataclass
class Record:
    events: list[Event]
    counts: Counter  # files read, lines that could not be read, calls without a recorded result
    outside_edits: int  # edits by these sessions to files outside the project


class Project:
    """Decides which paths belong to the project folder."""

    def __init__(self, folder: Path):
        self.folder = Path(os.path.abspath(folder))
        self.roots = {self._key(self.folder), self._key(self.folder.resolve())}

    @staticmethod
    def _key(p: Path | str) -> str:
        return unicodedata.normalize("NFC", os.path.normcase(os.path.normpath(str(p)))).replace("\\", "/")

    def relative(self, path: str, cwd: str = "") -> str | None:
        """The path inside the project, "." for the folder itself, or None when it lies outside."""
        if not path:
            return None
        full = os.path.join(cwd, path) if cwd else path
        key = self._key(full)
        for root in self.roots:
            if key == root:
                return "."
            if key.startswith(root.rstrip("/") + "/"):
                kept = unicodedata.normalize("NFC", os.path.normpath(full)).replace("\\", "/")
                return kept[len(root.rstrip("/")) + 1 :]
        return None

    @cached_property
    def names(self) -> set[str]:
        """The ways a command may spell the folder."""
        out = set()
        for p in (self.folder, self.folder.resolve()):
            spelled = [str(p)]
            if p != Path.home() and p.is_relative_to(Path.home()):
                tail = p.relative_to(Path.home()).as_posix()
                spelled += [f"~/{tail}", f"$HOME/{tail}", f"${{HOME}}/{tail}"]
            out |= {unicodedata.normalize(form, s) for s in spelled for form in ("NFC", "NFD")}
        return out

    def slugs(self) -> set[str]:
        out = set()
        for p in (self.folder, self.folder.resolve()):
            for form in ("NFC", "NFD"):
                s = unicodedata.normalize(form, str(p))
                out.add("".join(c if c.isascii() and c.isalnum() else "-" * (2 if ord(c) > 0xFFFF else 1) for c in s))
        return out


def default_store() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def session_files(store: Path, project: Project, everywhere: bool) -> list[Path]:
    slugs = [s[:180] for s in project.slugs()]
    out = []
    for d in sorted(store.iterdir()) if store.is_dir() else []:
        if d.is_dir() and (everywhere or any(d.name == s or d.name.startswith(s + "-") or (len(s) == 180 and d.name.startswith(s)) for s in slugs)):
            out += sorted([*d.rglob("*.jsonl"), *d.rglob("*.jsonl.superseded-*")])  # the second kind is an older transcript that was set aside
    if everywhere:
        marks = set()
        for name in project.names:
            marks |= {json.dumps(name, ensure_ascii=a)[1:-1].encode() for a in (True, False)}
        out = [f for f in out if _mentions(f, marks)]
    return out


def _mentions(file: Path, marks: set[bytes]) -> bool:
    try:
        data = file.read_bytes()
    except OSError:
        return False
    return any(m in data for m in marks)


def _time(v: object) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _rows(file: Path, counts: Counter) -> Iterator[dict]:
    try:
        with file.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.strip() or ('"user"' not in line and '"assistant"' not in line and "<task-notification>" not in line and line.rstrip().endswith("}")):
                    continue  # other kinds of records say nothing about use
                try:
                    d = json.loads(line)
                except ValueError:
                    counts["unreadable lines"] += 1
                    continue
                if isinstance(d, dict):
                    yield d
    except OSError:
        counts["unreadable files"] += 1


def _result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, list):
        c = "\n".join(str(x.get("text", "")) for x in c if isinstance(x, dict))
    return c if isinstance(c, str) else ""


def _typed(d: dict) -> str | None:
    """What a person typed, or None for tool results, summaries and messages written by the program."""
    if d.get("isMeta") or d.get("isCompactSummary") or d.get("isSidechain") or d.get("toolUseResult") is not None:
        return None
    c = (d.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
            return None
        c = "\n".join(str(x.get("text", "")) for x in c if isinstance(x, dict) and x.get("type") == "text")
    return c if isinstance(c, str) and c.strip() and not c.lstrip().startswith("<") else None


def _numbered(text: str) -> str | None:
    """The file text from a numbered listing, or None when it is not the complete file."""
    text = re.sub(r"(?s)<system-reminder>.*?</system-reminder>", "", text)
    out = []
    for i, line in enumerate(text.rstrip("\n").split("\n"), 1):
        m = re.match(r"\s*(\d+)[\t\u2192]", line)
        if not m or int(m[1]) != i:
            return None
        out.append(line[m.end() :])
    return "\n".join(out) + "\n"


def read(store: Path, project: Project, everywhere: bool = False) -> Record:
    counts: Counter = Counter()
    events: list[Event] = []
    finished: set[str] = set()
    unfinished: set[str] = set()
    seen_messages: set[str] = set()
    ended: dict[str, datetime] = {}  # background commands and tasks, by call and by task
    lasting: list[tuple[Event, str, str]] = []
    outside = 0
    for file in session_files(store, project, everywhere):
        counts["session files"] += 1
        calls: dict[str, tuple[Event, dict, str]] = {}
        ours: bool | None = None
        for d in _rows(file, counts):
            kind, message = d.get("type"), d.get("message")
            typed = message.get("content") if kind == "user" and isinstance(message, dict) else None
            told = json.dumps(d) if kind in ("queue-operation", "attachment") else typed if isinstance(typed, str) else ""
            if "<task-notification>" in told and (at := _time(d.get("timestamp"))):
                for m in ENDED.finditer(told):
                    ended[m[1]] = min(at, ended.get(m[1], at))
            if kind not in ("assistant", "user") or not isinstance(message, dict):
                continue
            at = _time(d.get("timestamp"))
            if at is None:
                counts["records without a time"] += 1
                continue
            cwd = str(d.get("cwd") or "")
            if ours is None and cwd:
                ours = project.relative(cwd) is not None
            here = bool(ours) or project.relative(cwd) is not None  # a session elsewhere may enter this folder later
            session = str(d.get("sessionId") or file.stem)
            content = message.get("content")
            blocks = [x for x in content if isinstance(x, dict)] if isinstance(content, list) else []
            if kind == "assistant":
                model = message.get("model")
                key = str(d.get("uuid") or message.get("id") or "")
                fresh = not key or key not in seen_messages
                seen_messages.add(key)
                real = isinstance(model, str) and model and not model.startswith("<")
                if here and real and fresh:
                    events.append(Event(at, "model", session, data={"model": model, "version": d.get("version"), "helper": bool(d.get("isSidechain")), "reply": str(message.get("id") or key)}))
                for x in blocks:
                    if x.get("type") != "tool_use" or str(x.get("id")) in finished:
                        continue  # a resumed session repeats earlier calls
                    given = x.get("input") if isinstance(x.get("input"), dict) else {}
                    name = str(x.get("name") or "?")
                    data = {"tool": name, "input": given, "model": model if real else None, "version": d.get("version"), "server": d.get("attributionMcpServer")}
                    calls[str(x.get("id"))] = (Event(at, "tool", session, data=data), given, cwd)
                continue
            for x in blocks:
                call = calls.pop(str(x.get("tool_use_id")), None) if x.get("type") == "tool_result" else None
                if call is None:
                    continue
                finished.add(str(x.get("tool_use_id")))
                result = d.get("toolUseResult") if isinstance(d.get("toolUseResult"), dict) else {}
                made, elsewhere = _finish(call, x, result, project, here)
                if call[0].data["tool"] in ("TaskStop", "KillShell", "KillBash") and not x.get("is_error"):
                    ended.setdefault(str(call[1].get("task_id") or call[1].get("shell_id")), at)
                lasting += [(e, str(x.get("tool_use_id")), str(result.get("backgroundTaskId"))) for e in made if e.kind == "shell" and e.data["lasting"]]
                events += made
                outside += elsewhere
            if here and (text := _typed(d)) and d.get("uuid") not in seen_messages:
                seen_messages.add(str(d.get("uuid")))
                events.append(Event(at, "prompt", session, data={"text": text}))
        unfinished |= set(calls) if ours else set()
    for e, call_id, task in lasting:
        # Without a recorded end the command may still be running.
        e.data["end"] = FOREVER if left_running(e.data["command"]) else ended.get(call_id) or ended.get(task) or FOREVER
    counts["calls without a recorded result"] = len(unfinished - finished)
    events.sort(key=lambda e: e.at)
    return Record(events, counts, outside)


def _finish(call: tuple[Event, dict, str], block: dict, result: dict, project: Project, ours: bool) -> tuple[list[Event], int]:
    """Turn a call and its result into events. Refused and failed calls changed nothing and are dropped, except shell commands, which may fail halfway."""
    e, given, cwd = call
    tool, failed = e.data["tool"], bool(block.get("is_error"))
    raw = str(given.get("file_path") or given.get("notebook_path") or "")
    path = project.relative(raw, cwd) if raw else None
    e.data["failed"] = failed
    out: list[Event] = []

    def add(kind: str, where: str, **data) -> None:
        out.append(Event(e.at, kind, e.session, where, data | {"model": e.data["model"], "version": e.data["version"]}))

    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        if failed:
            return ([e] if ours else []), 0
        if path is None or path == ".":
            return ([e] if ours else []), 1 if ours else 0
        original = result.get("originalFile")
        original = original if isinstance(original, str) else None
        if tool == "Write":
            said = _result_text(block)
            created = True if result.get("type") == "create" or "created successfully" in said else False if result.get("type") == "update" or "updated" in said else None
            final = result.get("content") if result.get("userModified") else None
            add("write", path, text=str(given.get("content") or ""), created=created, original=original, final=final if isinstance(final, str) else None)
        elif tool == "NotebookEdit":
            add("edit", path, notebook=True)
        else:
            steps = given.get("edits") if tool == "MultiEdit" else [given]
            steps = [(str(s.get("old_string") or ""), str(s.get("new_string") or ""), bool(s.get("replace_all"))) for s in steps or [] if isinstance(s, dict)]
            final = result.get("newString") if result.get("userModified") and tool == "Edit" else None
            add("edit", path, steps=steps, original=original, final=final if isinstance(final, str) else None)
        e.path = path
        return [e, *out], 0
    if tool == "Read" and path and not failed:
        f = result.get("file") if isinstance(result.get("file"), dict) else {}
        text = f.get("content")
        if isinstance(text, str) and f.get("startLine") == 1 and f.get("numLines") == f.get("totalLines") and not f.get("truncatedByTokenCap"):
            add("read", path, text=text)
        elif not f and not (given.get("offset") or given.get("limit") or given.get("pages")) and (text := _numbered(_result_text(block))) is not None:
            add("read", path, text=text)
    if tool in ("Bash", "PowerShell"):
        command = str(given.get("command") or "")
        diff = result.get("bashEditDiff") if isinstance(result.get("bashEditDiff"), dict) else None
        changes = _shell_diff(diff, project, cwd) if diff else None
        touches = bool(changes and (changes["exact"] or changes["partial"]))
        if not ours and not touches and not any(name in command for name in project.names):
            return [], 0
        rest = command
        if diff is None and not failed:
            found, rest = heredocs(command)
            for entered, name, text in found:
                here = cwd
                for folder in entered:
                    here = os.path.join(here, os.path.expanduser(folder))
                where = project.relative(os.path.expanduser(name), here)
                if where and where != ".":
                    add("write", where, text=text, created=None, original=None, final=None, shell=True)
        background = bool(given.get("run_in_background") or result.get("backgroundTaskId")) or left_running(rest)
        add("shell", "", command=rest, whole=command, diff=changes, near=not ours and not touches, lasting=background)
    return ([e, *out] if ours else out), 0


def _shell_diff(diff: dict, project: Project, cwd: str) -> dict:
    """What Claude Code recorded about files changed by a command: exact changes, and files for which the change is not complete."""
    exact, partial = {}, set()
    names, sizes = diff.get("changedFiles") or [], diff.get("changedLines") or []
    size = {str(n): s for n, s in zip(names, sizes, strict=False)}
    for f in diff.get("files") or []:
        raw = str(f.get("filePath") or "")
        path = project.relative(raw, cwd)
        if not path:
            continue
        hunks = [h for h in f.get("hunks") or [] if isinstance(h, dict)]
        added = sum(str(x).startswith("+") for h in hunks for x in h.get("lines") or [])
        s = size.get(raw)
        if f.get("deleted"):
            continue
        if diff.get("shared") or not hunks or (raw in size and (not isinstance(s, dict) or s.get("added") != added)):
            partial.add(path)
        else:
            exact[path] = {"hunks": hunks, "created": bool(f.get("created"))}
    for n in names:
        p = project.relative(str(n), cwd)
        if p and p not in exact:
            partial.add(p)
    return {"exact": exact, "partial": partial, "complete": not diff.get("moreFiles") and not diff.get("shared")}
