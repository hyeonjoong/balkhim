"""For which kinds of work the agent was used. Every rule is a sentence the author can read and disagree with."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from .origin import FileOrigin
from .shell import programs
from .transcripts import Event

DOCUMENT = set(".md .markdown .txt .tex .rst .org .adoc .typ .html .htm .rtf .qmd .bib".split())
CODE = set(
    ".py .js .ts .tsx .jsx .mjs .cjs .r .jl .m .c .h .cc .cpp .hpp .cs .java .kt .go .rs .rb .php .swift .scala .sh .bash .zsh .ps1 .sql .lua .pl .do .sas .css .scss .vue .svelte .ipynb .rmd".split()
)
FIGURE = set(".svg .png .jpg .jpeg .gif .webp .eps .tiff .mmd .dot .drawio".split())
SCHOLARLY = re.compile(
    r"(^|\.)(arxiv\.org|biorxiv\.org|medrxiv\.org|pubmed\.ncbi\.nlm\.nih\.gov|pmc\.ncbi\.nlm\.nih\.gov|eutils\.ncbi\.nlm\.nih\.gov|doi\.org|semanticscholar\.org|openalex\.org|core\.ac\.uk|scholar\.google\.\w+|crossref\.org|europepmc\.org)$"
)
SCHOLARLY_TOOL = re.compile(r"pubmed|openalex|arxiv|biorxiv|medrxiv|consensus|semantic.?scholar|elicit|crossref|europepmc|scholar|search_(articles|papers|works|preprints|trials)", re.I)
STATISTICS = re.compile(r"\b(import|from) (pandas|numpy|scipy|statsmodels|sklearn|polars|pingouin)\b|\blibrary\((tidyverse|dplyr|lme4|survival|ggplot2)\)|\bread_(csv|excel|parquet|spss)\b")
RUNS_STATISTICS = {"Rscript", "julia", "stata", "sas", "jupyter", "quarto"}
DATA_FILE = re.compile(r"\.(csv|tsv|xlsx|parquet|sav|dta|rds|feather)\b", re.I)
PLOT = re.compile(r"\bsavefig\(|\bggsave\(|\bimport matplotlib|\bfrom matplotlib|\bimport (seaborn|plotly)|\bggplot\(")
LANGUAGE = r"(ko|kr|en|ja|jp|zh|zh-cn|de|fr|es|korean|english)"
TRANSLATE = re.compile(r"\btranslat(e|ion|ing)\b|\ubc88\uc5ed", re.I)

KINDS = {
    "writing": "a document file that the agent created",
    "editing": "a document file that existed before and that the agent changed",
    "code": "a code file that the agent created or changed",
    "analysis": "a command or file that uses a statistics package or runs one of Rscript, julia, stata, sas, jupyter, quarto, or a Python command that names a data file",
    "literature search": "a search tool for papers, or a page opened on a site of papers (arXiv, PubMed, DOI and similar)",
    "web search": "a web search, or a page opened on another site",
    "figures": "an image file the agent wrote, or code that draws and saves a plot",
    "translation": "two language versions of one document that the agent both wrote (name.md and name.ko.md)",
}
WEAK = {"translation": "a typed message contains the word translate or its Korean equivalent"}


@dataclass
class Kind:
    name: str
    count: int = 0
    weak: int = 0  # signs that need the author's confirmation
    evidence: Counter = field(default_factory=Counter)
    events: list[Event] = field(default_factory=list)  # tells which models did this kind of work, and when

    def add(self, what: str, events: list[Event], n: int | None = None) -> None:
        n = len(events) if n is None else n
        self.count += n
        self.evidence[what] += n
        self.events += events


def _suffix(path: str) -> str:
    return PurePosixPath(path.lower()).suffix


def _plain_name(path: str) -> str | None:
    p = PurePosixPath(path)
    m = re.fullmatch(rf"(.+?)[._-]{LANGUAGE}", p.stem, re.I)
    return str(p.with_name(m[1] + p.suffix)).lower() if m else None


def changed_by(e: Event) -> list[str]:
    """Files that the record says a command changed, also when the exact change is missing."""
    d = e.data.get("diff") or {}
    return [*d.get("exact", {}), *sorted(d.get("partial", ()))]


def find(events: list[Event], files: list[FileOrigin]) -> dict[str, Kind]:
    """events: only those inside the period. files: those with a recorded change inside the period."""
    out = {k: Kind(k) for k in KINDS}
    touched: dict[str, list[Event]] = {f.path: [] for f in files}
    for e in events:
        for path in changed_by(e) if e.kind == "shell" else [e.path] if e.kind in ("write", "edit") else []:
            if path in touched:
                touched[path].append(e)
    for f in files:
        s, mine = _suffix(f.path), touched[f.path]
        if s in DOCUMENT:
            out["writing" if f.created_in_period else "editing"].add(f.path, mine)
        if s in CODE:
            out["code"].add(f.path, mine)
        if s in FIGURE:
            out["figures"].add(f.path, mine)
    versions: dict[str, set[str]] = {}
    for f in files:
        if _suffix(f.path) in DOCUMENT:
            versions.setdefault(_plain_name(f.path) or f.path.lower(), set()).add(f.path)
    for group in versions.values():
        if len(group) > 1:
            out["translation"].add(" + ".join(sorted(group)), [e for p in group for e in touched[p]], 1)
    for e in events:
        d = e.data
        if e.kind in ("write", "edit") and e.path in touched:
            text = d.get("text") or "\n".join(s[1] for s in d.get("steps") or [])
            if _suffix(e.path) in CODE and STATISTICS.search(text):
                out["analysis"].add(e.path, [e])
            if _suffix(e.path) in CODE and PLOT.search(text):
                out["figures"].add(e.path, [e])
        elif e.kind == "shell":
            c = d["whole"]
            ran = programs(c)
            python = any(re.fullmatch(r"python[\d.]*|py", x) for x in ran)
            if statistics := sorted(ran & RUNS_STATISTICS):
                out["analysis"].add(f"command: {statistics[0]}", [e])
            elif python and (STATISTICS.search(c) or DATA_FILE.search(c)):
                out["analysis"].add("command: python with a statistics package or a data file", [e])
            if (python or statistics) and PLOT.search(c):
                out["figures"].add("command: draws a plot", [e])
        elif e.kind == "tool" and not d.get("failed"):
            name = d["tool"]
            if name.startswith("mcp__") and SCHOLARLY_TOOL.search(f"{d.get('server') or ''} {name}"):
                out["literature search"].add(tool_name(d), [e])
            elif name == "WebFetch":
                try:
                    host = (urlsplit(str(d["input"].get("url") or "")).hostname or "").lower()
                except ValueError:
                    host = ""
                out["literature search" if SCHOLARLY.search(host) else "web search"].add(f"page on {host or 'an unknown site'}", [e])
            elif name == "WebSearch":
                out["web search"].add("WebSearch", [e])
        elif e.kind == "prompt" and TRANSLATE.search(d["text"]):
            out["translation"].weak += 1
    return {k: v for k, v in out.items() if v.count or v.weak}


def tool_name(d: dict) -> str:
    """The connector instead of its internal tool name, when the record has it."""
    name = d["tool"]
    if not name.startswith("mcp__"):
        return name
    server = d.get("server") or name.split("__")[1]
    server = str(server)
    if re.match(r"[0-9a-f]{8}-[0-9a-f]{4}-", server):
        server = f"unnamed connector {server[:8]}"
    return f"connector: {server}"
