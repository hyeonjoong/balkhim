"""Collect the facts once. The table, the JSON and the statements all read the same dictionary."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

from . import __version__
from .history import Git
from .kinds import KINDS, WEAK, find, tool_name
from .lines import AGENT, AGENT_CHANGED, EARLIER, EDITED, ORIGINS, OWN, UNCLEAR
from .origin import Replay
from .shell import may_write
from .transcripts import Project, read


def model_name(model: str) -> str:
    base = re.sub(r"-\d{8}$|\[.*\]$|-latest$", "", model)
    if m := re.fullmatch(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?", base):
        return f"Claude {m[1].capitalize()} {m[2]}" + (f".{m[3]}" if m[3] else "")
    if m := re.fullmatch(r"claude-(\d+)(?:-(\d{1,2}))?-([a-z]+)", base):
        return f"Claude {m[1]}" + (f".{m[2]}" if m[2] else "") + f" {m[3].capitalize()}"
    return model


def day(t: datetime) -> str:
    return t.astimezone().date().isoformat()


def percent(n: int, total: int) -> str:
    """Whole percent, but never 0% for something and never 100% for not quite everything."""
    if not total:
        return "0%"
    p = round(100 * n / total)
    if n and p == 0:
        return "under 1%"
    if n < total and p == 100:
        return "over 99%"
    return f"{p}%"


def excluder(patterns: list[str]) -> Callable[[str], bool]:
    def wanted(path: str) -> bool:
        parts = path.split("/")
        return not any(fnmatch(path, p) or fnmatch(parts[-1], p) or any(fnmatch("/".join(parts[:i]), p.rstrip("/")) for i in range(1, len(parts))) for p in patterns)

    return wanted


def build(folder: Path, store: Path, since: datetime | None = None, exclude: list[str] | None = None, everywhere: bool = False, prompts: bool = False) -> dict:
    project, git, wanted = Project(folder), Git(folder), excluder(exclude or [])
    record = read(store, project, everywhere)
    files = sorted(Replay(project.folder, git, since, wanted).run(record.events), key=lambda f: f.path)
    events = [e for e in record.events if since is None or e.at >= since]
    near = [e for e in events if e.kind == "shell" and e.data["near"]]  # run by sessions elsewhere, naming this folder
    events = [e for e in events if not e.data.get("near")]
    active = [e for e in events if e.kind in ("model", "write", "edit", "shell")]
    models: dict[str, dict] = {}
    replies: dict[str, set] = {}
    for e in active:
        m = e.data.get("model")
        if not m:
            continue
        row = models.setdefault(m, {"id": m, "name": model_name(m), "replies": 0, "first": day(e.at), "last": day(e.at)})
        row["last"] = day(e.at)
        if e.kind == "model":
            replies.setdefault(m, set()).add(e.data["reply"])
    for m, ids in replies.items():
        models[m]["replies"] = len(ids)
    versions = sorted({str(e.data["version"]) for e in active if e.data.get("version")}, key=lambda v: [int(x) for x in re.findall(r"\d+", v)])
    tools = Counter(tool_name(e.data) for e in events if e.kind == "tool")
    kinds = find(events, files)
    totals = {o: sum(f.lines.get(o, 0) for f in files if f.status == "present") for o in ORIGINS}
    first = record.events[0].at if record.events else None
    without = {p for p in git.tracked if wanted(p)} - {f.path for f in files}
    ai_commits = without & {p for c in git.commits if c.names_ai for p in c.files}
    writers = sum(may_write(e.data["command"], "", True) for e in events if e.kind == "shell" and (e.data["lasting"] or not (e.data["diff"] and e.data["diff"]["complete"])))
    earlier_ai = [c for c in git.commits if c.names_ai and first and c.at < first and any(wanted(p) for p in c.files)]
    out = {
        "balkhim": __version__,
        "folder": project.folder.name,
        "since": since.isoformat() if since else None,
        "excluded": list(exclude or []),
        "oldest_record": day(first) if first else None,
        "commands_that_may_have_written_files": writers,
        "searched_other_folders": everywhere,
        "first": day(active[0].at) if active else None,
        "last": day(active[-1].at) if active else None,
        "sessions": len({e.session for e in active}),
        "days": len({day(e.at) for e in active}),
        "models": sorted(models.values(), key=lambda m: (-m["replies"], m["id"])),
        "claude_code_versions": versions,
        "kinds": [
            {
                "name": k,
                "rule": KINDS[k],
                "count": v.count,
                "evidence": [{"what": w, "count": n} for w, n in v.evidence.most_common()],
                "models": [m for m in models if m in {e.data.get("model") for e in v.events}],
                "first": day(min(e.at for e in v.events)) if v.events else None,
                "last": day(max(e.at for e in v.events)) if v.events else None,
                "sessions": sorted({e.session for e in v.events}),
                "needs_confirmation": f"{WEAK[k]} (messages: {v.weak})" if v.weak and not v.count else None,
            }
            for k, v in kinds.items()
        ],
        "files": [
            {"path": f.path, "status": f.status, "created_by_agent": f.made_by_agent, "writes": f.writes, "edits": f.edits, "lines": f.lines if f.status == "present" else None, "notes": f.notes}
            for f in files
        ],
        "totals": {"files_with_line_origin": sum(f.status == "present" for f in files), "lines": sum(totals.values()), **totals},
        "tools": dict(tools.most_common()),
        "git": {"commits": len(git.commits), "tracked_files_without_recorded_edit": len(without), "of_these_in_commits_naming_an_ai": len(ai_commits)} if git.there else None,
        "unknown": [],
    }
    unknown = out["unknown"]
    if first:
        unknown.append(f"The oldest record found is from {day(first)}. Claude Code deletes session files after a time (30 days unless set otherwise), so earlier use may be missing.")
    if earlier_ai:
        unknown.append(f"Commits before the oldest record that name an AI tool: {len(earlier_ai)}. That use is not described here.")
    if ai_commits:
        unknown.append(f"Other files in git that commits naming an AI tool have touched, with no recorded edit: {len(ai_commits)}.")
    if writers:
        unknown.append(f"Shell commands that may have written files without the record showing it: {writers}. A file that only such a command wrote is not in the table.")
    if near:
        unknown.append(f"Shell commands of sessions in other folders that name this folder, not counted as use: {len(near)}.")
    if exclude:
        unknown.append(f"Left out because of --exclude: {', '.join(exclude)}.")
    if record.outside_edits:
        unknown.append(f"Edits in these sessions to files outside this folder, not in the table: {record.outside_edits}.")
    if not everywhere:
        unknown.append("Sessions started in other folders were not searched. Use --everywhere to include their edits to files in this folder.")
    unknown.append("Other AI tools, such as a chat in a browser, and sessions on another computer or in the cloud leave no trace here.")
    for what in ("unreadable files", "unreadable lines", "records without a time", "calls without a recorded result"):
        if record.counts[what]:
            unknown.append(f"{what.capitalize()} among the session files: {record.counts[what]}.")
    if prompts:
        out["prompts"] = [{"at": e.at.isoformat(), "text": e.data["text"]} for e in events if e.kind == "prompt"]
    return out


COLUMNS = ((AGENT, "AI"), (EARLIER, "AI before"), (AGENT_CHANGED, "AI, changed"), (EDITED, "own, AI edit"), (OWN, "own"), (UNCLEAR, "unclear"))
MEANING = (
    ("AI", "as the AI wrote it"),
    ("AI before", "as the AI wrote it before the --since date"),
    ("AI, changed", "written by the AI, changed later outside the recorded edits"),
    ("own, AI edit", "not from the AI at first, then edited by the AI"),
    ("own", "nothing in the record says the AI wrote it"),
    ("unclear", "the record cannot tell, for example because a script ran"),
)


def _width(s: str) -> int:
    return sum(2 if ord(c) > 0x1100 else 1 for c in s)


def table(d: dict) -> str:
    out = [f"AI use in {d['folder']}, from Claude Code session records"]
    if not d["models"]:
        return "\n".join(out + ["", "No AI use found in the records for this folder" + (" and period." if d["since"] else "."), ""] + [f"- {u}" for u in d["unknown"]])
    out += ["", f"Period      {d['first']} to {d['last']}, {d['sessions']} session{'s' if d['sessions'] != 1 else ''} on {d['days']} day{'s' if d['days'] != 1 else ''}", "Models"]
    out += [f"  {m['name']} ({m['id']}): {str(m['replies']) + ' replies' if m['replies'] else 'edits only'}, {m['first']} to {m['last']}" for m in d["models"]]
    v = d["claude_code_versions"]
    if v:
        out.append(f"Claude Code {v[0]}" + (f" to {v[-1]}" if len(v) > 1 else ""))
    out += ["", "Kinds of work, with the rule that found them"]
    for k in d["kinds"]:
        out.append(f"  {k['name']}: {k['rule']}" if k["count"] else f"  {k['name']}: not established. {k['needs_confirmation']}")
        out += [f"    {e['count']} x {e['what']}" for e in k["evidence"][:5]]
        if len(k["evidence"]) > 5:
            out.append(f"    and {len(k['evidence']) - 5} more")
    if not d["kinds"]:
        out.append("  none of the rules matched")
    out += ["", "Files the AI created (+) or changed, and where their present lines come from (blank lines not counted)"]
    columns = [c for c in COLUMNS if c[0] != EARLIER or d["since"]]
    shown = [f for f in d["files"] if f["status"] == "present"]
    if shown:
        wide = max([_width(f["path"]) for f in shown] + [5]) + 2
        out.append("    " + " " * wide + "".join(f"{h:>14}" for _, h in columns) + f"{'lines':>8}")
        rows = [("+ " if f["created_by_agent"] else "  ", f["path"], f["lines"]) for f in shown] + [("  ", "total", d["totals"])]
        for mark, path, n in rows:
            total = sum(n[o] for o in ORIGINS)
            cells = "".join(f"{(str(n[o]) + ' (' + percent(n[o], total).replace('under ', '<').replace('over ', '>') + ')') if n[o] else '-':>14}" for o, _ in columns)
            out.append(f"  {mark}{path}{' ' * (wide - _width(path))}{cells}{total:>8}")
        out += [""] + [f"  {h}: {m}" for (_, h), m in zip(COLUMNS, (m for _, m in MEANING), strict=True) if (_, h) in columns]
    for status, label in (("not text", "Line origin not worked out"), ("gone", "No longer there")):
        if paths := [f["path"] for f in d["files"] if f["status"] == status]:
            out.append(f"  {label}: {', '.join(paths)}")
    if not d["files"]:
        out.append("  none")
    if d["git"]:
        out.append(f"  {d['git']['tracked_files_without_recorded_edit']} other files in git have no recorded AI edit")
    if notes := [f"  {f['path']}: {n}" for f in d["files"] for n in f["notes"] if f["status"] == "present"]:
        out += ["", "Notes on files", *notes]
    out += ["", "Tools and connectors (calls)", "  " + (", ".join(f"{k} {n}" for k, n in d["tools"].items()) or "none")]
    out += ["", "What this cannot know"] + [f"- {u}" for u in d["unknown"]]
    if "prompts" in d:
        out += ["", "Typed messages (you asked for these with --prompts)"] + [f"  {p['at'][:16]}  {p['text']}" for p in d["prompts"]]
    return "\n".join(out)
