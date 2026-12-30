"""Command line."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import __version__
from .report import build, table
from .statement import FORMS, draft, policies, statements
from .transcripts import default_store


def _since(text: str) -> datetime:
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date. Write it like 2026-11-01.") from None
    return t.astimezone()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="balkhim", description="Draft a statement of AI use for one project folder from its Claude Code session records.")
    p.add_argument("folder", nargs="?", default=".", help="project folder (default: this one)")
    p.add_argument("--since", type=_since, metavar="DATE", help="only use from this date on, for example 2026-11-01")
    p.add_argument("--exclude", action="append", default=[], metavar="PATTERN", help='leave out files, for example "*.lock" or "vendor". May be repeated')
    p.add_argument("--everywhere", action="store_true", help="also search sessions started in other folders for edits to files in this one (slower)")
    p.add_argument("--form", choices=FORMS, action="append", help="only this form of the statement. May be repeated")
    p.add_argument("--lang", choices=("en", "ko"), help="only this language")
    p.add_argument("--statement-only", action="store_true", help="leave out the table")
    p.add_argument("--json", action="store_true", help="print everything as JSON")
    p.add_argument("--prompts", action="store_true", help="also print the messages you typed. Off by default")
    p.add_argument("--out", type=Path, metavar="FILE", help="write to a new file instead of the screen")
    p.add_argument("--transcripts", type=Path, metavar="FOLDER", help="where the session records are (default: Claude Code's own folder)")
    p.add_argument("--policies", action="store_true", help="list the policies the templates were written to, with links and dates")
    p.add_argument("--version", action="version", version=f"balkhim {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    a = parser().parse_args(argv)
    if a.policies:
        print(policies())
        return 0
    folder, store = Path(a.folder), a.transcripts or default_store()
    if not folder.is_dir():
        return _stop(f"There is no folder {a.folder}.")
    if not store.is_dir():
        return _stop(f"There are no session records at {store}. Give their folder with --transcripts.")
    if a.out and a.out.exists():
        return _stop(f"{a.out} exists already and was not changed. Choose another name.")
    d = build(folder, store, a.since, a.exclude, a.everywhere, a.prompts)
    forms, langs = tuple(dict.fromkeys(a.form or FORMS)), (a.lang,) if a.lang else ("en", "ko")
    if a.json:
        d["statements"] = {f: {x: draft(d, f, x) for x in langs} for f in forms}
        text = json.dumps(d, ensure_ascii=False, indent=2)
    else:
        text = statements(d, forms, langs) if a.statement_only else table(d) + "\n\n\n" + statements(d, forms, langs)
    if a.out:
        try:
            with a.out.open("x", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
        except OSError as e:
            return _stop(f"Could not write {a.out}: {e.strerror}")
        print(f"Written to {a.out}")
    else:
        print(text)
    return 0


def _stop(message: str) -> int:
    print(message, file=sys.stderr)
    return 1
