# Kionjo 0.3.0: review handoff (do NOT release before Bernard's review)

Status (25 Nov 2026): branch `time-remap`, unreleased. Bernard wants a separate review of every feature added since
0.2.3 before any release, tag or merge to main. Baraza stays on v0.2.3. Chronicles of Kilwa VR uses this branch
through `"com.seedexr.kionjo": "file:../../kionjo"` (its trailer v01 and v02 were made with it).

## What the branch adds (review each)

| Commit | Feature | Where | Tests |
|---|---|---|---|
| 27bb191 | Time remap: per-shot speed keys (slow motion, ramps, frozen time) during render; take replay follows the curve | `Runtime/Replay/KionjoReplayer.cs` (`speedKeys`, `_source`), `KionjoSpeed`, `KionjoTimeRemap` | 7 speed + 5 render host tests (24 Nov) |
| 27bb191 | Kionjo Camera Move: path through waypoints / orbit around a pivot, on render time | `Runtime/Camera/KionjoCameraMove.cs` | EditMode suite |
| 2b7f028 | Cut: per-shot aspect (letterbox/pillarbox), grade (ffmpeg filters), flash-in | `Editor/Cut/*` | 264 EditMode + 22 PlayMode pass (25 Nov 01:38) |
| 2b7f028 | Documentation~/Techniques.md | docs | - |

Review questions: speed curve vs physics step (Time.fixedDeltaTime shrink) on a physics-heavy scene; Camera Move
interruption when a render is aborted; grade filters escaping on Windows paths; changelog wording.

## Field findings from the first headset (Performance) takes in a real game (Kilwa, 25 Nov 2026)

Bernard recorded 11 takes (7 shots) over Link with the Headset pass sequence. Three things broke when rendering
them; Kilwa worked around all three on its side, without touching Kionjo. Each is a candidate Kionjo fix.

### 1. The render camera does not follow the Head track when the game renders through its own camera
`KionjoRenderHost.BindReplayer` copies the recorder's tracks. The recorder's `Head` target is the rig's eye
(`CenterEyeAnchor`), so `hasHead` is true and `headOverride` is never set: the head moves the rig's eye, while
`KionjoCameraSource.Resolve()` returns the game's separate trailer camera, which nothing moves (Kilwa's render showed
the world origin, at sea level). Baraza never hit this: its render camera was the head camera.
- Suggested fix: when the resolved render camera is not the Head track's target, set `headOverride = camera.transform`
  (render through the render camera at the head's pose). One condition in `BindReplayer`. Add a RenderHost test with
  a recorder whose Head target differs from the source camera.
- Kilwa's workaround: stage verb `boat` creates a scene `KionjoReplayer` named KilwaVrReplayer with Head bound to the
  trailer camera; `BindReplayer` uses an existing scene replayer that has tracks
  (Kilwa: `Assets/Kilwa/Trailer/Editor/KilwaTrailer.cs`, `VrReplayer`).

### 2. The render host's own replayer cannot be found from game code
The host GameObject is created with `HideFlags.DontSave`, and its replayer did not show up in
`Object.FindObjectsByType<KionjoReplayer>()` from a stage handler's per-frame hook, so game code cannot read the
replay clock (needed for finding 3).
- Suggested fix: expose the active replay (`KionjoReplayer.Active`, like `KionjoRecorder.Active`), or pass it to
  `IKionjoStageHandler` (a second hook called every replayed frame with the clock).

### 3. Takes are world space; a moving platform (a sailing ship) puts the replay somewhere else
Tracks are recorded as world poses. In Kilwa the player stands on a ship that NorthStar's FakeMovement moves every
LateUpdate (order 8000) and restores at the end of the frame; any difference in the ship's pose between recording and
render puts the camera off the deck.
- Kilwa's workaround: the take also records the ship's rigid parts (ladder rungs, door frames, prop stands); a stage
  verb solves the ship pose per frame (Horn best-fit, 12 parts, fit error 0.0 cm on V02_take01) and writes it into
  FakeMovement before order 8000.
- Suggested Kionjo feature: an optional "relative to" Transform per recorder (record poses in the platform's space and
  replay them into the platform's current pose), or a `platform` track that the replayer uses to re-base the others.

### Also noticed
- Shots imported as Organise Only cannot render ("This shot uses a device capture or is organise only"). Fine, but the
  Shoot tab let Bernard record into them without a hint.
- Rendering a specific take needs the shot's `selectedTake` set first, and RenderJob reads it when it starts, so takes
  of one shot render one at a time (Kilwa bridge verb `KilwaTrailerKionjo.RenderTake`). A "render all takes of this
  shot" button would make reviewing takes easier: Bernard asked for every take to be watched before choosing, not the
  newest by default.
- Body-tracked games: the hands the player sees may be a body rig's bones, not the hand anchors. The Headset pass doc
  says "LeftHand / RightHand: the hand anchor (or the hand root you see)"; worth a line that any visible bones and
  moved props must be tracks too (Kilwa records 70 body bones and 86 rigidbodies, 159 tracks, ~23 s takes fine).

## Not done here
No release, no tag, no merge, no version bump. CHANGELOG 0.3.0 stays "Unreleased" with these findings under Known.

## Feature idea for the next version: trailer templates (Bernard, 25 Nov 2026; brainstorm before building)
Bernard: "have trailer templates or types, so next time when I'm creating a trailer on another project, I could just
select the template and Kionjo already knows the kind of trailer and what kind of shots to take."
- A template = a storyboard skeleton: the structure (cold open / prologue with narration, bumper of flashes, title
  card, beats, montage, climax burst, end card), each slot's kind (Performance take, Live Camera move, card, piece of
  another shot), target lengths, transitions (flash, whip, match cut), aspect/grade per world, and the shot list a
  person must perform in the headset vs what the camera can do alone.
- First worked example: Chronicles of Kilwa trailer v02 (Kilwa repo docs/trailer/make_storyboard.py and
  docs/trailer/techniques.md): narrated prologue over illustrations, VR performance takes (pickup, turn, look through,
  pull, steer, carry, place), camera-only beats, bullet time, era burst, title. Baraza's posts are another family.
- Open questions for the brainstorm: template as a ScriptableObject vs JSON; how a template binds to a new project's
  objects (named slots the user fills); genre presets (story/arrival, action, cosy, explainer, store 30 s); how much the
  Shoot tab guides the headset person through the template's performance list.

## Field findings, part 2 (Kilwa trailer v03, 25 Nov 2026 afternoon)

### 4. FIXED: a take that lists a child before its parent replays the child off its recorded pose
Poses are world space and were written in take order, so a parent written after its child dragged the child by the
parent's motion that frame (Kilwa's lantern ring slid up to 12.7 cm off the lantern while lifted; recorded offset 0.0 cm).
Fix 1e05399: `KionjoReplayer` writes parents before children (stable sort by hierarchy depth); test
`ChildTrackBeforeParent_ChildLandsOnItsRecordedPose`. PlayMode 23/23, EditMode 264/264.

