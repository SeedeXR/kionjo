"""Kionjo hooks for Claude Code: a session that did real work leaves a journal step without being asked.

    stop      after a reply: ask the agent, once per session, to write a step when real work is unrecorded
    end       as a session closes: hand the event to `closed` and return at once, since Claude Code hardly waits here
    closed    leave a note in <journal>/pending/ when real work is still unrecorded, and sync a shared journal
    start     as a session opens: tell the agent about the notes left in this folder, and sync a shared journal
    install   show the settings these need; write them only with --apply, after a backup

Real work counts actions that change something, from the session's own transcript. The transcript's format is not
documented as stable, so reading it never fails: what cannot be read is not counted, and a hook that goes wrong stays
silent. The threshold is KIONJO_WORK_THRESHOLD (default 10).
Stdlib only; runs under `python -I`. Design: Documentation~/Design/Kionjo-Stories-Design.md.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kionjo_journal as kj  # noqa: E402

THRESHOLD = 10
BREAK_SECONDS = 300  # a longer silence is a break, not work
APPS = {"blender": "Blender", "resolve": "Resolve", "unity": "Unity", "coplay": "Unity", "figcraft": "FigCraft", "figma": "Figma"}
LOOKS = re.compile(r"(get|list|search|look|read|inspect|check|capture|screenshot|find|jump|open|select|launch|render_(thumbnail|viewport))(_|$)")
# A shell command that writes: a redirect into a file, an editor, a renderer, a build, a commit.
WRITES = re.compile(r"""(?<!\S)>>?\s*["']?(?!\s|&|\d|/dev/null|\$null|NUL\b)[\w./~$({\\-]"""
                    r"""|\bsed\s+(-\w+\s+)*-i|\btee\s|\bgit\s+(-C\s+\S+\s+)?(commit|merge|apply)(?![\w-])|\bffmpeg\b.*\s-i\s"""
                    r"""|\b(Set-Content|Add-Content|Out-File|Copy-Item|Move-Item)\b|\b(write_text|write_bytes|json\.dump)\("""
                    r"""|\bopen\([^)\n]*,\s*["'][wax]b?["']|-executeMethod|\bblender\b.*\s(-b|--background)\b|\b(cp|mv)\s+\S""", re.I)
STEP = re.compile(r"""kionjo_journal\.py["']?\s+(--journal\s+("[^"]*"|\S+)\s+)?step\b""")
DROP = re.compile(r"""kionjo_journal\.py["']?\s+(--journal\s+("[^"]*"|\S+)\s+)?pending\s+--drop\s+["']?([\w-]+)""")
NOT_PROMPTS = ("<", "[SYSTEM NOTIFICATION", "[Request interrupted", "Base directory for this skill", "Caveat:")


# ----------------------------------------------------------------------------------------------------- measuring

def _action(name, given, session):
    """(what kind of work a tool call is, or None; whether it settles the work so far: a step, or a no for this session)."""
    if name in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        return "files", str(given.get("file_path") or "").replace("\\", "/").endswith("/entry.json")
    if name in ("Bash", "PowerShell"):
        command = str(given.get("command") or "")
        writes = bool(WRITES.search(command))
        step = bool(STEP.search(command)) or (writes and "entry.json" in command)
        dropped = DROP.search(command)
        step = step or bool(dropped and dropped.group(3) == session)
        return ("shell" if writes or step else None), step
    if name.startswith("mcp__"):
        _, server, tool = (name.split("__", 2) + ["", ""])[:3]
        app = next((label for key, label in APPS.items() if key in server.lower()), None)
        if app and not LOOKS.match(tool):
            return app, False
    return None, False


