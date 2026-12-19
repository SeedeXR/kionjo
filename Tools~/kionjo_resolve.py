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
import hashlib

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
    """Film seconds of a marker. Timeline markers count frames from the timeline start; clip markers count timeline
    frames from the clip's left edge. One place to correct if Resolve proves otherwise (verify live)."""
    return (clip["filmStart"] if clip else 0.0) + frame / fps


def _read_item(item, track, index, start_frame, fps):
    mpi = item.GetMediaPoolItem()
    clip = {
        "uid": item.GetUniqueId(), "track": track, "trackIndex": index, "kind": "media" if mpi else "title",
        "name": item.GetName(), "source": None, "sourceFps": None, "sourceIn": None, "sourceOut": None,
        "inSeconds": None, "outSeconds": None,
        "filmStart": (item.GetStart() - start_frame) / fps, "filmEnd": (item.GetEnd() - start_frame) / fps,
        "enabled": bool(item.GetClipEnabled()), "color": item.GetClipColor() or "", "tag": None,
    }
    if mpi:
        src_fps = _fps(mpi.GetClipProperty("FPS")) or fps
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
    fps = _fps(timeline.GetSetting("timelineFrameRate")) or 30.0
    start = timeline.GetStartFrame() or 0
    clips, raw_markers = [], []
    for track in ("video", "audio"):
        for index in range(1, (timeline.GetTrackCount(track) or 0) + 1):
            for item in timeline.GetItemListInTrack(track, index) or []:
                clip = _read_item(item, track, index, start, fps)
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
            "clips": clips, "markers": markers,
            "selection": [i.GetUniqueId() for i in (timeline.GetSelectedClips() or [])]}


def fingerprint(edit):
    """sha1 of what the clips are and where; changes when anyone trims, moves, adds, removes or disables a clip."""
    rows = sorted((c["track"], c["trackIndex"], c["source"] or c["name"], c["sourceIn"], c["sourceOut"],
                   round(c["filmStart"], 3), c["enabled"]) for c in edit["clips"])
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


def diff(sidecar, edit):
    """Plain lines describing how the picture track differs from the pushed plan. Audio is never diffed."""
    segments = sorted(sidecar["segments"], key=lambda s: s["filmStart"])
    pushed = [s["label"] for s in segments]
    by_label = {s["label"]: s for s in segments}
    video = [c for c in edit["clips"] if c["track"] == "video"]
    tagged = [c for c in video if c["tag"] and c["tag"].get("label") in by_label]

    first, counts = {}, {}
    for c in tagged:
        label = c["tag"]["label"]
        counts[label] = counts.get(label, 0) + 1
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
        old_in, old_out = s["sourceIn"], s["sourceIn"] + s["duration"]
        half_frame = 0.5 / (c["sourceFps"] or edit["fps"])
        if abs(c["inSeconds"] - old_in) > half_frame or abs(c["outSeconds"] - old_out) > half_frame:
            trimmed.append(f"trimmed: {label} in {old_in:.2f} -> {c['inSeconds']:.2f} s, "
                           f"out {old_out:.2f} -> {c['outSeconds']:.2f} s")
    for c in video:
        if c["kind"] == "media" and not (c["tag"] and c["tag"].get("label") in by_label):
            added.append(f"added: {c['name']} {c['inSeconds']:.2f}-{c['outSeconds']:.2f} s at {c['filmStart']:.1f} s")
    removed = [f"removed: {label}" for label in pushed if label not in first]
    disabled = [f"disabled: {label}" for label in current if not first[label]["enabled"]]
    twice = [f"twice: {label} appears {n} times" for label, n in counts.items() if n > 1]
    for m in edit["markers"]:
        notes.append(f"note {m['label'] or '-'} @ {m['at']:.1f} s [{m['color']}] {m['note'] or m['name']}".rstrip())
    return moved + trimmed + added + removed + disabled + twice + notes
