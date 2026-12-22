# DaVinci Resolve recipes

What a script or an agent can do in Resolve beyond laying out clips, tried on Resolve Studio 21.1.2 (December 2026) and
checked in the rendered file, not only by the return value. `resolve`, `project`, `timeline` and `item` are the scripting
API's objects.

## Who does what

| Work | Best done by |
|---|---|
| Pace, order, the exact moment, taste | The person, on the timeline |
| Rough cut, versions, titles, subtitles, tightening pauses | A script in Resolve |
| Cleaning a voice (isolation, leveler) | Resolve |
| Music dipping under a voice, final loudness and peaks | ffmpeg (Kionjo's Cut, and `export`) |
| Mix moves, effect knobs, panel arrangement | The person: the API cannot |

## Four rules that save an evening

1. **Open the Edit page first** (`resolve.OpenPage("edit")`). Titles and Fusion comps come back empty while no page is open.
2. **Wait for long jobs.** `CreateSubtitlesFromAudio` and `RenderWithQuickExport` return at once and run on. Until they finish,
   other calls return `None`. Poll `project.GetCreateSubtitlesFromAudioStatus()` until `JobStatus` is `Complete`.
3. **A title pushes the clips along.** It goes into track 1 at the playhead. Insert it after the last clip, then
   `timeline.MoveItems([title], {"trackIndex": 2, "startFrame": start})`. `lay --hook` does this.
4. **`True` means accepted, not good.** Render and measure or look.

## Picture

| Want | Call |
|---|---|
| Fill a vertical frame with wide clips | timeline setting `timelineInputResMismatchBehavior` = `scaleToCrop` (`lay --fill`), then `item.SmartReframe()` |
| Two versions stacked | two tracks, `Tilt` up and down; `Tilt` is scaled by how the clip fits (0.32 px a unit for 16:9 in 1080x1920) |
| Transition | `item.AddTransition({"type": "Cross Dissolve", "category": "simple", "position": "start", "alignment": "center", "duration": 10})` |
| Effect | `item.AddEffect(category, id)`, names from `resolve.GetEffectsList()` (131 for video) |
| Speed | `item.SetSpeed({"Percentage": 200.0, "RippleTimeline": True})` |
| Animated zoom | `comp = item.AddFusionComp()`, a `Transform` between `MediaIn1` and `MediaOut1`, `x.Size = comp.BezierSpline()`, `x.Size[0] = 1.0`, `x.Size[60] = 1.4` |
| Colour | `item.SetCDL({...})`, `item.GetNodeGraph().SetLUT(1, "Film Looks/Rec709 Kodak 2383 D65.cube")` |

Effects made in Fusion expose their inner tools through `effect.GetFusionComp()`. Resolve FX and audio effects do not: a
script can add, order and switch them, never turn their knobs. Set one up by hand once and copy it with `CopyAttributes`.

## Sound

| Want | Call |
|---|---|
| Clean a voice | `item.SetProperties({"AudioVoiceIsolationEnabled": True, "AudioVoiceIsolationAmount": 60, "AudioDialogueLevelerEnabled": True})` |
| Cut the pauses | `item.RippleDeleteSilence({"threshold": -40.0, "preHead": 3, "postTail": 3, "minimumToStrip": 12})`; 60 s of narration became 45 s, picture included |
| Measure | `item.AnalyzeAudioLevels("ITU-R BS.1770-4")` |
| Subtitles | `timeline.CreateSubtitlesFromAudio({"charsPerLine": 24})`; it mishears names, so a person reads them. Swahili needs the extended language models |

Clean first, set the level last. Normalising to -14 LUFS before the leveler came out at -10.7 with peaks over 0 dB. In the
right order with Resolve's limiter at its default it reached -14.3, still peaking at +0.3 dB. ffmpeg's `loudnorm` on the
same sound gave -14.7 and -1.0 dB, so `export` finishes with it (`--keep-sound` leaves the mix alone).

## The window

A script can save, load, export and import a layout (`SaveLayoutPreset`, `LoadLayoutPreset`, `ExportLayoutPreset`,
`ImportLayoutPreset`) but cannot open, close or size a panel. Arrange it once by hand, then it can be saved and carried to
another machine.

A starting point for short vertical films on one screen (our suggestion, not a standard):

- **Cut:** Edit page, one viewer, Media Pool open, Inspector and Mixer closed, timeline tall enough to read the waveforms.
- **Finish:** Edit page, Inspector and Effects open, Media Pool closed.
- **Sound:** Fairlight page, Mixer and meters open.
- Workspace > Layout Presets > Save Layout As Preset. Up to five presets can have a shortcut (Keyboard Customization >
  Application > Workspace > Layout Presets).
- If the window rearranges itself when a vertical timeline opens, that is Preferences > User > UI Settings > Use optimized UI
  layouts for vertical video.
