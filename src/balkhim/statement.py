"""Draft statements from the facts. What only the author can know stays a marked blank."""

from __future__ import annotations

from .lines import AGENT, AGENT_CHANGED, EARLIER, EDITED, OWN, UNCLEAR
from .report import percent

FORMS = ("general", "icmje", "short", "pr")
OPENED = "2026-12-30"
ICMJE = "https://www.icmje.org/recommendations/browse/"
POLICIES = [
    {
        "form": "icmje",
        "name": "ICMJE Recommendations (updated January 2026), sections II.A.4, IV.A.3.d and V.A",
        "links": [
            ICMJE + "roles-and-responsibilities/defining-the-role-of-authors-and-contributors.html",
            ICMJE + "manuscript-preparation/preparing-for-submission.html",
            ICMJE + "artificial-intelligence/ai-use-by-authors.html",
        ],
        "opened": OPENED,
        "asks": "Describe how AI was used in the cover letter and, where applicable, in the work: writing assistance in the acknowledgment section; data collection, analysis and figure "
        "generation in the methods. AI used to conduct the study is described in enough detail to repeat the approach, with the tool, version and prompts where applicable. Authors should "
        "carefully review and edit the result. Do not list AI as an author. It gives no fixed sentence to copy.",
    },
    {
        "form": "pr",
        "name": "Linux kernel guidelines for tool-generated content",
        "links": ["https://docs.kernel.org/process/generated-content.html"],
        "opened": OPENED,
        "asks": "Suggests naming the tools, their input (the prompts, or a summary of them and of the assistance for longer sessions), "
        "the portions they affected, and how the submission was tested. Other projects have their own rules.",
    },
]
NOT_OPENED = ["COPE position on authorship and AI tools", "NIH notice NOT-OD-25-132", "the policy of your journal, funder or employer"]

NAMES = {
    "en": {
        "writing": "drafting documents",
        "editing": "editing existing documents",
        "code": "writing and changing code",
        "analysis": "data analysis",
        "literature search": "literature search",
        "web search": "web search",
        "figures": "making figures",
        "translation": "translation",
    },
    "ko": {
        "writing": "문서 초안 작성",
        "editing": "기존 문서 수정",
        "code": "코드 작성과 수정",
        "analysis": "데이터 분석",
        "literature search": "문헌 검색",
        "web search": "웹 검색",
        "figures": "그림 제작",
        "translation": "번역",
    },
}
BLANK = {
    "en": {
        "review": "[AUTHOR TO COMPLETE: who checked this output, how, and what was corrected]",
        "duty": "[AUTHOR TO COMPLETE: whether the authors take responsibility for the content]",
        "other": "[AUTHOR TO COMPLETE: any other AI tool used, or none]",
        "prompts": "[AUTHOR TO COMPLETE: the prompts, where applicable]",
        "purpose": "[AUTHOR TO COMPLETE: what it was used for]",
        "tests": "[AUTHOR TO COMPLETE: how this was tested]",
        "input": "[AUTHOR TO COMPLETE: the prompts, or for longer sessions a summary of them and of the help they gave]",
        "confirm": "[AUTHOR TO CONFIRM: was it also used for {}?]",
    },
    "ko": {
        "review": "[저자 작성: 확인한 사람, 확인 방법, 수정한 내용]",
        "duty": "[저자 작성: 저자가 내용에 책임을 지는지]",
        "other": "[저자 작성: 그 밖에 사용한 AI 도구. 없으면 '없음']",
        "prompts": "[저자 작성: 해당하는 경우 프롬프트]",
        "purpose": "[저자 작성: 사용 목적]",
        "tests": "[저자 작성: 테스트 방법]",
        "input": "[저자 작성: 프롬프트. 긴 세션이면 프롬프트와 도움받은 내용의 요약]",
        "confirm": "[저자 확인: {}에도 사용하였는지]",
    },
}


def _join(items: list[str], lang: str) -> str:
    if lang == "ko" or len(items) < 2:
        return ", ".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _date(iso: str, lang: str) -> str:
    if lang == "en":
        return iso
    year, month, day = iso.split("-")
    return f"{year}년 {int(month)}월 {int(day)}일"


def _tool(d: dict, lang: str, models: list[dict] | None = None) -> str:
    v = d["claude_code_versions"]
    models = _join([f"{m['name']} ({m['id']})" if m["name"] != m["id"] else m["id"] for m in models or d["models"]], lang)
    if lang == "en":
        version = f", version {v[0]}" + (f" to {v[-1]}" if len(v) > 1 else "") if v else ""
        return f"Claude Code (Anthropic{version}) with {models}"
    version = f", 버전 {v[0]}" + (f"부터 {v[-1]}까지" if len(v) > 1 else "") if v else ""
    return f"Claude Code(Anthropic{version}, 모델 {models})"


def _when(d: dict, lang: str) -> str:
    one = d["first"] == d["last"]
    n = d["sessions"]
    if lang == "en":
        return (f"on {d['first']}" if one else f"between {d['first']} and {d['last']}") + f" ({n} session{'s' if n != 1 else ''})"
    first, last = _date(d["first"], lang), _date(d["last"], lang)
    return (f"{first}에" if one else f"{first}부터 {last}까지") + f" {n}개 세션에서"


