# Kionjo Resolve bridge, phase 1: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `push` a Kionjo draft into DaVinci Resolve as a tagged timeline, and `pull` any timeline back as an edit file with a diff, so the person can edit by hand and the agent reads it exactly.

**Architecture:** The Cut writes a `<draft>.timeline.json` sidecar next to its existing FCP7 XML. A stdlib-only Python tool, `Tools~/kionjo_resolve.py`, imports that XML through Resolve's scripting API, stamps every clip with a shot marker, and keeps a ledger; `pull` reads timelines back through the API into `edit.json` and diffs them against the ledger's copy of the pushed sidecar. Pure logic (reading, diffing, fingerprinting) takes duck-typed Resolve objects so it is tested with fakes.

**Tech Stack:** Unity 6000.0 C# (EditMode NUnit), Python 3.9+ stdlib (`unittest`), DaVinci Resolve Studio 21.1.2 scripting API.

**Spec:** `Documentation~/Design/Kionjo-Resolve-Design.md` (approved and corrected 2026-12-20). Read it first.

## Global Constraints

- Resolve is optional: no Kionjo C# code references Resolve; Kionjo works fully without it.
- Mode b: the storyboard is the master; phase 1 never changes a timeline that already exists.
- The FCP7 writer stays unchanged: Resolve reads clipitem in/out at the sequence rate (measured).
- Shot identity lives in a clip marker: color `Cream`, name `kionjo`, `customData` `kionjo:shot=<id>;label=<label>;draft=<draft>`. Markers whose `customData` does not start with `kionjo:` are the person's.
- Kionjo timeline names: `K <draftShort><letter> <idea>`, `draftShort` = `d` + the draft folder name after `draft` (`draft22` -> `d22`, `draft21w` -> `d21w`), letter = first of `a`..`z` unused for that draftShort. The idea part is omitted when empty.
- Files: sidecar `<cut folder>/<OutputName without .mp4>.timeline.json`; ledger `<Kionjo folder>/cut/resolve-ledger.json`; pulls `<Kionjo folder>/cut/from-resolve/<timeline>-<yyyymmdd-hhmm>.edit.json` plus `.otio` beside it. Timeline names are made filename-safe by replacing `\/:*?"<>|` with `_`.
- Public MIT package: no studio, project or person names in code, tests or docs.
- Python: stdlib only; must run under `python -I` (it sets up its own module path).
- Commits: plain messages, no AI attribution lines (maintainer's rule).
- Unity runs: check free memory first; note `Get-Process Unity` PIDs before, close any editor you started, confirm the PID is gone.

## Review Focus

1. A timeline the person made from scratch starts at 01:00:00:00 (frame 108000 at 30 fps): film times must still count from 0 s. Test in Task 2.
2. Titles, Text+, generators and adjustment clips have no media pool item: listed with `kind` `title`, never a crash. Test in Task 2.
3. The person duplicates a clip, so one shot appears twice: both listed, the diff says so. Test in Task 2.
4. Another project is open in Resolve when `push` runs: refuse without `--switch`, naming both projects, so the person's open work is never switched away. Test in Task 3.
5. A marker on a 36 fps clip and a marker on the timeline both land on the right film second and shot. Pinned with fakes in Task 2, confirmed live in Task 4.

---

### Task 1: Timeline sidecar from the Cut

**Files:**
- Create: `Editor/Cut/TimelineSidecar.cs`
- Modify: `Editor/Cut/CutJob.cs:76-78` (write the sidecar right after the XML; add `public string OutputSidecar`)
- Test: `Tests/Editor/TimelineSidecarTests.cs` (new), `Tests/Editor/Tier2Tests.cs` (`Fcp7XmlWriterTests`), the existing `CutJobTests` test that checks `OutputXml`

**Interfaces:**
- Produces: JSON file consumed by Task 2/3, shape:
  `{ "draft": "draft22", "baseName": "Trailer", "fps": 30, "width": 1280, "height": 720, "totalSeconds": 13.5, "segments": [ { "label": "02_S01", "shotId": "...", "kind": "Video", "source": "D:/T/S03_take06.mp4", "sourceIn": 0.5, "duration": 6.0, "filmStart": 7.5, "lines": [] } ] }`
  `kind` is the `SegmentKind` name. For non-Video segments `source` is the seg file the XML points at: `Path.Combine(cutFolder, CutCommandBuilder.SegmentFile(s))`, and `sourceIn` is 0.
- C#: `[Serializable] public sealed class TimelineSidecar` (fields as above, `List<SidecarSegment> segments`), `[Serializable] public sealed class SidecarSegment`, `public static TimelineSidecar TimelineSidecar.From(CutPlan plan, string draftName, string cutFolder)`, `public string ToJson()` (`JsonUtility.ToJson(this, true)`).

- [ ] **Step 1: Write the failing tests**
  - `TimelineSidecarTests.From_ListsSegmentsInFilmOrder_WithShotIds`: using a plan like `Fcp7XmlWriterTests.Plan()` with `ShotId`s set, assert 2 segments, labels `01_C01`, `02_S01`, kinds `Black`, `Video`, second `source` `D:/T/S03_take06.mp4`, `sourceIn` 0.5, `filmStart` 7.5, `shotId` as set; `totalSeconds` 13.5; `draft` `draft01`.
  - `TimelineSidecarTests.Card_Source_IsSegFile`: first segment `source` ends with `seg/01_C01.mp4` (normalise slashes before asserting).
  - `TimelineSidecarTests.Json_RoundTrips`: `JsonUtility.FromJson<TimelineSidecar>(s.ToJson())` keeps labels and numbers.
  - `Fcp7XmlWriterTests.InOut_CountAtSequenceRate_ResolveReadsThemSo`: the video clipitem's `rate/timebase` is `30`; comment cites the 2026-12-20 Resolve 21.1.2 measurement (a declared 36 fps rate shifts a 10 s in point to 12 s).
  - In the `CutJobTests` test that asserts `OutputXml` exists, also assert `File.Exists(job.OutputSidecar)` and that it parses with `JsonUtility`.
- [ ] **Step 2: Run EditMode tests in `Kionjo-TestProject` with the `unity` CLI** (unity:unity-cli skill). Expected: the new tests fail to compile (`TimelineSidecar` missing); the Fcp7 test may already pass (it pins existing behaviour).
- [ ] **Step 3: Implement `TimelineSidecar` and the `CutJob` write** (UTF-8 without BOM, like the XML).
- [ ] **Step 4: Run EditMode tests.** Expected: all pass, none of the earlier ones newly failing. Close the editor you started.
- [ ] **Step 5: Commit** `git add Editor/Cut/TimelineSidecar.cs* Editor/Cut/CutJob.cs Tests/Editor/TimelineSidecarTests.cs* Tests/Editor/Tier2Tests.cs Tests/Editor/CutJobTests.cs` (include the `.meta` files Unity generated) `git commit -m "Cut writes a timeline.json sidecar beside the FCP7 XML; pin XML in/out at the sequence rate"`

### Task 2: Reading and diffing a timeline (pure Python)

**Files:**
- Create: `Tools~/kionjo_resolve.py` (this task: the pure functions only)
- Create: `Tools~/test_kionjo_resolve.py` (fakes + tests)

**Interfaces:**
- Consumes: the sidecar dict (Task 1 shape).
- Produces:
  - `parse_tag(custom_data: str) -> dict | None`: `"kionjo:shot=a;label=02_S01;draft=draft22"` -> `{"shot": "a", "label": "02_S01", "draft": "draft22"}`; `None` for anything not starting with `kionjo:`.
  - `make_tag(shot: str, label: str, draft: str) -> str`: the inverse.
  - `read_timeline(timeline) -> dict`: the edit model:
    `{ "timeline", "uid", "fps", "startFrame", "clips": [...], "markers": [...], "selection": [uid...] }`, each clip
    `{ "uid", "track": "video"|"audio", "trackIndex", "kind": "media"|"title", "name", "source", "sourceFps", "sourceIn", "sourceOut", "inSeconds", "outSeconds", "filmStart", "filmEnd", "enabled", "color", "tag" }`.
    Clips sorted by `(filmStart, track == "audio", trackIndex)`. `sourceIn`/`sourceOut` = `GetSourceStartFrame()`/`GetSourceEndFrame()` (source frames, end exclusive); seconds = frames / the media pool item's `FPS` clip property; film seconds = `(GetStart() - timeline.GetStartFrame()) / timeline fps` (timeline fps from `GetSetting("timelineFrameRate")`). `tag` = first clip marker that parses. `markers` = the person's markers only (timeline and clip markers), each `{ "at", "duration", "color", "name", "note", "clipUid", "shot" }` in film seconds; convert positions in one helper `_marker_film_seconds(...)` so a live correction is one edit. Timeline marker frame ids count from the timeline start; clip marker frame ids count from the clip's left edge in timeline frames (verify both live in Task 4). A timeline marker's `clipUid`/`shot` is the topmost enabled video clip under it.
  - `fingerprint(edit: dict) -> str`: sha1 hex of the sorted `(track, trackIndex, source, sourceIn, sourceOut, round(filmStart, 3), enabled)` tuples.
  - `diff(sidecar: dict, edit: dict) -> list[str]`: plain lines, in this order: `moved`, `trimmed`, `added`, `removed`, `disabled`, `twice`, `note`. Video clips only (audio is listed, never diffed). Match clips to segments by `tag.label`. Trimmed when in or out differs by more than half a source frame; line `trimmed: 02_S01 in 0.50 -> 1.25 s, out 6.50 -> 6.50 s`. Moved: the labels in film order vs pushed order; keep the longest common subsequence, every matched label outside it is moved (`moved: 04_S03 now 2nd (was 4th)`). `added: eye.mp4 10.00-12.00 s at 30.0 s` for untagged media clips; `removed: 05_S04`; `disabled: 02_S01`; `twice: 03_S02 appears 2 times`; `note 02_S01 @ 12.4 s [Blue] hold longer`.
- Fakes in the test file: `FakeTimeline`, `FakeItem`, `FakeMediaPoolItem` exposing exactly the methods named above plus `GetTrackCount`, `GetItemListInTrack`, `GetMarkers`, `GetSelectedClips`, `GetUniqueId`, `GetName`, `GetEnd`, `GetClipEnabled`, `GetClipColor`, `GetClipProperty`.

- [ ] **Step 1: Write the failing tests**
  - `test_tag_round_trip`; `test_parse_tag_ignores_person_data` (`"my note"` -> `None`).
  - `test_read_36fps_clip_seconds`: item with source frames 360-432, clip `FPS` `36.0`, timeline fps 30, start 60 -> `inSeconds` 10.0, `outSeconds` 12.0, `filmStart` 2.0.
  - `test_film_time_counts_from_timeline_start`: timeline start frame 108000, item start 108060 -> `filmStart` 2.0. (Review Focus 1)
  - `test_title_without_media_is_listed`: item whose `GetMediaPoolItem()` is `None` -> `kind` `title`, `source` `None`, no exception. (Review Focus 2)
  - `test_markers_split_person_from_kionjo_and_map_to_film`: a clip marker at clip frame 15 on a clip starting at film 2.0 s -> `at` 2.5; a timeline marker at frame 90 -> `at` 3.0 with that clip's `shot`; the Kionjo tag marker absent from `markers`. (Review Focus 5)
  - `test_diff_trim_move_add_remove_disable_note`: one fixture covering each line kind with exact expected strings.
  - `test_diff_shot_twice`: two clips tagged `03_S02` -> includes `twice: 03_S02 appears 2 times`. (Review Focus 3)
  - `test_fingerprint_changes_on_trim_only`: same edit -> same hash; one `sourceIn` +1 -> different.
- [ ] **Step 2: Run** `python -m unittest discover -s "Tools~" -p "test_kionjo_resolve.py" -v`. Expected: FAIL (`ImportError` / missing names).
- [ ] **Step 3: Implement the functions above in `Tools~/kionjo_resolve.py`** (module docstring: what it is, the three verbs, that Resolve Studio must be running).
- [ ] **Step 4: Run the same command.** Expected: all PASS.
- [ ] **Step 5: Commit** `git add "Tools~/kionjo_resolve.py" "Tools~/test_kionjo_resolve.py"` `git commit -m "kionjo_resolve: read a Resolve timeline into an edit model, diff it against a pushed sidecar"`

### Task 3: push, pull, notes and the CLI

**Files:**
- Modify: `Tools~/kionjo_resolve.py`
- Modify: `Tools~/test_kionjo_resolve.py`
- Modify: `Documentation~/AgentGuide.md` (new section "Resolve bridge": the three commands, `edit.json` fields from Task 2, the marker convention, mode b loop)
- Modify: `CHANGELOG.md` (Unreleased: the bridge, the sidecar)

**Interfaces:**
- Consumes: Task 1 sidecar, Task 2 functions.
- Produces:
  - `connect() -> resolve | None`: sets `RESOLVE_SCRIPT_API`/`RESOLVE_SCRIPT_LIB` defaults per platform when unset (Windows: `%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting` and `C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll`; macOS and Linux: Blackmagic's README defaults), appends `<api>/Modules` to `sys.path`, returns `DaVinciResolveScript.scriptapp("Resolve")`.
  - `timeline_name(existing: list[str], draft: str, idea: str) -> str` (the Global Constraints rule).
  - `push(resolve, draft_dir: Path, idea: str = "", switch: bool = False) -> dict`: finds the single `*.timeline.json` and its `.xml` in `draft_dir`; project = sidecar `baseName`. If the current project has that name, use it. Else if `switch` or the current project is named `Untitled Project` with no timelines, load it or create it. Else raise `BridgeError("Resolve has <current> open; push targets <baseName>. Save your work, then rerun with --switch.")`. Sets the current media pool folder to `Kionjo/<draft>` (creating it), imports with `ImportTimelineFromFile(xml, {"timelineName": name, "importSourceClips": True})`, stamps each video track 1 item in film order with `AddMarker(0, "Cream", "kionjo", "", 1, make_tag(...))` from the sidecar segment at the same index (if the counts differ, match by `filmStart` within one timeline frame and report unmatched items), appends `{project, timeline, uid, draft, pushedAt, fingerprint, sidecar}` to the ledger, returns that entry without `sidecar`.
  - `pull(resolve, kionjo_dir: Path, timeline: str | None = None) -> tuple[dict, list[str], Path]`: reads the named or current timeline, exports OTIO beside the edit file (`timeline.Export(path, resolve.EXPORT_OTIO, None)`; a failed export is a warning, not an error), writes `edit.json` (with `"project"` and `"pulledAt"` added), picks the baseline as the newest ledger entry whose `draft` equals the most common `tag.draft` among the clips, returns `(edit, diff lines or [], path)`. No tagged clips: empty diff.
  - `notes(resolve) -> dict`: `{"timeline", "markers", "selection"}` for the current timeline, nothing written.
  - CLI `python -I "Tools~/kionjo_resolve.py" push <draft dir> [--idea TEXT] [--switch]`, `pull [--timeline NAME] [--kionjo DIR]` (default `./Kionjo`), `notes`. Exit 2 with `Resolve is not running, or external scripting is off (Preferences > System > General > External scripting using: Local).` when `connect()` returns `None`; exit 1 with the message on `BridgeError`.

- [ ] **Step 1: Write the failing tests** (extend the fakes with `FakeResolve`, `FakeProjectManager`, `FakeProject`, `FakeMediaPool` that record calls; `ImportTimelineFromFile` returns a `FakeTimeline` built from the sidecar)
  - `test_timeline_name_letters`: existing `["K d22a pace", "K d22b"]`, draft `draft22`, idea `"hand sweep"` -> `"K d22c hand sweep"`; draft `draft21w`, no idea -> `"K d21wa"`.
  - `test_push_refuses_other_open_project` (Review Focus 4): current project `Client Cut` with timelines -> `BridgeError` naming `Client Cut` and the base name; no project switch recorded.
  - `test_push_switch_creates_project`: `switch=True` -> project created with the base name.
  - `test_push_stamps_markers_and_writes_ledger`: every imported item has one `Cream` marker whose tag label matches its segment; ledger file holds one entry with the sidecar copy and a 40-hex fingerprint.
  - `test_pull_writes_edit_and_diff_against_ledger`: after a push, trim one fake item; `pull` writes `from-resolve/<name>-<stamp>.edit.json` and returns a `trimmed:` line.
  - `test_pull_untagged_timeline_has_no_diff`.
- [ ] **Step 2: Run** `python -m unittest discover -s "Tools~" -p "test_kionjo_resolve.py" -v`. Expected: new tests FAIL.
- [ ] **Step 3: Implement** `connect`, `timeline_name`, `push`, `pull`, `notes`, `BridgeError`, ledger read/write (create folders; ledger is a JSON list) and `main()` with `argparse`; then the AgentGuide section and CHANGELOG line.
- [ ] **Step 4: Run the same command.** Expected: all PASS. Then a live smoke check with Resolve running: `python -I "Tools~/kionjo_resolve.py" notes` prints the current timeline (or none) and exits 0.
- [ ] **Step 5: Commit** `git add "Tools~/kionjo_resolve.py" "Tools~/test_kionjo_resolve.py" "Documentation~/AgentGuide.md" CHANGELOG.md` `git commit -m "kionjo_resolve: push, pull and notes against a running Resolve; Resolve bridge section in the agent guide"`

### Task 4: Live acceptance on a real trailer (needs the person)

**Files:** none in the package unless a defect is found (then fix it in the owning task's file with a test first). Record results in `Documentation~/Design/review-0.3.0.md` under a new heading.

- [ ] **Step 1: Make a fresh draft** of the acceptance trailer with the Cut in its consuming project (the maintainer's progress trailer; coordinate with whoever owns that project's editor first). Check memory, note Unity PIDs, close what you start. Expected: `draftNN/` holds the mp4, the XML and the `.timeline.json`.
- [ ] **Step 2: Push** `python -I "<kionjo>/Tools~/kionjo_resolve.py" push "<project>/Kionjo/cut/draftNN" --idea "acceptance"`. Expected: a `K dNNa acceptance` timeline in the trailer's Resolve project; every V1 clip shows a Cream marker; the ledger has the entry.
- [ ] **Step 3: The person edits by hand:** trims the hand-sweep shot (a 36 fps headset clip), moves two shots, disables one, drops one Blue timeline marker with a note and one marker on a clip, and selects one clip.
- [ ] **Step 4: Pull and notes.** Expected: the diff shows the trim (headset in/out within one source frame of what Resolve's inspector shows), both moves, the disabled shot, and both notes at the right film second and shot; `notes` lists the selected clip. If a marker lands wrong, correct `_marker_film_seconds` and its Task 2 test.
- [ ] **Step 5: Commit** the review notes `git commit -m "Resolve bridge acceptance: <one line result>"`.
