"""Kionjo Resolve bridge: a DaVinci Resolve timeline as a surface the person and an agent both edit.

    push   a Kionjo draft (its FCP7 XML and <draft>.timeline.json) becomes a new timeline, every clip tagged
           with its shot in a marker
    pull   any timeline becomes <Kionjo>/cut/from-resolve/<timeline>-<stamp>.edit.json (plus an .otio export),
           with a diff against the plan Kionjo pushed
    notes  the person's markers and the clips they have selected

For a journal story (kionjo_journal.py), from any tool and without a Kionjo draft:
    lay     a new timeline from the story's videos, in step order, or from a list of picks
    answer  a copy of a timeline, the person's or Kionjo's, for the agent to work in; the original is never touched
    export  render a timeline small enough to upload, and put the file on the story's card
    pull    with --story, reads a story's timeline back

Needs DaVinci Resolve Studio running (scripting is Studio-only from 21.1). Stdlib only; runs under `python -I`.
Design: Documentation~/Design/Kionjo-Resolve-Design.md and Kionjo-Stories-Design.md. Measured on Resolve 21.1.2: an imported XML's clip in and
out count at the sequence rate; GetSourceStartFrame/GetSourceEndFrame count in the source's own frames (end
exclusive); the FPS clip property is the source rate.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kionjo_journal as kj  # noqa: E402

TAG_PREFIX = "kionjo:"
TAG_COLOR = "Cream"
TAG_NAME = "kionjo"


# ---------------------------------------------------------------------------------------------------- shot tags

def make_tag(shot, label, draft):
    """customData of the marker that carries a clip's shot."""
    return f"{TAG_PREFIX}shot={shot or ''};label={label};draft={draft}"


def parse_tag(custom_data):
    """{'shot', 'label', 'draft'} from a Kionjo marker's customData; None for anything else (the person's)."""
    if not custom_data or not custom_data.startswith(TAG_PREFIX):
        return None
    out = {}
    for part in custom_data[len(TAG_PREFIX):].split(";"):
        key, _, value = part.partition("=")
        if key:
            out[key] = value
    return out


# ---------------------------------------------------------------------------------------------------- reading

