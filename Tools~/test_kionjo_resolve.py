"""Tests for kionjo_resolve.py against fake Resolve objects. Run:
    python -m unittest discover -s "Tools~" -p "test_kionjo_resolve.py" -v
The fakes expose only the Resolve scripting calls the bridge uses, with the semantics measured on Resolve 21.1.2:
source frames count in the source's own rate (end exclusive), the FPS clip property is a number."""
import itertools
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kionjo_resolve as kr  # noqa: E402

_uids = itertools.count(1)


class FakeMediaPoolItem:
    def __init__(self, path, fps):
        self.path, self.fps = path, fps

    def GetName(self):
        return os.path.basename(self.path)

    def GetClipProperty(self, name=None):
        props = {"File Path": self.path, "FPS": self.fps}
        return props if name is None else props.get(name, "")


class FakeItem:
    def __init__(self, start, end, src_start=0, src_end=0, mpi=None, name=None, enabled=True, color="", markers=None):
        self.start, self.end, self.src_start, self.src_end, self.mpi = start, end, src_start, src_end, mpi
        self.name = name or (mpi.GetName() if mpi else "Text+")
        self.enabled, self.color = enabled, color
        self.markers = dict(markers or {})
        self.uid = f"item-{next(_uids)}"

    def GetName(self): return self.name
    def GetStart(self, subframe=False): return self.start
    def GetEnd(self, subframe=False): return self.end
    def GetSourceStartFrame(self): return self.src_start
    def GetSourceEndFrame(self): return self.src_end
    def GetMediaPoolItem(self): return self.mpi
    def GetMarkers(self): return dict(self.markers)
    def GetClipEnabled(self): return self.enabled
    def GetClipColor(self): return self.color
    def GetUniqueId(self): return self.uid

    def AddMarker(self, frame, color, name, note, duration, custom=None):
        if frame in self.markers:
            return False
        self.markers[frame] = {"color": color, "name": name, "note": note, "duration": duration, "customData": custom or ""}
        return True


class FakeTimeline:
    def __init__(self, name="T", fps=30, start=0, video=None, audio=None, markers=None, selected=None):
        self.name, self.fps, self.start = name, fps, start
        self.tracks = {"video": video or [[]], "audio": audio or []}
        self.markers = dict(markers or {})
        self.selected = selected or []
        self.uid = f"tl-{next(_uids)}"
        self.exported = []

    def GetName(self): return self.name
    def GetUniqueId(self): return self.uid
    def GetStartFrame(self): return self.start
    def GetSetting(self, key=None): return str(self.fps) if key == "timelineFrameRate" else {}
    def GetTrackCount(self, kind): return len(self.tracks.get(kind, []))
    def GetItemListInTrack(self, kind, i): return list(self.tracks[kind][i - 1])
    def GetMarkers(self): return dict(self.markers)
    def GetSelectedClips(self): return list(self.selected)

    def Export(self, path, kind, sub=None):
        Path(path).write_text("otio", encoding="utf-8")
        self.exported.append(path)
        return True


def tag(label, shot=None, draft="draft22"):
    return {0: {"color": "Cream", "name": "kionjo", "note": "", "duration": 1,
                "customData": kr.make_tag(shot or f"id-{label}", label, draft)}}


SIDECAR = {
    "draft": "draft22", "baseName": "Trailer", "fps": 30, "width": 1280, "height": 720, "totalSeconds": 8.0,
    "segments": [
        {"label": "01_C01", "shotId": "id-01_C01", "kind": "Black", "source": "D:/cut/draft22/seg/01_C01.mp4",
         "sourceIn": 0.0, "duration": 2.0, "filmStart": 0.0, "lines": []},
        {"label": "02_S01", "shotId": "id-02_S01", "kind": "Video", "source": "D:/T/a.mp4",
         "sourceIn": 0.5, "duration": 2.0, "filmStart": 2.0, "lines": []},
        {"label": "03_S02", "shotId": "id-03_S02", "kind": "Video", "source": "D:/T/eye.mp4",
         "sourceIn": 10.0, "duration": 2.0, "filmStart": 4.0, "lines": []},
        {"label": "04_S03", "shotId": "id-04_S03", "kind": "Video", "source": "D:/T/b.mp4",
         "sourceIn": 1.0, "duration": 2.0, "filmStart": 6.0, "lines": []},
    ],
}


class TagTests(unittest.TestCase):
    def test_tag_round_trip(self):
        self.assertEqual({"shot": "a", "label": "02_S01", "draft": "draft22"},
                         kr.parse_tag(kr.make_tag("a", "02_S01", "draft22")))

    def test_parse_tag_ignores_person_data(self):
        self.assertIsNone(kr.parse_tag("my note"))
        self.assertIsNone(kr.parse_tag(""))
        self.assertIsNone(kr.parse_tag(None))


