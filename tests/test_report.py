"""The text and numbers a reader sees, for one invented paper folder with a known history."""

import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from helpers import START, Session, put

from balkhim.cli import main
from balkhim.report import build, model_name, percent, table
from balkhim.statement import BLANK, FORMS, draft

SECRET = "please translate the zebra paragraph"


@pytest.fixture
def paper(place):
    """Two sessions, two models, four text files. Every number below follows from these lines."""
    project, store = place
    put(project / "methods.md", "We asked forty adults to sleep at home.\nNoise was recorded near the bed.\n")
    s = Session(store, project, "s1")
    s.says(SECRET)
    s.write("intro.md", "Night noise is common in cities.\nPeople rarely remember waking up.\nFew studies measured both together.\nWe did so here.\n")
    s.edit("methods.md", "Noise was recorded near the bed.", "Noise was recorded near the bed with one microphone.")
    s.call("mcp__abc__search_articles", {"query": "noise sleep"}, server="PubMed")
    s.call("WebFetch", {"url": "https://arxiv.org/abs/0000.00000", "prompt": "x"})
    s.call("WebSearch", {"query": "private words"})
    t = Session(store, project, "s2", model="claude-haiku-5-5", start=START + timedelta(days=2))
    t.write("plot.py", "import pandas as pd\nimport matplotlib.pyplot as plt\nplt.savefig('f.png')\n")
    put(project / "intro.md", "Night noise is common in large cities.\nPeople rarely remember waking up.\nFew studies measured both together.\nWe did so here.\nThe donor had no role.\n")
    return project, store


def test_facts(paper):
    d = build(*paper)
    assert (d["first"], d["last"], d["sessions"], d["days"]) == ("2026-11-03", "2026-11-05", 2, 2)
    assert [(m["name"], m["replies"]) for m in d["models"]] == [("Claude Opus 5.5", 5), ("Claude Haiku 5.5", 1)]
    assert {f["path"]: {k: v for k, v in f["lines"].items() if v} for f in d["files"]} == {
        "intro.md": {"agent": 3, "agent_then_changed": 1, "own": 1},
        "methods.md": {"own": 1, "own_then_agent": 1},
        "plot.py": {"agent": 3},
    }
    assert d["totals"] == {"files_with_line_origin": 3, "lines": 10, "agent": 6, "agent_earlier": 0, "agent_then_changed": 1, "own_then_agent": 1, "own": 2, "unclear": 0}
    assert d["tools"] == {"Write": 2, "Edit": 1, "connector: PubMed": 1, "WebFetch": 1, "WebSearch": 1}
    counts = {k["name"]: k["count"] for k in d["kinds"]}
    assert counts == {"writing": 1, "editing": 1, "code": 1, "analysis": 1, "literature search": 2, "web search": 1, "figures": 1, "translation": 0}


def test_table_text(paper):
    text = table(build(*paper))
    assert "Period      2026-11-03 to 2026-11-05, 2 sessions on 2 days" in text
    assert re.search(r"\+ intro\.md +3 \(60%\) +1 \(20%\) +- +1 \(20%\) +- +5\n", text)
    assert re.search(r"  total +6 \(60%\) +1 \(10%\) +1 \(10%\) +2 \(20%\) +- +10\n", text)
    assert "translation: not established. a typed message contains the word translate or its Korean equivalent (messages: 1)" in text


