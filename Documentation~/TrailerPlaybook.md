# Trailer playbook: from pitch to delivery

How to make a game trailer with Kionjo, written down after Baraza VR Trailer 2 (Nov-Dec 2026: 27 drafts, 63.6 s final,
a 4K master and a 9:16 vertical). Read it before the next trailer, for any project. `Techniques.md` has the shot
recipes (bullet time, ramps, flashes); this page has the order of work, the rules that held up, and the traps.

## 1. Write the pitch before any footage

Derek Lieu, "The Best Game Trailer Template" (youtu.be/2F5WBfqf0Sc), quoting Jonas Tyroller, "What Sells on Steam:
You Don't Need a Hook" (youtu.be/uiBDyZ-Pf2M). Lieu calls it the **verbal pitch**: it "will translate into a great
skeleton" for the trailer. Write it as text first; "if your pitch works through text alone", the visuals enhance it.

> **[NAME] is a [GENRE] game about [FANTASY]. You [VERBS + USP]. [COMPLICATIONS] force you to [VERBS] in order to [GOAL].**

- **GENRE** is concrete (a side-scrolling platformer, a VR courtroom drama), not a mood.
- **FANTASY** is the player's ROLE or the thing they do ("you play a tourist on trial before an AI court"). Players buy
  experiences, not mechanics: watering plants is dull, "I get to be a drug lord" sells (Tyroller).
- **USP** goes last in sentence two, where the format puts the weight.
- **GOAL** must be one every viewer gets ("to be found not guilty", not "to repair the harm").
- Test it on someone who has never played: ask them to say back what you do. If they need to know the game, rewrite.

Lieu's example: "Dosa Divas is a turn-based RPG game about two sisters piloting a food mech. You cook delicious meals,
fight corpos, build your reputation with local communities and reconcile with loved ones. Rocky relationships,
friendships, and new enemies force you to learn new recipes, and get new tools in order to take down your sister's
fast food empire."

Baraza's: "Baraza VR is a VR courtroom drama where you play a tourist on trial before an AI court in a future East
Africa. You defend yourself out loud, in your own words, and the court judges your reasons, not just your crime."

## 2. The skeleton is the pitch, in the same order

A trailer does not read the pitch out; it shows each slot once, in order. Each verb gets one shot, so nothing repeats.

| Order (Lieu) | What | Time |
|---|---|---|
| Genre | perspective + a little PLAYER-CONTROLLED play | first 1-2 shots |
| Hook + what you do | the USP, shown working | by 10-15 s, never later than half way |
| Twists on the hook | the loop under pressure | the middle |
| Loose end | variety montage, world, cosmetics | short, late |
| Title + call to action | "Coming soon to <store>" | last 8-15 % |

Rules that held up:
- **Anchors stay short.** Anchors are what the genre's fans expect (a pretty world, animals, a judge, glowing UI).
  The unique thing gets the time. Pick 1-3 pillars; the key pillar gets the most weight.