class ReadTimelineTests(unittest.TestCase):
    def test_read_36fps_clip_seconds(self):
        item = FakeItem(60, 120, 360, 432, FakeMediaPoolItem("D:/T/eye.mp4", 36.0))
        clip = kr.read_timeline(FakeTimeline(video=[[item]]))["clips"][0]
        self.assertEqual("media", clip["kind"])
        self.assertEqual("D:/T/eye.mp4", clip["source"])
        self.assertEqual((360, 432), (clip["sourceIn"], clip["sourceOut"]))
        self.assertAlmostEqual(10.0, clip["inSeconds"])
        self.assertAlmostEqual(12.0, clip["outSeconds"])
        self.assertAlmostEqual(2.0, clip["filmStart"])
        self.assertAlmostEqual(4.0, clip["filmEnd"])

    def test_film_time_counts_from_timeline_start(self):
        item = FakeItem(108060, 108120, 0, 60, FakeMediaPoolItem("D:/T/a.mp4", 30.0))
        edit = kr.read_timeline(FakeTimeline(start=108000, video=[[item]]))
        self.assertAlmostEqual(2.0, edit["clips"][0]["filmStart"])
        self.assertEqual(108000, edit["startFrame"])

    def test_title_without_media_is_listed(self):
        clip = kr.read_timeline(FakeTimeline(video=[[FakeItem(0, 30)]]))["clips"][0]
        self.assertEqual("title", clip["kind"])
        self.assertIsNone(clip["source"])
        self.assertIsNone(clip["inSeconds"])

    def test_markers_split_person_from_kionjo_and_map_to_film(self):
        markers = tag("03_S02")
        markers[15] = {"color": "Blue", "name": "", "note": "hold longer", "duration": 1, "customData": ""}
        item = FakeItem(60, 120, 360, 432, FakeMediaPoolItem("D:/T/eye.mp4", 36.0), markers=markers)
        tl = FakeTimeline(video=[[item]], markers={90: {"color": "Red", "name": "pace", "note": "", "duration": 30,
                                                       "customData": ""}}, selected=[item])
        edit = kr.read_timeline(tl)
        self.assertEqual("03_S02", edit["clips"][0]["tag"]["label"])
        notes = sorted(edit["markers"], key=lambda m: m["at"])
        self.assertEqual(2, len(notes), "the Kionjo tag marker is not a note")
        self.assertAlmostEqual(2.5, notes[0]["at"])
        self.assertEqual("hold longer", notes[0]["note"])
        self.assertEqual("03_S02", notes[0]["label"])
        self.assertAlmostEqual(3.0, notes[1]["at"])
        self.assertAlmostEqual(1.0, notes[1]["duration"])
        self.assertEqual("id-03_S02", notes[1]["shot"])
        self.assertEqual(item.uid, notes[1]["clipUid"])
        self.assertEqual([item.uid], edit["selection"])


def pushed_timeline(**changes):
    """The timeline a push of SIDECAR makes, with per-label changes: dict(label -> dict of FakeItem kwargs)."""
    items = []
    for seg in SIDECAR["segments"]:
        fps = 36.0 if "eye" in seg["source"] else 30.0
        kw = dict(start=round(seg["filmStart"] * 30), end=round((seg["filmStart"] + seg["duration"]) * 30),
                  src_start=round(seg["sourceIn"] * fps), src_end=round((seg["sourceIn"] + seg["duration"]) * fps),
                  mpi=FakeMediaPoolItem(seg["source"], fps), markers=tag(seg["label"]))
        kw.update(changes.get(seg["label"], {}))
        if kw.pop("drop", False):
            continue
        items.append(FakeItem(**kw))
    return items


class DiffTests(unittest.TestCase):
    def test_unchanged_timeline_has_empty_diff(self):
        self.assertEqual([], kr.diff(SIDECAR, kr.read_timeline(FakeTimeline(video=[pushed_timeline()]))))

    def test_diff_trim_move_add_remove_disable_note(self):
        items = pushed_timeline(**{
            # trimmed: the 36 fps take now starts at 11.0 s and ends at 12.5 s
            "03_S02": dict(src_start=396, src_end=450, start=0, end=45,
                           markers={**tag("03_S02"), 9: {"color": "Blue", "name": "", "note": "hold longer",
                                                          "duration": 1, "customData": ""}}),
            "01_C01": dict(start=45, end=105),            # moved after it
            "02_S01": dict(start=105, end=165, enabled=False),
            "04_S03": dict(drop=True),                    # removed
        })
        items.append(FakeItem(165, 225, 360, 420, FakeMediaPoolItem("D:/T/new.mp4", 30.0)))  # added
        lines = kr.diff(SIDECAR, kr.read_timeline(FakeTimeline(video=[items])))
        self.assertEqual([
            "moved: 03_S02 now 1st (was 3rd)",
            "trimmed: 03_S02 in 10.00 -> 11.00 s, out 12.00 -> 12.50 s",
            "added: new.mp4 12.00-14.00 s at 5.5 s",
            "removed: 04_S03",
            "disabled: 02_S01",
            "note 03_S02 @ 0.3 s [Blue] hold longer",
        ], lines)

    def test_diff_shot_twice(self):
        items = pushed_timeline()
        items.append(FakeItem(240, 300, 360, 432, FakeMediaPoolItem("D:/T/eye.mp4", 36.0), markers=tag("03_S02")))
        lines = kr.diff(SIDECAR, kr.read_timeline(FakeTimeline(video=[items])))
        self.assertIn("twice: 03_S02 appears 2 times", lines)

    def test_diff_ignores_audio(self):
        audio = [[FakeItem(0, 300, 0, 300, FakeMediaPoolItem("D:/M/music.mp3", 30.0))]]
        self.assertEqual([], kr.diff(SIDECAR, kr.read_timeline(FakeTimeline(video=[pushed_timeline()], audio=audio))))


class FingerprintTests(unittest.TestCase):
    def test_fingerprint_changes_on_trim_only(self):
        a = kr.fingerprint(kr.read_timeline(FakeTimeline(video=[pushed_timeline()])))
        b = kr.fingerprint(kr.read_timeline(FakeTimeline(video=[pushed_timeline()])))
        c = kr.fingerprint(kr.read_timeline(FakeTimeline(video=[pushed_timeline(**{"02_S01": dict(src_start=16)})])))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertRegex(a, r"^[0-9a-f]{40}$")


if __name__ == "__main__":
    unittest.main()