def _kinds(d: dict, lang: str, only: tuple[str, ...] | None = None) -> list[str]:
    return [NAMES[lang][k["name"]] for k in d["kinds"] if k["count"] and (only is None or k["name"] in only)]


def _confirm(d: dict, lang: str) -> list[str]:
    return [BLANK[lang]["confirm"].format(NAMES[lang][k["name"]]) for k in d["kinds"] if not k["count"]]


def _share(d: dict, lang: str) -> str:
    t = d["totals"]
    total, files = t["lines"], t["files_with_line_origin"]
    since = (d["since"] or "")[:10]
    if not total:
        return _uncounted(d, lang)
    parts = [
        (AGENT, "as the AI wrote them", "AI가 작성한 그대로인 줄"),
        (EARLIER, f"as the AI wrote them before {since}", f"{since and _date(since, 'ko')} 이전에 AI가 작성한 그대로인 줄"),
        (AGENT_CHANGED, "written by the AI and changed later", "AI가 작성한 뒤 변경된 줄"),
        (EDITED, "edited by the AI", "기존 내용을 AI가 수정한 줄"),
        (OWN, "no AI edit in the record", "AI가 작성하거나 수정한 기록이 없는 줄"),
        (UNCLEAR, "could not be determined", "출처를 판단할 수 없는 줄"),
    ]
    if lang == "en":
        said = ", ".join(f"{en} {t[o]} ({percent(t[o], total)})" for o, en, _ in parts if t[o])
        return f"Origin of the {total} non-blank lines now in the {files} text file{'s' if files != 1 else ''} that the record shows it created or changed: {said}." + _uncounted(d, lang, " ")
    said = ", ".join(f"{ko} {t[o]}개({percent(t[o], total).replace('under 1%', '1% 미만').replace('over 99%', '99% 초과')})" for o, _, ko in parts if t[o])
    return f"AI가 작성하거나 수정한 기록이 있는 텍스트 파일 {files}개의 현재 내용 {total}줄(빈 줄 제외)을 출처별로 나누면 다음과 같다: {said}." + _uncounted(d, lang, " ")


def _uncounted(d: dict, lang: str, before: str = "") -> str:
    """Files the AI changed that the line counts leave out."""
    other = sum(f["status"] == "not text" for f in d["files"])
    gone = sum(f["status"] == "gone" for f in d["files"])
    if not other and not gone:
        return ""
    if lang == "en":
        said = [f"{other} not readable as plain text"] * bool(other) + [f"{gone} no longer there under the recorded name"] * bool(gone)
        return f"{before}It also created or changed files whose lines were not counted: {' and '.join(said)}."
    said = [f"일반 텍스트가 아닌 파일 {other}개"] * bool(other) + [f"기록된 이름으로 남아 있지 않은 파일 {gone}개"] * bool(gone)
    return f"{before}AI가 작성하거나 수정하였으나 줄 수에 포함하지 않은 파일: {', '.join(said)}."


def _limits(d: dict, lang: str, polite: bool = False) -> str:
    """What the record cannot show. Without this a statement would claim less use than there may have been."""
    since, left, n, start = (d["since"] or "")[:10], ", ".join(d["excluded"]), d["commands_that_may_have_written_files"], d["oldest_record"]
    ai = (d["git"] or {}).get("of_these_in_commits_naming_an_ai", 0)
    if lang == "en":
        out = [f"This description is based on the session records of the tool, the oldest of which is from {start}, and actual use may be larger."]
        out.append(
            "The records do not show deleted or unsaved sessions, "
            + ("" if d["searched_other_folders"] else "sessions started in other folders, ")
            + "sessions on other computers, or files written only by scripts."
        )
        out += [f"Shell commands that may have written files without a record of it: {n}."] * bool(n)
        out += [f"Other files touched by commits that name an AI tool: {ai}."] * bool(ai)
        out += [f"Use before {since} is not described."] * bool(since)
        out += [f"Files left out of this description: {left}."] * bool(left)
        return " ".join(out)
    end = (lambda plain, formal: formal) if polite else (lambda plain, formal: plain)
    out = [f"이 내용은 Claude Code의 세션 기록에 근거하며, 확인된 가장 오래된 기록은 {_date(start, lang)}의 것{end('이다', '입니다')}. 실제 사용은 이보다 많을 수 있{end('다', '습니다')}."]
    folders = "" if d["searched_other_folders"] else "다른 폴더에서 시작한 세션, "
    out.append(f"삭제되었거나 저장되지 않은 세션, {folders}다른 컴퓨터의 세션, 스크립트로만 작성된 파일은 기록에 나타나지 않{end('는다', '습니다')}.")
    out += [f"파일을 작성하였을 가능성이 있으나 그 내용이 기록되지 않은 셸 명령은 {n}개{end('이다', '입니다')}."] * bool(n)
    out += [f"그 밖에 AI 도구 이름이 적힌 커밋에서 변경된 파일은 {ai}개{end('이다', '입니다')}."] * bool(ai)
    out += [f"{since and _date(since, lang)} 이전의 사용 내역은 포함하지 않{end('았다', '았습니다')}."] * bool(since)
    out += [f"이 설명에서 제외한 파일: {left}."] * bool(left)
    return " ".join(out)


