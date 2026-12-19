# Kionjo Resolve bridge: design

Status: approved by the maintainer 2026-12-20; corrected the same day after a live spike (4, 6.3, 9). Builds on the Cut (`Editor/Cut`), which already
writes a Final Cut 7 XML of every draft.

## 1. Intent and why

A trailer is shaped over many rounds between the person and an AI agent. The rounds that cost the most are
the ones words carry badly: pace, shot order, and picking the exact moment of a take. Kilwa's progress
trailer (v01 to v05, 21 drafts) is the worked example: "very rushed" pace, the helm shot placed before any
sailing, the agent picking the wrong part of a hand sweep twice. A person fixes each of these in seconds
with their hands on a timeline.

The bridge makes a DaVinci Resolve timeline a shared surface. Either side can start: the agent lays out one
or more timelines in a Resolve project (one per idea), or the person starts and drops in clips. The person
edits directly; the agent reads the edit back exactly (order, trims, markers with notes, the clips the
person has selected) and continues from it. Fewer rounds, fewer tokens, and the person's intent arrives
undistorted.

## 2. Goals

- `push`: a Kionjo draft becomes a named timeline in a Resolve project, every clip tagged with its shot, the
  whole takes in the media pool so the person can pull in a different moment.
- `pull`: any timeline in the project (made by Kionjo or by the person) becomes a structured edit file: clips
  in film order with source, in and out in the source's own frames and seconds, track, enabled state,
  markers and notes, selection; plus a short readable diff against what Kionjo pushed.
- `notes`: the person's markers and current selection, fast, so "this one" in a prompt is unambiguous.
- Several timelines per project, side by side, each an idea; nothing the person did is ever overwritten.
- Works for any Kionjo project, any agent vendor, with or without Unity running.

## 3. Non-goals and anti-goals

- Not a renderer in phase 1. The Kionjo Cut keeps rendering the film: grades, burned captions and cards,
  push-ins, ducking, loudness, the 4K, 9:16 and language deliveries. Resolve is the sketchpad (mode b).
- Not a general Resolve automation library. Only what the round trip needs.
- Anti-goal: the agent changing a timeline the person has edited. Their work is never touched in place.
- Anti-goal: an edit read back at the wrong frame (the 36 fps lesson, 4). A pull that cannot be trusted to
  the frame reports what it could not resolve instead of guessing.
- Anti-goal: anything studio-specific in this public package (names, paths, the Kilwa project).

## 4. Constraints

- DaVinci Resolve Studio 21.1.2 on the maintainer's machine, with Blackmagic's MCP server (`ResolveMCP.exe`,
  registered in Claude Code as `davinci-resolve`). Scripting is Studio-only from 21.1. The bridge is
  optional: Kionjo works fully without Resolve.
- Resolve must be running; the API sees the current project and its timelines.
- Frames are absolute and include the timeline start timecode (usually 01:00:00:00); read it with
  `GetStartFrame()`. Each source keeps its own rate: headset captures are 36 fps, renders 30 fps.
- Measured on Resolve 21.1.2 (spike, 2026-12-20): Resolve reads an FCP7 clipitem's in and out at the
  sequence rate, whatever rate the clip declares. Kionjo's writer already counts them that way, and a 36 fps
  headset clip with a 10.0 s in point lands on source frame 360 exactly. A per-clip rate would shift it to
  12.0 s. The writer stays as it is; a regression test pins it. (Resolve's own XML exports do count in the
  clip's rate, which is what Kilwa's reader handles.)
- Windows first; nothing may break macOS or Linux. Python is already an optional Kionjo tool language
  (`Tools~/kionjo_words.py`).