def measure(transcript):
    """Minutes at work, the person's prompts, edits, actions per tool, and the actions since the last step written."""
    out, times = {"minutes": 0, "prompts": 0, "edits": 0, "tools": {}, "sinceStep": 0, "cwd": ""}, []
    trying = {}  # a step being written: the actions it would cover, given back when the command fails
    with open(transcript, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"type":"assistant"' not in line and '"type":"user"' not in line and '"type": "' not in line:
                continue
            try:
                entry = json.loads(line)
                kind = entry["type"]
                if kind not in ("user", "assistant") or entry.get("isSidechain"):
                    continue
                out["cwd"] = out["cwd"] or entry.get("cwd") or ""
                if entry.get("timestamp"):
                    times.append(datetime.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp())
                content = entry["message"]["content"]
                blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
                if kind == "user":
                    for b in blocks:
                        if b.get("type") == "tool_result" and b.get("is_error"):
                            out["sinceStep"] += trying.pop(b.get("tool_use_id"), 0)
                    texts = [b["text"].lstrip() for b in blocks if b.get("type") == "text"]
                    if texts and not entry.get("isMeta") and not all(t.startswith(NOT_PROMPTS) or not t for t in texts):
                        out["prompts"] += 1
                    continue
                for b in blocks:
                    if b.get("type") != "tool_use":
                        continue
                    work, step = _action(b.get("name") or "", b.get("input") or {}, Path(transcript).stem)
                    if step:
                        trying[b.get("id")] = out["sinceStep"]
                        out["sinceStep"] = 0
                    elif work:
                        out["sinceStep"] += 1
                        out["edits"] += work in ("files", "shell")
                        out["tools"][work] = out["tools"].get(work, 0) + 1
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    times.sort()
    out["minutes"] = round(sum(b - a for a, b in zip(times, times[1:]) if b - a <= BREAK_SECONDS) / 60)
    return out


def measure_session(session_id):
    """What a step records about its session, found by id; None when the transcript cannot be found or read."""
    try:
        config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        found = next((config / "projects").glob(f"*/{session_id}.jsonl"), None)
        measured = measure(found) if found else None
    except (OSError, ValueError, NotImplementedError):
        return None
    if measured:
        measured.pop("sinceStep")
        measured.pop("cwd")
    return measured


# ---------------------------------------------------------------------------------------------------- the hooks

def _threshold():
    try:
        return int(os.environ.get("KIONJO_WORK_THRESHOLD") or THRESHOLD)
    except ValueError:
        return THRESHOLD


def _unrecorded(event):
    path = event.get("transcript_path")
    seen = measure(path) if path and os.path.isfile(path) else None
    return seen if seen and seen["sinceStep"] >= _threshold() else None


def _tool():
    return f'python -I "{Path(kj.__file__).resolve().as_posix()}"'


def on_stop(event, root):
    asked = Path(root) / "pending" / f"{kj.slug(event['session_id'])}.asked"
    if event.get("stop_hook_active") or asked.exists():
        return None
    work = _unrecorded(event)
    if not work:
        return None
    asked.parent.mkdir(parents=True, exist_ok=True)
    asked.touch()
    work = work["sinceStep"]
    return {"decision": "block", "reason":
            f"Kionjo journal: this session has made about {work} changes and written no step for them. If something here is "
            "worth keeping (progress, a decision, something tried and rejected and why), write one step now, briefly:\n"
            f"{_tool()} step - --session {event['session_id']}\n"
            "with JSON on stdin: project, feature (the thing being worked on; reuse the name of its earlier steps, see the "
            "stories verb), title, stage (idea, prototype, build or complete), making, reference, goal, achieved, hurdle, "
            "trick, decisions (list), hookOptions (list), media (list of {path, role, note}). Forward slashes in paths. "
            "Record only what happened. The same command later in this session updates the step. If nothing is worth keeping, "
            f"run this instead and say so in one short line:\n{_tool()} pending --drop {event['session_id']}\n"
            "Then carry on: this is asked once per session."}


def on_end(event, root):
    """A long transcript takes longer to read than a plugin's closing hook may run, so another process does it."""
    child = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "closed"], stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, **kj.QUIET)
    child.stdin.write(json.dumps(event).encode())
    child.stdin.close()


def on_closed(event, root):
    pending = Path(root) / "pending"
    name = kj.slug(event["session_id"])
    (pending / f"{name}.asked").unlink(missing_ok=True)
    work = _unrecorded(event)
    if work:
        kj.write_json(pending / f"{name}.json", {
            "session": event["session_id"], "cwd": work["cwd"] or event.get("cwd") or "", "transcript": event["transcript_path"],
            "closed": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "work": work["sinceStep"]})
    kj.sync_later(root)


