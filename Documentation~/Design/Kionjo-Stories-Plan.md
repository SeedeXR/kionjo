# Kionjo Stories Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sessions leave journal steps on their own, steps group into stories, and a story can be laid out, answered
and exported in Resolve, ready for Buffer drafts.

**Architecture:** Two new standard-library Python tools beside the Resolve bridge: `kionjo_journal.py` (steps, projects,
story cards, checks, repair) and `kionjo_hooks.py` (measures a session, asks once, safety net). `kionjo_resolve.py`
gains three verbs that read stories through `kionjo_journal`. Buffer stays with the agent, in the guide.

**Tech Stack:** Python 3.10+ standard library, `unittest`, Resolve scripting 21.1.2, one NUnit test.

**Spec:** `Documentation~/Design/Kionjo-Stories-Design.md`

## Global Constraints

- Standard library only; runs under `python -I`; Windows first, nothing that breaks macOS or Linux.
- Files are UTF-8 without BOM, written to a temporary file and then moved into place.
- Journal root: `--journal`, else `KIONJO_JOURNAL`, else `<user home>/KionjoJournal`. Cards in `<journal>/cards/`,
  pending notes in `<journal>/pending/`. Neither ever holds an `entry.json`.
- A step is always `Draft`. The tool never sets `Posted`, `posted` or `postedUrl` on a step.
- Buffer's upload limit: 100 MB = 104857600 bytes a file.
- "Real work" threshold: 10, setting `KIONJO_WORK_THRESHOLD`.
- A hook that fails stays silent and exits 0.
- Never change a timeline the person made or touched.
- No studio names, accounts or projects in the package. No tests against a real journal.

## Review Focus

1. A path like `D:\new\take.mp4` in broken JSON: `\n` and `\t` are valid escapes, so a naive fix corrupts it silently.
2. Two steps on the same day with the same title from different sessions: neither may overwrite the other.
3. Text with Swahili, emoji or curly quotes piped through a Windows console: must arrive unchanged.
4. A transcript that is half written, huge or gone: no crash, no nagging, no lost step.
5. A very long timeline whose bit rate would be too low to look good: refuse with the reason, do not export mush.

---

### Task 1: Steps and projects

**Files:** Create `Tools~/kionjo_journal.py`, `Tools~/test_kionjo_journal.py`

**Produces:** `JournalError`; `journal_root(arg=None) -> Path`; `read_json(path)`; `write_json(path, data)`;
`slug(text) -> str` (same rules as `KionjoJournal.Slug`); `resolve_project(root, name) -> (name, confirmed, closest)`;
`write_step(root, step, session_id=None, measured=None, today=None) -> (folder, warnings)`;
`steps(root) -> (list, warnings)`; `story_steps(root, project, feature) -> list`

- [ ] Tests: slug matches the C# examples; a step without `feature`, `project` or `title` is refused; backslash paths
  become `/`; plain-path media become objects; "garden mr" finds "Garden-MR"; an unknown project is written, returned as a
  warning and stored unconfirmed; same session and feature updates the same folder and unions `media` and `decisions`;
  another session gets `-2`; `Posted` is forced to `Draft`; an older step's pending capture moves to the new step and is
  marked `dropped` there; unknown fields survive.
- [ ] See them fail, implement, see them pass, commit.

### Task 2: Story cards, check and digest

**Files:** Modify both files of Task 1

**Consumes:** Task 1. **Produces:** `card_path(root, project, feature) -> Path`; `load_card(root, project, feature)`;
`save_card(root, card)`; `change_card(root, project, feature, **changes) -> card`; `check(card) -> [problem]`;
`stories(root) -> [summary]`; `used_references(root) -> [reference]`; `digest(root, month) -> str`

