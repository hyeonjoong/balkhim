# balkhim

Drafts a statement of how AI was used in a project, from the record instead of from memory.

Journals, funders and employers ask people to say how they used AI. A statement written weeks later from memory can leave things out. A study that developed a form-based tool for such statements describes them as "rare and inconsistent" ([arXiv 2604.02760](https://arxiv.org/abs/2604.02760)), and an analysis of 13,867 statements from two computer science conferences found a large gap between what researchers expect to read and what is written ([arXiv 2608.23271](https://arxiv.org/abs/2608.23271)).

balkhim (밝힘, Korean for disclosing something) reads the Claude Code session records of one project folder, and its git history if there is one. It works out which models were used, when, for what, and where the present lines of each file came from. Then it drafts the statement in English and Korean and leaves a marked blank for everything only you can know.

```text
Period      2026-11-03 to 2026-11-09, 2 sessions on 2 days
...
Files the AI created (+) or changed, and where their present lines come from (blank lines not counted)
                                 AI   AI, changed  own, AI edit           own       unclear   lines
  + figure1.py             5 (100%)             -             -             -             -       5
  + introduction.md         4 (67%)             -             -             -       2 (33%)       6
    methods.md                    -             -       1 (25%)       3 (75%)             -       4
    total                   9 (60%)             -        1 (7%)       3 (20%)       2 (13%)      15
```

```text
Acknowledgment section (writing assistance): Claude Code (Anthropic, version 3.1.0) with Claude Opus 5.5
(claude-opus-5-5) was used on 2026-11-03 (1 session) for drafting documents and editing existing documents.
Actual use may be larger than the session records show.
[AUTHOR TO COMPLETE: who checked this output, how, and what was corrected]
```

The folder in this sample is invented. The [full output](https://github.com/hyeonjoong/balkhim/blob/main/examples/sample-output.txt) is in the repository, and `python examples/make_example.py NEW_FOLDER` builds it again.

[한국어 안내](https://github.com/hyeonjoong/balkhim/blob/main/README.ko.md) | [Design notes (Korean)](https://github.com/hyeonjoong/balkhim/blob/main/docs/planning.ko.md)

## Start

```bash
pip install git+https://github.com/hyeonjoong/balkhim
```

In your project folder:

```bash
balkhim
```

It needs Python 3.11 or later and nothing else. It only reads, except that `--out` writes one new file. Nothing is sent anywhere.

| option | effect |
|---|---|
| `--since 2026-11-01` | only use from that day on. Lines the AI wrote earlier get their own column |
| `--exclude "*.lock"` | leave out files or folders. May be repeated |
| `--everywhere` | also search sessions started in other folders for edits to files in this one. Slower |
| `--form icmje --lang en` | only that form (`general`, `icmje`, `short`, `pr`) and language |
| `--statement-only` | leave out the table |
| `--json` | everything as JSON, with all evidence |
| `--out FILE` | write to a new file. An existing file is never overwritten |
| `--prompts` | also print the messages you typed. They appear nowhere otherwise. Search queries and the text of commands are never printed |
| `--policies` | the policies the templates were written to, with links and dates |

## How it works

Line origin. The recorded edits of each file are replayed in order, and the outcome is compared with the file as it is now.

| label | meaning |
|---|---|
| AI | as the AI wrote it |
| AI, changed | written by the AI, changed later outside the recorded edits |
| own, AI edit | not from the AI at first, then edited by the AI. A comma added to your paragraph does not make the paragraph the AI's |
| own | nothing in the record says the AI wrote it |
| unclear | the record cannot tell |

A line that was moved keeps its label. If a script or another command that could have written the file ran between two known states, new lines are unclear, not yours. The same holds when such a command ran before the first recorded change of a file, except for lines that git shows to be older. A command left running in the background counts until the record shows that it ended, and if no end is recorded, until now. Whether a command could have written a file is judged cautiously: only a fixed list of commands such as `cat`, `grep`, `git status` and `pytest` is taken to change no document.

Kinds of work. Each kind has one rule, printed next to its evidence, for example "a document file that the agent created". A word in a message is only a hint, so it becomes a question to you and not a claim.

Statements. The ICMJE form follows sections II.A.4, IV.A.3.d and V.A of the [ICMJE Recommendations](https://www.icmje.org/recommendations/browse/roles-and-responsibilities/defining-the-role-of-authors-and-contributors.html), and the pull request form follows the Linux kernel [guidelines for tool-generated content](https://docs.kernel.org/process/generated-content.html), both opened on 2026-12-30. The kernel page suggests what to add and does not prescribe a form. ICMJE says what to report and where. It gives no sentence to copy, so the wording is ours. COPE and NIH pages could not be opened, so no template claims to follow them. Check the policy of your own journal, funder or employer.

No statement says that a person checked the output. That is always a blank. Every statement says that actual use may be larger than the records show. The general, cover letter and pull request texts also say what the records leave out, how many commands may have written files unseen, and what `--since` and `--exclude` removed.

## What was tested

- 112 automated tests. Line origin is checked on invented histories whose answer was worked out by hand, and one statement is checked word for word.
- One real run. In three short Claude Code sessions an agent created one file, edited another and appended a line with a script. The table gave the known answer: 5 AI lines and 1 unclear in the first file, 3 own, 1 edited and 1 AI in the second. After two changes by hand to the first file it said 4 AI and 3 unclear, because the script had run in between and the record cannot separate the two.
- One real run of a background command (0.1.1). It added a line 25 seconds after the agent had written the file, and one more line was typed by hand. Version 0.1.0 called both lines own. Now both are unclear.
- Not tested: whether statements drafted this way satisfy an editor or a reviewer.

## Limits

- Claude Code deletes session records after 30 days by default (`cleanupPeriodDays`). Sessions from Claude Desktop are kept by default ([documentation](https://code.claude.com/docs/en/claude-directory#cleaned-up-automatically)). Sessions can also run without being saved. What is gone cannot be described. balkhim prints the date of the oldest record. Run it while the work is fresh and keep the output.
- It knows Claude Code only. A chat in a browser or another agent leaves no trace here, and neither does a session on another computer or in the cloud.
- "Own" means that no recorded AI edit explains the line. Text you pasted from another AI looks the same.
- A background command is recognized by the record, by a single `&` or by `nohup`, `setsid` or `disown`. A program that detaches itself in another way and writes later is not noticed, and its lines can appear as own.
- A development server left running in the background with no recorded end makes later lines of your own unclear, because the record cannot show what it wrote.
- If scripts often run in your project, many of your own lines will be unclear. A file that only a script wrote is not in the table.
- Lines are a rough measure. They say nothing about who had the idea, and in a text with one line per paragraph a line is a whole paragraph.
- Word, PDF and notebook files are listed when the record shows an edit, but their lines are not worked out.
- Renamed files are not followed. The statement counts them as no longer there under the recorded name.

## Related tools

[git-ai](https://github.com/git-ai-project/git-ai) records line origin at commit time and is more exact if you install it before you start. [ai-credit](https://github.com/debugtheworldbot/ai-credit) counts AI lines from the session files of several agents. [AgentNote](https://github.com/wasabeef/AgentNote) saves the conversation with each commit. DAISY (arXiv 2604.02760) is a form that helps authors write a statement. In two searches we found no tool that drafts the statement from the session record. That is not proof that none exists.

## Development

```bash
pip install -e ".[test]"
```

```bash
pytest -n 3
```

The core has no dependencies. MIT license.
