# Kionjo Stories: design

Status: draft for the maintainer's approval, 2026-12-22. Extends the journal (`Kionjo-Posts-Design.md`,
`Kionjo-Progress-Design.md`) beyond Unity, and uses the Resolve bridge (`Kionjo-Resolve-Design.md`).

## 1. Intent and why

Work happens in many tools (Unity, Blender, Resolve, the web), mostly with an AI agent alongside. The steps,
decisions and pivots are the story worth sharing, and nobody wants to stop working to write them down.
A real journal of 110 entries in five weeks showed where it breaks today:

- Capture depends on the agent remembering an instruction. Entries came out uneven: 17 name no project, the
  same project goes by two names, 2 files are not valid JSON, and only 5 use `feature`, the field that ties
  the steps of one thing together.
- 11 post folders were made and none was finished. The stall is the finishing step, not the material.

Kionjo Stories makes capture automatic, groups steps into stories, and carries a story through an edit in
Resolve to a published post. The person and the agent make it **together**: a post holds ideas from both,
and the person, who is a creator too, gets better at making content with each one.

## 2. Goals

- An agent session that did real work leaves a journal step, whichever tool it worked in, without being asked.
- The steps of one thing read as one story, with its pivots.
- Either side can start a post, and either side can shape the edit. Nothing the other did is overwritten.
- No post goes out without an idea from the person and one from the agent.
- Every post is made from **technique and intuition together**. The agent goes out for real references that match this
  idea at this moment (posts, creators, tutorials, how-tos), ranks them, and says why each works and what to borrow. The
  person picks, and gets better as a creator along the way. It is short enough to read between other work.
- A finished story reaches each platform as a draft with its own caption and its own export; the person says go.
- What was published, and how it did, comes back to the journal.

## 3. Non-goals and anti-goals

- Not a scheduler or a social media client. Buffer does that.
- Not a capture tool for solo work with no agent present. It may come later.
- Trailers do not change: the storyboard stays the master and the Cut keeps rendering them.
- Anti-goal: the agent publishing on its own. A published post cannot be unsent.
- Anti-goal: the agent writing the person's idea for them. Their words are stored as they gave them.
- Anti-goal: learning that feels like homework. Five references at most, at the moment they are used.
- Anti-goal: a hook that nags or slows normal work.
- Anti-goal: anything studio-specific (names, accounts, projects) in this public package.

## 4. Constraints

- The journal is one folder per machine, read by Unity. Fields Unity does not know survive its saves, and a
  folder without an `entry.json` is ignored, so stories can live in `<journal>/cards/`.
- Buffer is reached through its connector, which only an agent can call. A script cannot.
- Through that connector an agent can add ideas but not edit or move them. Post drafts can be edited.
- Buffer uploads stop at 100 MB a file. The free plan allows 3 channels and 10 scheduled posts.
- Resolve must be running, and scripting needs Resolve Studio.
- Resolve can create a timeline from loose clips, make subtitles from audio and render with a set bit rate
  (confirmed in the 21.1.2 scripting stubs; not yet exercised).
- Tools are Python, standard library only, run with `python -I`, like `kionjo_resolve.py`. Windows first;
  nothing may break macOS or Linux.

## 5. Approaches

| | Approach | Trade-off |
|---|---|---|
| **A** | **A small tool outside Unity, plus a playbook for agents** | Works from any tool, checks what is written, testable. One more piece of code to maintain. **Chosen.** |
| B | Grow the Posts tab in Unity | Already has screens and a post builder, but Unity must be open for every post, even a Blender one. |
| C | A playbook only, no code | Starts at once, but relies on agents following instructions, which is what produced the uneven entries. |

## 6. The design

### 6.1 Steps and stories

A **step** stays what it is today: one `entry.json`. Steps are kept, not merged, because the pivots between
them are the story. A **story** is every step that shares a `project` and `feature`, plus one card:
`<journal>/cards/<project>--<feature>.json`.