def _part(d: dict, only: tuple[str, ...]) -> tuple[dict, list[dict]]:
    """Dates, sessions and models of some kinds of work only, so that a section does not credit a model with work it did not do."""
    rows = [k for k in d["kinds"] if k["count"] and k["name"] in only]
    used = {m for k in rows for m in k["models"]}
    when = {"first": min(k["first"] for k in rows), "last": max(k["last"] for k in rows), "sessions": len({s for k in rows for s in k["sessions"]})}
    return when, [m for m in d["models"] if m["id"] in used]


def _sentence(d: dict, lang: str, only: tuple[str, ...] | None = None, polite: bool = False) -> str:
    when, models = _part(d, only) if only else (d, d["models"])
    used = _join(_kinds(d, lang, only), lang) or BLANK[lang]["purpose"]
    if lang == "en":
        return f"{_tool(d, lang, models)} was used {_when(when, lang)} for {used}."
    return f"{_tool(d, lang, models)}를 {_when(when, lang)} {used}에 {'사용하였습니다' if polite else '사용하였다'}."


def draft(d: dict, form: str, lang: str) -> str:
    b, en = BLANK[lang], lang == "en"
    more = "Actual use may be larger than the session records show." if en else "실제 사용은 세션 기록에 나타난 것보다 많을 수 있다."
    if not d["models"]:
        return (
            "No statement was drafted, because the records show no AI use. That does not prove there was none."
            if en
            else "기록에 AI 사용이 없어 문안을 만들지 않았다. 사용하지 않았다는 증명은 아니다."
        )
    if form == "general":
        return " ".join(x for x in [_sentence(d, lang), _share(d, lang), _limits(d, lang), *_confirm(d, lang), b["review"], b["other"]] if x)
    if form == "short":
        return " ".join([_sentence(d, lang), more, *_confirm(d, lang), b["review"], b["other"]])
    if form == "pr":
        rows = [
            ("Tools" if en else "도구", _tool(d, lang)),
            ("Used for" if en else "용도", " ".join([_join(_kinds(d, lang), lang) or b["purpose"], *_confirm(d, lang)])),
            ("Portions affected" if en else "영향을 받은 부분", _share(d, lang) or ("no text file" if en else "텍스트 파일 없음")),
            ("Not shown by the record" if en else "기록으로 알 수 없는 것", _limits(d, lang)),
            ("Input to the tool" if en else "도구에 준 입력", b["input"]),
            ("Testing" if en else "테스트", b["tests"]),
            ("Checked by a person" if en else "사람의 확인", b["review"]),
            ("Other AI tools" if en else "그 밖의 AI 도구", b["other"]),
        ]
        return "\n".join(f"{k}: {v}" for k, v in rows)
    text = ("writing", "editing", "translation")
    study = ("analysis", "figures", "literature search", "web search", "code")
    parts = [("Cover letter" if en else "커버레터", " ".join([_sentence(d, lang, polite=True), _limits(d, lang, polite=True), *_confirm(d, lang), b["review"], b["duty"], b["other"]]))]
    if _kinds(d, lang, text):
        parts.append(("Acknowledgment section (writing assistance)" if en else "감사의 글(원고 작성 지원)", " ".join([_sentence(d, lang, text), more, b["review"]])))
    if _kinds(d, lang, study):
        parts.append(("Methods section (data collection, analysis, figures)" if en else "연구방법(자료 수집, 분석, 그림)", " ".join([_sentence(d, lang, study), more, b["prompts"], b["review"]])))
    return "\n".join(f"{k}: {v}" for k, v in parts)


TITLES = {"general": "General", "icmje": "Following ICMJE", "short": "Short, for an acknowledgement", "pr": "Pull request"}


def statements(d: dict, forms: tuple[str, ...] = FORMS, langs: tuple[str, ...] = ("en", "ko")) -> str:
    if not d["models"]:
        return "\n\n".join(draft(d, forms[0], lang) for lang in langs)
    out = ["Draft statements. Fill in every [bracket]; only you know those things."]
    for form in forms:
        out += ["", f"{TITLES[form]}"]
        for p in POLICIES:
            if p["form"] == form:
                out.append(f"  Written to: {p['name']}, opened {p['opened']}, {p['links'][0]}")
        if form in ("general", "short"):
            out.append("  Not written to any policy.")
        for lang in langs:
            out += ["", draft(d, form, lang)]
    out += ["", "Not checked, because the text was not opened: " + "; ".join(NOT_OPENED) + "."]
    return "\n".join(out)


def policies() -> str:
    out = []
    for p in POLICIES:
        out += [p["name"], f"  opened {p['opened']}", *[f"  {x}" for x in p["links"]], f"  {p['asks']}", ""]
    return "\n".join(out + ["Not opened, so no template claims to follow them:"] + [f"- {x}" for x in NOT_OPENED])