## 5. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **1** | **A bridge script in the package** (`Tools~/kionjo_resolve.py`) with fixed verbs, used by agents and later by the Cut tab | Same steps every round, no tokens re-deriving the mapping, testable. A real piece of code to maintain. **Chosen** (maintainer, 2026-12-20). |
| 2 | No code: the agent writes ad hoc Resolve scripts through the MCP each session | Starts now, but every session re-learns the mapping and makes its own mistakes: the token cost this exists to cut. Kept for spikes only. |
| 3 | Files only: fixed XML writer plus Kilwa's `resolve_timeline.py` reader, the person imports and exports by hand | Works with free Resolve and Premiere, Resolve need not run. Two menu trips per round, no selection, picture track only. Kept as the fallback the rate fix restores. |

## 6. The design

### 6.1 Who holds the truth

A setting, not a structure. In **mode b** (phase 1) the Kionjo storyboard is the master: Resolve timelines
are sketches whose decisions flow back into the storyboard. In **mode a** (later) a Resolve timeline is the
master and Resolve renders. The bridge only converts in both directions and never assumes which side wins,
so mode a is a later switch, not a rewrite.

### 6.2 Project and timelines

- One Resolve project per storyboard, named after the storyboard title; `push` creates it if missing and
  never touches other projects.
- Media pool: a bin `Kionjo/<draft>` per push, and `Kionjo/Takes` with the whole source files.
- A timeline per idea. Kionjo names its own timelines `K <draft><letter> <idea>` (for example
  `K d22a pace by place`); the person names theirs however they like.
- **Single writer.** In phase 1 Kionjo only ever creates timelines; it never changes one that exists.
  Kionjo keeps a ledger of every timeline it created: Resolve's unique id, the draft, a copy of the pushed
  `timeline.json`, and a fingerprint of the items. Phase 2 adds editing in place, and then the rule holds:
  if a timeline's items no longer match the fingerprint, the person has touched it, so Kionjo duplicates it
  (`DuplicateTimeline`) and edits the copy.
- **Continuing from the person's work** in phase 1 goes through the storyboard, which mode b makes the
  master: `pull` the person's timeline, the agent applies the edit to the storyboard (6.6), the Cut makes
  a new draft, and `push` lays it out as a new timeline next to theirs. This holds whether the person
  started from a Kionjo timeline or from clips of their own (their clips come back as **new**, 6.3).

### 6.3 Shot identity

Every clip `push` places carries its shot in a clip marker whose `customData` holds
`kionjo:shot=<shot id>;label=<label>;draft=<draft>`. Clip names cannot carry it: the import names timeline
items after their files, and the API has no call to rename one (measured). `pull` reads the tag first; a clip
without one (dragged in by the person) is matched by source file and overlap with a pushed clip, and if
none fits it is reported as **new** with its source, in and out.

### 6.4 Markers are notes

- The person's markers, on the timeline or on a clip, any colour, are notes. `pull` and `notes` return each
  with its time, the clip and shot under it, colour, name and note text.
- Kionjo's own markers use one colour and `customData` starting `kionjo:`, so the two never mix. Kionjo uses
  them to say what it changed in a timeline it made, and why.

### 6.5 Verbs

`kionjo_resolve.py push <draft folder> [--idea "pace by place"]`
1. Reads the draft's XML (with the rate fix) and a new sidecar `timeline.json` the Cut writes next to it:
   every segment with shot id, code, label, kind, source path, source rate, source in, duration, film
   start, and card or caption lines.
2. Imports the XML as a new timeline (`ImportTimelineFromFile`), names it, stamps the shot tags (6.3),
   imports the draft's subtitles as a subtitle track for reference, and records the ledger entry.

`kionjo_resolve.py pull [<timeline name>]` (default: the current timeline)
1. Reads every video and audio track through the API: per clip the shot tag, source path, in and out in the
   source's own frames and in seconds, film start and end, track, enabled, name and colour.
2. Reads markers and selection, and exports the same timeline to OTIO alongside, for what the API cannot see
   (transitions, speed changes).
3. Writes `Kionjo/cut/from-resolve/<timeline>-<yyyymmdd-hhmm>.edit.json` and prints the diff: moved,
   trimmed (old and new in/out), added, removed, disabled, and notes by shot.

