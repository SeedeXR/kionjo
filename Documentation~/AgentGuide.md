# Kionjo for AI agents

Kionjo works without any AI. When an agent (Claude Code, or any tool that can run a command)
helps, it uses the same verbs a person uses in the window, through the Unity CLI and the
`com.unity.pipeline` package (0.9 or newer). Without that package these commands are simply not
compiled; everything else works.

Making a whole trailer? Read `TrailerPlaybook.md` first (pitch formula, skeleton, sound, vertical, delivery, traps),
then `Techniques.md` for the shot recipes.

## Commands

Every command takes `--project-path "<your project>"` (pass it always: with two editors open the
CLI may otherwise answer from the other one). Every answer has `ok` and `message`.

| Command | What it does |
|---|---|
| `unity command kionjo status` | The storyboard, every shot (takes, render, state), Play mode, recording, the running job |
| `unity command kionjo create --storyboard Assets/Trailer/Storyboard.asset --title "My Trailer"` | New storyboard, opened in the window |
| `unity command kionjo open --storyboard Assets/Trailer/Storyboard.asset` | Open an existing storyboard |
| `unity command kionjo select --shot S03` | Select a shot by code or id |
| `unity command kionjo stage` | Play mode: apply hide and show lists, run stage handlers |
| `unity command kionjo check` | Is the selected shot ready? Lists what is wrong |
| `unity command kionjo record --start true` | Play mode: start a take (`--start false` stops it) |
| `unity command kionjo render --shot S03 --preset HD1080p60` | Play mode: render one shot, or every shot missing a render when `--shot` is empty |
| `unity command kionjo cut` | Assemble the next numbered draft (`--animatic true` for an animatic) |
| `unity command kionjo export --json storyboard.json` | The storyboard as JSON |
| `unity command kionjo import --json storyboard.json --replace false` | Append shots from JSON (`--replace true` replaces everything; undoable) |

## The state file

The window writes `<output folder>/state.json` (default `Kionjo/state.json` in the project folder)
whenever something changes, at most twice a second. An agent can watch it instead of polling the
editor:

```json
{
  "storyboard": "Assets/Trailer/Storyboard.asset",
  "title": "My Trailer",
  "isPlaying": true,
  "isRecording": false,
  "currentShot": "ab72ffac99ba4865805fe10b224a88a7",
  "plannedSeconds": 64.0,
  "targetSeconds": 80.0,
  "shots": [
    { "code": "S01", "name": "Crane down on the dome", "takes": 2, "hasRender": true, "state": "rendered" }
  ],
  "job": { "title": "Render S03", "running": true, "progress": 0.44, "status": "frame 108 of 231" }
}
```

## Storyboard JSON

`kionjo export` writes Unity's serialised form of the storyboard. The fields that matter:

- Storyboard: `title`, `outputFolder`, `targetSeconds`, `shots`, `music`, `musicCrossfadeSeconds`,
  `ducking`, `loudness`, `subtitles`, `renderPreset`, `cutPreset`.
- Shot: `id` (leave empty for new shots, one is made), `code` (S01, C01), `name`, `beat`,
  `location`, `type` (0 Performance, 1 LiveCamera, 2 Still, 3 Card), `outputMode` (0
  OfflineRender, 1 DeviceCapture, 2 OrganiseOnly), `targetSeconds`, `inPoint`, `outPoint`,
  `fadeIn`, `fadeOut`, `horizontalFov`, `stageCommand`, `hidePaths`, `showPaths` (hierarchy paths
  like `/Environment/Outside UI`), `voice`, `sfx`, `notes`, `cardKind` (0 Black, 1 Text, 2 Image),
  `cardLines`, `cardImagePath`.
- Voice line: `audioPath`, `subtitle`, `at` (seconds after the shot starts), `trimIn`, `trimOut`,
  `trimMode` (0 Manual, 1 Silence, 2 Words), `overrideTags` (each tag in its own braces, for
  example `{\an5}{\fad(500,1100)}`).
- SFX cue: `audioPath`, `at`, or `eventName` to play at a recorded moment of the take, `volume`.
- Music cue: `audioPath`, `trimIn`, `trimOut`, `at` (absolute), `fadeIn`, `fadeOut`, `volume`.

## Recipe: suggest a storyboard

1. Read the project's narration script (voice line files and their text) and list the scene's
   main places: `unity command eval --project-path "<p>" "return string.Join(\"\\n\", UnityEngine.SceneManagement.SceneManager.GetActiveScene().GetRootGameObjects().Select(g => g.name));"`.
