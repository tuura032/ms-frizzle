# AGENTS.md: Ask Ms. Frizzle

You are an agent working on this repo. This file is the whole workflow. It doesn't matter which model or tool
you are, or who started you.

Read this file, then `BACKLOG.md` (the vision, the exact contract, the rules and the stories). If `BUGS.md` exists and
has open items, those come first. `BRIEF.md` is background; BACKLOG.md is what you build.

## Repo layout
- `frizzle/`: the Python package (Flask app, pure logic modules, `static/` frontend). See BACKLOG.md section 3.
- `config/frizzle.toml`, `content/` (prompts, episodes.json), `evals/cases.toml`: the owner's content. Never edit them.
- `tests/`: pytest tests. `tests/fixtures/` is a frozen copy of config and content: never edit it to make a test pass.
- `scripts/smoke.py`: real-HTTP smoke test with a fake model (exists from story 6 on).
- `archive/`: old material. Ignore it; the app never reads it.
- `WORKLOG.md`: your log. `BUGS.md`: review findings (written by the reviewer).

## Workflow
1. **One task per session**: the task you were given (a story number, or the open items in BUGS.md).
   Don't start other stories.
2. Read the story's **Done when** and the contract in BACKLOG.md. The contract names are fixed.
3. Implement it. Write the tests for the rules' worked examples first, then the code.
4. **Verify inside this repo** (don't use directories outside it; scratch files go in `tmp/`, which is gitignored):
   - `python -m pytest` (the whole suite, not only your new tests) must pass.
   - Run every other command in the story's **Done when** line, e.g. `python scripts/smoke.py` (from story 6 on)
     and `node --check frizzle/static/app.js` (UI stories).
   - Never start a server in the foreground: it never exits. Use `scripts/smoke.py`, which stops by itself.
   - Tests never call the real model server or the Anthropic API. Use `FakeLLM`, the stub server from
     `tests/test_llm.py`, or a monkeypatched fake `anthropic.Anthropic`. Only "Done when" checks that say "live"
     talk to the llm-box. There is no Anthropic API key in the build environment; that is expected.
   - Don't hide exit codes: `cmd | tail` reports tail's success, not cmd's.
5. Tick the story in BACKLOG.md (`- [x]`), append a WORKLOG.md entry, and commit everything:
   `git add -A && git commit -m "story #n: <summary>"`.
   The WORKLOG entry: `- [story #n] what you did — the actual test summary line(s) — anything left undone or
   suspicious`. Mark what you could not check (looks, speech, Docker if unavailable) as `UNVERIFIED:`. Be honest: an
   unfinished story logged as unfinished is far more useful than a false ✓.
6. Stop. Don't continue to the next story unless your task says so.

## BUGS.md (checkpoint reviews)
At checkpoints a reviewer reads the code and the WORKLOG, runs the tests, and writes `BUGS.md`: a numbered list of
`- [ ] B<n>: <problem> — <where> — <expected>`. When your task is "fix BUGS.md": fix every open item, mark each `- [x]`
with a one-line note, verify (step 4), log, and commit as `fix: BUGS.md B1..Bn`.

## Rules
- Never delete, skip or weaken a test to make it pass. Never edit the contract or rules of BACKLOG.md
  (sections 3, 4 and 7.1–7.3); if one looks wrong, say so in WORKLOG.md and follow it anyway.
- Dependencies: `flask`, `gunicorn`, `pytest`, and (from v1.1) `anthropic` only. The local-model client uses
  `urllib.request`; Claude calls use the official `anthropic` SDK. No CDNs or external URLs in the frontend.
- Pure modules (`config`, `episodes`, `textutil`, `pipeline`, `store`) never read the clock; time comes in as an argument.
- Text the kid page displays never contains model names, provider names, or the words "AI" / "model". (JSON keys
  and error codes like `model_unavailable` are fine; they are never shown.)
- Commit only this repo's files. Never `git push`.
