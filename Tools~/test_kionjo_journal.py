"""Tests for kionjo_journal.py, on temporary journals only. Run:
    python -m unittest discover -s "Tools~" -p "test_kionjo_*.py" -v"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kionjo_journal as kj  # noqa: E402


def step(**changes):
    base = {"project": "My Game", "feature": "ghost", "title": "The ghost turns", "stage": "build",
            "making": "A ghost.", "decisions": ["Grey"], "media": []}
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


class Temp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve() / "journal"
        self.root.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def entry(self, folder):
        return json.loads((Path(folder) / "entry.json").read_text(encoding="utf-8"))

    def raw(self, name, text):
        folder = self.root / name
        folder.mkdir()
        (folder / "entry.json").write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return folder


class StepTests(Temp):
    def test_slug_matches_unity(self):
        self.assertEqual("the-ghost-never-turns-round", kj.slug("The ghost never turns round!"))
        self.assertEqual("entry", kj.slug(""))
        self.assertEqual(48, len(kj.slug("a" * 60)))

    def test_required_fields(self):
        for field in ("project", "feature", "title"):
            with self.assertRaisesRegex(kj.JournalError, field):
                kj.write_step(self.root, step(**{field: None}))
        with self.assertRaisesRegex(kj.JournalError, "stage"):
            kj.write_step(self.root, step(stage="finished"))

    def test_writes_dated_draft_without_bom(self):
        folder, _ = kj.write_step(self.root, step(status="Posted", posted="x"), today="2026-12-22")
        self.assertEqual("2026-12-22-the-ghost-turns", folder.name)
        self.assertFalse((folder / "entry.json").read_bytes().startswith(b"\xef\xbb\xbf"))
        e = self.entry(folder)
        self.assertEqual("Draft", e["status"])
        self.assertNotIn("posted", e)
        self.assertRegex(e["id"], "^[0-9a-f]{32}$")
        self.assertEqual("2026-12-22", e["created"])
        self.assertEqual([], [p.name for p in folder.iterdir() if p.name != "entry.json"])

    def test_media_normalised_and_missing_reported(self):
        folder, warnings = kj.write_step(self.root, step(media=["D:\\no\\take.mp4", {"path": "D:\\no\\b.png", "role": "still"}]))
        media = self.entry(folder)["media"]
        self.assertEqual("D:/no/take.mp4", media[0]["path"])
        self.assertEqual("still", media[1]["role"])
        self.assertTrue(any("take.mp4" in w for w in warnings))

    def test_known_project_by_any_spelling(self):
        kj.add_project(self.root, "Cradle-MR", aliases=["Cradle"])
        folder, warnings = kj.write_step(self.root, step(project="cradle mr"))
        self.assertEqual("Cradle-MR", self.entry(folder)["project"])
        self.assertEqual([], warnings)
        self.assertEqual("Cradle-MR", kj.resolve_project(self.root, "CRADLE")[0])

    def test_unknown_project_never_blocks(self):
        kj.add_project(self.root, "Harbor VR")
        folder, warnings = kj.write_step(self.root, step(project="Harbor"))
        self.assertEqual("Harbor", self.entry(folder)["project"])
        self.assertTrue(any("Harbor VR" in w for w in warnings))
        self.assertEqual((("Harbor"), False), kj.resolve_project(self.root, "harbor")[:2])
        kj.add_project(self.root, "Harbor VR", aliases=["Harbor"])
        self.assertEqual("Harbor VR", kj.resolve_project(self.root, "Harbor")[0])

    def test_same_session_updates_its_step(self):
        a, _ = kj.write_step(self.root, step(media=["D:/a.mp4"], brief="keep"), session_id="s1", today="2026-12-22")
        b, _ = kj.write_step(self.root, step(title="The ghost stops", achieved="She stops.", decisions=["Grey", "Slow"],
                                             media=["D:/a.mp4", "D:/b.mp4"]), session_id="s1", today="2026-12-23")
        self.assertEqual(a, b)
        e = self.entry(a)
        self.assertEqual(["Grey", "Slow"], e["decisions"])
        self.assertEqual(["D:/a.mp4", "D:/b.mp4"], [m["path"] for m in e["media"]])
        self.assertEqual(("The ghost stops", "She stops.", "keep", "2026-12-22"),
                         (e["title"], e["achieved"], e["brief"], e["created"]))

    def test_an_update_keeps_the_stage_and_takes_new_media_fields(self):
        clip = {"path": "D:/a.mp4", "note": "first"}
        kj.write_step(self.root, step(stage="complete", media=[clip]), "s9")
        folder, _ = kj.write_step(self.root, {k: v for k, v in step(media=[{"path": "D:\\a.mp4", "inPoint": 3, "outPoint": 5}]).items()
                                              if k != "stage"}, "s9")
        e = kj.read_json(folder / "entry.json")
        self.assertEqual("complete", e["stage"])
        self.assertEqual([(3, 5, "first")], [(m["inPoint"], m["outPoint"], m["note"]) for m in e["media"]])

    def test_other_session_or_none_never_overwrites(self):
        folders = {kj.write_step(self.root, step(), session_id=s, today="2026-12-22")[0].name for s in ("s1", "s2", None, None)}
        self.assertEqual(4, len(folders))

    def test_pending_captures_move_to_the_new_step(self):
        old, _ = kj.write_step(self.root, step(captures=[{"label": "x", "state": "pending"}, {"label": "y", "state": "taken"}]),
                               today="2026-12-20")
        new, _ = kj.write_step(self.root, step(title="Next"), today="2026-12-22")
        self.assertEqual(["dropped", "taken"], [c["state"] for c in self.entry(old)["captures"]])
        self.assertIn(new.name, self.entry(old)["captures"][0]["reason"])
        self.assertEqual([("x", "pending")], [(c["label"], c["state"]) for c in self.entry(new)["captures"]])

    def test_unknown_fields_and_measured_session_kept(self):
        folder, _ = kj.write_step(self.root, step(mood="odd"), session_id="s1", measured={"minutes": 12})
        e = self.entry(folder)
        self.assertEqual("odd", e["mood"])
        self.assertEqual({"id": "s1", "minutes": 12}, e["session"])

    def test_steps_skip_broken_with_warning(self):
        kj.write_step(self.root, step())
        self.raw("2026-01-01-bad", "{nope")
        (self.root / "cards").mkdir(exist_ok=True)
        found, warnings = kj.steps(self.root)
        self.assertEqual(1, len(found))
        self.assertEqual(1, len(warnings))

    def test_command_line_keeps_any_language(self):
        text = "Mbio za Sakafuni 🏁 “haraka”"
        out = subprocess.run([sys.executable, "-I", os.path.join(HERE, "kionjo_journal.py"), "--journal", str(self.root), "step", "-"],
                             input=json.dumps(step(making=text), ensure_ascii=False).encode("utf-8"), capture_output=True)
        self.assertEqual(0, out.returncode, out.stderr.decode("utf-8", "replace"))
        self.assertEqual(text, kj.steps(self.root)[0][0]["making"])


class CardTests(Temp):
    def change(self, **kw):
        return kj.change_card(self.root, "My Game", "ghost", **kw)

    REF = {"kind": "example", "who": "A maker", "url": "https://example.org/reel", "why": "The result is on screen at once.",
           "borrow": "Open on her turning.", "seen": True}

    def full(self, size=10):
        video = self.root / "out.mp4"
        with open(video, "wb") as f:
            f.truncate(size)
        self.change(idea=("person", "Make them feel  watched."), references=[self.REF], use=1, leave_out=["prices"], reviewed=True,
                    platforms=["linkedin"])
        return self.change(idea=("agent", "Start on the back of her head."), export=("linkedin", str(video)))

    def test_complete_card_passes(self):
        card = self.full()
        self.assertEqual([], kj.check(card))
        self.assertEqual("Make them feel  watched.", card["ideas"][0]["text"])
        self.assertEqual("ready", self.change(status="ready")["status"])

    def test_empty_card_names_everything(self):
        text = " ".join(kj.check(self.change(title="Ghost")))
        for word in ("person", "agent", "reference", "leaveOut", "platform"):
            self.assertIn(word, text)

    def test_export_per_platform_and_size(self):
        self.full()
        self.assertTrue(any("instagram" in p for p in kj.check(self.change(platforms=["linkedin", "instagram"]))))
        self.assertTrue(any("100 MB" in p for p in kj.check(self.full(size=kj.UPLOAD_LIMIT + 1))))

    def test_text_card_needs_no_export(self):
        self.full()
        self.assertEqual([], kj.check(self.change(kind="text", platforms=["linkedin", "x"])))

    def test_new_leave_out_needs_a_new_review(self):
        self.full()
        self.assertTrue(any("leaveOut" in p for p in kj.check(self.change(leave_out=["app figures"]))))

    def test_refusals(self):
        for kw, word in ((dict(fact=("x", "a friend")), "link"), (dict(references=[{**self.REF, "url": "a friend"}]), "link"),
                         (dict(references=[{**self.REF, "why": "why " * 46}]), "under 45"),
                         (dict(references=[{**self.REF, "borrow": " "}]), "borrow"),
                         (dict(references=[{**self.REF, "kind": "vibe"}]), "tutorial"),
                         (dict(references=[{**self.REF, "seen": None}]), "seen"),
                         (dict(references=[self.REF] * 6), "best 5"), (dict(use=1), "no reference 1"), (dict(status="skipped"), "reason"),
                         (dict(status="ready"), "not ready"), (dict(status="done"), "status"),
                         (dict(idea=("robot", "x")), "person"), (dict(idea=("person", "  ")), "empty")):
            with self.subTest(word), self.assertRaisesRegex(kj.JournalError, word):
                self.change(**kw)

    def test_posted_needs_a_link(self):
        self.full()
        with self.assertRaisesRegex(kj.JournalError, "link"):
            self.change(status="posted")
        card = self.change(post={"platform": "linkedin", "url": "https://example.org/p/1"}, status="posted")
        self.assertEqual("posted", card["status"])
        card = self.change(post={"platform": "linkedin", "numbers": {"reactions": 4}})
        self.assertEqual([{"platform": "linkedin", "url": "https://example.org/p/1", "numbers": {"reactions": 4}}], card["posts"])

    def test_a_new_project_name_takes_its_cards_along(self):
        self.change(idea=("person", "Mine"), leave_out=["prices"])
        folder = kj.card_path(self.root, "My Game", "ghost").with_suffix("")
        (folder / "exports").mkdir(parents=True)
        (folder / "exports" / "a.mp4").write_bytes(b"x")
        self.change(export=("linkedin", folder / "exports" / "a.mp4"))
        kj.add_project(self.root, "The Game", aliases=["My Game"])
        card = kj.load_card(self.root, "The Game", "ghost")
        self.assertEqual(("The Game", "Mine", ["prices"]), (card["project"], card["ideas"][0]["text"], card["leaveOut"]["items"]))
        self.assertTrue(os.path.isfile(card["exports"]["linkedin"][0]))
        self.assertEqual(1, len(list((self.root / "cards").glob("*.json"))))

    def test_two_filled_cards_are_never_merged_silently(self):
        self.change(idea=("person", "Mine"))
        kj.change_card(self.root, "Other", "ghost", idea=("person", "Theirs"))
        before = {p.name: p.read_bytes() for p in (self.root / "cards").glob("*.json")}
        with self.assertRaisesRegex(kj.JournalError, "both have a card"):
            kj.add_project(self.root, "Other", aliases=["My Game"])
        self.assertEqual(before, {p.name: p.read_bytes() for p in (self.root / "cards").glob("*.json")})
        self.assertNotIn("My Game", str(kj._projects(self.root)))

    def test_changes_at_the_same_time_all_arrive(self):
        tool = str(Path(kj.__file__))
        runs = [subprocess.Popen([sys.executable, "-I", tool, "--journal", str(self.root), "card", "My Game", "ghost", "--idea-agent",
                                  f"idea {n}"], stdout=subprocess.DEVNULL) for n in range(8)]
        self.assertEqual([0] * 8, [r.wait(60) for r in runs])
        self.assertEqual(8, len(kj.load_card(self.root, "My Game", "ghost")["ideas"]))
        self.assertEqual([], list((self.root / "cards").glob("*.partial")))

    def test_names_in_other_scripts_stay_apart(self):
        paths = {kj.card_path(self.root, p, f) for p in ("東京", "Мой проект", "大阪 1", "東京 1") for f in ("愛", "動き")}
        self.assertEqual(8, len(paths))
        self.assertEqual(kj.card_path(self.root, "мой Проект", "愛"), kj.card_path(self.root, "Мой проект", "愛"))

    def test_numbers_from_the_command_line(self):
        run = lambda *a: kj.main(["--journal", str(self.root), "card", "My Game", "ghost", *a])
        self.assertEqual(0, run("--post", "linkedin", "https://example.org/p/1"))
        self.assertEqual(0, run("--numbers", "linkedin", "reactions=40", "comments=6"))
        self.assertEqual([{"platform": "linkedin", "url": "https://example.org/p/1", "numbers": {"reactions": 40, "comments": 6}}],
                         kj.load_card(self.root, "My Game", "ghost")["posts"])
        self.assertEqual(1, run("--numbers", "linkedin", "many"))

    def test_new_references_keep_the_picked_ones(self):
        two = [self.REF, {**self.REF, "who": "B", "url": "https://example.org/b", "kind": "tutorial"}]
        self.change(references=two, use=2)
        card = self.change(references=[{**self.REF, "who": "C", "url": "https://example.org/c"}])
        self.assertEqual([("B", True), ("C", False)], [(r["who"], r["use"]) for r in card["references"]])

    def test_references_show_how_the_post_did(self):
        self.full()
        self.change(post={"platform": "linkedin", "url": "https://example.org/p/1", "numbers": {"reactions": 4}})
        c = kj.used_references(self.root)[0]
        self.assertEqual(("A maker", "My Game / ghost", {"linkedin": {"reactions": 4}}), (c["who"], c["story"], c["numbers"]))

    def test_step_makes_card_and_stories_list_it(self):
        kj.write_step(self.root, step(), today="2026-12-01")
        kj.write_step(self.root, step(title="Two"), today="2026-12-02")
        self.change(qualifies=("pivot", "The face was dropped"))
        s = kj.stories(self.root)
        self.assertEqual([("My Game", "ghost", 2, "open", "2026-12-02")],
                         [(x["project"], x["feature"], x["steps"], x["status"], x["last"]) for x in s])
        self.assertEqual("pivot", s[0]["qualifies"][0]["rule"])

    def test_digest_only_skipped_in_month(self):
        for feature, day in (("a", "2026-12-03"), ("b", "2026-11-03"), ("c", "2026-12-04")):
            kj.write_step(self.root, step(feature=feature, title=f"Title {feature}", achieved=f"Did {feature}."), today=day)
        for feature in "ab":
            kj.change_card(self.root, "My Game", feature, status="skipped", skip_reason="nothing to look at")
        text = kj.digest(self.root, "2026-12")
        self.assertIn("Did a.", text)
        self.assertNotIn("Did b.", text)
        self.assertNotIn("Did c.", text)


class RepairTests(Temp):
    BROKEN = '{"project": "P", "title": "T", "making": "Wrote D:\\work\\x", "media": [{"path": "D:\\new\\take.mp4"}, "D:\\b\\t.mp4"]}'

    def test_fix_json_paths(self):
        data, _ = kj.fix_json(self.BROKEN)
        self.assertEqual("D:/new/take.mp4", data["media"][0]["path"])
        self.assertEqual("D:/b/t.mp4", data["media"][1])
        self.assertIn("work", data["making"])

    def test_good_text_is_untouched(self):
        good = {"making": "a\nb \\ c", "media": ["D:\\new\\x.mp4"]}
        self.assertEqual((good, ""), kj.fix_json(json.dumps(good)))

    def test_dry_run_then_apply_with_backup(self):
        a = self.raw("2026-01-01-a", self.BROKEN)
        b = self.raw("2026-01-02-b", b"\xef\xbb\xbf" + json.dumps({"project": "Q VR", "title": "B", "odd": 1}).encode())
        before = {p: (p / "entry.json").read_bytes() for p in (a, b)}
        mapping = {"projects": {"Q VR": "Q"}, "entries": {a.name: {"feature": "arc"}, "gone": {"feature": "x"}}}
        changes = kj.repair(self.root, mapping)
        self.assertEqual(before, {p: (p / "entry.json").read_bytes() for p in (a, b)})
        self.assertTrue(any("gone" in c for c in changes))
        kj.repair(self.root, mapping, apply=True)
        self.assertEqual("arc", self.entry(a)["feature"])
        self.assertEqual(("Q", 1), (self.entry(b)["project"], self.entry(b)["odd"]))
        self.assertFalse((b / "entry.json").read_bytes().startswith(b"\xef\xbb\xbf"))
        backups = [p for p in self.root.parent.iterdir() if p.name.startswith("journal-backup-")]
        self.assertEqual(1, len(backups))
        self.assertEqual(before[a], (backups[0] / a.name / "entry.json").read_bytes())
        self.assertEqual([], kj.repair(self.root, {"projects": {}, "entries": {}}))

    def test_cards_follow_renamed_steps_and_lists_are_reported(self):
        self.raw("2026-01-01-a", json.dumps({"title": "A", "project": "P", "feature": "old"}))
        self.raw("2026-01-02-b", "[1]")
        kj.change_card(self.root, "P", "old", idea=("person", "Mine"))
        changes = kj.repair(self.root, {"entries": {"2026-01-01-a": {"project": "Q", "feature": "new"}}}, apply=True)
        self.assertEqual("Mine", kj.load_card(self.root, "Q", "new")["ideas"][0]["text"])
        self.assertTrue(any("2026-01-02-b: cannot be fixed" in c for c in changes))
        self.assertIsInstance(kj.propose(self.root), dict)

    def test_propose(self):
        self.raw("2026-01-01-a", json.dumps({"title": "A"}))
        self.raw("2026-01-02-b", json.dumps({"title": "B", "project": "Harbor VR", "feature": "x"}))
        self.raw("2026-01-03-c", json.dumps({"title": "C", "project": "Harbor", "feature": "x"}))
        m = kj.propose(self.root)
        self.assertEqual(["2026-01-01-a"], list(m["entries"]))
        self.assertIn(["Harbor", "Harbor VR"], m["alike"])


if __name__ == "__main__":
    unittest.main()