def test_general_statement_word_for_word(paper):
    d = build(*paper)
    assert draft(d, "general", "en") == (
        "Claude Code (Anthropic, version 3.1.0) with Claude Opus 5.5 (claude-opus-5-5) and Claude Haiku 5.5 (claude-haiku-5-5) was used between 2026-11-03 and 2026-11-05 (2 sessions) "
        "for drafting documents, editing existing documents, writing and changing code, data analysis, literature search, web search and making figures. "
        "Origin of the 10 non-blank lines now in the 3 text files that the record shows it created or changed: as the AI wrote them 6 (60%), written by the AI and changed later 1 (10%), "
        "edited by the AI 1 (10%), no AI edit in the record 2 (20%). This description is based on the session records of the tool, the oldest of which is from 2026-11-03, "
        "and actual use may be larger. "
        "The records do not show deleted or unsaved sessions, sessions started in other folders, sessions on other computers, or files written only by scripts. "
        "[AUTHOR TO CONFIRM: was it also used for translation?] [AUTHOR TO COMPLETE: who checked this output, how, and what was corrected] [AUTHOR TO COMPLETE: any other AI tool used, or none]"
    )
    assert (
        "텍스트 파일 3개의 현재 내용 10줄(빈 줄 제외)을 출처별로 나누면 다음과 같다: "
        "AI가 작성한 그대로인 줄 6개(60%), AI가 작성한 뒤 변경된 줄 1개(10%), 기존 내용을 AI가 수정한 줄 1개(10%), AI가 작성하거나 수정한 기록이 없는 줄 2개(20%)."
        in draft(d, "general", "ko")
    )
    assert draft(d, "short", "ko") == (
        "Claude Code(Anthropic, 버전 3.1.0, 모델 Claude Opus 5.5 (claude-opus-5-5), Claude Haiku 5.5 (claude-haiku-5-5))를 2026년 11월 3일부터 2026년 11월 5일까지 2개 세션에서 "
        "문서 초안 작성, 기존 문서 수정, 코드 작성과 수정, 데이터 분석, 문헌 검색, 웹 검색, 그림 제작에 사용하였다. 실제 사용은 세션 기록에 나타난 것보다 많을 수 있다. "
        "[저자 확인: 번역에도 사용하였는지] [저자 작성: 확인한 사람, 확인 방법, 수정한 내용] [저자 작성: 그 밖에 사용한 AI 도구. 없으면 '없음']"
    )