2. Write a storyboard JSON: an opening card, shots grouped by beat (AND, BUT, THEREFORE), each with
   a location, a target length, the voice line that plays over it with its subtitle, and a closing
   card. Keep the total near the target length.
3. `kionjo import --json draft.json --replace true`, then `kionjo cut --animatic true` so the team
   can watch the pacing before anything is shot.
4. The person edits the storyboard in the window. The agent never records: a take needs a person
   in the headset.

## Recipe: render and cut overnight

After a shoot, in Play mode with the headset unplugged: `kionjo render` (every shot missing a
render, queued one after another), watch `state.json` until `job.running` is false and nothing is
queued, then `kionjo cut`. The draft folder holds the MP4, the SRT, a Premiere XML timeline and
`commands.txt`, which re-runs the cut by hand.

## Journal entries

An agent session that did the work can draft the journal entry at the end of it, so the person curates instead of
writing from scratch. The journal is one folder per machine (Preferences > Kionjo > Journal folder, default
`<user home>/KionjoJournal`). Each entry is `<journal>/<yyyy-MM-dd>-<slug>/entry.json`, UTF-8, written by
`JsonUtility` (every field below; unknown fields are ignored). Media are never copied: they are referenced by
absolute path.

| Field | Meaning |
|---|---|
| `id` | 32 hex characters, stable |
| `created` | `yyyy-MM-dd`; kept in the file, never shown in post text |
| `project` | Project name |
| `title` | Working title; the folder slug and the post file names come from it |
| `story` | One of the brand kit's story types (default list: Origin, Villain, Magic, Prophecy, Alchemy) |
| `owner` | Brand kit name of whoever posts it |
| `stage` | `idea`, `prototype`, `build` or `complete` |
| `making`, `reference`, `goal`, `achieved`, `hurdle`, `trick` | The six beats, plain sentences, each optional. The first sentence of `making`, `achieved`, `hurdle` and `trick` becomes on-screen text |
| `decisions` | Short sentences, the choices made at this step; each becomes on-screen text after the beats |
| `media` | List of `{ path, role, inPoint, outPoint, note, notOwn }`. `role` is `hook`, `before`, `after`, `broll`, `still` or `facecam` (`still` items are not put in the video; the `hook` item goes first). `outPoint` at or below `inPoint` means the whole file; a picture holds 3 s unless an out point is set. `notOwn` marks footage someone else made |
| `hookOptions` | 1 to 4 candidate hook lines of 7 words or fewer; the person picks or rewrites |
| `status` | `Draft`, `Ready` or `Posted` |
| `posts` | Posts built from the entry (written by Kionjo) |
| `feature` | The arc the step belongs to (for example `hero`). A later entry of the same feature (and project) supersedes this one |
| `version` | Where the version lives, `branch@commit` or a tag. Information only: Kionjo never checks anything out |
| `brief` | Free Markdown for whoever edits the post (approach, why, shot ideas); copied into `BRIEF.md` as written |
| `captures` | The capture backlog of this step: requests (see below) with `state` `pending`, `taken`, `failed` or `dropped` and a `reason` |

Rules for agents: write `Draft` entries only; never set `posted` or `postedUrl` and never mark an entry `Posted`
(only the person does, after posting in the app themselves); plain words on screen, no jargon and no dates; leave
`posts` empty.

Example:

```json
{
    "id": "3f2a9c1e5b7d4e8f9a0b1c2d3e4f5a6b",
    "created": "2026-11-08",
    "project": "My Game",
    "title": "The ghost never turns round",
    "story": "Magic",
    "owner": "My Studio",
    "stage": "prototype",
    "making": "A ghost girl who runs ahead of you in the dark.",
    "reference": "Old stories of spirits that never show their face.",
    "goal": "She must never turn to look at you.",
    "achieved": "She runs, stops and waits, and her face stays hidden.",
    "hurdle": "Her head kept turning toward the camera.",
    "trick": "We lock the head and turn only the body.",
    "decisions": ["She stays grey, like everything outside."],
    "media": [
        { "path": "D:/Footage/My Game/2026-11-08/ghost-run.mp4", "role": "hook", "inPoint": 1.0, "outPoint": 4.0, "note": "Best first frame", "notOwn": false },
        { "path": "D:/Footage/My Game/2026-11-08/ghost-wait.mp4", "role": "after", "inPoint": 0.0, "outPoint": 0.0, "note": "", "notOwn": false }
    ],
    "hookOptions": ["Can a ghost refuse to turn round?", "POV: she never looks back"],
    "status": "Draft",
    "posts": []
}
```

Build it from the Posts tab, or with Tools > Kionjo > Build post from journal entry.

