"""Could a shell command have changed a file? When in doubt the answer is yes."""

from __future__ import annotations

import re

READ_ONLY = set(
    "cat head tail less more grep egrep fgrep rg ag ls ll tree wc diff cmp file stat du df pwd echo printf date which whoami type sleep true false test [ uniq cut tr nl column read "
    "jq find open pytest mypy pyright pip pip3 cd export set unset mkdir touch chmod ps kill pkill top lsof ping uname basename dirname realpath readlink "
    "md5 shasum sha256sum pdfinfo for fi done esac wait exit : gh".split()
)
PREFIX = set("sudo time nohup command env ( { do then else if elif while until !".split())
GIT_WRITES = set("checkout switch restore stash merge pull rebase reset apply am mv rm clean cherry-pick revert worktree submodule bisect subtree read-tree checkout-index".split())
GH_WRITES = set("checkout clone download sync".split())
_PATH = r"""(?:"[^"\n$`]+"|'[^'\n]+'|[^\s;&|<>$`"']+)"""
_MARK = r"""-?[ \t]*(?P<q{0}>['"]?)(?P<t{0}>\w+)(?P=q{0})"""
HEREDOC = re.compile(
    rf"(?P<lead>(?:^|&&|;)[ \t]*)cat[ \t]*(?:>[ \t]*(?P<p1>{_PATH})[ \t]*<<{_MARK.format(1)}"
    rf"|<<{_MARK.format(2)}[ \t]*>[ \t]*(?P<p2>{_PATH}))(?P<after>[^\n]*)\n(?P<body>.*?)^(?:(?P=t1)|(?P=t2))[ \t]*$",
    re.M | re.S,
)
CD = re.compile(rf"(?:^|&&|;)[ \t]*cd[ \t]+(?P<to>{_PATH})", re.M)


def heredocs(command: str) -> tuple[list[tuple[list[str], str, str]], str]:
    """Files written word for word with cat > file <<'EOF', as (folders entered before, path, text), and the command without them."""
    found, rest, at = [], "", 0
    for m in HEREDOC.finditer(command):
        rest += command[at : m.start()]
        at = m.end()
        body, quoted = m["body"], m["q1"] or m["q2"]
        tabs = m[0].split("\n", 1)[0].find("<<-") >= 0
        if tabs or (not quoted and re.search(r"[$`\\]", body)):
            # The shell changes this text, so it is not certain. Keep the command as one that may have written the file.
            rest += m[0]
            continue
        found.append(([c["to"].strip("\"'") for c in CD.finditer(rest)], (m["p1"] or m["p2"]).strip("\"'"), body))
        rest += m["lead"] + "true" + m["after"]
    return found, rest + command[at:]


def _bare(command: str) -> str:
    """Quoted text is blanked unless it can run something itself."""
    command = re.sub(r"cat[ \t]*<<-?[ \t]*(['\"]?)(\w+)\1[ \t]*\n.*?^[ \t]*\2[ \t]*$", "true", command, flags=re.M | re.S)
    return re.sub(r"'[^']*'|\"[^\"$`]*\"", "Q", command)


def left_running(command: str) -> bool:
    """Whether the command starts something that goes on after the shell returns."""
    bare = _bare(command)
    return bool(re.search(r"(?<![<>&|])&(?![>&])|\b(nohup|setsid|disown)\b", bare)) and not re.search(r"(^|[\s;&])wait\b", bare)


def segments(command: str) -> list[str]:
    """The single commands in a line."""
    command = _bare(command)
    return [s.strip() for s in re.split(r"\|\||&&|\$\(|[|;\n`]|(?<![>&\d])&(?!>)", command) if s.strip()]


def _name(word: str) -> str:
    return re.split(r"[\\/]", word.strip("\"'()"))[-1]


def _words(segment: str) -> list[str]:
    w = segment.split()
    while w and (re.fullmatch(r"\w+=\S*", w[0]) or w[0] in PREFIX):
        w.pop(0)
    return w


def programs(command: str) -> set[str]:
    """Names of what the command runs, with their unquoted arguments (uv run python). Commands that only read or manage files, such as grep, are left out."""
    rows = [_words(s) for s in segments(command)]
    return {_name(x) for w in rows if w and _name(w[0]) not in READ_ONLY | {"git", "brew", "rm", "cp", "mv", "ln"} for x in w}


def may_write(command: str, name: str, strict: bool = True) -> bool:
    """name is the file name without folders. strict: also count programs that do not name the file but might have written it."""
    named = name in command
    if not strict and not named:
        return False
    for target in re.findall(r"(?<!2)>{1,2}\|?\s*(\"[^\"]+\"|'[^']+'|[^\s;&|<>]+)", command):
        target = target.strip("\"'")
        if name in target or "$" in target:
            return True
    for s in segments(command):
        w = _words(s)
        if not w:
            continue
        if w[0] == "." and len(w) > 1:  # runs a script in this shell
            return True
        head = _name(w[0])
        rest = " ".join(w[1:])
        if not re.search(r"\w|[:\[]", head):
            continue
        if head == "git":
            sub = next((x for x in w[1:] if x in GIT_WRITES), None)
            if sub:
                return True
        elif head == "gh" and GH_WRITES & set(w[1:]):
            return True
        elif head == "sed" and not re.search(r"(^|\s)(-\w*i|--in-place)", rest):
            continue
        elif head in ("curl", "sort") and not re.search(r"(^|\s)(-\w*[oO]\b|--output|--remote-name)", rest):
            continue
        elif head == "find" and re.search(r"-(exec|delete|ok)", rest):
            return True
        elif head == "ruff" and "--fix" not in rest and not (rest.startswith("format") and "--check" not in rest):
            continue
        elif re.fullmatch(r"python[\d.]*|py", head) and re.match(r"(-\w+ )*-m (pytest|pip|venv|mypy|json\.tool)\b", rest):
            continue
        elif head not in READ_ONLY:
            return True
    return False