### 5. A replay fights the game's physics (fixed game-side; consider an option here)
Replayed Rigidbodies stayed dynamic, so physics moved them between frames (Kilwa's spyglass halves sprang shut and the
game drew its tube closed: a flicker; the lantern sagged under gravity). Kilwa makes every replayed `rb/` target
kinematic and not interpolated for the replay. Candidate Kionjo option: "the replay owns its Rigidbodies" (default on).

### 6. A game's "tracking lost" fallbacks fire in a replay (game-side, worth a line in the docs)
With no headset, NorthStar hid the player's body every frame ("body tracking failed") and Meta's controller block left
all ten controller models on: the render showed controllers and no body. Kilwa switches those off for replays only.
Docs: list the game's "if X is missing" fallbacks before trusting a replay; compare one replayed frame with the headset.

### 7. What a replay cannot re-render: keep the performer's own view with each take
Simulated physics (NorthStar's rope) is not a recorded object, so the replayed hands pull at nothing. Kilwa records a
Unity Recorder video of the Game view (his eye) into the take folder (`eye.mp4`) and cuts that piece from it.
Candidate feature: an optional eye video per take, started and stopped with the take.

### 8. Takes driven from outside (candidate for the agent commands)
Kilwa's `KilwaTakeSession` runs a whole session from the terminal while the performer only wears the headset: stage
the shot's beat, hold the story on it, record (take + eye video), cut, review. Kionjo's `ShootController` was enough
to build it on. Candidate: the same verbs in Kionjo's agent commands.

### 9. Smaller notes
- Range renders: `RenderJob` renders whole takes (its own ponytail); a 48 s take at 4K60 for 3.5 s used = minutes wasted.
- The take's frame count is the truth for the game's frame rate over Link (~36 fps); an editor-side fps reading was off by ~2x.

## Field findings, part 3 (Baraza VR Trailer 2, 27 Nov - 10 Dec 2026)
The method that came out of it is in `Documentation~/TrailerPlaybook.md`. Tool-level findings, each a candidate:

### 10. Live performers give a new performance in every render
AI animals, NPC glances and random-driven effects differed between the 720p preview and the 4K render of the same shot
(the giraffe walked another way; the Judge's glance put a shadow on his face). Baraza scripted them for the final pass
with a project `walk` verb (positions solved from the preview frames). Candidate: record live performers as tracks in a
take ("freeze this performance") so a re-render at another preset is the same performance.

### 11. A wrong `selectedTake` silently renders the newest take
A misspelled take name fell back to the newest take with no warning. Candidate: fail the job, or log the fallback.

### 12. Shot type set wrong survives into the job
A shot authored as Live Camera that was really a Performance rendered without its take until the type was fixed in
both the JSON and the asset. Candidate: warn when a Performance-only setting (selectedTake) sits on a Live Camera shot.

### 13. Renders are named per take, not per shot
`renders/<shot>/<shot>_takeNN_<preset>.mp4`: a cut script that expects `<shot>_<preset>.mp4` picks up nothing.
Worth a line in the docs and in the agent guide.

### 14. Frame pinning belongs in the cut
60 fps sources rounded shot lengths differently from the 30 fps preview, so cards slid 2-3 frames off the music. The
Baraza cut pins every shot to the approved draft's frame counts and pads looped stills. Candidate for Kionjo's cut:
"pin to draft" (re-time a new preset to an approved draft's frame list).

### 15. Camera parented to a moving animal = treadmill legs
`rel=` on a walking animal made its legs slide. Frame at the walk target instead (`atr=`). Worth a line in Techniques.

### 16. Trailer templates: second worked example
Baraza's d26n skeleton (ghost hook, world, opening card, why-here, charges, walk, question, spoken answer, index
cards on one bar, verdict cliffhanger, withering 3D title, COMING SOON) is the "story/drama, one strong loop" family
for the templates idea above; its storyboard is Baraza `Design/Trailer2/kionjo-storyboard.json` and the cut is
`Design/Trailer2/tools/cut.py --d26`.