## Progress

A step of progress is one journal entry. Kionjo watches the journal and the footage folder (Preferences > Kionjo >
Footage folder: one `yyyy-MM-dd` folder per day, with a `notes.md` holding one line per file,
`- <file name>: what it shows, the hurdle or trick`) while the editor is open, with no polling loop. A new media file
in a day folder is added to that day's entry (the one whose `feature` starts the file name, `<feature>-...`, or the
only entry of that day), noted "found in footage folder" plus its notes line. Kionjo only ever appends to `media`,
changes the `state` and `reason` of `captures` and writes `posts`; every write loads the entry from disk, merges and
saves, so text you saved in between is kept. Entries you write yourself may list `media` as plain paths (or mix
paths and objects) and use `date` instead of `created`; fields Kionjo does not know are written back unchanged.

Build a step's post without the window: `unity command kionjo post --entry <entry folder> --project-path "<project>"`,
or in batch mode `-executeMethod SeedeXR.Kionjo.EditorTools.PostMenu.RunFromCommandLine -kionjoPost <entry folder>`
(exits 0 when built).

Each step gets a post folder, `<output>/posts/<created>_<slug>/vNN/`:

| Part | What |
|---|---|
| `materials/` | Every media file of the entry, hard linked (no extra disk) or copied on another drive |
| `post/` | Kionjo's edit: `<name>_9x16.mp4`, `<name>_nomusic_9x16.mp4`, `cover.jpg`, `caption.txt` |
| `capcut/` | The same edit without burned text, `<name>_clean_9x16.mp4`, and `<name>.srt` |
| `BRIEF.md` | One sentence, why, approach, decisions, hurdle and trick, each material with its note, hooks, your `brief` |
| `recipe/` | `post.json`, `commands.txt` and the files they need to rebuild the edit |

Materials and the brief refresh when the entry changes. The edit is rendered only on Build post (never by the
watcher). A new build writes the next `vNN` and deletes the videos of the older ones (pictures, briefs and recipes
stay; footage is never deleted). Another post of the same step (a different name) is linked into the new `vNN`, so
posts sit side by side. A material that is a copy rather than a link is never deleted by a build: it may be the only
copy left.

Mark as posted removes the older `vNN` folders without losing anything: a file is deleted only when its data
survives elsewhere (a hard link whose footage still exists, or an identical file in the latest version); everything
else (briefs, recipes, covers, a copy whose original is gone) moves to `<latest vNN>/older/vNN/`.

### Capture request

```json
{
    "entry": "D:/KionjoJournal/2026-11-17-the-hero-rises",
    "scene": "Assets/Scenes/Hero dev.unity",
    "seconds": 30,
    "fps": 30,
    "subject": "Stage/Hero",
    "rigs": ["main", "main-vertical", "wide", "orbit", "side", "low", "close"],
    "stills": 0.5,
    "label": "rises-v2"
}
```

`subject` is a hierarchy path (empty = the largest renderer); `rigs` empty = all seven; `stills` = a still from
every rig this often in seconds (0 = none). Kionjo enters Play mode, films every rig from the same simulated frame,
records the scene's sound into every file and writes `<footage>/<today>/<feature>-<label>-<rig>.mp4` (a free name
is picked, earlier footage is never overwritten), stills under `stills/`, one notes line per video, and adds them
to the entry's media. Run it:

- in a running editor: `unity command kionjo capture --request <file.json> --project-path "<project>"`;
- in batch mode: `Unity -batchmode -projectPath "<project>" -executeMethod SeedeXR.Kionjo.EditorTools.KionjoCapture.RunFromCommandLine -kionjoCapture <file.json>` (no `-quit`; the editor exits by itself with 0 when taken).

Both write `<file.json>.result.json`: `{ state, reason, outputs, pid }`. Check that `pid` is gone afterwards.
A request ends `dropped` when a later step of the feature exists, `pending` (with the numbers) when free memory is
under twice its need plus the floor (Preferences > Kionjo > Keep free) or another tool holds the heavy-work lock,
and `failed` (with the reason) when the scene has no camera or the subject is not there.