| Card field | Meaning |
|---|---|
| `project`, `feature`, `title` | Which story this is |
| `status` | `open`, `making`, `ready`, `posted` or `skipped` (with `skipReason`) |
| `platforms` | Where this story is going: any of the channels connected in Buffer. Not every story goes to all |
| `qualifies` | Which post rules (6.4) it meets, each with a one-line reason |
| `ideas` | `{ by: person or agent, when, text }`, in order. The person's text is verbatim |
| `references` | Best first: `{ kind: example or tutorial, who, url, why, borrow, seen, when, use }`. `seen` is false when the agent only read about it; `use` marks what the person picked |
| `facts` | `{ claim, url, checked }`: only when the post makes a claim, with the date the source was read |
| `leaveOut` | What must not be public (prices, deal terms, other people's work), reviewed by the person |
| `timelines` | Resolve timelines made for this story, by unique id |
| `exports` | Final files, one per platform |
| `posts` | `{ platform, bufferId, url, sentAt, numbers }` |

The journal holds the truth. Buffer and Resolve show it or feed it.

### 6.2 The tool: `Tools~/kionjo_journal.py`

- `step`: reads a step as JSON, checks it, fixes path slashes, writes it safely (temporary file, then move).
  Refuses a missing `feature`. **One session, one step per feature:** run again in the same session, it updates
  that step instead of adding another, so a long session ends up recorded by its outcome, not its opening.
  An unknown project never blocks capture: the step is written, the closest known names are listed, and the new
  name waits in `projects.json` as unconfirmed until the person accepts it or maps it to an existing one.
  In Kionjo a newer step of a feature drops the older one's pending captures; `step` first moves those requests
  to the new step, so automatic steps never lose a queued capture.
- `projects`: the list of project names and their aliases (`<journal>/projects.json`); adding one is explicit.
- `stories`: every story with its status, step count, and which post rules (6.4) it meets.
- `card`: adds an idea, fact, export or post to a card, or marks the reference the person picked.
- `refs`: sets a story's references, at most five and 45 words each. Alone, it lists every reference borrowed from so
  far and how its post did, so what works for this person becomes visible.
- `check`: says whether a story may go out (6.5).
- `repair`: one-time clean-up of an existing journal. Broken JSON is fixed by the script. Project names and
  missing features cannot be guessed safely, so an agent proposes a mapping file and the person approves it.
  `repair` shows every change first and writes only with `--apply`, after copying the journal to a dated backup.

### 6.3 Capture without being asked

Hooks for Claude Code, installed by the person with one command that shows the settings change first.
Other agents can call `step` themselves.

Per the Claude Code hooks documentation (read 2026-12-22), a hook at session end cannot make the agent do
anything, and the "stop" hook fires after every reply, not once per session. So there are two:

- **Ask once, while it is fresh** (stop hook). After a reply, if the session has done real work and written no
  step, it asks the agent once to write one. It never asks twice in a session and stays silent in sessions that
  only talked or read.
- **Safety net** (session end, then the next session start). If a session closes with real work done since its last
  step was written, or with no step at all, the end hook adds it to `<journal>/pending/`: session id, folder, transcript path, time. The next session
  started in that folder is told about it, and the agent writes or updates the step from the transcript. The end hook must
  finish within its short time limit, so it only writes that note.

"Real work" is a count of actions that change something (file edits and writes; Blender, Resolve or Unity
actions), with a threshold in one setting. It starts at 10 and is tuned from real sessions.
If a hook fails for any reason, it stays silent and lets the session continue. The transcript format is not
documented as stable, so everything that reads it must tolerate surprises.

- **Measured, not typed.** Each step gets a `session` block from the transcript: minutes, prompts, edits and
  tools used. If the transcript cannot be read, the block is left out and the step is still written.

### 6.4 Which stories become posts

A story qualifies with at least one of:

1. **A visible before and after**, with its arc complete.
2. **A pivot with a reason**: something was rejected, and the step says why.
3. **A milestone**: shipped, shown in public, or stage `complete`.

It waits while it is still changing. Plumbing with nothing to look at is skipped. Skipped stories go into a
**devlog digest**: `stories --digest <month>` gathers them, and the agent drafts one text post.

The agent judges, because no field can tell a pivot from a small change. It records its verdict and reason on the
card (`qualifies`), the tool lists them, and the two collaborators choose.

The digest is a post like any other and has its own card: ideas from both sides and a reference.
It is text only, so `check` does not ask it for an export.

### 6.5 Making a post together

1. **Spark.** Either side adds the first idea.
2. **Look.** The agent searches afresh for this idea, never from an old list: work with a similar subject, format or
   technique, and how-tos for what the edit needs. It ranks them by how well they fit and how well they were received,
   and says why each works and what to borrow. The person picks. Borrow the technique, never the content.
3. **Answer.** The other adds to it, changes it or argues with it. The agent says so when an idea
   is weak.
4. **Cut.** Either side lays out the first timeline. When it is the agent, the cut is complete, not a pile of
   clips: the moments chosen by looking at the footage (and saved as in and out points), a hook title,
   subtitles, the brand elements and a music bed the person can swap.
5. **Trade.** The person moves clips or leaves markers. The agent reads them, duplicates the person's timeline and
   works in the copy, so their titles, transitions, grades and sound all carry over.
6. **Words.** The agent drafts a caption per platform; the person puts it in their voice.
7. **Go.** The person says publish.

`check` passes only when the card has an idea from each side, a reference the person picked, a reviewed `leaveOut`, and an export under 100 MB for each platform the card lists. It cannot stop an agent that ignores it, so the
playbook makes it a required step before Buffer.

### 6.6 Resolve, from any story

Additions to `kionjo_resolve.py`:

- `lay <card>`: a new timeline from the story's media, in step order, using each item's in and out points.
  One Resolve project per story, vertical or landscape. Clips are tagged with their step.
- `answer <timeline>`: duplicates a timeline under the next name and records it on the card. The agent edits only
  the copy.
- `pull` and `notes` work on these timelines too, compared with what `lay` made.
- `export <card> --platform <name>`: renders the chosen timeline, with a bit rate worked out from its length
  so the file stays under 100 MB. It takes the heavy-work lock and checks free memory first.

For stories Resolve is the renderer, which is mode a of the bridge design. The rule stands: Kionjo never
changes a timeline the person made or touched.

`lay` places clips; the agent adds titles, subtitles and music through Resolve's scripting. The trial decides which
of those steps are worth automating, and whether the brand kit and hook cards from Kionjo Posts are reused.

### 6.7 Buffer, through the agent

- A qualifying story may be added to the Buffer ideas board, with its title and hooks. Ideas the person puts
  there are read as sparks.
- Each platform gets its own **draft** post: its export, its caption, a proposed date.
- When the person says go, the agent schedules that draft. Nothing is scheduled or shared before that.
- Later the agent reads the sent post back and writes its link and numbers to the card. In one or two lines it tells the
  person whether what they borrowed seems to have helped. One post proves little, and it says so.

### 6.8 The playbook

A "Stories" section in `AgentGuide.md` holds the general steps. A person's own accounts, voice and habits stay
in their private notes. CapCut stays an optional handoff in the package; Resolve becomes the default route here.

## 7. Order of work

0. **Trial.** One real story, by hand, with today's tools. Throwaway. It tests 6.5 to 6.7 and this document is
   corrected from it.
1. **Capture**: `kionjo_journal.py`, the hooks, `repair`.
2. **Resolve from a story**: `lay`, `answer` and `export`.
3. **Buffer and the playbook**, including the digest.

Each phase is useful alone and gets its own plan.

## 8. How we know it works

- Two weeks after phase 1: every working session has a step, no step lacks a project, no file is broken.
- After phase 3: one story every two weeks is published, each with an idea from both sides.
- The person can name something they now do differently because of a reference.

## 9. Tests

- Python unit tests for every verb, on temporary folders; the real journal is never touched by a test.
- Hooks tested with recorded inputs, including a transcript that cannot be read.
- `lay` and `export` tested against fake Resolve objects, then one live smoke test.
- One Unity test: a journal with a `cards` folder and `session` blocks loads and saves without loss.

## 10. Left to the builder

File layout, function names, exact messages, and the wording of the hook's request.

## Addendum, 2026-12-24: one install for anyone, one journal on several computers

- **The repository is the plugin.** `.claude-plugin/` at the root, with paths into `Tools~`, so the guide and the recipes
  come along. A plugin inside `Tools~` would have left them behind or needed copies. There is no `version` in
  `plugin.json`: every commit is an update, and nothing has to be kept in step with `package.json`.
- **Buffer is connected by setup, not bundled.** A bundled server takes the place of a connector the person already has
  and asks them to sign in again.
- **Closing hooks return at once.** Claude Code gives a plugin's closing hooks about a second and a half, so `end` hands
  its event to a separate process.
- **Sync is git.** History, privacy and sign in are already solved there. Notes about sessions (`pending/`) stay on the
  computer they ran on. Files are never merged line by line; only the project list, and a card one side left empty, are
  put together without asking.
