# Changelog

## 0.1.1 (2026-12-30)

- Wrong result: lines that a background command wrote after a later recorded edit were shown as your own. They are now unclear until the record shows that the command ended
- Wrong result: `. script.sh`, `if python x.py` and `while python x.py` were taken for commands that change no file, so lines they wrote could be shown as your own
- Wrong result: a command that only mentioned a program, such as `git commit -m "add julia support"` or `grep "savefig("`, was reported as data analysis or making figures
- Wrong result: with `--since`, a document the AI created before that day and edited after it was reported as drafted in the period
- Korean statements reworded in the style of a journal, with dates such as 2026년 11월 3일
- When no AI use is found, the message appears once and not once per form
- Tests no longer depend on the time zone of the computer

## 0.1.0 (2026-12-30)

- First version: table of AI use for one project folder from Claude Code session records and git
- Line origin with five labels, plus one for lines written before `--since`
- Statements in English and Korean: general, ICMJE, short, pull request