A scene that steps its own simulation (by hand, on its own clock) needs a driver, or it is filmed standing still or
at the wrong speed. Put a MonoBehaviour that implements `SeedeXR.Kionjo.IKionjoCaptureDriver` in the scene (or add
it at runtime): `CaptureBegin(fps)` runs once before frame 0 (turn off your own Update stepping, restart your
timeline), `CaptureStep(dt)` once per captured frame before the rigs render (step by exactly `dt`, start sounds at
their times), and `TryGetFocus(out centre, out radius)` may give the rigs the point to frame (a soft body's
centroid) and a radius (0 keeps the size measured from the subject's renderers).

### Heavy-work lock

`<lock folder>/heavy.lock` (Preferences > Kionjo, default `<user home>/.kionjo`) holds `{ owner, pid, gb, since }`
of whoever runs heavy work. Kionjo takes it for captures. Create it with exclusive create, delete it when done; a
lock whose `pid` is not running, or whose process started after `since` (the pid was reused), is stale and may be
replaced.

### For agents that build

- At each checkpoint, write or update the step's entry: `feature`, `version`, what changed, `decisions`, `hurdle`
  and `trick`, and `brief` for the editor.
- Capture while the version exists: run a capture request now. If there is no room, add the request to `captures`
  with `state` `pending` instead; never film an older version later from another checkout.
- New footage gets new names; never reuse or overwrite an earlier step's footage.
- Take the heavy-work lock for your own heavy jobs (builds, renders, transcription) and release it.

### For a documentarian agent

- Act only on the pending requests of current steps (a step is current until a later entry of its feature exists);
  never film a step that is not current.
- Take pending captures when the lock is free and memory allows; fill gaps in briefs.
- Delete only what you created yourself, once it has been used.


## Resolve bridge

The person edits a draft by hand in DaVinci Resolve Studio (pace, order, the exact moment of a take) and you read
the edit back instead of guessing from words. Resolve must be running. Commands, from the project root:

```
python -I "<kionjo package>/Tools~/kionjo_resolve.py" push Kionjo/cut/draft22 --idea "pace by place"
python -I "<kionjo package>/Tools~/kionjo_resolve.py" pull [--timeline "K d22a pace by place"]
python -I "<kionjo package>/Tools~/kionjo_resolve.py" notes
```

- `push` needs a draft the Cut made (its XML and `<draft>.timeline.json`). It opens the Resolve project named after
  the storyboard's base name, importing into a `Kionjo/<draft>` bin, and creates a new timeline `K <dNN><letter> <idea>`.
  If the person has another project open it refuses; rerun with `--switch` only after they have saved. It never
  changes a timeline that exists. Each clip gets a Cream marker named `kionjo` whose custom data is
  `kionjo:shot=<id>;label=<label>;draft=<draft>`; leave those markers alone. The push is recorded in
  `Kionjo/cut/resolve-ledger.json` with a copy of the timeline.json.
- `pull` reads the named timeline (else the current one) into
  `Kionjo/cut/from-resolve/<timeline>-<yyyymmdd-hhmm>.edit.json`, exports the same timeline as `.otio` beside it
  (transitions and speed changes the API cannot see), and prints the diff against the last push of the draft its
  clips are tagged with. A timeline with no tagged clips gets a listing and no diff.
- `notes` prints the person's markers and the clips they have selected: when they say "this one", read it here.

`edit.json`: `timeline`, `uid`, `project`, `pulledAt`, `fps`, `startFrame`, `baseline`, `diff`, `warnings`,
`selection` (clip uids), `clips` and `markers`. Each clip: `uid`, `track` (video or audio), `trackIndex`, `kind`
(media, or title for anything without a media pool clip), `name`, `source` (file path), `sourceFps`, `sourceIn` and
`sourceOut` (frames of the source, end exclusive), `inSeconds`, `outSeconds`, `filmStart`, `filmEnd` (seconds from
the timeline start), `enabled`, `color`, `tag` (`shot`, `label`, `draft`, or null). Each marker (the person's only):
`at`, `duration` (seconds), `color`, `name`, `note`, `clipUid`, `shot`, `label` (the clip under it).

Diff lines: `moved`, `trimmed` (old and new in and out of the source, seconds), `added` (an untagged clip the person
brought in), `removed`, `disabled`, `twice` (a shot used more than once), `note`. Audio is listed, never diffed:
music and voice stay with the Cut.

Working with it (mode b, the storyboard is the master): push one timeline per idea; the person edits one, or
duplicates it and edits the copy; pull it, apply the diff to wherever the storyboard comes from (a generator script
or the asset), cut a new draft and push it next to theirs. To leave a note yourself, add a marker with a non-empty
name (Resolve refuses an empty one). Marker frame ids (measured on Resolve 21.1.2): a timeline marker counts frames
from the timeline's start; a clip marker counts timeline-rate frames from the start of the clip's source media, so
0.5 s into a clip whose in point is 10 s is id 315 at 30 fps. Kionjo's tag markers sit at the media's first frame,
usually out of sight in the clip's trimmed head. A clip the person drags in from the same file, overlapping a shot
they removed, is read as that shot. Resolve reads an imported XML's in and out at the sequence rate; the Cut writes
them that way, so never "fix" a 36 fps clip's frames in the XML.

## Stories

A story is the steps of one piece of work (journal entries sharing `project` and `feature`) plus one card, from the
first idea to the post and its numbers. It works from any tool, not only Unity. Python 3.12, no packages:

```
python -I "<kionjo package>/Tools~/kionjo_journal.py" <verb>     (--journal <folder> goes before the verb)
  projects [--add NAME --alias OTHER]        the project names to choose from; a new one is accepted with a warning
  step -                                     write a step from JSON on stdin; the same session, project and feature
                                             updates its step instead of adding one
  stories [--digest YYYY-MM]                 every story, last worked on first; the digest gathers a month's skipped ones
  card <project> <feature> [--idea-person TEXT] [--idea-agent TEXT] [--fact CLAIM URL] [--qualifies RULE WHY] [--leave-out ITEM]
                           [--platforms P ...] [--use N] ... (card --help lists the rest)
  refs <project> <feature> [-]               set the ranked references from JSON on stdin; without -, show them
  refs                                       every reference borrowed from so far, and how its post did
  check <project> <feature>                  what the post still misses
  pending                                    sessions that ended without a step
  repair --propose > map.json                a mapping to fill in; then repair --mapping map.json, and --apply once the
                                             person has read what it would change
  sync [--share URL]                         keep one journal on several computers through a private git repository; --share
                                             once on each, then it syncs by itself
python -I "<kionjo package>/Tools~/kionjo_resolve.py" <verb>
  lay <project> <feature> [--picks picks.json] [--idea "..."] [--landscape] [--fill] [--hook "opening words"]
  answer <project> <feature> [--timeline NAME] [--idea "..."]
  pull --story <project> <feature> [--timeline NAME]
  export <project> <feature> --platform linkedin [--timeline NAME] [--keep-sound]    (long films: run it in the background)
```

Making a post together. The person brings intuition, you bring technique; a post needs both:

1. **Spark.** Either side adds the first idea: `card --idea-person` (their own words) or `--idea-agent`.
2. **Look.** Search afresh for this idea at this moment, never from an old list: real work with a similar subject, format
   or technique, and tutorials for what the edit needs. Rank at most five, best first, by fit and by how well they were
   received, and store them with `refs`: `[{"kind": "example" | "tutorial", "who", "url", "why", "borrow", "seen"}]`,
   45 words each. `seen` is true only for what you watched yourself; when you read about it, say so. Show them in a few
   lines and let the person pick (`card --use N`). Borrow the technique, never the content.
3. **Answer.** The other side adds its own idea. Say so when an idea is weak, and why.
4. **Cut.** Whoever starts lays out the first timeline. `lay` never changes an existing one. Look at an export before you
   show it.
5. **Trade.** `pull` the person's edit, then `answer` with a copy; never edit their timeline. Repeat until it is right.
6. **Words.** One text per platform, facts with sources, nothing from the card's `leaveOut`. Run `check`.
7. **Go.** Save drafts in the publishing tool. Never publish or schedule until the person says go for that post. When
   its numbers arrive, put them on the card (`card --numbers linkedin reactions=40 comments=6`) and say in one line whether what they borrowed seems to have helped.

`picks.json` is a list of `{"path", "in", "out", "step", "sound"}` in film order, in seconds; `"sound": false` leaves the
sound out. A story is worth a post when it shows a before and after, a change of mind, or a milestone (`--qualifies`).
Everything a story makes in Resolve is recorded in `<journal>/cards/<project>--<feature>/`.

Effects, titles, subtitles, sound and window layouts: [ResolveRecipes.md](ResolveRecipes.md), all tried and measured.

Measured on Resolve 21.1.2: `AppendToTimeline` takes an exclusive `endFrame`; `SetRenderSettings` refuses every
`VideoQuality`, so `export` uses the automatic quality and shrinks with ffmpeg only when the file is too big; a clip's
`Tilt` is scaled by how the clip fits the frame (a 16:9 clip in a 1080x1920 timeline moves 0.32 px per unit).

A sync clash (the same step or card changed on two computers) changes nothing here: `pending/sync-problem.txt` names the
files. Merge `origin/main` with git, keep what both sides added, commit, and run `sync` again.

Capture without being asked: the Claude Code plugin brings the hooks (see the README). Without it, `python -I "<kionjo package>/Tools~/kionjo_hooks.py" install` shows the Claude Code hooks it
would add, and `--apply` adds them after backing up the settings. Ask the person first.
