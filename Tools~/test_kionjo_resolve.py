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
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kionjo_journal as kj  # noqa: E402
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
        if not os.path.isabs(path):
            return False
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
        # Clip marker ids count timeline frames from the start of the source media (measured on Resolve 21.1.2):
        # this clip shows source 10.0-12.0 s, so 0.5 s into it is id 315.
        markers[315] = {"color": "Blue", "name": "", "note": "hold longer", "duration": 1, "customData": ""}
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


def pushed_timeline(tags=True, sidecar=None, **changes):
    """The items a push of SIDECAR makes (tagged, or as Resolve imports them when tags=False), with per-label
    changes: label -> dict of FakeItem kwargs."""
    items = []
    for seg in (sidecar or SIDECAR)["segments"]:
        fps = 36.0 if "eye" in seg["source"] else 30.0
        start, end = round(seg["filmStart"] * 30), round((seg["filmStart"] + seg["duration"]) * 30)
        src_in = round(round(seg["sourceIn"] * 30) / 30 * fps)  # the XML rounds to sequence frames
        kw = dict(start=start, end=end, src_start=src_in, src_end=src_in + round((end - start) / 30 * fps),
                  mpi=FakeMediaPoolItem(seg["source"], fps), markers=tag(seg["label"]) if tags else None)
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
                           markers={**tag("03_S02"), 339: {"color": "Blue", "name": "", "note": "hold longer",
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
        self.assertIn("twice: 03_S02 appears 2 times, at 4.0 s and 8.0 s", lines)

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


# ------------------------------------------------------------------------------------------------ push / pull

class FakeFolder:
    def __init__(self, name):
        self.name, self.subs = name, []

    def GetName(self): return self.name
    def GetSubFolderList(self): return list(self.subs)


class FakeMediaPool:
    def __init__(self, project):
        self.project, self.root, self.current, self.imported = project, FakeFolder("Master"), None, []

    def GetRootFolder(self): return self.root

    def AddSubFolder(self, parent, name):
        folder = FakeFolder(name)
        parent.subs.append(folder)
        return folder

    def SetCurrentFolder(self, folder):
        self.current = folder
        return True

    def ImportTimelineFromFile(self, path, options=None):
        """Like Resolve: one item per XML clip, named after its file, no markers. Needs an absolute path."""
        self.imported.append(path)
        if not os.path.isabs(path):
            return None
        sidecar = json.loads(Path(path[:-len(".xml")] + ".timeline.json").read_text(encoding="utf-8"))
        tl = FakeTimeline(name=options["timelineName"], video=[pushed_timeline(tags=False, sidecar=sidecar)])
        tl.folder = self.current
        self.project.timelines.append(tl)
        return tl


class FakeProject:
    def __init__(self, name, timelines=None):
        self.name, self.timelines = name, list(timelines or [])
        self.pool, self.current = FakeMediaPool(self), None

    def GetName(self): return self.name
    def GetTimelineCount(self): return len(self.timelines)
    def GetTimelineByIndex(self, i): return self.timelines[i - 1]
    def GetMediaPool(self): return self.pool
    def GetCurrentTimeline(self): return self.current or (self.timelines[-1] if self.timelines else None)

    def SetCurrentTimeline(self, tl):
        self.current = tl
        return True


class FakeProjectManager:
    def __init__(self, current):
        self.projects = {current.GetName(): current}
        self.current, self.calls = current, []

    def GetCurrentProject(self): return self.current

    def LoadProject(self, name):
        self.calls.append(("load", name))
        if name not in self.projects:
            return None
        self.current = self.projects[name]
        return self.current

    def CreateProject(self, name):
        self.calls.append(("create", name))
        self.projects[name] = self.current = FakeProject(name)
        return self.current


class FakeResolve:
    EXPORT_OTIO = "otio"

    def __init__(self, project):
        self.pm = FakeProjectManager(project)

    def GetProjectManager(self): return self.pm


def draft_folder(root, sidecar=None, name="draft22"):
    draft = Path(root) / "Kionjo" / "cut" / name
    draft.mkdir(parents=True)
    (draft / "Trailer_draft22.timeline.json").write_text(json.dumps(sidecar or SIDECAR), encoding="utf-8")
    (draft / "Trailer_draft22.xml").write_text("<xmeml/>", encoding="utf-8")
    return draft


class TimelineNameTests(unittest.TestCase):
    def test_timeline_name_letters(self):
        self.assertEqual("K d22c hand sweep", kr.timeline_name(["K d22a pace", "K d22b", "B cut"], "draft22", "hand sweep"))
        self.assertEqual("K d21wa", kr.timeline_name([], "draft21w", ""))


class PushPullTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.draft = draft_folder(Path(self.tmp.name).resolve())  # Windows temp may be an 8.3 short path
        self.kionjo = self.draft.parent.parent

    def tearDown(self):
        self.tmp.cleanup()

    def test_push_refuses_other_open_project(self):
        resolve = FakeResolve(FakeProject("Client Cut", [FakeTimeline("their edit")]))
        with self.assertRaises(kr.BridgeError) as err:
            kr.push(resolve, self.draft)
        self.assertIn("Client Cut", str(err.exception))
        self.assertIn("Trailer", str(err.exception))
        self.assertEqual([], resolve.pm.calls, "never switches away from the person's project")

    def test_push_switch_creates_project(self):
        resolve = FakeResolve(FakeProject("Client Cut", [FakeTimeline("their edit")]))
        kr.push(resolve, self.draft, switch=True)
        self.assertEqual("Trailer", resolve.pm.GetCurrentProject().GetName())
        self.assertIn(("create", "Trailer"), resolve.pm.calls)

    def test_push_stamps_markers_and_writes_ledger(self):
        resolve = FakeResolve(FakeProject("Untitled Project"))
        entry = kr.push(resolve, self.draft, idea="pace")
        project = resolve.pm.GetCurrentProject()
        tl = project.timelines[-1]
        self.assertEqual("K d22a pace", tl.GetName())
        self.assertEqual("Kionjo", project.pool.root.subs[0].GetName())
        self.assertIs(tl.folder, project.pool.root.subs[0].subs[0])
        labels = []
        for item in tl.GetItemListInTrack("video", 1):
            (info,) = item.GetMarkers().values()
            self.assertEqual("Cream", info["color"])
            labels.append(kr.parse_tag(info["customData"])["label"])
        self.assertEqual([s["label"] for s in SIDECAR["segments"]], labels)
        ledger = json.loads((self.kionjo / "cut" / "resolve-ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(1, len(ledger))
        self.assertEqual(SIDECAR, ledger[0]["sidecar"])
        self.assertRegex(ledger[0]["fingerprint"], r"^[0-9a-f]{40}$")
        self.assertEqual(tl.GetUniqueId(), entry["uid"])
        self.assertNotIn("sidecar", entry)

    def test_pull_writes_edit_and_diff_against_ledger(self):
        resolve = FakeResolve(FakeProject("Untitled Project"))
        kr.push(resolve, self.draft)
        tl = resolve.pm.GetCurrentProject().timelines[-1]
        tl.tracks["video"][0][1].src_start += 15  # the person trims 02_S01's head by half a second
        edit, lines, path = kr.pull(resolve, self.kionjo)
        self.assertEqual(["trimmed: 02_S01 in 0.50 -> 1.00 s, out 2.50 -> 2.50 s"], lines)
        self.assertEqual(self.kionjo / "cut" / "from-resolve", path.parent)
        self.assertTrue(path.name.startswith("K d22a-") and path.name.endswith(".edit.json"), path.name)
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual("Trailer", on_disk["project"])
        self.assertEqual(len(SIDECAR["segments"]), len(on_disk["clips"]))
        self.assertTrue(path.with_name(path.name.replace(".edit.json", ".otio")).exists())

    def test_pull_untagged_timeline_has_no_diff(self):
        items = pushed_timeline(tags=False)
        resolve = FakeResolve(FakeProject("Trailer", [FakeTimeline("my own cut", video=[items])]))
        edit, lines, path = kr.pull(resolve, self.kionjo, timeline="my own cut")
        self.assertEqual([], lines)
        self.assertEqual(4, len(edit["clips"]))

    def test_notes_lists_markers_and_selected_clips(self):
        items = pushed_timeline()
        tl = FakeTimeline("cut", video=[items], selected=[items[2]],
                          markers={60: {"color": "Blue", "name": "", "note": "faster", "duration": 1, "customData": ""}})
        out = kr.notes(FakeResolve(FakeProject("Trailer", [tl])))
        self.assertEqual("cut", out["timeline"])
        self.assertEqual(["faster"], [m["note"] for m in out["markers"]])
        self.assertEqual(["03_S02"], [c["label"] for c in out["selection"]])

    # ---- fixes after the final review

    def test_untouched_push_with_unaligned_in_point_has_no_trim(self):
        sidecar = json.loads(json.dumps(SIDECAR))
        sidecar["segments"][2]["sourceIn"] = 12.43  # storyboard in points are not on any frame grid
        draft = draft_folder(self.tmp.name + "/b", sidecar)
        resolve = FakeResolve(FakeProject("Untitled Project"))
        kr.push(resolve, draft)
        edit, lines, _ = kr.pull(resolve, draft.parent.parent)
        self.assertEqual([], lines)

    def test_relative_paths_reach_resolve_absolute(self):
        resolve = FakeResolve(FakeProject("Untitled Project"))
        cwd = os.getcwd()
        os.chdir(self.tmp.name)
        try:
            kr.push(resolve, Path("Kionjo/cut/draft22"))
            edit, lines, path = kr.pull(resolve, Path("Kionjo"))
        finally:
            os.chdir(cwd)
        self.assertTrue(os.path.isabs(resolve.pm.GetCurrentProject().pool.imported[0]))
        self.assertEqual([], edit["warnings"], "the OTIO export got an absolute path")
        self.assertTrue((self.kionjo / "cut" / "resolve-ledger.json").exists())

    def test_refused_tag_marker_counts_as_untagged(self):
        resolve = FakeResolve(FakeProject("Untitled Project"))
        original = FakeItem.AddMarker
        FakeItem.AddMarker = lambda self, *a: False if self.name == "eye.mp4" else original(self, *a)
        try:
            entry = kr.push(resolve, self.draft)
        finally:
            FakeItem.AddMarker = original
        self.assertEqual(["eye.mp4"], entry["untagged"])

    def test_pull_baseline_prefers_the_same_timeline(self):
        resolve = FakeResolve(FakeProject("Untitled Project"))
        kr.push(resolve, self.draft)                     # K d22a, from SIDECAR
        sidecar = json.loads(json.dumps(SIDECAR))
        sidecar["segments"][1]["sourceIn"] = 3.0         # the draft is cut again under the same number
        (self.draft / "Trailer_draft22.timeline.json").write_text(json.dumps(sidecar), encoding="utf-8")
        kr.push(resolve, self.draft)                     # K d22b
        edit, lines, _ = kr.pull(resolve, self.kionjo, timeline="K d22a")
        self.assertEqual([], lines, "K d22a is compared with its own push, not the newer one")

    def test_dragged_in_part_of_the_same_take_counts_as_that_shot(self):
        # The person deletes 03_S02 and drags a later moment of the same take into its place.
        items = pushed_timeline(**{"03_S02": dict(drop=True)})
        items.insert(2, FakeItem(120, 180, 432, 504, FakeMediaPoolItem("D:\\T\\eye.mp4", 36.0)))
        lines = kr.diff(SIDECAR, kr.read_timeline(FakeTimeline(video=[items])))
        self.assertEqual(["trimmed: 03_S02 in 10.00 -> 12.00 s, out 12.00 -> 14.00 s"], lines)

    # ---- deferred minors from the final review

    def test_unreadable_rates_are_reported(self):
        items = [FakeItem(0, 60, 0, 60, FakeMediaPoolItem("D:/T/odd.mp4", ""))]
        edit = kr.read_timeline(FakeTimeline(fps=None, video=[items]))
        self.assertEqual(["Timeline frame rate unreadable; assumed 30 fps.",
                          "odd.mp4: source frame rate unreadable; assumed the timeline's 30 fps."], edit["warnings"])

    def test_fingerprint_survives_a_title_and_a_fileless_clip_with_one_name(self):
        items = [FakeItem(0, 30, name="X"), FakeItem(30, 60, 0, 30, FakeMediaPoolItem("", 30.0), name="X")]
        self.assertEqual(40, len(kr.fingerprint(kr.read_timeline(FakeTimeline(video=[items])))))

    def test_pull_refuses_a_missing_kionjo_folder(self):
        resolve = FakeResolve(FakeProject("Trailer", [FakeTimeline("cut", video=[pushed_timeline()])]))
        with self.assertRaises(kr.BridgeError) as err:
            kr.pull(resolve, Path(self.tmp.name) / "nowhere" / "Kionjo", timeline="cut")
        self.assertIn("nowhere", str(err.exception))
        self.assertFalse((Path(self.tmp.name) / "nowhere").exists())

    def test_push_with_a_corrupt_ledger_imports_nothing(self):
        (self.kionjo / "cut" / "resolve-ledger.json").write_text("{", encoding="utf-8")
        project = FakeProject("Untitled Project")
        with self.assertRaises(kr.BridgeError) as err:
            kr.push(FakeResolve(project), self.draft)
        self.assertIn("resolve-ledger.json", str(err.exception))
        self.assertEqual(0, project.GetTimelineCount())



# --------------------------------------------------------------------------------------------------------- stories

class StoryTimeline(FakeTimeline):
    """Adds what stories use: settings, duplication, and the render queue's view of its length."""
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.settings = {}

    def SetSetting(self, key, value):
        self.settings[key] = value
        return True

    def GetSetting(self, key=None):
        return self.settings.get(key) or super().GetSetting(key)

    def SetCurrentTimecode(self, timecode): self.timecode = timecode; return True
    def AddTrack(self, kind): self.tracks[kind].append([]); return True

    def InsertFusionTitleIntoTimeline(self, name):
        title = FakeTitle(self.GetEndFrame(), self.GetEndFrame() + 150, name=name)
        self.tracks["video"][0].append(title)
        return title

    def MoveItems(self, items, to):
        for i in items:
            self.tracks["video"][0].remove(i)
            i.start, i.end = to["startFrame"], to["startFrame"] + i.end - i.start
            self.tracks["video"][to["trackIndex"] - 1].append(i)
        return True

    def GetEndFrame(self): return max((i.end for t in self.tracks["video"] for i in t), default=self.start)
    def SetName(self, name): self.name = name; return True


class FakeTitle(FakeItem):
    """A Text+ title: its Fusion comp and its one tool are the item itself."""
    inputs = None

    def GetDuration(self): return self.end - self.start
    def GetRightOffset(self): return 0
    def SetRightOffset(self, frames): self.end -= frames; return True
    def GetFusionCompByIndex(self, index): return self
    def GetToolList(self): return {1: self}
    def GetAttrs(self): return {"TOOLS_RegID": "TextPlus"}
    def SetInput(self, name, value): self.inputs = {**(self.inputs or {}), name: value}


class StoryPool(FakeMediaPool):
    def ImportMedia(self, paths):
        assert all(os.path.isabs(p) for p in paths)
        return [FakeMediaPoolItem(p, 36.0 if "eye" in p else 30.0) for p in paths]

    def CreateEmptyTimeline(self, name):
        tl = StoryTimeline(name=name, fps=30)
        tl.tracks["video"] = [[]]
        self.project.timelines.append(tl)
        return tl

    def AppendToTimeline(self, infos):
        tl, items = self.project.GetCurrentTimeline(), []
        for i in infos:
            fps, at = i["mediaPoolItem"].fps, tl.GetEndFrame()
            frames = i["endFrame"] - i["startFrame"]
            item = FakeItem(at, at + round(frames / fps * 30), i["startFrame"], i["endFrame"], i["mediaPoolItem"])
            tl.tracks["video"][0].append(item)
            items.append(item)
        return items


class StoryProject(FakeProject):
    def __init__(self, name, timelines=None, size=1000):
        super().__init__(name, timelines)
        self.pool, self.render, self.size, self.deleted, self.settings = StoryPool(self), {}, size, [], {}

    def SetSetting(self, key, value): self.settings[key] = value; return True
    def SetCurrentRenderFormatAndCodec(self, fmt, codec): self.render["format"] = (fmt, codec); return True
    def SetRenderSettings(self, settings): self.render.update(settings); return "VideoQuality" not in settings  # as 21.1.2 does
    def AddRenderJob(self): return "job-1"
    def DeleteRenderJob(self, job): self.deleted.append(job); return True
    def IsRenderingInProgress(self): return False

    def StartRendering(self, jobs, interactive=False):
        with open(Path(self.render["TargetDir"]) / (self.render["CustomName"] + ".mp4"), "wb") as f:
            f.truncate(self.size)
        return True

    def GetRenderJobStatus(self, job): return {"JobStatus": "Complete", "CompletionPercentage": 100}


class StoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()
        self.root = self.dir / "journal"
        for name in ("a.mp4", "eye.mp4", "still.png"):
            (self.dir / name).write_bytes(b"x")
        self.write("One", "2026-12-01", [{"path": str(self.dir / "a.mp4"), "inPoint": 1, "outPoint": 3}])
        self.write("Two", "2026-12-02", [{"path": str(self.dir / "eye.mp4"), "inPoint": 10, "outPoint": 12},
                                         {"path": str(self.dir / "gone.mp4")}, {"path": str(self.dir / "still.png"), "role": "still"}])
        self.project = StoryProject("Ghost story")
        self.resolve = FakeResolve(self.project)
        kj.change_card(self.root, "My Game", "ghost", title="Ghost story")
        self.env = mock.patch.dict(os.environ, KIONJO_LOCKS=str(self.dir / "locks"))
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write(self, title, day, media):
        kj.write_step(self.root, {"project": "My Game", "feature": "ghost", "title": title, "media": media}, today=day)

    def lay(self, **kw):
        return kr.lay(self.resolve, self.root, "My Game", "ghost", **kw)

    def test_lay_uses_step_order_and_source_frames(self):
        out = self.lay(idea="quiet")
        tl = self.project.timelines[0]
        self.assertEqual("K cut1a quiet", tl.GetName())
        self.assertEqual([(30, 90), (360, 432)], [(i.src_start, i.src_end) for i in tl.tracks["video"][0]])
        self.assertEqual(("1080", "1920"), (tl.settings["timelineResolutionWidth"], tl.settings["timelineResolutionHeight"]))
        self.assertTrue(any("gone.mp4" in w for w in out["warnings"]))
        self.assertEqual([tl.GetUniqueId()], [t["uid"] for t in kj.load_card(self.root, "My Game", "ghost")["timelines"]])
        self.assertTrue(all(kr.parse_tag(i.markers[0]["customData"]) for i in tl.tracks["video"][0]))

    def test_lay_again_is_a_new_timeline(self):
        self.lay()
        self.lay(landscape=True)
        self.assertEqual(["K cut1a", "K cut1b"], [t.GetName() for t in self.project.timelines])
        self.assertEqual("1920", self.project.timelines[1].settings["timelineResolutionWidth"])

    def test_picks_replace_the_media_list(self):
        self.lay(picks=[{"path": str(self.dir / "eye.mp4"), "in": 2, "out": 2.5}, {"path": str(self.dir / "a.mp4"), "in": 0, "out": 1}])
        self.assertEqual([(72, 90), (0, 30)], [(i.src_start, i.src_end) for i in self.project.timelines[0].tracks["video"][0]])

    def test_lay_refuses(self):
        with self.assertRaisesRegex(kr.BridgeError, "no video"):
            kr.lay(self.resolve, self.root, "My Game", "nothing")
        with self.assertRaisesRegex(kr.BridgeError, "a.mp4"):
            self.lay(picks=[{"path": str(self.dir / "a.mp4"), "in": 3, "out": 3}])
        busy = FakeResolve(StoryProject("Client", [FakeTimeline("x")]))
        with self.assertRaisesRegex(kr.BridgeError, "switch"):
            kr.lay(busy, self.root, "My Game", "ghost")
        self.assertEqual([], self.project.timelines)

    def test_pull_diffs_against_what_lay_made(self):
        self.lay()
        folder = kr.story_dir(self.root, "My Game", "ghost")
        self.assertEqual([], kr.pull(self.resolve, folder)[1])
        self.project.timelines[0].tracks["video"][0][0].src_start = 45
        self.assertTrue(kr.pull(self.resolve, folder)[1][0].startswith("trimmed: "))

    def test_answer_leaves_theirs_alone(self):
        self.lay()
        theirs = self.project.timelines[0]
        theirs.name = "B my cut"

        def duplicate(name):
            copy = StoryTimeline(name=name, video=[list(theirs.tracks["video"][0])])
            self.project.timelines.append(copy)
            return copy
        theirs.DuplicateTimeline = duplicate
        before = kr.fingerprint(kr.read_timeline(theirs))
        out = kr.answer(self.resolve, self.root, "My Game", "ghost", timeline="B my cut", idea="faster")
        self.assertEqual("K cut1a faster", out["timeline"])
        self.assertEqual("K cut1a faster", self.project.current.GetName())
        self.assertEqual(("B my cut", before), (theirs.GetName(), kr.fingerprint(kr.read_timeline(theirs))))
        self.assertEqual(2, len(kj.load_card(self.root, "My Game", "ghost")["timelines"]))

    def test_a_clip_resolve_refuses_does_not_shift_the_tags(self):
        (self.dir / "b.mp4").write_bytes(b"x")
        lay_all = self.project.pool.AppendToTimeline
        self.project.pool.AppendToTimeline = lambda infos: lay_all([i for i in infos if "eye" not in i["mediaPoolItem"].path])
        self.lay(picks=[{"path": str(self.dir / n), "in": 0, "out": 1} for n in ("a.mp4", "eye.mp4", "b.mp4")])
        labels = [kr.parse_tag(i.markers[0]["customData"])["label"] for i in self.project.timelines[0].tracks["video"][0]]
        self.assertEqual(["01_a", "03_b"], labels)

    def test_stories_with_one_title_stay_apart(self):
        self.lay()
        kj.change_card(self.root, "My Game", "other", title="Ghost story")
        with self.assertRaisesRegex(kr.BridgeError, "belongs to the story my-game--ghost"):
            kr.export(self.resolve, self.root, "My Game", "other", "linkedin")
        with self.assertRaisesRegex(kr.BridgeError, "another title"):
            kr.lay(self.resolve, self.root, "My Game", "other", picks=[{"path": str(self.dir / "a.mp4"), "in": 0, "out": 1}])
        kj.change_card(self.root, "My Game", "ghost", title="Renamed later")
        self.assertTrue(kr.export(self.resolve, self.root, "My Game", "ghost", "linkedin")["file"])

    def test_pull_of_a_story_refuses_another_project(self):
        self.lay()
        client = FakeResolve(StoryProject("Client", [StoryTimeline(name="theirs")]))
        with mock.patch.object(kr, "connect", return_value=client):
            self.assertEqual(1, kr.main(["pull", "--story", "My Game", "ghost", "--journal", str(self.root)]))
        self.assertFalse((kr.story_dir(self.root, "My Game", "ghost") / "cut" / "from-resolve").exists())

    def test_interrupted_export_stops_the_render(self):
        self.lay()
        calls = []
        self.project.IsRenderingInProgress = lambda: bool(self.project.render.get("CustomName")) and not calls
        self.project.StopRendering = lambda: calls.append("stopped")
        self.project.GetRenderJobStatus = mock.Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            kr.export(self.resolve, self.root, "My Game", "ghost", "linkedin")
        self.assertEqual(["stopped"], calls)

    def test_hook_sits_above_the_picture_and_moves_nothing(self):
        self.resolve.OpenPage = lambda page: True
        self.lay(fill=True, hook="We banned orange.")
        tl = self.project.timelines[0]
        self.assertEqual([(0, 60), (60, 120)], [(i.start, i.end) for i in tl.tracks["video"][0]])
        self.assertEqual([(0, 75, "We banned orange.")], [(i.start, i.end, i.inputs["StyledText"]) for i in tl.tracks["video"][1]])
        self.assertEqual("scaleToCrop", tl.settings["timelineInputResMismatchBehavior"])
        self.assertEqual([], kr.pull(self.resolve, kr.story_dir(self.root, "My Game", "ghost"))[1])

    def test_sound_is_levelled_unless_kept_or_absent(self):
        self.lay()
        with mock.patch.object(kr, "_finish") as finish:
            self.assertEqual("none", kr.export(self.resolve, self.root, "My Game", "ghost", "x")["sound"])
            self.project.timelines[0].tracks["audio"] = [list(self.project.timelines[0].tracks["video"][0])]
            self.assertEqual("as mixed", kr.export(self.resolve, self.root, "My Game", "ghost", "x", keep_sound=True)["sound"])
            finish.assert_not_called()
            self.assertEqual("-14 LUFS", kr.export(self.resolve, self.root, "My Game", "ghost", "x")["sound"])
            finish.assert_called_once()

    def test_bit_rate_fits_the_limit(self):
        for seconds in (5, 60, 180, 420):
            total = (kr.bit_rate(seconds) + kr.AUDIO_KBPS) * 1000 / 8 * seconds
            self.assertLess(total, kj.UPLOAD_LIMIT * 0.95)
        self.assertLessEqual(kr.bit_rate(5), kr.MAX_KBPS)
        with self.assertRaisesRegex(kr.BridgeError, "too long"):
            kr.bit_rate(1200)

    def test_export_records_the_file_and_frees_the_lock(self):
        self.lay()
        out = kr.export(self.resolve, self.root, "My Game", "ghost", "LinkedIn")
        self.assertTrue(os.path.isfile(out["file"]))
        self.assertEqual([out["file"]], kj.load_card(self.root, "My Game", "ghost")["exports"]["linkedin"])
        self.assertEqual(["job-1"], self.project.deleted)
        self.assertFalse((self.dir / "locks" / "heavy.lock").exists())
        self.assertNotEqual(out["file"], kr.export(self.resolve, self.root, "My Game", "ghost", "linkedin")["file"])

    def test_export_waits_for_other_heavy_work(self):
        self.lay()
        lock = self.dir / "locks" / "heavy.lock"
        lock.parent.mkdir()
        lock.write_text(json.dumps({"owner": "a render", "pid": os.getpid(), "gb": 3, "since": "2099-01-01T00:00:00+00:00"}), encoding="utf-8")
        with self.assertRaisesRegex(kr.BridgeError, "a render"):
            kr.export(self.resolve, self.root, "My Game", "ghost", "linkedin")
        self.assertTrue(lock.exists())

    def test_export_too_big_is_not_recorded(self):
        self.lay()
        self.project.size = kj.UPLOAD_LIMIT + 1
        with mock.patch.object(kr, "_finish") as finish, self.assertRaisesRegex(kr.BridgeError, "100 MB"):
            kr.export(self.resolve, self.root, "My Game", "ghost", "linkedin")
        self.assertEqual((kr.MAX_KBPS, False), finish.call_args.args[1:])
        self.assertEqual({}, kj.load_card(self.root, "My Game", "ghost")["exports"])


if __name__ == "__main__":
    unittest.main()