def _fps(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _marker_film_seconds(frame, fps, clip=None):
    """Film seconds of a marker. Measured on Resolve 21.1.2: timeline marker ids count frames from the timeline's
    start; clip marker ids count timeline-rate frames from the start of the clip's source media (they span the whole
    file), so the clip's in point comes off."""
    if clip is None:
        return frame / fps
    return clip["filmStart"] + frame / fps - (clip["inSeconds"] or 0.0)


def _read_item(item, track, index, start_frame, fps, warnings):
    mpi = item.GetMediaPoolItem()
    clip = {
        "uid": item.GetUniqueId(), "track": track, "trackIndex": index, "kind": "media" if mpi else "title",
        "name": item.GetName(), "source": None, "sourceFps": None, "sourceIn": None, "sourceOut": None,
        "inSeconds": None, "outSeconds": None,
        "filmStart": (item.GetStart() - start_frame) / fps, "filmEnd": (item.GetEnd() - start_frame) / fps,
        "enabled": bool(item.GetClipEnabled()), "color": item.GetClipColor() or "", "tag": None,
    }
    if mpi:
        src_fps = _fps(mpi.GetClipProperty("FPS"))
        if not src_fps:
            src_fps = fps
            warnings.append(f"{clip['name']}: source frame rate unreadable; assumed the timeline's {fps:g} fps.")
        clip.update(source=mpi.GetClipProperty("File Path") or None, sourceFps=src_fps,
                    sourceIn=item.GetSourceStartFrame(), sourceOut=item.GetSourceEndFrame())
        clip["inSeconds"] = clip["sourceIn"] / src_fps
        clip["outSeconds"] = clip["sourceOut"] / src_fps
    return clip


def _note(info, at, fps, clip):
    tag = clip["tag"] if clip else None
    return {"at": at, "duration": (info.get("duration") or 0) / fps, "color": info.get("color", ""),
            "name": info.get("name", ""), "note": info.get("note", ""), "clipUid": clip["uid"] if clip else None,
            "shot": tag.get("shot") if tag else None, "label": tag.get("label") if tag else None}


def read_timeline(timeline):
    """The edit model of a timeline: its clips in film order, the person's markers, and the selection."""
    warnings = []
    fps = _fps(timeline.GetSetting("timelineFrameRate"))
    if not fps:
        fps = 30.0
        warnings.append("Timeline frame rate unreadable; assumed 30 fps.")
    start = timeline.GetStartFrame() or 0
    clips, raw_markers = [], []
    for track in ("video", "audio"):
        for index in range(1, (timeline.GetTrackCount(track) or 0) + 1):
            for item in timeline.GetItemListInTrack(track, index) or []:
                clip = _read_item(item, track, index, start, fps, warnings)
                for frame, info in sorted((item.GetMarkers() or {}).items()):
                    tag = parse_tag(info.get("customData"))
                    if tag and clip["tag"] is None:
                        clip["tag"] = tag
                    elif not tag:
                        raw_markers.append((frame, info, clip))
                clips.append(clip)
    clips.sort(key=lambda c: (c["filmStart"], c["track"] == "audio", c["trackIndex"]))

    markers = [_note(info, _marker_film_seconds(frame, fps, clip), fps, clip) for frame, info, clip in raw_markers]
    for frame, info in sorted((timeline.GetMarkers() or {}).items()):
        if parse_tag(info.get("customData")):
            continue
        at = _marker_film_seconds(frame, fps)
        under = [c for c in clips if c["track"] == "video" and c["enabled"] and c["filmStart"] <= at < c["filmEnd"]]
        markers.append(_note(info, at, fps, max(under, key=lambda c: c["trackIndex"]) if under else None))
    markers.sort(key=lambda m: m["at"])

    return {"timeline": timeline.GetName(), "uid": timeline.GetUniqueId(), "fps": fps, "startFrame": start,
            "clips": clips, "markers": markers, "warnings": warnings,
            "selection": [i.GetUniqueId() for i in (timeline.GetSelectedClips() or [])]}


def fingerprint(edit):
    """sha1 of what the clips are and where; changes when anyone trims, moves, adds, removes or disables a clip."""
    rows = sorted(((c["track"], c["trackIndex"], c["source"] or c["name"], c["sourceIn"], c["sourceOut"],
                    round(c["filmStart"], 3), c["enabled"]) for c in edit["clips"]), key=repr)  # titles hold None
    return hashlib.sha1(repr(rows).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------------- diff

def _ordinal(n):
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _lcs(a, b):
    """Longest common subsequence of two lists of labels."""
    table = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            table[i][j] = table[i + 1][j + 1] + 1 if a[i] == b[j] else max(table[i + 1][j], table[i][j + 1])
    out, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            out.append(a[i]); i += 1; j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


def _same_file(a, b):
    return bool(a and b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def _labels(video, segments, by_label):
    """Each video clip's shot label: its tag, else (a clip the person dragged in) the one pushed segment it replaces,
    matched by the same source file and overlapping film time."""
    labels = {c["uid"]: c["tag"]["label"] for c in video if c["tag"] and c["tag"].get("label") in by_label}
    missing = [s for s in segments if s["label"] not in labels.values()]
    for c in video:
        if c["uid"] in labels or c["kind"] != "media":
            continue
        fits = [s for s in missing if _same_file(s["source"], c["source"])
                and c["filmStart"] < s["filmStart"] + s["duration"] and s["filmStart"] < c["filmEnd"]]
        if len(fits) == 1:
            labels[c["uid"]] = fits[0]["label"]
            missing.remove(fits[0])
    return labels


def diff(sidecar, edit, pushed_frames=None):
    """Plain lines describing how the picture track differs from the pushed plan. Audio is never diffed.
    pushed_frames (label -> [sourceIn, sourceOut] as Resolve read them right after the push) makes trims exact; without
    it the plan's seconds are compared with half a source frame of slack."""
    segments = sorted(sidecar["segments"], key=lambda s: s["filmStart"])
    pushed = [s["label"] for s in segments]
    by_label = {s["label"]: s for s in segments}
    video = [c for c in edit["clips"] if c["track"] == "video"]
    label_of = _labels(video, segments, by_label)
    tagged = [c for c in video if c["uid"] in label_of]

    first, places = {}, {}
    for c in tagged:
        label = label_of[c["uid"]]
        places.setdefault(label, []).append(c["filmStart"])
        first.setdefault(label, c)
    current = list(first)  # film order, first occurrence of each label

    moved, trimmed, added, removed, disabled, twice, notes = [], [], [], [], [], [], []
    keep = set(_lcs([label for label in pushed if label in first], current))
    for pos, label in enumerate(current):
        if label not in keep:
            moved.append(f"moved: {label} now {_ordinal(pos + 1)} (was {_ordinal(pushed.index(label) + 1)})")
    for label in current:
        c, s = first[label], by_label[label]
        if c["inSeconds"] is None:
            continue
        frames = (pushed_frames or {}).get(label)
        if frames:
            old_in, old_out = frames[0] / c["sourceFps"], frames[1] / c["sourceFps"]
            changed = [c["sourceIn"], c["sourceOut"]] != list(frames)
        else:
            old_in, old_out = s["sourceIn"], s["sourceIn"] + s["duration"]
            half_frame = 0.5 / (c["sourceFps"] or edit["fps"])
            changed = abs(c["inSeconds"] - old_in) > half_frame or abs(c["outSeconds"] - old_out) > half_frame
        if changed:
            trimmed.append(f"trimmed: {label} in {old_in:.2f} -> {c['inSeconds']:.2f} s, "
                           f"out {old_out:.2f} -> {c['outSeconds']:.2f} s")
    for c in video:
        if c["kind"] == "media" and c["uid"] not in label_of:
            added.append(f"added: {c['name']} {c['inSeconds']:.2f}-{c['outSeconds']:.2f} s at {c['filmStart']:.1f} s")
    removed = [f"removed: {label}" for label in pushed if label not in first]
    disabled = [f"disabled: {label}" for label in current if not first[label]["enabled"]]
    twice = [f"twice: {label} appears {len(at)} times, at " + " and ".join(f"{t:.1f} s" for t in sorted(at))
             for label, at in places.items() if len(at) > 1]
    for m in edit["markers"]:
        notes.append(f"note {m['label'] or '-'} @ {m['at']:.1f} s [{m['color']}] {m['note'] or m['name']}".rstrip())
    return moved + trimmed + added + removed + disabled + twice + notes


# ---------------------------------------------------------------------------------------------------- Resolve

class BridgeError(Exception):
    """A refusal or failure to report to the person in plain words."""


def connect():
    """The running Resolve, or None. Sets Blackmagic's documented defaults when the environment does not."""
    if sys.platform.startswith("win"):
        api = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
                           r"Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting")
        lib = r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll"
    elif sys.platform == "darwin":
        api = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
        lib = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
    else:
        api = "/opt/resolve/Developer/Scripting"
        lib = "/opt/resolve/libs/Fusion/fusionscript.so"
    os.environ.setdefault("RESOLVE_SCRIPT_API", api)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", lib)
    sys.path.append(os.path.join(os.environ["RESOLVE_SCRIPT_API"], "Modules"))
    try:
        import DaVinciResolveScript
    except ImportError:
        return None
    return DaVinciResolveScript.scriptapp("Resolve")


def timeline_name(existing, draft, idea=""):
    """K <draftShort><letter> <idea>: draft22 -> d22, the first letter not yet used for it."""
    short = "d" + draft[len("draft"):] if draft.startswith("draft") else draft
    for letter in "abcdefghijklmnopqrstuvwxyz":
        prefix = f"K {short}{letter}"
        if not any(n == prefix or n.startswith(prefix + " ") for n in existing):
            return f"{prefix} {idea}".strip()
    raise BridgeError(f"26 Kionjo timelines already exist for {draft}; rename or delete some first.")


def _timelines(project):
    return [project.GetTimelineByIndex(i) for i in range(1, (project.GetTimelineCount() or 0) + 1)]


def _subfolder(pool, parent, name):
    for folder in parent.GetSubFolderList() or []:
        if folder.GetName() == name:
            return folder
    return pool.AddSubFolder(parent, name)


def _ledger_path(kionjo_dir):
    return Path(kionjo_dir) / "cut" / "resolve-ledger.json"


def _read_ledger(kionjo_dir):
    path = _ledger_path(kionjo_dir)
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    except ValueError as err:
        raise BridgeError(f"{path} is not valid JSON ({err}); fix it or move it aside.") from None


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _open_project(resolve, name, switch):
    """The project to push into. Never switches away from a project the person is working in unless asked."""
    pm = resolve.GetProjectManager()
    current = pm.GetCurrentProject()
    if current and current.GetName() == name:
        return current
    idle = current is None or (current.GetName() == "Untitled Project" and not current.GetTimelineCount())
    if not (switch or idle):
        raise BridgeError(f"Resolve has {current.GetName()} open; push targets {name}. "
                          "Save your work, then rerun with --switch.")
    project = pm.LoadProject(name) or pm.CreateProject(name)
    if not project:
        raise BridgeError(f"Resolve could not open or create the project {name}.")
    return project


def push(resolve, draft_dir, idea="", switch=False):
    """Lay out a Kionjo draft as a new tagged timeline; record it in the ledger. Returns the ledger entry."""
    draft_dir = Path(draft_dir).resolve()  # Resolve is another process: it needs absolute paths
    sidecars = sorted(draft_dir.glob("*.timeline.json"))
    if len(sidecars) != 1:
        raise BridgeError(f"{draft_dir} needs exactly one .timeline.json (found {len(sidecars)}); cut it again with Kionjo.")
    sidecar = json.loads(sidecars[0].read_text(encoding="utf-8"))
    xml = sidecars[0].with_name(sidecars[0].name[:-len(".timeline.json")] + ".xml")
    if not xml.exists():
        raise BridgeError(f"{xml} is missing; cut the draft again with Kionjo.")
    draft = sidecar.get("draft") or draft_dir.name
    kionjo_dir = draft_dir.parent.parent
    ledger = _read_ledger(kionjo_dir)  # before touching Resolve: a bad ledger must not leave an unrecorded timeline

    project = _open_project(resolve, sidecar["baseName"], switch)
    name = timeline_name([t.GetName() for t in _timelines(project)], draft, idea)
    pool = project.GetMediaPool()
    pool.SetCurrentFolder(_subfolder(pool, _subfolder(pool, pool.GetRootFolder(), "Kionjo"), draft))
    timeline = pool.ImportTimelineFromFile(str(xml), {"timelineName": name, "importSourceClips": True})
    if not timeline:
        raise BridgeError(f"Resolve could not import {xml}.")
    project.SetCurrentTimeline(timeline)

    fps = _fps(timeline.GetSetting("timelineFrameRate")) or sidecar["fps"]
    start = timeline.GetStartFrame() or 0
    items = sorted(timeline.GetItemListInTrack("video", 1) or [], key=lambda i: i.GetStart())
    segments = sorted(sidecar["segments"], key=lambda s: s["filmStart"])
    if len(items) == len(segments):
        pairs = list(zip(items, segments))
    else:  # match by position on the film, one frame of slack
        pairs = [(i, s) for i in items for s in segments
                 if abs(round(s["filmStart"] * fps) - (i.GetStart() - start)) <= 1]
    tagged = {id(item) for item, seg in pairs
              if item.AddMarker(0, TAG_COLOR, TAG_NAME, "", 1, make_tag(seg.get("shotId"), seg["label"], draft))}

    as_read = read_timeline(timeline)
    entry = {"project": project.GetName(), "timeline": name, "uid": timeline.GetUniqueId(), "draft": draft,
             "pushedAt": _now(), "fingerprint": fingerprint(as_read),
             "untagged": [i.GetName() for i in items if id(i) not in tagged]}
    # The frames Resolve holds right after the push: the XML rounds in points to sequence frames, so the plan's own
    # seconds are not what the person starts from. Trims are diffed against these.
    frames = {c["tag"]["label"]: [c["sourceIn"], c["sourceOut"]]
              for c in as_read["clips"] if c["track"] == "video" and c["tag"] and c["sourceIn"] is not None}
    ledger.append(dict(entry, sidecar=sidecar, frames=frames))
    _ledger_path(kionjo_dir).parent.mkdir(parents=True, exist_ok=True)
    _ledger_path(kionjo_dir).write_text(json.dumps(ledger, indent=1), encoding="utf-8")
    return entry


def _find_timeline(resolve, name):
    project = resolve.GetProjectManager().GetCurrentProject()
    if not project:
        raise BridgeError("Resolve has no project open.")
    if name:
        match = [t for t in _timelines(project) if t.GetName() == name]
        if not match:
            raise BridgeError(f"No timeline named {name} in {project.GetName()}.")
        return project, match[0]
    timeline = project.GetCurrentTimeline()
    if not timeline:
        raise BridgeError(f"{project.GetName()} has no current timeline.")
    return project, timeline


def pull(resolve, kionjo_dir, timeline=None):
    """Read a timeline (by name, else the current one) into an edit file, export OTIO beside it, and diff it
    against the plan Kionjo pushed. Returns (edit, diff lines, edit file path)."""
    kionjo_dir = Path(kionjo_dir).resolve()
    if not kionjo_dir.is_dir():
        raise BridgeError(f"No Kionjo folder at {kionjo_dir}; run from the game project or pass --kionjo.")
    project, tl = _find_timeline(resolve, timeline)
    edit = read_timeline(tl)
    edit.update(project=project.GetName(), pulledAt=_now())
    out_dir = Path(kionjo_dir) / "cut" / "from-resolve"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[\\/:*?"<>|]', "_", edit["timeline"]) + "-" + datetime.datetime.now().strftime("%Y%m%d-%H%M")
    otio = out_dir / f"{stem}.otio"
    if not tl.Export(str(otio), resolve.EXPORT_OTIO, None):
        edit["warnings"].append(f"OTIO export failed: {otio}")

    lines = []
    drafts = Counter(c["tag"]["draft"] for c in edit["clips"] if c["tag"] and c["tag"].get("draft"))
    if drafts:
        draft = drafts.most_common(1)[0][0]
        ledger = _read_ledger(kionjo_dir)
        # The push that made this very timeline, else the newest push of the draft its clips came from.
        entries = [e for e in ledger if e.get("uid") == edit["uid"]] or [e for e in ledger if e.get("draft") == draft]
        if entries:
            base = entries[-1]
            edit["baseline"] = {"draft": base["draft"], "timeline": base["timeline"], "pushedAt": base["pushedAt"]}
            lines = diff(base["sidecar"], edit, base.get("frames"))
        else:
            edit["warnings"].append(f"No push of {draft} in this Kionjo folder's ledger; no diff.")
    edit["diff"] = lines
    path = out_dir / f"{stem}.edit.json"
    path.write_text(json.dumps(edit, indent=1), encoding="utf-8")
    return edit, lines, path


def notes(resolve):
    """The person's markers and selected clips on the current timeline; writes nothing."""
    _, tl = _find_timeline(resolve, None)
    edit = read_timeline(tl)
    by_uid = {c["uid"]: c for c in edit["clips"]}
    selection = []
    for uid in edit["selection"]:
        c = by_uid.get(uid, {})
        selection.append({"uid": uid, "name": c.get("name"), "label": (c.get("tag") or {}).get("label"),
                          "filmStart": c.get("filmStart"), "filmEnd": c.get("filmEnd"),
                          "inSeconds": c.get("inSeconds"), "outSeconds": c.get("outSeconds")})
    return {"timeline": edit["timeline"], "markers": edit["markers"], "selection": selection}


# ---------------------------------------------------------------------------------------------------- stories

VIDEO = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mxf"}
STORY_FPS = 30
AUDIO_KBPS = 192
MAX_KBPS, MIN_KBPS = 16000, 1500  # above, no gain a platform keeps; below, 1080p falls apart
EXPORT_GB = 3
HOOK_SECONDS = 2.5
LOUDNESS = "loudnorm=I=-14:TP=-1:LRA=11"  # what the Cut aims at; Resolve's own limiter let peaks over 0 dB through


def story_dir(root, project, feature):
    """Where a story's Resolve ledger, edits and exports live; pull takes it as its Kionjo folder."""
    return kj.card_path(root, project, feature).with_suffix("")


def _story_clips(root, project, feature, picks, warnings):
    """[(path, in seconds, out seconds or None for the whole file, the step it is from, with its sound)]"""
    clips = []
    if picks is not None:
        for p in picks:
            if not p["out"] > p["in"] >= 0:
                raise BridgeError(f"The pick of {p['path']} must end after it starts ({p['in']} to {p['out']} s).")
            clips.append((p["path"], p["in"], p["out"], p.get("step", ""), p.get("sound", True)))
    else:
        for e in kj.story_steps(root, project, feature):
            for m in kj._media(e.get("media")):
                if m["role"] != "still" and Path(m["path"]).suffix.lower() in VIDEO:
                    whole = m["outPoint"] <= m["inPoint"]
                    clips.append((m["path"], m["inPoint"], None if whole else m["outPoint"], Path(e["_folder"]).name, True))
    found = [c for c in clips if os.path.isfile(c[0])]
    warnings += [f"Not found: {c[0]}" for c in clips if c not in found]
    if not found:
        raise BridgeError(f"The story {project} / {feature} has no video to lay out.")
    return [(str(Path(c[0]).resolve()), *c[1:]) for c in found]


def _record(root, project, feature, resolve_project, timeline, draft):
    """Remember a timeline Kionjo made as it is now: in the story's ledger, for pull's diff, and on its card."""
    with kj.locked(root):
        return _record_locked(root, project, feature, resolve_project, timeline, draft)


def _record_locked(root, project, feature, resolve_project, timeline, draft):
    folder = story_dir(root, project, feature)
    ledger = _read_ledger(folder)
    as_read, segments, frames = read_timeline(timeline), [], {}
    for n, c in enumerate((c for c in as_read["clips"] if c["track"] == "video" and c["kind"] == "media"), 1):
        label = (c["tag"] or {}).get("label") or f"{n:02}_{c['name']}"
        if label in frames:
            label = f"{label}_{n:02}"
        segments.append({"label": label, "shotId": (c["tag"] or {}).get("shot") or "", "source": c["source"],
                         "sourceIn": c["inSeconds"], "duration": c["outSeconds"] - c["inSeconds"], "filmStart": c["filmStart"]})
        frames[label] = [c["sourceIn"], c["sourceOut"]]
    entry = {"project": resolve_project.GetName(), "timeline": timeline.GetName(), "uid": timeline.GetUniqueId(), "draft": draft,
             "pushedAt": _now(), "fingerprint": fingerprint(as_read)}
    ledger.append(dict(entry, sidecar={"segments": segments}, frames=frames))
    kj.write_json(_ledger_path(folder), ledger)
    card = kj.load_card(root, project, feature)
    card["timelines"].append({"uid": entry["uid"], "name": entry["timeline"], "project": entry["project"], "made": entry["pushedAt"]})
    if card["status"] == "open":
        card["status"] = "making"
    kj.save_card(root, card)
    return entry


def _add_hook(resolve, timeline, text, warnings):
    """Opening words above the picture. Resolve inserts a title into track 1 and pushes the clips along, so it goes in
    after the last clip and is then moved. Titles need the Edit page open."""
    resolve.OpenPage("edit")
    fps, start, end = round(_fps(timeline.GetSetting("timelineFrameRate")) or STORY_FPS), timeline.GetStartFrame(), timeline.GetEndFrame()
    timeline.SetCurrentTimecode(f"{end // (fps * 3600):02}:{end // (fps * 60) % 60:02}:{end // fps % 60:02}:{end % fps:02}")
    title = timeline.InsertFusionTitleIntoTimeline("Text+")
    if not title:
        warnings.append("Resolve did not add the hook; add it by hand.")
        return
    if timeline.GetTrackCount("video") < 2:
        timeline.AddTrack("video")
    if not timeline.MoveItems([title], {"trackIndex": 2, "startFrame": start}):
        warnings.append("The hook is at the end of the timeline; move it to the start by hand.")
    title.SetRightOffset(title.GetRightOffset() + max(0, title.GetDuration() - round(HOOK_SECONDS * fps)))
    tools = title.GetFusionCompByIndex(1).GetToolList().values()
    words = next(t for t in tools if t.GetAttrs()["TOOLS_RegID"] == "TextPlus")
    for name, value in {"StyledText": text, "Style": "Bold", "Size": 0.09, "Center": {1: 0.5, 2: 0.72}, "Enabled2": 1,
                        "Thickness2": 0.12, "Red2": 0, "Green2": 0, "Blue2": 0}.items():  # white with a black outline
        words.SetInput(name, value)


def lay(resolve, root, project, feature, idea="", picks=None, landscape=False, switch=False, fill=False, hook=""):
    """A new timeline from the story's videos, each clip tagged with its step. fill crops the clips to the whole frame;
    hook is the opening words. Returns the ledger entry and warnings."""
    warnings = []
    clips = _story_clips(root, project, feature, picks, warnings)
    _read_ledger(story_dir(root, project, feature))  # before touching Resolve: a bad ledger must not leave a stray timeline
    card = kj.load_card(root, project, feature)
    rp = _open_project(resolve, _project_name(card), switch)
    if rp.GetTimelineCount() and not card["timelines"]:
        raise BridgeError(f"Resolve already has a project called {rp.GetName()} that this story did not make. "
                          "Give the story another title (card --title), then try again.")
    if not rp.GetTimelineCount():
        rp.SetSetting("timelineFrameRate", str(STORY_FPS))  # Resolve fixes the rate with the first timeline
    pool = rp.GetMediaPool()
    name = timeline_name([t.GetName() for t in _timelines(rp)], "cut1", idea)
    pool.SetCurrentFolder(_subfolder(pool, _subfolder(pool, pool.GetRootFolder(), "Kionjo"), name.split(" ")[1]))
    items = {os.path.normcase(os.path.normpath(i.GetClipProperty("File Path"))): i
             for i in pool.ImportMedia(sorted({c[0] for c in clips})) or []}
    infos, tags = [], []
    for n, (path, a, b, step, sound) in enumerate(clips, 1):
        item = items.get(os.path.normcase(os.path.normpath(path)))
        fps = _fps(item.GetClipProperty("FPS")) if item else None
        if not fps:
            warnings.append(f"Resolve could not read {path}.")
            continue
        end = round(b * fps) if b is not None else int(item.GetClipProperty("Frames") or 0)
        infos.append({"mediaPoolItem": item, "startFrame": round(a * fps), "endFrame": end, **({} if sound else {"mediaType": 1})})
        tags.append(make_tag(step, f"{n:02}_{re.sub('[;=]', '_', Path(path).stem)}", "cut1"))
    if not infos:
        raise BridgeError("Resolve could not read any of the story's videos.")
    timeline = pool.CreateEmptyTimeline(name)
    if not timeline:
        raise BridgeError(f"Resolve could not make the timeline {name}.")
    width, height = (1920, 1080) if landscape else (1080, 1920)
    timeline.SetSetting("useCustomSettings", "1")
    timeline.SetSetting("timelineResolutionWidth", str(width))
    timeline.SetSetting("timelineResolutionHeight", str(height))
    if fill:
        timeline.SetSetting("timelineInputResMismatchBehavior", "scaleToCrop")
    rp.SetCurrentTimeline(timeline)
    pool.AppendToTimeline(infos)
    laid = sorted(timeline.GetItemListInTrack("video", 1) or [], key=lambda i: i.GetStart())
    if len(laid) != len(infos):
        warnings.append(f"Resolve laid out {len(laid)} of {len(infos)} clips.")
    left = list(zip(infos, tags))
    for item in laid:  # by source and in point: Resolve may have refused a clip in between
        source = item.GetMediaPoolItem().GetClipProperty("File Path")
        pair = next((p for p in left if p[0]["mediaPoolItem"].GetClipProperty("File Path") == source
                     and abs(p[0]["startFrame"] - item.GetSourceStartFrame()) <= 1), None)
        if pair:
            left.remove(pair)
            item.AddMarker(0, TAG_COLOR, TAG_NAME, "", 1, pair[1])
    if hook:
        _add_hook(resolve, timeline, hook, warnings)
    return dict(_record(root, project, feature, rp, timeline, "cut1"), warnings=warnings)


def _project_name(card):
    """The Resolve project a story lives in: where its timelines were made, else named after its title."""
    return card["timelines"][-1]["project"] if card["timelines"] else card["title"]


def _story_timeline(resolve, root, project, feature, name):
    """(the open project, the timeline), refusing another project and a timeline Kionjo made for another story."""
    rp, timeline = _find_timeline(resolve, name)
    card = kj.load_card(root, project, feature)
    if rp.GetName() != _project_name(card):
        raise BridgeError(f"Resolve has {rp.GetName()} open; this story is in the project {_project_name(card)}.")
    mine = kj.card_path(root, project, feature)
    for path in (Path(root) / "cards").glob("*.json"):
        if path != mine and timeline.GetUniqueId() in {t["uid"] for t in kj.read_json(path)["timelines"]}:
            raise BridgeError(f"{timeline.GetName()} belongs to the story {path.stem}.")
    return rp, timeline


def answer(resolve, root, project, feature, timeline=None, idea=""):
    """Duplicate a timeline (by name, else the current one) for the agent to work in, and make the copy current."""
    _read_ledger(story_dir(root, project, feature))
    rp, theirs = _story_timeline(resolve, root, project, feature, timeline)
    copy = theirs.DuplicateTimeline(timeline_name([t.GetName() for t in _timelines(rp)], "cut1", idea))
    if not copy:
        raise BridgeError(f"Resolve could not duplicate {theirs.GetName()}.")
    rp.SetCurrentTimeline(copy)
    return dict(_record(root, project, feature, rp, copy, "cut1"), answers=theirs.GetName())


def bit_rate(seconds):
    """Video kb/s that keeps a film of this length under the upload limit with a tenth to spare."""
    kbps = min(MAX_KBPS, int(kj.UPLOAD_LIMIT * 0.9 * 8 / max(seconds, 1) / 1000) - AUDIO_KBPS)
    if kbps < MIN_KBPS:
        raise BridgeError(f"{seconds / 60:.0f} minutes is too long to look good under 100 MB; cut it shorter or post it elsewhere.")
    return kbps


def _finish(file, kbps=None, level=False):
    """Pass a render through ffmpeg: encode the picture again to fit the upload limit, bring the sound to its level."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise BridgeError(f"ffmpeg is not here to finish the export: {file}")
    picture = ["-c:v", "libx264", "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k", "-pix_fmt", "yuv420p"] \
        if kbps else ["-c:v", "copy"]
    sound = (["-af", LOUDNESS, "-ar", "48000"] if level else []) + ["-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k"]
    done_file = file.with_suffix(".finished.mp4")
    done = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(file), *picture, *sound, "-movflags", "+faststart", str(done_file)],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if done.returncode:
        done_file.unlink(missing_ok=True)
        raise BridgeError(f"ffmpeg could not finish the export: {done.stderr.strip()[-300:]}")
    done_file.replace(file)


def _running_since(pid, since):
    """Whether the process that took a lock still runs (not a later process that was given its number)."""
    if not sys.platform.startswith("win"):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        return True
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied: it exists and is someone else's
    try:
        handle = wintypes.HANDLE(handle)
        code, times = wintypes.DWORD(), [wintypes.FILETIME() for _ in range(4)]
        kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        if code.value != 259:  # STILL_ACTIVE
            return False
        kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times))
        started = ((times[0].dwHighDateTime << 32) + times[0].dwLowDateTime) / 1e7 - 11644473600
        return started <= datetime.datetime.fromisoformat(since).timestamp() + 2
    except ValueError:
        return True  # an unreadable time: believe the lock
    finally:
        kernel.CloseHandle(handle)


class HeavyLock:
    """The machine-wide lock Kionjo takes for heavy work (Editor/Progress/HeavyLock.cs)."""

    def __init__(self, owner, gb):
        self.path = Path(os.environ.get("KIONJO_LOCKS") or Path.home() / ".kionjo") / "heavy.lock"
        self.holder = {"owner": owner, "pid": os.getpid(), "gb": gb, "since": datetime.datetime.now().isoformat(timespec="seconds")}

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                with open(self.path, "x", encoding="utf-8") as f:
                    json.dump(self.holder, f)
                return self
            except FileExistsError:
                try:
                    held = json.loads(self.path.read_text(encoding="utf-8-sig"))
                    if _running_since(int(held["pid"]), held["since"]):
                        raise BridgeError(f"Other heavy work is running: {held['owner']}. Try again when it is done.")
                except (ValueError, KeyError, TypeError, FileNotFoundError):
                    pass
                self.path.unlink(missing_ok=True)
        raise BridgeError("Another program took the heavy-work lock first. Try again when it is done.")

    def __exit__(self, *_):
        self.path.unlink(missing_ok=True)


def _free_gb():
    """Memory Windows can still promise, in GB; None elsewhere."""
    if not sys.platform.startswith("win"):
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "free", "totalPage", "freePage", "totalVirtual", "freeVirtual", "extended")]
    status = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.freePage / 1024 ** 3


def export(resolve, root, project, feature, platform, timeline=None, keep_sound=False):
    """Render a timeline (by name, else the current one) under the upload limit, bring its sound to -14 LUFS unless
    keep_sound, and put it on the card."""
    rp, tl = _story_timeline(resolve, root, project, feature, timeline)
    if rp.IsRenderingInProgress():
        raise BridgeError("Resolve is already rendering. Try again when it is done.")
    fps = _fps(tl.GetSetting("timelineFrameRate")) or STORY_FPS
    seconds = (tl.GetEndFrame() - tl.GetStartFrame()) / fps
    free, need = _free_gb(), 2 * EXPORT_GB + float(os.environ.get("KIONJO_KEEP_FREE_GB") or 8)
    if free is not None and free < need:
        raise BridgeError(f"Only {free:.1f} GB of memory is free; an export wants {need:.0f} GB. Close something and try again.")
    platform = platform.lower()
    folder = story_dir(root, project, feature) / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    n = 1
    while any(folder.glob(f"{kj.slug(platform)}-v{n:02}.*")):
        n += 1
    file = folder / f"{kj.slug(platform)}-v{n:02}.mp4"
    with HeavyLock(f"Resolve export of {tl.GetName()}", EXPORT_GB):
        rp.SetCurrentTimeline(tl)
        ready = rp.SetCurrentRenderFormatAndCodec("mp4", "H264") and rp.SetRenderSettings({
            "SelectAllFrames": True, "TargetDir": str(folder.resolve()), "CustomName": file.stem, "ExportVideo": True, "ExportAudio": True,
            "FormatWidth": int(tl.GetSetting("timelineResolutionWidth")), "FormatHeight": int(tl.GetSetting("timelineResolutionHeight")),
            "AudioCodec": "aac", "NetworkOptimization": True})  # no VideoQuality: Resolve 21.1.2 refuses every value
        job = rp.AddRenderJob() if ready else None
        if not job:
            raise BridgeError("Resolve did not accept the export settings.")
        try:
            if not rp.StartRendering([job]):
                raise BridgeError("Resolve did not start the export.")
            while (status := rp.GetRenderJobStatus(job) or {}).get("JobStatus") in ("Ready", "Rendering"):
                time.sleep(1)
        finally:
            if rp.IsRenderingInProgress():  # interrupted: do not free the lock with the render still going
                rp.StopRendering()
            rp.DeleteRenderJob(job)
        if status.get("JobStatus") != "Complete" or not file.is_file():
            raise BridgeError(f"The export did not finish: {status.get('Error') or status.get('JobStatus') or 'no file was written'}.")
        heard = any(tl.GetItemListInTrack("audio", n) for n in range(1, (tl.GetTrackCount("audio") or 0) + 1))
        level, kbps = heard and not keep_sound, bit_rate(seconds) if file.stat().st_size > kj.UPLOAD_LIMIT else None
        if level or kbps:
            _finish(file, kbps, level)
    size = file.stat().st_size
    if size > kj.UPLOAD_LIMIT:
        raise BridgeError(f"The export is {size / 1048576:.0f} MB, over the 100 MB upload limit: {file}")
    kj.change_card(root, project, feature, export=(platform, file.resolve()))
    return {"file": file.resolve().as_posix(), "mb": round(size / 1048576, 1), "sound": "-14 LUFS" if level else "as mixed" if heard else "none",
            "timeline": tl.GetName()}


# ---------------------------------------------------------------------------------------------------- command line

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="kionjo_resolve", description=__doc__.split("\n\n")[0])
    verbs = parser.add_subparsers(dest="verb", required=True)
    p = verbs.add_parser("push", help="lay out a Kionjo draft as a new timeline")
    p.add_argument("draft", help="the draft folder, e.g. Kionjo/cut/draft22")
    p.add_argument("--idea", default="", help="a few words naming the idea, used in the timeline name")
    p.add_argument("--switch", action="store_true", help="open the trailer's project even if another one is open")
    p = verbs.add_parser("pull", help="read a timeline back as an edit file and a diff")
    p.add_argument("--timeline", help="timeline name (default: the current timeline)")
    p.add_argument("--kionjo", default="Kionjo", help="the project's Kionjo folder (default: ./Kionjo)")
    p.add_argument("--story", nargs=2, metavar=("PROJECT", "FEATURE"), help="a journal story instead of a Kionjo folder")
    p.add_argument("--journal")
    verbs.add_parser("notes", help="the person's markers and selected clips")
    for verb, text in (("lay", "lay out a story as a new timeline"), ("answer", "copy a timeline to work in"),
                       ("export", "render a timeline for a platform")):
        p = verbs.add_parser(verb, help=text)
        p.add_argument("project")
        p.add_argument("feature")
        p.add_argument("--journal", help="the journal folder (default: KIONJO_JOURNAL, else ~/KionjoJournal)")
        if verb == "export":
            p.add_argument("--platform", required=True)
            p.add_argument("--keep-sound", action="store_true", help="leave the sound level as mixed in Resolve")
        else:
            p.add_argument("--idea", default="", help="a few words naming the idea, used in the timeline name")
        if verb == "lay":
            p.add_argument("--picks", help="a JSON list of {path, in, out, step, sound}, in film order, in seconds; sound false leaves it out")
            p.add_argument("--landscape", action="store_true", help="1920x1080 instead of 1080x1920")
            p.add_argument("--fill", action="store_true", help="crop the clips to fill the frame instead of leaving bars")
            p.add_argument("--hook", default="", help="opening words shown above the picture for the first seconds")
            p.add_argument("--switch", action="store_true", help="open the story's project even if another one is open")
        else:
            p.add_argument("--timeline", help="timeline name (default: the current timeline)")
    args = parser.parse_args(argv)

    resolve = connect()
    if resolve is None:
        print("Resolve is not running, or external scripting is off "
              "(Preferences > System > General > External scripting using: Local).", file=sys.stderr)
        return 2
    try:
        if args.verb == "push":
            print(json.dumps(push(resolve, args.draft, args.idea, args.switch), indent=1))
        elif args.verb in ("lay", "answer", "export"):
            root = kj.journal_root(args.journal)
            if args.verb == "lay":
                out = lay(resolve, root, args.project, args.feature, args.idea, kj.read_json(args.picks) if args.picks else None,
                          args.landscape, args.switch, args.fill, args.hook.replace("\\n", "\n"))
            elif args.verb == "answer":
                out = answer(resolve, root, args.project, args.feature, args.timeline, args.idea)
            else:
                out = export(resolve, root, args.project, args.feature, args.platform, args.timeline, args.keep_sound)
            print(json.dumps(out, indent=1, ensure_ascii=False))
        elif args.verb == "pull":
            folder = args.kionjo
            if args.story:
                folder = story_dir(kj.journal_root(args.journal), *args.story)
                _story_timeline(resolve, kj.journal_root(args.journal), *args.story, args.timeline)
            edit, lines, path = pull(resolve, folder, args.timeline)
            print(path)
            for warning in edit["warnings"]:
                print("warning:", warning)
            print("\n".join(lines) if lines else f"no diff ({len(edit['clips'])} clips listed)")
        else:
            out = notes(resolve)
            print(f"timeline: {out['timeline']}")
            for m in out["markers"]:
                print(f"note {m['label'] or '-'} @ {m['at']:.1f} s [{m['color']}] {m['note'] or m['name']}")
            for c in out["selection"]:
                print(f"selected: {c['label'] or c['name']} at {c['filmStart']:.1f}-{c['filmEnd']:.1f} s")
    except BridgeError as err:
        print(err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
