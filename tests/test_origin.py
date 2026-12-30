"""Line origin on invented histories whose answer was worked out by hand."""

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from helpers import START, Session, put

from balkhim.lines import count, split
from balkhim.report import build
from balkhim.shell import heredocs, may_write
from balkhim.statement import draft

A, E, AC, ED, OWN, U = "agent", "agent_earlier", "agent_then_changed", "own_then_agent", "own", "unclear"

DRAFT = """# Sleep and noise

We measured sleep in forty adults during two weeks.
Noise was recorded with a small microphone near the bed.
Louder nights had more awakenings.
"""


def lines(project, store, path, **more):
    d = build(project, store, **more)
    f = next(f for f in d["files"] if f["path"] == path)
    return {k: v for k, v in f["lines"].items() if v}


def test_untouched_file_is_all_agent_and_blank_lines_do_not_count(place):
    s = Session(place[1], place[0])
    s.write("a.md", DRAFT)
    assert lines(*place, "a.md") == {A: 4}


def test_person_changes_adds_and_deletes(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", DRAFT)
    # one line reworded, one new line, one line deleted
    put(project / "a.md", DRAFT.replace("forty adults", "forty-two adults").replace("Louder nights had more awakenings.\n", "") + "Funding came from a private donor called Example.\n")
    assert lines(project, store, "a.md") == {A: 2, AC: 1, OWN: 1}


def test_agent_edits_a_persons_document(place):
    project, store = place
    put(project / "a.md", DRAFT)
    s = Session(store, project)
    s.edit("a.md", "Louder nights had more awakenings.", "Louder nights had more awakenings (p = 0.03).\nThis agrees with earlier laboratory work by others.")
    # two sentences and the title stay the person's, one line was edited, one is new
    assert lines(project, store, "a.md") == {OWN: 3, ED: 1, A: 1}


def test_one_comma_does_not_make_a_paragraph_the_agents(place):
    project, store = place
    paragraph = "In this study we asked whether noise at night which most people do not remember still changes how rested they feel the next day.\n"
    put(project / "a.md", paragraph)
    s = Session(store, project)
    s.edit("a.md", "noise at night which most", "noise at night, which most")
    assert lines(project, store, "a.md") == {ED: 1}


def test_a_moved_line_keeps_its_origin(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "first agent line here\nsecond agent line here\nthird agent line here\n")
    put(project / "a.md", "third agent line here\nfirst agent line here\nsecond agent line here\n")
    assert lines(project, store, "a.md") == {A: 3}


def test_person_edit_between_two_agent_edits_is_seen(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "alpha line by agent\nbeta line by agent\n")
    put(project / "a.md", "alpha line by agent\nbeta line by agent\nPerson adds something entirely different.\n")
    s.edit("a.md", "alpha line by agent", "alpha line by agent\ngamma words inserted afterwards")
    assert lines(project, store, "a.md") == {A: 3, OWN: 1}


def test_failed_and_refused_edits_change_nothing(place):
    project, store = place
    put(project / "a.md", "mine one\nmine two\n")
    s = Session(store, project)
    s.call("Edit", {"file_path": str(project / "a.md"), "old_string": "mine one", "new_string": "yours"}, text="String not found", error=True)
    assert build(project, store)["files"] == []


def test_edit_without_the_surrounding_file_is_placed_in_the_present_file(place):
    """Helper agents record only the old and new text."""
    project, store = place
    s = Session(store, project)
    s.call("Edit", {"file_path": str(project / "a.md"), "old_string": "intro", "new_string": "intro\nadded by a helper"}, text="The file has been updated successfully.")
    put(project / "a.md", "title\nintro\nadded by a helper\nend\n")
    assert lines(project, store, "a.md") == {OWN: 3, A: 1}


def test_replaced_file_without_old_version_is_unclear(place):
    project, store = place
    s = Session(store, project)
    s.call("Write", {"file_path": str(project / "a.md"), "content": DRAFT}, text="The file has been updated successfully.")
    put(project / "a.md", DRAFT)
    assert lines(project, store, "a.md") == {U: 4}


def test_change_after_a_script_ran_is_unclear_not_own(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\ntwo agent line\n")
    s.shell("python3 tidy.py")
    put(project / "a.md", "one agent line\ntwo agent line\nsomething the script or the person added\n")
    assert lines(project, store, "a.md") == {A: 2, U: 1}


@pytest.mark.parametrize("told_by", ["queue-operation", "user"])
def test_background_command_may_write_after_a_later_edit(place, told_by):
    project, store = place
    s = Session(store, project)
    call = f"{s.name}-call-{s.n}"
    s.call("Bash", {"command": "python3 slow.py", "run_in_background": True}, {"stdout": "", "backgroundTaskId": "b1"})
    s.write("a.md", "one agent line\n")
    late = "one agent line\nadded by the script or by the person\n"
    put(project / "a.md", late)
    assert lines(project, store, "a.md") == {A: 1, U: 1}
    # the record shows that it ended, but only after the edit
    done = f"<task-notification>\n<task-id>b1</task-id>\n<tool-use-id>{call}</tool-use-id>\n<status>completed</status>\n</task-notification>"
    row = {"type": told_by, "sessionId": s.name, "timestamp": s.at.isoformat(), "content": done, "message": {"role": "user", "content": done}}
    with s.file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    assert lines(project, store, "a.md") == {A: 1, U: 1}
    # a state seen after its end clears it
    s.at += timedelta(minutes=5)
    s.edit("a.md", "one agent line", "one agent line, edited")
    put(project / "a.md", (project / "a.md").read_text(encoding="utf-8") + "typed by hand at the very end\n")
    assert lines(project, store, "a.md") == {A: 1, U: 1, OWN: 1}


@pytest.mark.parametrize(
    "command,unclear",
    [("python3 slow.py &", True), ("nohup python3 slow.py > log.txt 2>&1 &", True), ("python3 slow.py & wait", False), ("python3 slow.py > log.txt 2>&1", False)],
)
def test_command_left_running_by_the_shell(place, command, unclear):
    project, store = place
    s = Session(store, project)
    s.shell(command)
    s.write("a.md", "one agent line\n")
    put(project / "a.md", "one agent line\nadded later\n")
    assert lines(project, store, "a.md") == {A: 1, U if unclear else OWN: 1}


def test_stopped_background_command_is_not_blamed(place):
    project, store = place
    s = Session(store, project)
    s.call("Bash", {"command": "npm run dev", "run_in_background": True}, {"stdout": "", "backgroundTaskId": "b1"})
    s.call("TaskStop", {"task_id": "b1"}, {})
    s.write("a.md", "one agent line\n")
    put(project / "a.md", "one agent line\ntyped by hand\n")
    assert lines(project, store, "a.md") == {A: 1, OWN: 1}


def test_script_after_the_last_save_is_not_blamed(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\n")
    put(project / "a.md", "one agent line\nwritten by hand before the script\n")
    saved = (s.at + timedelta(minutes=5)).timestamp()
    os.utime(project / "a.md", (saved, saved))
    s.at += timedelta(hours=1)
    s.shell("python3 tidy.py")
    assert lines(project, store, "a.md") == {A: 1, OWN: 1}


def test_reading_commands_do_not_make_lines_unclear(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\n")
    s.shell("cat a.md | wc -l && git status 2>/dev/null")
    put(project / "a.md", "one agent line\nwritten by hand afterwards\n")
    assert lines(project, store, "a.md") == {A: 1, OWN: 1}


def test_heredoc_counts_as_written_by_the_agent(place):
    project, store = place
    s = Session(store, project)
    s.shell("cat > notes.md <<'EOF'\nfirst note\nsecond note\nEOF\nwc -l notes.md")
    put(project / "notes.md", "first note\nsecond note\n")
    assert lines(project, store, "notes.md") == {A: 2}


def test_recorded_command_diff_is_used(place):
    project, store = place
    put(project / "a.md", "keep this line\nold words here\nlast line\n")
    s = Session(store, project)
    s.call(
        "Read",
        {"file_path": str(project / "a.md")},
        {"type": "text", "file": {"filePath": str(project / "a.md"), "content": "keep this line\nold words here\nlast line\n", "numLines": 3, "startLine": 1, "totalLines": 3}},
    )
    hunk = {"oldStart": 1, "oldLines": 3, "newStart": 1, "newLines": 4, "lines": [" keep this line", "-old words here", "+new words here", "+brand new sentence", " last line"]}
    diff = {"files": [{"filePath": str(project / "a.md"), "hunks": [hunk]}], "moreFiles": 0, "changedFiles": [str(project / "a.md")], "changedLines": [{"added": 2, "removed": 1}]}
    s.shell("python3 fix.py", {"stdout": "", "bashEditDiff": diff})
    put(project / "a.md", "keep this line\nnew words here\nbrand new sentence\nlast line\n")
    assert lines(project, store, "a.md") == {OWN: 2, ED: 1, A: 1}


def test_incomplete_command_diff_leaves_the_lines_unclear(place):
    """The record says two lines were added but shows one, so nothing about the new lines is certain."""
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\n")
    hunk = {"oldStart": 1, "oldLines": 1, "newStart": 1, "newLines": 2, "lines": [" one agent line", "+shown by the record"]}
    name = str(project / "a.md")
    diff = {"files": [{"filePath": name, "hunks": [hunk]}], "moreFiles": 0, "changedFiles": [name], "changedLines": [{"added": 2, "removed": 0}]}
    s.shell("cat a.md", {"stdout": "", "bashEditDiff": diff})
    put(project / "a.md", "one agent line\nshown by the record\nleft out of the record\n")
    assert lines(project, store, "a.md") == {A: 1, U: 2}


def test_since_keeps_earlier_agent_lines_apart(place):
    project, store = place
    Session(store, project, "old").write("a.md", "early line by agent\nanother early line by agent\n")
    late = Session(store, project, "new", start=START + timedelta(days=10))
    late.edit("a.md", "another early line by agent", "another early line by agent\nfresh words from November")
    since = datetime(2026, 11, 8, tzinfo=UTC)
    d = build(project, store, since)
    assert {k: v for k, v in d["files"][0]["lines"].items() if v} == {E: 2, A: 1}
    assert d["sessions"] == 1
    assert (d["files"][0]["writes"], d["files"][0]["edits"]) == (0, 1)


def test_resumed_session_copy_is_not_counted_twice(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", DRAFT)
    (s.file.parent / "copy.jsonl").write_text(s.file.read_text(encoding="utf-8"), encoding="utf-8")
    d = build(project, store)
    assert (d["sessions"], d["files"][0]["writes"], d["tools"]) == (1, 1, {"Write": 1})


def test_transcript_that_was_set_aside_is_read(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", DRAFT)
    s.file.rename(s.file.parent / "s1.jsonl.superseded-1700000000000")
    assert lines(project, store, "a.md") == {A: 4}


def test_edits_from_a_session_elsewhere_need_everywhere(place, tmp_path):
    project, store = place
    other = tmp_path / "elsewhere"
    other.mkdir()
    s = Session(store, project, "far", cwd=other)
    s.write("a.md", DRAFT)
    assert build(project, store)["files"] == []
    assert lines(project, store, "a.md", everywhere=True) == {A: 4}


def test_neighbour_folder_with_a_similar_name_is_not_mixed_in(place, tmp_path):
    project, store = place
    neighbour = tmp_path / "paper-two"
    neighbour.mkdir()
    Session(store, neighbour, "n").write("b.md", DRAFT)
    d = build(project, store)
    assert (d["models"], d["files"], d["tools"]) == ([], [], {})


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_git_gives_the_version_before_the_first_edit(place):
    project, store = place

    def git(*args, when="2026-11-01T03:00:00+00:00"):
        env = os.environ | {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *args], cwd=project, check=True, env=env, capture_output=True)

    git("init", "-q")
    put(project / "a.md", "typed by a person\nsecond typed line\n")
    put(project / "b.md", "from an earlier assistant\n")
    git("add", "a.md")
    git("commit", "-q", "-m", "first")
    git("add", "b.md")
    git("commit", "-q", "-m", "second\n\nCo-Authored-By: Claude <x@example.org>")
    s = Session(store, project)
    for name, text in (("a.md", "typed by a person\nsecond typed line\nwholly new sentence\n"), ("b.md", "from an earlier assistant\nwholly new sentence\n")):
        s.call("Write", {"file_path": str(project / name), "content": text}, text="The file has been updated successfully.")
        put(project / name, text)
    d = build(project, store)
    got = {f["path"]: {k: v for k, v in f["lines"].items() if v} for f in d["files"]}
    assert got == {"a.md": {OWN: 2, A: 1}, "b.md": {U: 1, A: 1}}
    assert any(u == "Commits before the oldest record that name an AI tool: 1. That use is not described here." for u in d["unknown"])


@pytest.mark.parametrize(
    "command,expected",
    [
        ("cat a.md", False),
        ("grep -n x a.md | head -3", False),
        ("ls 2>/dev/null; git diff a.md", False),
        ("python3 -m pytest -q", False),
        ("sed -n 1,5p a.md", False),
        ("ruff check .", False),
        ("sed -i '' s/a/b/ a.md", True),
        ("echo hi >> a.md", True),
        ("git checkout -- .", True),
        ("ruff format .", True),
        ("make all", True),
        (". ./build.sh", True),
        ("if python3 build.py; then echo ok; fi", True),
        ("while python3 step.py; do sleep 1; done", True),
        ("if [ -f a.md ]; then cat a.md; fi", False),
        ("find . -name '*.md' -exec touch {} +", True),
        ("echo hi > other.txt", False),
        ('echo hi > "$OUT"', True),
        ("FOO=1 python build.py", True),
        ("env X=1 node build.js", True),
        ("uv run tidy.py", True),
        ("claude -p 'fix it'", True),
        ("echo $(python3 tidy.py)", True),
        ("make 2>/dev/null", True),
        ("echo hi &> a.md", True),
        ("echo hi 1> a.md", True),
        ("echo hi >| a.md", True),
        ("cat b.md 2>/dev/null", False),
        ("gh pr checkout 12", True),
        ("gh pr view 12", False),
        ("curl -s https://example.org", False),
        ("curl -so a.md https://example.org", True),
        ("git add -A && git commit -m 'first line\nmake all; done'", False),
        ("git commit -m \"$(cat <<'EOF'\nmake all\nEOF\n)\"", False),
    ],
)
def test_may_write(command, expected):
    assert may_write(command, "a.md") is expected


def test_heredoc_reader():
    found, rest = heredocs("cd sub\ncat > 'my file.md' <<'X' && ls\nbody $HOME\nX\ncd deeper; cat <<Y > b.md\nplain\nY\necho done")
    assert found == [(["sub"], "my file.md", "body $HOME\n"), (["sub", "deeper"], "b.md", "plain\n")]
    assert "body" not in rest and "echo done" in rest and "&& ls" in rest
    # an unquoted marker expands variables, so that text is not certain
    found, rest = heredocs("cat > a.md <<X\n$HOME\nX")
    assert found == [] and may_write(rest, "a.md")


def test_session_elsewhere_that_enters_this_folder_is_seen(place, tmp_path):
    project, store = place
    s = Session(store, project, "far", cwd=tmp_path)
    s.shell("ls")
    s.cwd = project
    s.write("a.md", "one agent line\n")
    s.shell("python3 tidy.py")
    put(project / "a.md", "one agent line\nfrom the script or a person\n")
    assert lines(project, store, "a.md", everywhere=True) == {A: 1, U: 1}


def test_windows_line_ends_and_byte_order_mark():
    assert split("\ufeffa\r\nb\r\n") == ["a", "b"]
    assert sum(count([]).values()) == 0


def test_file_made_by_a_script_and_then_edited_is_unclear_not_own(place):
    """The first recorded text is what the script left behind. Calling it the person's would hide AI use."""
    project, store = place
    s = Session(store, project)
    s.shell("python3 build_report.py")
    put(project / "report.md", "first generated sentence\nsecond generated sentence\nthird generated sentence\n")
    s.edit("report.md", "second generated sentence", "second generated sentence, corrected")
    assert lines(project, store, "report.md") == {U: 3}


def test_edit_by_a_helper_after_a_script_leaves_the_rest_unclear(place):
    project, store = place
    s = Session(store, project)
    s.shell("python3 build_report.py")
    s.call("Edit", {"file_path": str(project / "a.md"), "old_string": "intro", "new_string": "intro\nadded by a helper"}, text="The file has been updated successfully.")
    put(project / "a.md", "title\nintro\nadded by a helper\nend\n")
    assert lines(project, store, "a.md") == {U: 3, A: 1}


def test_command_with_an_unknown_change_puts_the_file_in_the_table(place):
    """The record names the file but not the change. It must not vanish from the statement."""
    project, store = place
    s = Session(store, project)
    name = str(project / "a.md")
    diff = {"files": [], "moreFiles": 0, "changedFiles": [name], "changedLines": [{"added": 2, "removed": 0}]}
    s.shell("python3 build.py", {"stdout": "", "bashEditDiff": diff})
    put(project / "a.md", "one\ntwo\n")
    d = build(project, store)
    assert [(f["path"], f["edits"], f["lines"][U]) for f in d["files"]] == [("a.md", 1, 2)]
    assert [k["name"] for k in d["kinds"]] == ["editing"]


def test_script_run_from_another_folder_counts_as_use_when_the_record_shows_the_change(place, tmp_path):
    project, store = place
    s = Session(store, project, "far", cwd=tmp_path)
    name = str(project / "a.md")
    hunk = {"oldStart": 0, "oldLines": 0, "newStart": 1, "newLines": 1, "lines": ["+made by the script"]}
    diff = {"files": [{"filePath": name, "hunks": [hunk], "created": True}], "moreFiles": 0, "changedFiles": [name], "changedLines": [{"added": 1, "removed": 0}]}
    s.shell("python3 build.py", {"stdout": "", "bashEditDiff": diff})
    put(project / "a.md", "made by the script\n")
    d = build(project, store, everywhere=True)
    assert (d["sessions"], [m["id"] for m in d["models"]], [k["name"] for k in d["kinds"]]) == (1, ["claude-opus-5-5"], ["writing"])
    assert lines(project, store, "a.md", everywhere=True) == {A: 1}


def test_write_whose_result_is_only_in_the_resumed_copy_is_counted(place):
    project, store = place
    s = Session(store, project, "a")
    s.write("a.md", DRAFT)
    rows = s.file.read_text(encoding="utf-8").splitlines(keepends=True)
    s.file.write_text(rows[0], encoding="utf-8")
    (s.file.parent / "b.jsonl").write_text("".join(rows), encoding="utf-8")
    d = build(project, store)
    assert lines(project, store, "a.md") == {A: 4}
    assert d["files"][0]["writes"] == 1 and not any("without a recorded result" in u for u in d["unknown"])


def test_connector_given_the_file_name_may_have_written_it(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\n")
    s.call("mcp__files__write_file", {"path": "a.md", "content": "x"})
    put(project / "a.md", "one agent line\nfrom the connector or a person\n")
    assert lines(project, store, "a.md") == {A: 1, U: 1}


def test_a_file_time_kept_by_a_copy_does_not_clear_a_script(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\n")
    s.shell("rsync -a build/ .")
    put(project / "a.md", "one agent line\nbrought in by the copy\n")
    old = (START - timedelta(days=30)).timestamp()
    os.utime(project / "a.md", (old, old))
    assert lines(project, store, "a.md") == {A: 1, U: 1}


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_git_separates_older_lines_from_a_script_and_shows_ai_commits_without_a_session(place):
    project, store = place

    def commit(message, when):
        env = os.environ | {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for args in (["init", "-q"], ["add", "."], ["commit", "-q", "-m", message]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *args], cwd=project, check=True, env=env, capture_output=True)

    put(project / "a.md", "typed by a person before\n")
    commit("first", "2026-11-01T03:00:00+00:00")
    s = Session(store, project)
    s.shell("python3 build.py")
    put(project / "a.md", "typed by a person before\nleft by the script or a person\n")
    s.edit("a.md", "left by the script or a person\n", "left by the script or a person\nwritten in the recorded session\n")
    assert lines(project, store, "a.md") == {OWN: 1, U: 1, A: 1}
    # work of a session on another computer arrives with a commit
    put(project / "a.md", (project / "a.md").read_text(encoding="utf-8") + "words from an unrecorded session elsewhere\n")
    put(project / "b.md", "whole file from there\n")
    commit("more\n\nCo-Authored-By: Claude <x@example.org>", "2026-11-05T03:00:00+00:00")
    assert lines(project, store, "a.md") == {OWN: 1, U: 2, A: 1}
    d = build(project, store)
    assert "Other files touched by commits that name an AI tool: 1." in draft(d, "general", "en")
