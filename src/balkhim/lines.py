"""Where each line of a file came from. No input or output here, only the line arithmetic."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

AGENT = "agent"  # as the agent wrote it, inside the period
EARLIER = "agent_earlier"  # as the agent wrote it, before --since
AGENT_CHANGED = "agent_then_changed"  # written by the agent, changed later outside the record
EDITED = "own_then_agent"  # not from the agent, then edited by the agent
OWN = "own"  # nothing in the record says the agent wrote it
UNCLEAR = "unclear"  # the record cannot tell
ORIGINS = (AGENT, EARLIER, AGENT_CHANGED, EDITED, OWN, UNCLEAR)

SIMILAR = 0.5  # share of matching words above which a replaced line counts as a changed line, not a new one
MOVED = 10  # a line this long that disappears and reappears unchanged was moved
WINDOW = 15


@dataclass
class Line:
    text: str
    origin: str


@dataclass
class Fragment:
    """An edit whose surrounding file was not known when it was made."""

    block: list[Line]


@dataclass
class State:
    lines: list[Line] | None = None  # None: the content is not known yet
    pending: list[Fragment] = field(default_factory=list)

    @property
    def text(self) -> str | None:
        return None if self.lines is None else "".join(x.text + "\n" for x in self.lines)


def split(text: str) -> list[str]:
    rows = text.replace("\r\n", "\n").replace("\r", "\n").removeprefix("\ufeff").split("\n")
    if rows and rows[-1] == "":
        rows.pop()
    return rows


def words(s: str) -> list[str]:
    return re.findall(r"\w+|[^\w\s]", s)


def alike(a: str, b: str) -> float:
    x, y = words(a), words(b)
    if not x or not y:
        return 0.0
    m = SequenceMatcher(None, x, y, autojunk=False)
    return m.ratio() if m.real_quick_ratio() >= SIMILAR and m.quick_ratio() >= SIMILAR else 0.0


def blocks(a: list[str], b: list[str]) -> list[tuple[int, int, int, int]]:
    """Changed regions (i1, i2, j1, j2). Common ends are cut first, which keeps ordinary edits fast."""
    lo = 0
    while lo < min(len(a), len(b)) and a[lo] == b[lo]:
        lo += 1
    hi = 0
    while hi < min(len(a), len(b)) - lo and a[-1 - hi] == b[-1 - hi]:
        hi += 1
    x, y = a[lo : len(a) - hi], b[lo : len(b) - hi]
    if not x and not y:
        return []
    m = SequenceMatcher(None, x, y, autojunk=len(x) * len(y) > 20_000_000)
    return [(i1 + lo, i2 + lo, j1 + lo, j2 + lo) for tag, i1, i2, j1, j2 in m.get_opcodes() if tag != "equal"]


def merge(old: list[Line], new: list[str], rule) -> list[Line]:
    """The new text, each line with an origin. rule(origin of the line it replaces, or None) names the origin of a line that is not in the old text."""
    out: list[Line | None] = [None] * len(new)
    changed = blocks([x.text for x in old], new)
    at = 0
    for i1, _i2, j1, j2 in changed + [(len(old), len(old), len(new), len(new))]:
        for k in range(j1 - at):
            out[at + k] = old[i1 - (j1 - at) + k]
        at = j2
    gone = [i for i1, i2, _, _ in changed for i in range(i1, i2)]
    by_text: dict[str, list[int]] = defaultdict(list)
    for i in gone:
        if len(old[i].text.strip()) >= MOVED:
            by_text[old[i].text].append(i)
    used: set[int] = set()
    for _, _, j1, j2 in changed:
        for j in range(j1, j2):
            if by_text.get(new[j]):
                i = by_text[new[j]].pop(0)
                used.add(i)
                out[j] = Line(new[j], old[i].origin)
    for i1, i2, j1, j2 in changed:
        for j in range(j1, j2):
            if out[j] is not None:
                continue
            best, score = None, SIMILAR
            if new[j].strip():
                middle = i1 + (j - j1) * (i2 - i1) // max(1, j2 - j1)
                near = range(max(i1, middle - WINDOW), min(i2, middle + WINDOW + 1))
                for i in near:
                    if i not in used and (s := alike(old[i].text, new[j])) >= score and (best is None or s > score):
                        best, score = i, s
            if best is not None:
                used.add(best)
            out[j] = Line(new[j], rule(None if best is None else old[best].origin))
    return [x if x is not None else Line(new[j], UNCLEAR) for j, x in enumerate(out)]


def by_agent(stamp: str):
    """How a line is labelled when the agent writes it. stamp is AGENT or EARLIER."""

    def rule(before: str | None) -> str:
        if before in (OWN, EDITED):
            return EDITED
        return before if before in (AGENT_CHANGED, UNCLEAR) else stamp

    return rule


def outside(clear: bool):
    """How a line is labelled when it appeared between two recorded states."""

    def rule(before: str | None) -> str:
        if not clear or before == UNCLEAR:
            return UNCLEAR
        if before in (AGENT, EARLIER, AGENT_CHANGED):
            return AGENT_CHANGED
        return before or OWN

    return rule


def see(state: State, text: str, clear: bool, base: str = OWN) -> None:
    """The file is known to read like this now. clear: no command of the agent can have changed it since the last known state."""
    rows = split(text)
    if state.lines is None:
        fresh = [Line(r, base if clear else UNCLEAR) for r in rows]
    else:
        fresh = merge(state.lines, rows, outside(clear))
    for f in state.pending:
        _place(fresh, f)
    state.lines, state.pending = fresh, []


def _place(lines: list[Line], f: Fragment) -> None:
    texts = [x.text for x in lines]
    want = [x.text for x in f.block]
    n = len(want)
    spots = [i for i in range(len(texts) - n + 1) if texts[i : i + n] == want] if n else []
    if len(spots) == 1:
        for k, x in enumerate(f.block):
            if x.origin != OWN:
                lines[spots[0] + k].origin = x.origin
        return
    for x in f.block:
        if x.origin != OWN and x.text.strip() and texts.count(x.text) == 1:
            lines[texts.index(x.text)].origin = x.origin


def write(state: State, text: str, stamp: str, known: bool = True) -> None:
    """The agent wrote the whole file. known: False when an unseen older version was replaced, so kept lines cannot be told apart."""
    rows = split(text)
    if state.lines is None:
        state.lines = [Line(r, stamp if known else UNCLEAR) for r in rows]
    else:
        state.lines = merge(state.lines, rows, by_agent(stamp))
    state.pending = []


def edit(state: State, old: str, new: str, every: bool, stamp: str) -> bool:
    """The agent replaced old with new. Returns False when the place is not known; the edit is then matched against the next known state."""
    old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
    text = state.text
    if text is not None and old and old in text and (every or text.count(old) == 1):
        write(state, text.replace(old, new) if every else text.replace(old, new, 1), stamp)
        return True
    state.pending.append(Fragment(merge([Line(r, OWN) for r in split(old)], split(new), by_agent(stamp))))
    return False


def count(lines: list[Line]) -> dict[str, int]:
    """Lines per origin. Blank lines say nothing about who wrote them and are left out."""
    out = dict.fromkeys(ORIGINS, 0)
    for x in lines:
        if x.text.strip():
            out[x.origin] += 1
    return out