def test_a_command_that_only_mentions_a_program_is_not_analysis_or_a_figure(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\n")
    s.shell('git commit -m "add julia support"')
    s.shell("grep -rn quarto .")
    s.shell('grep -n "savefig(" fig.py')
    assert [k["name"] for k in build(project, store)["kinds"]] == ["writing"]
    s.shell("cd stats && Rscript fit.R")
    s.shell("uv run python -c \"import numpy; plt.savefig('f.png')\"")
    assert {k["name"]: k["count"] for k in build(project, store)["kinds"]} == {"writing": 1, "analysis": 2, "figures": 1}


def test_document_created_before_the_period_was_edited_in_it(place):
    project, store = place
    s = Session(store, project)
    s.write("a.md", "one agent line\n")
    s.at += timedelta(days=5)
    s.edit("a.md", "one", "1")
    d = build(project, store, since=START + timedelta(days=2))
    assert [k["name"] for k in d["kinds"]] == ["editing"] and "used on 2026-11-08 (1 session) for editing existing documents." in draft(d, "short", "en")


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("lang,larger,other", [("en", "ctual use may be larger", BLANK["en"]["other"]), ("ko", "많을 수 있", BLANK["ko"]["other"])])
def test_every_form_says_that_use_may_be_larger_and_asks_for_other_tools(paper, form, lang, larger, other):
    text = draft(build(*paper), form, lang)
    assert larger in text and other in text


def test_statement_names_what_was_left_out_on_request(paper):
    project, store = paper
    d = build(project, store, since=datetime(2026, 11, 4, tzinfo=UTC), exclude=["methods.md"])
    text = draft(d, "general", "en")
    assert "Use before 2026-11-04 is not described." in text or "Use before 2026-11-03 is not described." in text  # the local day
    assert "Files left out of this description: methods.md." in text
    assert "이 설명에서 제외한 파일: methods.md." in draft(d, "general", "ko")
    assert "제외한 파일: methods.md." in draft(d, "icmje", "ko") and "사용하였습니다" in draft(d, "icmje", "ko").split("\n")[0]


def test_statement_counts_commands_that_may_have_written_files(paper):
    project, store = paper
    s = Session(store, project, "s3", start=START + timedelta(days=3))
    s.shell("python3 make_report.py")
    s.shell("ls -l")
    assert "Shell commands that may have written files without a record of it: 1." in draft(build(project, store), "general", "en")


def test_statement_mentions_changed_files_without_line_counts(paper):
    project, store = paper
    s = Session(store, project, "s3", start=START + timedelta(days=3))
    s.write("old-name.md", "one line by agent\n")
    (project / "old-name.md").rename(project / "new-name.md")
    s.call("NotebookEdit", {"notebook_path": str(project / "run.ipynb"), "new_source": "x"}, {})
    put(project / "run.ipynb", "{}")
    d = build(project, store)
    assert "It also created or changed files whose lines were not counted: 1 not readable as plain text and 1 no longer there under the recorded name." in draft(d, "general", "en")
    assert "일반 텍스트가 아닌 파일 1개, 기록된 이름으로 남아 있지 않은 파일 1개." in draft(d, "pr", "ko")


def test_icmje_puts_each_use_in_its_section(paper):
    letter, acknowledgment, methods = draft(build(*paper), "icmje", "en").split("\n")
    assert letter.startswith("Cover letter: ") and BLANK["en"]["duty"] in letter
    assert "for drafting documents and editing existing documents." in acknowledgment and "analysis," not in acknowledgment.split(": ", 1)[1]
    # the second model only wrote code, so the writing section must not name it
    assert "Haiku" not in acknowledgment and "on 2026-11-03 (1 session)" in acknowledgment and "Haiku" in methods
    assert "for writing and changing code, data analysis, literature search, web search and making figures." in methods and BLANK["en"]["prompts"] in methods


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_no_statement_claims_a_check_by_a_person(paper, form, lang):
    text = draft(build(*paper), form, lang)
    assert BLANK[lang]["review"] in text
    outside = re.sub(r"\[[^\]]*\]", "", text)
    assert not re.search(r"review|verif|approved|responsib|checked(?! by a person: )|검토|책임|검증", outside)


def test_typed_messages_and_queries_stay_out_unless_asked(paper, capsys):
    project, store = paper
    base = [str(project), "--transcripts", str(store)]
    for more in ([], ["--json"]):
        assert main(base + more) == 0
        text = capsys.readouterr().out
        assert "zebra" not in text and "private words" not in text
    main(base + ["--prompts"])
    assert SECRET in capsys.readouterr().out


def test_exclude_changes_the_totals(paper):
    d = build(*paper, exclude=["*.py", "methods.md"])
    assert [f["path"] for f in d["files"]] == ["intro.md"]
    assert d["totals"]["lines"] == 5


def test_json_holds_the_same_numbers(paper, capsys):
    project, store = paper
    assert main([str(project), "--transcripts", str(store), "--json", "--form", "short", "--lang", "en"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["totals"]["agent"] == 6
    assert list(d["statements"]) == ["short"] and list(d["statements"]["short"]) == ["en"]


def test_since_after_everything_drafts_nothing(paper, capsys):
    project, store = paper
    assert main([str(project), "--transcripts", str(store), "--since", "2026-12-01"]) == 0
    text = capsys.readouterr().out
    assert "No AI use found in the records for this folder and period." in text
    assert text.count("That does not prove there was none.") == 1 and "[bracket]" not in text


def test_an_existing_file_is_never_overwritten(paper, tmp_path, capsys):
    project, store = paper
    out = tmp_path / "statement.txt"
    out.write_text("mine", encoding="utf-8")
    assert main([str(project), "--transcripts", str(store), "--out", str(out)]) == 1
    assert out.read_text(encoding="utf-8") == "mine"
    assert "was not changed" in capsys.readouterr().err
    assert main([str(project), "--transcripts", str(store), "--out", str(tmp_path / "new.txt")]) == 0
    assert "Draft statements." in (tmp_path / "new.txt").read_text(encoding="utf-8")


def test_wrong_input_is_explained(tmp_path, capsys):
    assert main([str(tmp_path / "none")]) == 1
    assert "There is no folder" in capsys.readouterr().err
    assert main([str(tmp_path), "--transcripts", str(tmp_path / "none")]) == 1
    assert "--transcripts" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["--since", "yesterday"])
    assert "Write it like 2026-11-01" in capsys.readouterr().err


def test_damaged_records_are_counted_not_fatal(paper):
    project, store = paper
    f = next(store.rglob("s1.jsonl"))
    with f.open("a", encoding="utf-8") as h:
        h.write('{"type": "assistant", "mess\n[]\n{"type": "user", "message": {"content": 5}}\n')
    d = build(project, store)
    assert "Unreadable lines among the session files: 1." in d["unknown"]
    assert d["totals"]["agent"] == 6


@pytest.mark.parametrize(
    "model,name",
    [
        ("claude-opus-5-6", "Claude Opus 5.6"),
        ("claude-fable-5", "Claude Fable 5"),
        ("claude-haiku-4-5-20251001", "Claude Haiku 4.5"),
        ("claude-3-5-sonnet-20241022", "Claude 3.5 Sonnet"),
        ("claude-sonnet-4-20250514", "Claude Sonnet 4"),
        ("some-local-model", "some-local-model"),
    ],
)
def test_model_names(model, name):
    assert model_name(model) == name


def test_percent_never_rounds_something_to_nothing():
    assert [percent(*x) for x in ((0, 5), (1, 1000), (999, 1000), (1, 3), (5, 5), (0, 0))] == ["0%", "under 1%", "over 99%", "33%", "100%", "0%"]
