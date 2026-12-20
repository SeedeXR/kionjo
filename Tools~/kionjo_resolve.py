"""Kionjo Resolve bridge: a DaVinci Resolve timeline as a surface the person and an agent both edit.

    push   a Kionjo draft (its FCP7 XML and <draft>.timeline.json) becomes a new timeline, every clip tagged
           with its shot in a marker
    pull   any timeline becomes <Kionjo>/cut/from-resolve/<timeline>-<stamp>.edit.json (plus an .otio export),
           with a diff against the plan Kionjo pushed
    notes  the person's markers and the clips they have selected

Needs DaVinci Resolve Studio running (scripting is Studio-only from 21.1). Stdlib only; runs under `python -I`.
Design: Documentation~/Design/Kionjo-Resolve-Design.md. Measured on Resolve 21.1.2: an imported XML's clip in and
out count at the sequence rate; GetSourceStartFrame/GetSourceEndFrame count in the source's own frames (end
exclusive); the FPS clip property is the source rate.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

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


# ---------------------------------------------------------------------------------------------------- command line

def main(argv=None):
    parser = argparse.ArgumentParser(prog="kionjo_resolve", description=__doc__.split("\n\n")[0])
    verbs = parser.add_subparsers(dest="verb", required=True)
    p = verbs.add_parser("push", help="lay out a Kionjo draft as a new timeline")
    p.add_argument("draft", help="the draft folder, e.g. Kionjo/cut/draft22")
    p.add_argument("--idea", default="", help="a few words naming the idea, used in the timeline name")
    p.add_argument("--switch", action="store_true", help="open the trailer's project even if another one is open")
    p = verbs.add_parser("pull", help="read a timeline back as an edit file and a diff")
    p.add_argument("--timeline", help="timeline name (default: the current timeline)")
    p.add_argument("--kionjo", default="Kionjo", help="the project's Kionjo folder (default: ./Kionjo)")
    verbs.add_parser("notes", help="the person's markers and selected clips")
    args = parser.parse_args(argv)

    resolve = connect()
    if resolve is None:
        print("Resolve is not running, or external scripting is off "
              "(Preferences > System > General > External scripting using: Local).", file=sys.stderr)
        return 2
    try:
        if args.verb == "push":
            print(json.dumps(push(resolve, args.draft, args.idea, args.switch), indent=1))
        elif args.verb == "pull":
            edit, lines, path = pull(resolve, args.kionjo, args.timeline)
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
