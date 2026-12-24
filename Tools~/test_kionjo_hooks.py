"""Tests for kionjo_hooks.py, on made-up transcripts and temporary folders. Run:
    python -m unittest discover -s "Tools~" -p "test_kionjo_*.py" -v"""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kionjo_hooks as kh  # noqa: E402
import kionjo_journal as kj  # noqa: E402


def use(name, minute=0, side=False, **given):
    return {"type": "assistant", "isSidechain": side, "timestamp": f"2026-12-22T10:{minute:02}:00.000Z",
            "message": {"content": [{"type": "tool_use", "name": name, "input": given}]}}


def said(text, minute=0, **extra):
    return {"type": "user", "isSidechain": False, "timestamp": f"2026-12-22T10:{minute:02}:00.000Z", "message": {"content": text}, **extra}


EDIT = use("Edit", file_path="D:/a.py")


class Temp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name).resolve()
        self.root = self.dir / "journal"

    def tearDown(self):
        self._tmp.cleanup()

    def transcript(self, *lines, name="s1.jsonl"):
        path = self.dir / name
        path.write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines), encoding="utf-8")
        return str(path)

    def event(self, *lines, **extra):
        return {"session_id": "s1", "cwd": str(self.dir), "transcript_path": self.transcript(*lines), **extra}


class MeasureTests(Temp):
    def test_counts_what_changes_something(self):
        m = kh.measure(self.transcript(
            said("make it blue"), EDIT, use("Read", file_path="D:/a.py"), use("Write", file_path="D:/b.py"),
            use("Bash", command="cat > a.txt <<'EOF'\nx\nEOF"), use("Bash", command="ls -la 2>/dev/null | head"),
            use("PowerShell", command="Set-Content a.txt hi"), use("Bash", command="grep -n x a.py 2>&1"),
            use("mcp__blender__execute_blender_code", code="x"), use("mcp__blender__get_scene_info"),
            use("mcp__davinci-resolve__run_script", script="x")))
        self.assertEqual(6, m["sinceStep"])
        self.assertEqual(1, m["prompts"])
        self.assertEqual({"files": 2, "shell": 2, "Blender": 1, "Resolve": 1}, m["tools"])

    def test_comparisons_are_not_redirects(self):
        for command in ("python -c 'print(1 if a > 0 else 2)'", "git merge-base --is-ancestor a b", "grep '<b>x' a.html"):
            self.assertEqual(0, kh.measure(self.transcript(use("Bash", command=command)))["sinceStep"], command)

    def test_restarts_after_a_step(self):
        for written in (use("Bash", command='python -I "D:/k/Tools~/kionjo_journal.py" step - <<X'),
                        use("Write", file_path="C:\\J\\2026-01-01-a\\entry.json")):
            self.assertEqual(1, kh.measure(self.transcript(EDIT, EDIT, written, EDIT))["sinceStep"])

    def test_a_step_that_failed_does_not_count(self):
        tried = use("Bash", command="python kionjo_journal.py step -")
        tried["message"]["content"][0]["id"] = "t1"
        for is_error, left in ((True, 3), (False, 1)):
            answer = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": is_error}]}}
            self.assertEqual(left, kh.measure(self.transcript(EDIT, EDIT, tried, answer, EDIT))["sinceStep"])

    def test_nothing_worth_keeping_is_an_answer(self):
        for session, left in (("s1", 1), ("another", 4)):  # dropping another session's note says nothing about this one
            drop = use("Bash", command=f'python -I "D:/k/Tools~/kionjo_journal.py" pending --drop {session}')
            self.assertEqual(left, kh.measure(self.transcript(EDIT, EDIT, EDIT, drop, EDIT))["sinceStep"])

    def test_reading_about_steps_is_not_writing_one(self):
        m = kh.measure(self.transcript(EDIT, use("Bash", command="python kionjo_journal.py stories"),
                                       use("Bash", command="cat J/x/entry.json"), EDIT))
        self.assertEqual(2, m["sinceStep"])

    def test_ignores_subagents_and_broken_lines(self):
        m = kh.measure(self.transcript(EDIT, use("Edit", side=True), '{"type":"assistant","mess', "", "[1]", EDIT))
        self.assertEqual(2, m["sinceStep"])

    def test_prompts_are_only_the_persons(self):
        m = kh.measure(self.transcript(said("hello"), said("<command-name>/clear</command-name>"), said("x", isMeta=True),
                                       said([{"type": "tool_result", "content": "x"}]), said([{"type": "text", "text": "and this"}])))
        self.assertEqual(2, m["prompts"])

    def test_minutes_leave_out_breaks(self):
        self.assertEqual(4, kh.measure(self.transcript(said("a", 0), said("b", 2), said("c", 50), said("d", 52)))["minutes"])