- [ ] Tests: ideas keep the person's text verbatim; a fact or reference needs an http(s) link; references are
  five at most, 45 words each, say whether they were seen, and are listed with their post's numbers once used; `skipped` needs a reason; `ready` is
  refused while `check` reports problems; `check` names each missing part (an idea from each side, a picked
  reference, `leaveOut` reviewed, a platform, an export per platform, a file over 100 MB); a text card needs no export; the digest
  lists only skipped stories with a step in that month.
- [ ] See them fail, implement, see them pass, commit.

### Task 3: Repair

**Files:** Modify both files of Task 1

**Produces:** `fix_json(text) -> (data, how)`; `propose(root) -> mapping`; `repair(root, mapping, apply=False) -> [change]`

- [ ] Tests: broken Windows paths are fixed, including `D:\new\take.mp4`; without `apply` nothing on disk changes; with it,
  a dated backup exists first and holds the originals; a byte order mark is removed; `propose` lists steps with no
  project or feature and project names that look alike.
- [ ] See them fail, implement, see them pass, commit.

### Task 4: Hooks

**Files:** Create `Tools~/kionjo_hooks.py`, `Tools~/test_kionjo_hooks.py`

**Consumes:** Task 1. **Produces:** `measure(transcript) -> {minutes, prompts, edits, tools, sinceStep}`;
`on_stop(event, root) -> dict or None`; `on_end(event, root)`; `on_start(event, root) -> dict or None`;
`install(settings_path, apply=False) -> str`

- [ ] Tests, on recorded lines: counts edits, tool actions and shell commands that write, not ones that read; counting
  restarts after a step is written; subagent lines are ignored; broken lines are skipped; stop asks once, and is silent
  under the threshold and when `stop_hook_active`; end leaves a note only when work is unrecorded; start reports notes for
  this folder only and drops notes whose transcript is gone; a step clears its note; install keeps existing hooks, is safe
  to run twice, and writes only with `apply`.
- [ ] Tune the shell-command rule on real transcripts, read only.
- [ ] See them fail, implement, see them pass, commit.

### Task 5: Lay, answer and export

**Files:** Modify `Tools~/kionjo_resolve.py`, `Tools~/test_kionjo_resolve.py`

**Consumes:** `kionjo_journal` (Tasks 1 and 2). **Produces:** `lay(resolve, root, project, feature, idea="", picks=None,
landscape=False, switch=False)`; `answer(resolve, root, project, feature, timeline=None, idea="")`;
`export(resolve, root, project, feature, platform, timeline=None)`; `bit_rate(seconds) -> int` (kb/s)

- [ ] Tests: clips land in step order with the right source frames at 30 and 36 fps; picks override the media list; a
  missing file is reported, not fatal; another open project is refused without `--switch`; the person's timeline is
  untouched by `answer` and the copy is on the card; bit rate keeps any length under 100 MB and refuses when it would fall
  under 1500 kb/s; export refuses when the heavy lock is held, and always releases its own.
- [ ] See them fail, implement, see them pass, commit.
- [ ] Live smoke test in Resolve, on a scratch journal. Correct the code to what Resolve really does.

### Task 6: Unity, guide and changelog

**Files:** Modify `Tests/Editor/JournalTests.cs`, `Documentation~/AgentGuide.md`, `CHANGELOG.md`

- [ ] Test `LoadAll_IgnoresCardsAndPending_KeepsSession`: a journal with `cards/x.json`, `pending/y.json` and a step with
  a `session` block loads one entry, no warnings, and keeps `session` after a save.
- [ ] Guide: a "Stories" section with the seven steps of making a post together, the commands, and the Buffer rules (drafts
  only until the person says go).
- [ ] Run every Python test and the Unity suite. Commit.

### Task 7: Trial, review and report

- [ ] First cut of one real story, laid out in its own Resolve project from a scratch copy of the journal.
- [ ] A repair mapping proposed for the real journal, not applied.
- [ ] A fresh review of the whole branch; fix what it finds.
- [ ] Report: what works, what was measured, what waits for the person.