- **No environment montage at the start** (Lieu's mistake no. 1): "how can we care about biomes before seeing what you
  do". No logo run, no title card or voice-over "just for the sake of it". Easing in is allowed only for a captive
  audience (a festival screening).
- **Opening on a late-game moment** works only if setup follows at once.
- **Value first, variety second**: "variety is a value multiplier, and you cannot multiply nothing".
- **Weight follows the game**: a 3 % story game does not get a 50/50 story trailer.
- **Papers, Please shape** for a game with one strong loop: ~35 % the loop, ~45 % twists on it, ~20 % end (world
  montage, title, call to action).
- **One question, one panel.** If the trailer asks the player something, it is the one they answer, shown once.
- **The goal and the antagonist are visible.** Without a goal "everything else has to be so much more top notch".
- **Humour is an outcome**: never announce it (a character saying "Hilarious." was cut); build it by setup and timing.

Measured norms (11 reference trailers, ffmpeg scene detection + loudness): VR game trailers 77-118 s (median 90),
festival pieces 54-104 s (median 64); average shot 1.8-2.6 s; one third of the trailer at 2.0 s per shot or faster,
then slower for the title (build, burst, release); 0-2 text cards of 3-9 words; title first appears at ~84 % of the
runtime; voice usually arrives by 5 s; sound opens quiet (-26 LUFS or less) and builds; silence used once, on purpose.
Meta store: 30 s to 2 min, full 16:9, no letterbox, Quest hardware only.

## 3. Order of work

1. Verbal pitch (section 1), agreed by the director.
2. **Paper edit**: the trailer as text, slot by slot, with the lines and cards. Check it on a newcomer.
3. Script lines and cards locked before recording. Then takes in small batches (three at a time), reviewed between.
4. Music first: mark the track's peaks (downbeats, drops, the ending), put the best images on the biggest peaks and
   keep dialogue out of them. A **stopdown** (music cuts out for a beat) lands a line or a title; the **drop** is the
   payoff, late. Cut picture to the bars, then nudge by feel ("two frames off can look more in sync").
5. Previews (720p30) of every shot; cut drafts from code; the director judges from the video, not from plans.
6. Fresh-eyes review: a reviewer that has not seen the work scores hook, suspense, wow, ending against the house
   references and this page. Take its blocking notes; the director picks the rest.
7. Final pass: re-render only the picked shots at 4K60, rebuild the cut pinned to the approved frames (section 6).

Keep only the chosen draft and the current one on disk; delete the previous cut when a new one lands.

## 4. Camera in VR

- The headset view is shaky; use Kionjo's Performance takes (re-rendered through a smooth camera) or Live Camera moves.
- Player agency reads three ways: an unbroken hands-on take of 8-10 s, hands or tools in the foreground, or a
  character who looks at you and speaks to you. A UI panel alone does not sell agency.
- **Live performers re-perform every render.** AI animals, NPC glances, particles and anything driven by random
  numbers give a new performance at 4K that does not match the approved preview. Script them for the final pass
  (Baraza used a `walk` verb: from/to positions solved from the preview frames), or record them as takes.
- **Never parent a camera to a moving animal** (its legs treadmill). Frame at the animal's walk target, along its
  arrival direction, and let it walk into the shot.
- **A world-fixed sky is a compass**: correlating the stars between two renders gives the camera heading.
- **No added lights on characters for the trailer** (it looks staged); scene light only. A look change is the
  director's call.
- Dark worlds read darker on phones; check every shot on a phone screen.

## 5. Sound

- Fade every clip; consecutive game clips get ~4-frame audio crossfades.
- Cut a music hit exactly where a line starts, then duck the music under the line.
- Mix to about -14 LUFS, peak at most -1 dBTP. Someone with ears listens before sign-off; numbers are not enough.
- Voice-over is easy to mute and hard to add later. Narrator voices must not clash with the cast (keep casting rules).
- ffmpeg: put `-ss` BEFORE `-i` whenever a filter uses times (`afade st=`), or the fade runs early and eats the last word.

## 6. Captions and the vertical

- Word timings: faster-whisper large-v3 on the GPU, then match the known script to the recognised words by sequence
  (difflib), and keep times in the CLIP's own time, not relative to a trim. Whisper hangs a breath onto the first word
  and ends words early: hand-set the few lines that start on a breath.
- Vertical = reframe every shot for 9:16 (a crop window that can move with keyframes to follow the subject); panels or
  text wider than 9:16 go in a square inset on a dark blurred fill. Never ship a 16:9 band in the middle.
- Caption style that worked: sticker captions in the cards' style, 1-3 words, capitals, one key word in the accent
  colour, each starting on its word; merge a caption that would flash for under 0.3 s into its neighbour.
- Safe area at 1080x1920 for Reels and TikTok: x 120-960, y 269-1248; below y 840 keep text left of x 900.

## 7. Delivery

- **Pin the final to the approved cut's frame counts.** 60 fps sources round shot lengths differently from a 30 fps
  preview; unpinned, cards slid 2-3 frames off the kicks. Pad looped still inputs by a few frames so the last segment
  is not one frame short.
- 4K master: HEVC 10-bit (libx265, preset slow, CRF 22, aq-mode 3, tag hvc1). Pick the CRF by measuring VMAF on a
  10 s slice (Baraza: CRF 18 99.4, 20 99.0, 22 98.4, 24 97.7), not by eye.
- **Upload limit**: when a platform caps the size, encode for size with two-pass at a target bitrate
  (bitrate = target bytes x 8 / seconds, minus audio, ~5 % margin), from the master if time allows. Baraza fitted
  108 MB into 94.7 MB (two-pass 11.5 Mb/s from the finished file) at VMAF 97.5.
- Name finals plainly: `<project>-trailer-FINAL-4k.mp4`, `...-FINAL-vertical-9x16.mp4`, `...-FINAL-4k-95MB.mp4`.
- Commit the blueprint (storyboard, cut script, cards, word timings, sound sources), not the videos.
- Never run a video encoder or VMAF beside a Unity render: the memory guard killed a 4K render at 1.4 GB free RAM.

## 8. Before the next trailer: checklist

- [ ] Verbal pitch written and tested on a newcomer.
- [ ] Paper edit slot by slot; one question, one panel; goal visible.
- [ ] Music chosen early, peaks marked, licence checked.
- [ ] Storyboard as code; previews for every shot; live performers scripted or recorded as takes.
- [ ] Fresh-eyes review before the final pass.
- [ ] Final pass pinned to the approved frames; 4K by VMAF; vertical reframed with captions in the safe area.
- [ ] Size limits of every destination known before encoding (festival portals often cap at 100 MB).
- [ ] Every visual copied to the project's footage folder with a one-line note, and a Kionjo journal entry.

Sources and the full research: Baraza VR repo `Design/Trailer2/` (PITCH.md, TrailerCraft.md with fetched sources,
TrailerStudy.md with measurements, PLAN.md ledger). Kilwa repo `docs/trailer/techniques.md` for the house's cinematic
moves.