class HookTests(Temp):
    def test_stop_asks_once(self):
        event = self.event(*[EDIT] * 10)
        first = kh.on_stop(event, self.root)
        self.assertEqual("block", first["decision"])
        self.assertIn("kionjo_journal.py", first["reason"])
        self.assertIn("s1", first["reason"])
        self.assertIsNone(kh.on_stop(event, self.root))

    def test_stop_stays_silent(self):
        self.assertIsNone(kh.on_stop(self.event(*[EDIT] * 9), self.root))
        self.assertIsNone(kh.on_stop(self.event(*[EDIT] * 20, stop_hook_active=True), self.root))
        self.assertIsNone(kh.on_stop({"session_id": "s1", "transcript_path": str(self.dir / "gone.jsonl")}, self.root))
        with mock.patch.dict(os.environ, KIONJO_WORK_THRESHOLD="30"):
            self.assertIsNone(kh.on_stop(self.event(*[EDIT] * 20), self.root))

    def test_end_leaves_a_note_only_for_unrecorded_work(self):
        step = use("Bash", command="python kionjo_journal.py step x.json")
        kh.on_closed(self.event(*[EDIT] * 20, step, EDIT), self.root)
        self.assertEqual([], list(self.root.glob("pending/*.json")))
        kh.on_closed(self.event(step, *[EDIT] * 12), self.root)
        note = kj.read_json(self.root / "pending" / "s1.json")
        self.assertEqual(("s1", 12), (note["session"], note["work"]))

    def test_start_tells_this_folder_only_and_forgets_lost_transcripts(self):
        kh.on_closed(self.event(*[EDIT] * 12), self.root)
        there = {"session_id": "s2", "cwd": str(self.dir / "other")}
        self.assertIsNone(kh.on_start(there, self.root))
        out = kh.on_start({"session_id": "s2", "cwd": str(self.dir)}, self.root)
        self.assertEqual("SessionStart", out["hookSpecificOutput"]["hookEventName"])
        self.assertIn("s1", out["hookSpecificOutput"]["additionalContext"])
        os.remove(self.dir / "s1.jsonl")
        self.assertIsNone(kh.on_start({"session_id": "s2", "cwd": str(self.dir)}, self.root))
        self.assertEqual([], list(self.root.glob("pending/*.json")))

    def test_the_note_belongs_to_the_folder_the_session_began_in(self):
        kh.on_closed(self.event({**EDIT, "cwd": "D:/game"}, *[{**EDIT, "cwd": "D:/game/sub"}] * 30, cwd="D:/game/sub"), self.root)
        self.assertIsNotNone(kh.on_start({"cwd": "D:/game"}, self.root))

    def test_a_step_clears_the_note(self):
        kh.on_closed(self.event(*[EDIT] * 12), self.root)
        f = self.dir / "step.json"
        f.write_text(json.dumps({"project": "P", "feature": "f", "title": "T"}), encoding="utf-8")
        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(0, kj.main(["--journal", str(self.root), "step", str(f), "--session", "s1"]))
        self.assertEqual([], list(self.root.glob("pending/*.json")))

    def test_failure_is_silent(self):
        for text in ("not json", "[]", '{"session_id": 5}'):
            for verb in ("stop", "end", "start"):
                with mock.patch("sys.stdin", mock.Mock(buffer=io.BytesIO(text.encode()))), \
                        mock.patch("sys.stdout", io.StringIO()) as out, mock.patch.dict(os.environ, KIONJO_JOURNAL=str(self.root)):
                    self.assertEqual(0, kh.main([verb]))
                    self.assertEqual("", out.getvalue())


class InstallTests(Temp):
    def test_a_sync_clash_is_told_at_the_start(self):
        note = self.root / "pending" / "sync-problem.txt"
        note.parent.mkdir(parents=True)
        note.write_text("Changed on both PCs: a/entry.json", encoding="utf-8")
        told = kh.on_start({"session_id": "s2", "cwd": str(self.dir)}, self.root)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("a/entry.json", told)

    def test_closing_returns_at_once_and_the_note_follows(self):
        event = self.event(*[EDIT] * 12)
        run = subprocess.run([sys.executable, "-I", kh.__file__, "end"], input=json.dumps(event).encode(), capture_output=True,
                             env={**os.environ, "KIONJO_JOURNAL": str(self.root)}, timeout=20)
        self.assertEqual((0, b""), (run.returncode, run.stdout))
        for _ in range(100):
            if (self.root / "pending" / "s1.json").exists():
                break
            time.sleep(0.1)
        self.assertEqual(12, kj.read_json(self.root / "pending" / "s1.json")["work"])

    def test_install_keeps_other_hooks_and_is_repeatable(self):
        settings = self.dir / "settings.json"
        theirs = {"model": "x", "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "node mine.js"}]}]}}
        settings.write_text(json.dumps(theirs), encoding="utf-8")
        text = kh.install(settings)
        self.assertIn("SessionEnd", text)
        self.assertEqual(theirs, kj.read_json(settings), "shown, not written")
        kh.install(settings, apply=True)
        once = kj.read_json(settings)
        kh.install(settings, apply=True)
        self.assertEqual(once, kj.read_json(settings))
        self.assertEqual("x", once["model"])
        self.assertEqual("node mine.js", once["hooks"]["SessionStart"][0]["hooks"][0]["command"])
        self.assertEqual({"SessionStart", "SessionEnd", "Stop"}, set(once["hooks"]))
        self.assertEqual(theirs, kj.read_json(next(self.dir.glob("settings.json.backup-*"))))

    def test_install_keeps_a_hook_that_shares_our_group(self):
        path = self.dir / "settings.json"
        path.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "my-own-notify"},
                                                                  {"type": "command", "command": "python kionjo_hooks.py stop"}]}]}}))
        kh.install(path, apply=True)
        commands = [h["command"] for g in kj.read_json(path)["hooks"]["Stop"] for h in g["hooks"]]
        self.assertEqual(2, len(commands))
        self.assertIn("my-own-notify", commands)

    def test_install_refuses_unreadable_settings(self):
        settings = self.dir / "settings.json"
        settings.write_text("{oops", encoding="utf-8")
        with self.assertRaises(kj.JournalError):
            kh.install(settings, apply=True)
        self.assertEqual("{oops", settings.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