def _same_folder(a, b):
    return os.path.normcase(os.path.normpath(a or "?")) == os.path.normcase(os.path.normpath(b or "?"))


def on_start(event, root):
    kj.sync_later(root)
    here, problem = [], Path(root) / "pending" / "sync-problem.txt"
    clash = f"Kionjo journal: the two PCs could not be put together. {problem.read_text(encoding='utf-8').strip()} " \
            f"Tell the person, settle it with git in {Path(root).as_posix()}, keeping what both sides added, then run: " \
            f"{_tool()} sync\n" if problem.exists() else ""
    for path in sorted((Path(root) / "pending").glob("*.json")):
        note = kj.read_json(path)
        if not os.path.isfile(note["transcript"]):
            path.unlink()  # Claude Code has cleaned the transcript away: nothing left to write the step from
        elif _same_folder(note["cwd"], event.get("cwd")):
            here.append(note)
    if not here and not clash:
        return None
    if not here:
        return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": clash}}
    listed = "\n".join(f"- session {n['session']}, closed {n['closed'][:16]}, about {n['work']} changes: {n['transcript']}"
                       for n in here[-5:])
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": clash +
            f"Kionjo journal: {len(here)} earlier session(s) in this folder closed with unrecorded work.\n{listed}\n"
            "When the person's own request leaves room, write or update a step for each from its transcript (search it, do not "
            f"read it whole):\n{_tool()} step - --session <that session's id>\n"
            f"or, if it holds nothing worth keeping: {_tool()} pending --drop <that session's id>"}}


# ------------------------------------------------------------------------------------------------------- install

def install(settings_path, apply=False):
    """The settings with Kionjo's hooks in them, as text; written only with apply. Other hooks stay as they are."""
    settings_path = Path(settings_path)
    try:
        settings = kj.read_json(settings_path) if settings_path.exists() else {}
    except ValueError as err:
        raise kj.JournalError(f"{settings_path} is not valid JSON ({err}); nothing was changed.") from None
    python = "python" if shutil.which("python") else "python3"
    script = Path(__file__).resolve().as_posix()
    ours = {}
    for event, verb, extra in (("Stop", "stop", {}), ("SessionEnd", "end", {}), ("SessionStart", "start", {"matcher": "startup|resume|clear"})):
        ours[event] = {**extra, "hooks": [{"type": "command", "command": f'{python} -I "{script}" {verb}; exit 0', "timeout": 30}]}
    hooks = settings.setdefault("hooks", {})
    for event, group in ours.items():
        kept = []
        for g in hooks.get(event, []):
            theirs = [h for h in g.get("hooks", []) if "kionjo_hooks.py" not in (h.get("command") or "")]
            if theirs or not g.get("hooks"):
                kept.append({**g, "hooks": theirs} if "hooks" in g else g)
        hooks[event] = kept + [group]
    if apply:
        if settings_path.exists():
            shutil.copy2(settings_path, f"{settings_path}.backup-{datetime.datetime.now():%Y%m%d-%H%M%S-%f}")
        kj.write_json(settings_path, settings)
    return json.dumps(ours, indent=2)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="kionjo_hooks", description=__doc__.split("\n\n")[0])
    verbs = parser.add_subparsers(dest="verb", required=True)
    for verb in ("stop", "end", "closed", "start"):
        verbs.add_parser(verb, help="run by Claude Code, with the event as JSON on stdin")
    p = verbs.add_parser("install", help="show the settings; --apply writes them")
    p.add_argument("--settings", default=str(Path.home() / ".claude" / "settings.json"))
    p.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.verb == "install":
        try:
            print(install(args.settings, args.apply))
        except (kj.JournalError, OSError) as err:
            print(err, file=sys.stderr)
            return 1
        print(f"\nWritten to {args.settings}, with a backup beside it." if args.apply else
              f"\nNot written. Run again with --apply to add these to {args.settings}.")
        return 0
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        out = {"stop": on_stop, "end": on_end, "closed": on_closed, "start": on_start}[args.verb](event, kj.journal_root())
        if out:
            print(json.dumps(out))
    except Exception:  # noqa: BLE001  a journal must never get in the way of the work
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
