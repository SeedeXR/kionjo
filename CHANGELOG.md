# Changelog

All notable changes to Kionjo are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Kionjo for Claude Code: this repository is now also a plugin (`/plugin install kionjo --marketplace SeedeXR/kionjo`) with
  the journal prompts, `/kionjo:setup` (checks the computer, connects what is missing) and `/kionjo:stories`.
- `kionjo_journal.py sync`: one journal on several computers, through a private git repository of your own. It syncs by
  itself when a session opens or closes and after each step. Changes to the same step on two computers are never merged
  line by line: both are kept, and the next session is told.
- Stories (`Tools~/kionjo_journal.py`): journal steps from any tool, one card per story with ideas from both sides,
  ranked references to borrow from, facts with sources, what to leave out, exports and results; `check` says what a post
  still misses, `repair` cleans an old journal after a backup.
- Capture without being asked (`Tools~/kionjo_hooks.py`): Claude Code hooks that ask once for a journal step after real
  work, leave a note when a session ends without one, and hand it to the next session.
- Resolve bridge for stories: `lay` makes a timeline from a story's videos or a list of picks, `answer` copies a
  timeline for the agent to work in, `export` renders under a 100 MB upload limit with its sound at -14 LUFS, `pull --story`
  reads one back. `lay --fill` fills a vertical frame, `lay --hook` puts the opening words above the picture.
- Documentation~/ResolveRecipes.md: what a script can and cannot do in Resolve (effects, titles, subtitles, sound,
  layouts), measured in rendered files.
- Resolve bridge (`Tools~/kionjo_resolve.py`, needs DaVinci Resolve Studio running): `push` lays out a draft as a new
  timeline with every clip tagged by its shot, `pull` reads any timeline back as an edit file plus a diff against what
  was pushed (moves, trims, additions, removals, disabled clips, notes), `notes` lists the person's markers and
  selected clips. See the agent guide.
- The Cut writes `<draft>.timeline.json` beside the FCP7 XML: the picture track the bridge tags and diffs against.

## [0.3.0] - 2026-12-10

### Added

- Time remap: a shot's Speed keys (seconds into the render, speed) run the game at that speed while it renders
  (`Time.timeScale`, with the physics step shrunk to match) and replay its take at the same speed. 0 freezes the world:
  bullet time. A take shot gets the frames its curve needs; a live shot keeps its length.
- Kionjo Camera Move: Path through waypoints (dolly, crane, whip pan, crash zoom with a field of view change) or Orbit
  around a pivot, on render time, so it keeps moving while the world is slowed or frozen. Starts with the render.