**What the diff compares against:** the pushed plan of the draft named in the clips' shot tags, from the
ledger copy (so a storyboard regenerated since does not shift the baseline). This covers Kionjo's
timelines, the person's edits of them, and their own duplicates of them, since tags travel with the clips.
A timeline with no tagged clips gets no diff, only the listing.

**Audio** is read and listed in `edit.json`, but the diff covers picture only in phase 1: music, voice and
sound effects stay owned by the Kionjo cut in mode b.

`push` needs a full draft (XML plus `timeline.json`). If the Cut can only write the XML after every ffmpeg
step succeeds, the builder adds a plan-only mode that writes the XML and sidecar without rendering.

`kionjo_resolve.py notes` prints markers and selection only.

The script connects to the running Resolve through Blackmagic's scripting module. Its functions take a
`resolve` object, so an agent can also run them through the MCP's `run_script_unsafe`.

### 6.6 Applying an edit (mode b)

Phase 1 stops at the edit file and diff; the agent applies it to wherever the storyboard comes from. Kilwa's
storyboard is generated by `make_storyboard_progress.py`, so writing straight into the asset would be
undone by the next regeneration; the agent edits the generator instead. A Kionjo command that applies an
edit file to a hand-made storyboard asset comes in phase 2.

## 7. Phases

1. A regression test pinning the XML's in and out at the sequence rate, the `timeline.json` sidecar, and
   `kionjo_resolve.py` with push, pull and notes. Python tests against a fake Resolve object; the C# parts
   tested in EditMode. Acceptance: a fresh draft of Kilwa's progress trailer (cut from the current
   storyboard; the hand-patched draft21w has no sidecar) is pushed; the person trims the hand sweep and
   moves two shots; `pull` reports both, the 36 fps trim correct to one frame, with their markers.
2. Editing existing timelines through the API (duplicate, then change the copy, 6.2); `kionjo apply-edit`
   for storyboard assets; Push and Pull buttons in the Cut tab; OTIO parsed for transitions and speed.
3. Mode a (Resolve renders) and timeline templates, joining the trailer templates idea (review-0.3.0.md).

## 8. Calls made in design (for review)

- Resolve is optional; no Kionjo feature requires it.
- Push reuses the existing XML writer, unchanged, instead of building timelines clip by clip through the API;
  one code path, and the files fallback stays tested.
- Single-writer by fingerprint, not by naming rules the person must follow.
- Shot identity by clip marker `customData` plus the clip name, with a source-and-overlap fallback.
- Pull writes files under `Kionjo/cut/from-resolve/`, the folder Kilwa's reader already uses.
- Applying edits to storyboards waits for phase 2 (6.6).
- Phase 1 only creates timelines; "you continue from my edit" runs through the storyboard and a new draft.
- The diff baseline is the ledger's copy of the pushed plan; audio is listed but not diffed in phase 1.
- Acceptance uses a fresh Kilwa draft, not the hand-patched draft21w.

## 9. Left to the builder

- Settled by the spike: an outside Python 3.12 connects with no preference change; the scripting module is
  found through `RESOLVE_SCRIPT_API`/`RESOLVE_SCRIPT_LIB`; the source rate is the media pool item's `FPS`
  property; `GetSourceStartFrame`/`GetSourceEndFrame` count in the source's own frames (end exclusive);
  an imported XML timeline starts at frame 0; OTIO export and clip markers with `customData` work.
- Settled in the final review (live, 2026-12-20): timeline marker ids count from the timeline start; clip marker ids
  count timeline-rate frames from the start of the source media; `AddMarker` refuses an empty name. Trims are diffed
  against the frames Resolve holds right after the push (the XML rounds in points to sequence frames).
- Whether a subtitle track can be imported by script; skip subtitles if not. (Phase 1 skips them.)
- Fingerprint contents and the ledger's location.
- The exact `edit.json` field names, documented in `AgentGuide.md`.