- Cut: per-shot Aspect (letterbox or pillarbox: one ratio per world), Grade (ffmpeg filters for the shot's look) and
  Flash In (a flash from white, the glue between bullet-time angles).
- Documentation~/Techniques.md: recipes for bullet time, speed ramps, whip pans, crash zooms, flash frames, aspect per
  world and the climax burst, with numbers measured from real trailers.
- Documentation~/TrailerPlaybook.md: the whole-trailer method (verbal pitch template, skeleton, sound, captions and
  the vertical, delivery under a size limit, checklist), written after Baraza VR Trailer 2.

### Fixed

- The replayer writes parents before children: a take that listed a child before its parent replayed the child off
  its recorded pose, dragged by the parent's motion.

### Known

- A render's first frames can carry camera motion blur from the camera's jump into place; start the cut 0.1 s in until
  warm-up frames are rendered before capture.
- Found with real headset takes (Kilwa, 25 Nov 2026; details and suggested fixes in
  Documentation~/Design/review-0.3.0.md): the render camera does not follow the Head track when it is not the
  recorder's Head target; the render host's replayer is not findable from game code; world-space takes drift on a
  moving platform (a sailing ship).

## [0.2.3] - 2026-11-17

### Fixed

- A post made from an entry whose videos are angles of one moment (a Kionjo capture: same length) cuts across them
  in time, hook angle first, so it is as long as the moment. Before, the angles played one after another (seven
  angles of 28.8 s made a 201 s post, which was refused).

## [0.2.2] - 2026-11-17

### Added

- Build a post without the window: `kionjo post --entry <folder>`, and a batch entry point
  (`-executeMethod SeedeXR.Kionjo.EditorTools.PostMenu.RunFromCommandLine -kionjoPost <entry folder>`).

### Fixed

- Journal entries written by hand or by other tools are read and saved safely: media may be plain paths (or a
  mix with objects), `date` stands in for `created`, and every field Kionjo does not know is written back exactly.
  Before, such media read as empty and unknown fields were dropped on the first save.

## [0.2.1] - 2026-11-17

### Added

- `IKionjoCaptureDriver`: a scene that steps its own simulation is started before frame 0, stepped once per
  captured frame and can tell the rigs what to frame.
- Mark as posted removes the step's older versions without losing anything: a file is deleted only when its data
  survives elsewhere; the rest moves to `<latest>/older/vNN/`.

### Fixed

- A build no longer deletes a material that is a copy (it may be the only one left).
- Design notes and tests use neutral names and paths.

## [0.2.0] - 2026-11-17

### Added

- Progress: Kionjo documents a feature step by step.
  - Journal entries carry `feature`, `version`, `brief` and a capture backlog (`captures`); a later entry of the same
    feature supersedes the step and drops its pending captures.
  - Watcher (editor, file system events, no polling loop): changed entries and new footage in the footage folder's
    day folders are noticed; found footage is added to the right entry with its `notes.md` line. It never renders.
  - Capture at the moment: one Play mode run filmed by up to seven frame-locked rigs placed from the subject's size
    (main, main-vertical, wide, orbit, side, low, close), the scene's sound in every file, stills, notes lines and
    entry media. `kionjo capture` command and a batch entry point with a result file.
  - Post folder per step, `<created>_<slug>/vNN/`: `materials/` (hard links, copies across drives), `post/`,
    `capcut/` (clean edit and SRT), `recipe/`, `BRIEF.md`. A new build deletes the older versions' videos.
  - Resources: a free memory check (twice the need, a floor left free) and a machine-wide heavy-work lock.
  - Preferences: footage folder, watch progress, keep free (GB), heavy-work lock folder.

- Posts (phase 1): turn a step of the work into a ready to post 1080x1920 Reel, with no storyboard needed.
  - Journal: one `entry.json` per step in a per-machine folder (Preferences > Kionjo > Journal folder): the six
    beats, stage (idea, prototype, build, complete), decisions, story type, media by absolute path, hook options.
  - Brand kit asset (Create > Kionjo > Brand Kit) and Posts settings (output folder, active kit), neutral defaults.
  - Post builder: hook templates (claim, promise, question, POV), overlays timed by reading speed, the safe zones,
    crop or blur fill to 9:16, clip sound with silence for clips without sound, optional music ducked under speech,
    word by word captions, loudness -14 LUFS, a call to action or a loop end.
  - The bundle: video with text, a no-music version (when music is set), a clean version plus SRT, a cover,
    caption text, `post.json` and `commands.txt` so the post can be rebuilt.
  - Warnings from the platform basics (length, no text, long hook, long shots, jargon, other apps' watermarks,
    footage that is not yours, silence); posts over 3 minutes are refused.
  - Posts tab in the Kionjo window: journal list with story balance, entry editor, post builder with a preview
    frame showing the safe zones, live warnings, Build post, Mark as posted, and a grid of the latest covers.
  - Tools > Kionjo > Build post from journal entry.

### Changed

- Post bundles moved from `posts/<slug>/<post id>/` to the versioned step folder (Progress).

## [0.1.0] - 2026-10-23

### Added

- Storyboard asset: shots and cards in one reorderable list, music cues, subtitle style, loudness
  and ducking settings, render and cut presets, a render quality override.
- Kionjo window (Window > Kionjo): Storyboard tab with thumbnail shot cards, a grouped inspector,
  drop zones for hide and show lists and a timeline bar against the target length; Shoot tab with
  Stage, a Ready check, Record (Space), takes (use, replay, show, delete) and Done (N); Cut tab
  with Render missing shots, Build animatic and Build draft; a status bar with the running job,
  progress and Cancel. Light and dark skins, a custom icon, undo for every edit.
- Kionjo Recorder: any Transforms plus timestamped events to a take folder (`take.json` and a
  compact binary `frames.bin` that survives a take cut short).
- Kionjo Replayer: frame locked playback with cut detection, roll lock and head smoothing; events
  raised to the game, never pressed.
- Offline render: the user's own camera rendered on demand each frame (URP render request or
  Camera.Render), read back and piped to ffmpeg. Works headless.
- Cut: ffmpeg drafts with cards (black, text, image with push in), burned subtitles and an SRT,
  voice lines placed per shot and trimmed at -55 dB or to words (faster-whisper), music with
  crossfades and ducking, SFX at recorded events, loudness normalisation, an FCP7 XML timeline for
  Premiere Pro and DaVinci Resolve, and a re-runnable `commands.txt`.
- Device capture import and organise only mode with an index.
- Preferences > Kionjo: ffmpeg path, encoder override (for example NVENC), Python path.
- Help that teaches as you go: a tooltip on every field and button, a ? next to each inspector
  heading that opens its page on the documentation site, a Help menu (guide, this tab's docs,
  troubleshooting) and a guided tour on the first open.
- Shot pictures that fill themselves: a new shot takes its picture from the Scene view; From Scene
  view, From camera, or drop a PNG or JPG on the picture to change it.
- Agent bridge (with `com.unity.pipeline` 0.9 or newer): the `kionjo` CLI command group,
  `state.json`, storyboard JSON import and export.
- Quick Start sample; headset pass script; agent guide.
