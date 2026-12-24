"""Kionjo journal: the steps of the work, and the stories they add up to, from any tool and without Unity.

    step      write a step (JSON from a file, or - for stdin); run again in the same session, it updates that step
    projects  the known project names; --add confirms one, --alias maps other spellings to it
    stories   every story with its status; --digest YYYY-MM gathers the skipped ones for a devlog post
    card      add an idea, fact, platform, export or post to a story's card, or pick a reference
    refs      set a story's references, ranked best first (JSON, - for stdin); alone, list the ones used so far and how
              their posts did
    check     say what is still missing before a story may go out
    pending   sessions that closed with unrecorded work; --drop removes one that is not worth a step
    repair    clean up an existing journal; shows the changes, writes them only with --apply
    sync      bring this journal and its private git repository together; --share <url> starts sharing, on each PC once

A step is <journal>/<yyyy-MM-dd>-<slug>/entry.json, the file Kionjo reads in Unity. A story is every step with the same
project and feature, plus one card in <journal>/cards/. Stdlib only; runs under `python -I`.
Design: Documentation~/Design/Kionjo-Stories-Design.md.
"""
import argparse
import contextlib
import datetime
import difflib
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

STAGES = ("idea", "prototype", "build", "complete")
STATUSES = ("open", "making", "ready", "posted", "skipped")
RULES = ("before-after", "pivot", "milestone")
MAX_REFERENCES = 5
REFERENCE_WORDS = 45
UPLOAD_LIMIT = 104857600  # Buffer takes at most 100 MB a file


class JournalError(Exception):
    """A refusal to report in plain words."""


# --------------------------------------------------------------------------------------------------------- files

def journal_root(arg=None):
    return Path(arg or os.environ.get("KIONJO_JOURNAL") or Path.home() / "KionjoJournal")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, data):
    """UTF-8 without BOM, to a temporary file and then moved into place, so a reader never sees half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.{os.getpid()}.partial")
    partial.write_text(json.dumps(data, indent=4, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for attempt in range(20):
        try:
            return os.replace(partial, path)
        except PermissionError:  # Windows refuses while someone has the file open to read it
            time.sleep(0.05)
    partial.unlink(missing_ok=True)
    raise JournalError(f"{path} is held open by another program; nothing was written.")


_held = {}


@contextlib.contextmanager
def locked(root):
    """One change to the journal at a time across sessions. The system frees the lock if its holder dies."""
    root = Path(root).resolve()
    if _held.get(root):
        yield
        return
    root.mkdir(parents=True, exist_ok=True)
    with open(root / ".lock", "a+b") as f:
        for _ in range(300):
            try:
                f.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise JournalError("Another session is still changing the journal. Try again in a moment.")
        _held[root] = True
        try:
            yield
        finally:
            del _held[root]
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def _one_at_a_time(change):
    @functools.wraps(change)
    def wrapper(root, *args, **kwargs):
        with locked(root):
            return change(root, *args, **kwargs)
    return wrapper


def slug(text):
    """The folder name Kionjo gives a title in Unity (KionjoJournal.Slug)."""
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:48].rstrip("-")
    return s or "entry"


def key(text):
    """What makes two project or feature names the same. The slug, told apart by a hash when it drops letters."""
    text = (text or "").strip().casefold()
    lost = "".join(c for c in text if c.isalnum() and not c.isascii())
    return f"{slug(text)}-{hashlib.sha1(text.encode()).hexdigest()[:8]}" if lost else slug(text)


def _today():
    return datetime.date.today().isoformat()


# ------------------------------------------------------------------------------------------------------ projects

def _projects(root):
    path = Path(root) / "projects.json"
    return read_json(path)["projects"] if path.exists() else []


def resolve_project(root, name):
    """(the project's own spelling, whether the person confirmed it, the closest known names)."""
    projects, wanted = _projects(root), key(name)
    for p in projects:
        if wanted in {key(n) for n in [p["name"], *p.get("aliases", [])]}:
            return p["name"], bool(p.get("confirmed")), _closest(projects, p["name"])
    return name.strip(), False, _closest(projects, name)


def _closest(projects, name):
    mine = key(name)
    return [p["name"] for p in projects if p.get("confirmed") and key(p["name"]) != mine and _alike(mine, key(p["name"]))]


def _alike(a, b):
    return a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


@_one_at_a_time
def add_project(root, name, aliases=(), confirmed=True):
    """Confirm a project name; the aliases stop being projects of their own and their cards move along."""
    path = Path(root) / "projects.json"
    before = _projects(root)
    taken = {key(name), *map(key, aliases)}
    projects, merged = [], set(aliases)
    for p in _projects(root):
        if key(p["name"]) in taken:
            merged |= {p["name"], *p.get("aliases", [])}
        else:
            projects.append(p)
    projects.append({"name": name, "aliases": sorted(a for a in merged if key(a) != key(name)), "confirmed": confirmed})
    write_json(path, {"projects": sorted(projects, key=lambda p: p["name"].lower())})
    try:
        _settle_cards(root)
    except JournalError:
        write_json(path, {"projects": before})
        raise


# --------------------------------------------------------------------------------------------------------- steps

def steps(root):
    """(every readable step, oldest first, with its folder in '_folder'; a warning for each unreadable one)."""
    found, warnings = [], []
    for folder in sorted(p for p in Path(root).iterdir() if p.is_dir()) if Path(root).is_dir() else []:
        path = folder / "entry.json"
        if not path.exists():
            continue
        try:
            data = read_json(path)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            found.append(dict(data, _folder=str(folder)))
        except (ValueError, OSError) as err:
            warnings.append(f"{path} could not be read ({err}); run repair.")
    found.sort(key=lambda e: (step_date(e), Path(e["_folder"]).name))
    return found, warnings


def step_date(e):
    return e.get("created") or e.get("date") or Path(e["_folder"]).name[:10]


def _story_of(root, project, feature):
    return key(resolve_project(root, project or "")[0]), key(feature)


def story_steps(root, project, feature):
    key = _story_of(root, project, feature)
    return [e for e in steps(root)[0]
            if e.get("project") and e.get("feature") and _story_of(root, e["project"], e["feature"]) == key]


def _media(items):
    out = []
    for m in items or []:
        m = {"path": m} if isinstance(m, str) else dict(m)
        if not m.get("path"):
            raise JournalError("A media item has no path.")
        m["path"] = m["path"].replace("\\", "/")
        out.append({"role": "broll", "inPoint": 0, "outPoint": 0, "note": "", "notOwn": False, **m})
    return out


def _merge_media(old, given):
    """The step's media with what is given now: a known path takes the new fields, a new path is added."""
    out = {m["path"]: m for m in _media(old)}
    for raw, full in zip(given or [], _media(given)):
        if full["path"] in out:
            out[full["path"]].update({k: v for k, v in raw.items() if k != "path"} if isinstance(raw, dict) else {})
        else:
            out[full["path"]] = full
    return list(out.values())


def _save_step(e):
    folder = e.pop("_folder")
    write_json(Path(folder) / "entry.json", e)
    return Path(folder)


@_one_at_a_time
def write_step(root, step, session_id=None, measured=None, today=None):
    """Write a step, or update the one this session already wrote for the feature. Returns (folder, warnings)."""
    root, warnings = Path(root), []
    if not isinstance(step, dict):
        raise JournalError("A step is one JSON object.")
    step = {k: v for k, v in step.items() if k not in ("posted", "postedUrl", "posts", "_folder")}
    missing = [f for f in ("project", "feature", "title") if not str(step.get(f) or "").strip()]
    if missing:
        raise JournalError(f"The step needs {', '.join(missing)}.")
    if step.get("stage") and step["stage"] not in STAGES:
        raise JournalError(f"stage must be one of {', '.join(STAGES)}.")
    step["status"] = "Draft"  # only the person marks a step Posted, in Kionjo
    given = step.get("media")
    step["media"] = _media(given)
    warnings += [f"Not found: {m['path']}" for m in step["media"] if not os.path.exists(m["path"])]

    name, confirmed, closest = resolve_project(root, step["project"])
    step["project"] = name
    if not confirmed:
        if not any(p["name"] == name for p in _projects(root)):
            add_project(root, name, confirmed=False)
        hint = f" Did you mean {' or '.join(closest)}?" if closest else ""
        warnings.append(f"{name} is a new project name, not confirmed by the person yet.{hint}")

    story = story_steps(root, name, step["feature"])
    moved_from = []
    mine = [e for e in story if session_id and (e.get("session") or {}).get("id") == session_id]
    if mine:
        e = mine[-1]
        step["media"] = _merge_media(e.get("media"), given)
        old = e.get("decisions") or []
        step["decisions"] = old + [d for d in step.get("decisions") or [] if d not in old]
        captures = e.get("captures") or []
        step["captures"] = captures + [c for c in step.get("captures") or [] if c not in captures]
        step["status"] = e.get("status") or "Draft"  # the person may have moved it on in Kionjo
        e.update({k: v for k, v in step.items() if v not in (None, "", []) and k not in ("id", "created")})
    else:
        day = today or _today()
        base, n = f"{day}-{slug(step['title'])}", 1
        root.mkdir(parents=True, exist_ok=True)
        while True:
            folder = root / (base if n == 1 else f"{base}-{n}")
            try:
                folder.mkdir()
                break
            except FileExistsError:
                n += 1
        e = {**step, "stage": step.get("stage") or "build", "id": uuid.uuid4().hex, "created": day, "_folder": str(folder)}
        moved, moved_from = _take_pending(story, folder.name)
        e["captures"] = list(step.get("captures") or []) + moved
    if session_id:
        e["session"] = {**(e.get("session") or {}), "id": session_id, **(measured or {})}
    feature, title = e["feature"], e["title"]
    folder = _save_step(e)
    for older in moved_from:  # only once the new step holds them
        _save_step(older)
    if not card_path(root, name, feature).exists():
        change_card(root, name, feature, title=title)
    return folder, warnings


def _take_pending(older, new_name):
    """Kionjo drops an older step's pending captures once a newer step of the feature exists: move them over. Returns
    (the captures, the older steps to save)."""
    moved, changed = [], []
    for e in older:
        pending = [c for c in e.get("captures") or [] if c.get("state") == "pending"]
        if pending:
            moved += [dict(c) for c in pending]
            for c in pending:
                c.update(state="dropped", reason=f"Moved to {new_name}.")
            changed.append(e)
    return moved, changed


# --------------------------------------------------------------------------------------------------------- cards

def card_path(root, project, feature):
    a, b = _story_of(root, project, feature)
    return Path(root) / "cards" / f"{a}--{b}.json"


def load_card(root, project, feature):
    """The story's card; a fresh one when it has none yet."""
    path = card_path(root, project, feature)
    if path.exists():
        return read_json(path)
    return {"project": resolve_project(root, project)[0], "feature": feature, "title": feature, "kind": "media", "status": "open",
            "platforms": [], "qualifies": [], "ideas": [], "references": [], "facts": [],
            "leaveOut": {"items": [], "reviewed": False}, "timelines": [], "exports": {}, "posts": []}


def save_card(root, card):
    write_json(card_path(root, card["project"], card["feature"]), card)


def _is_blank(card):
    return not any(card.get(k) for k in ("ideas", "references", "facts", "qualifies", "platforms", "timelines", "exports", "posts")) \
        and not card["leaveOut"]["items"]


def _settle_cards(root):
    """Move every card, with its folder, to where its project and feature now belong. Changes nothing when two cards
    with work in them would become one: only the person can say which holds."""
    moves, there = [], {}
    for path in sorted((Path(root) / "cards").glob("*.json")):
        card = read_json(path)
        there.setdefault(card_path(root, card["project"], card["feature"]), []).append((path, card))
    for new, cards in there.items():
        filled = [c for c in cards if not _is_blank(c[1]) or c[0].with_suffix("").exists()]
        if len(filled) > 1:
            raise JournalError(f"{' and '.join(p.stem for p, _ in filled)} both have a card with work in it. Move what you want to keep "
                               "into one, delete the other, then try again.")
        keep = (filled or cards)[0]
        if keep[0] != new or len(cards) > 1:
            moves.append((new, keep, cards))
    for new, (path, card), cards in moves:
        old_dir, new_dir = path.with_suffix(""), new.with_suffix("")
        if old_dir != new_dir and old_dir.exists():
            os.rename(old_dir, new_dir)
            for platform, files in card["exports"].items():
                for prefix in {old_dir.as_posix(), old_dir.resolve().as_posix()}:
                    files = [new_dir.resolve().as_posix() + f[len(prefix):] if f.startswith(prefix + "/") else f for f in files]
                card["exports"][platform] = files
        card["project"] = resolve_project(root, card["project"])[0]
        write_json(new, card)
        for other, _ in cards:
            if other != new:
                other.unlink()


def _is_link(url):
    return bool(re.match(r"https?://\S+$", url or ""))


def _reference(r):
    """A real piece of work or a how-to, found for this story: who made it, why it works, what to borrow from it."""
    r = {k: v.strip() if isinstance(v, str) else v for k, v in r.items()}
    missing = [k for k in ("who", "why", "borrow") if not r.get(k)]
    if missing:
        raise JournalError(f"A reference needs {', '.join(missing)}.")
    if not _is_link(r.get("url")):
        raise JournalError(f"The reference {r['who']} needs a link the person can open.")
    if r.get("kind") not in ("example", "tutorial"):
        raise JournalError(f"The reference {r['who']} is of kind example (a post or a creator) or tutorial (a how-to).")
    if not isinstance(r.get("seen"), bool):
        raise JournalError(f"Say whether you saw {r['who']} yourself: seen true, or false when you only read about it.")
    if len(f"{r['why']} {r['borrow']}".split()) > REFERENCE_WORDS:
        raise JournalError(f"Keep {r['who']} under {REFERENCE_WORDS} words: it is read between other work.")
    return {k: r[k] for k in ("kind", "who", "url", "why", "borrow", "seen")} | {"when": _today(), "use": False}


@_one_at_a_time
def change_card(root, project, feature, title=None, kind=None, idea=None, references=None, use=None, fact=None,
                qualifies=None, leave_out=None, reviewed=False, platforms=None, export=None, post=None, status=None,
                skip_reason=None):
    """Change a story's card and save it. Tuples: idea (person|agent, text), fact (claim, url),
    qualifies (rule, why), export (platform, file or files). references is a list, best first; it replaces the ones not
    in use. use is the place (1 for the best) of a reference the person picked. post is a dict with a platform; a second one for it adds to the first."""
    card = load_card(root, project, feature)
    if title:
        card["title"] = title
    if kind:
        if kind not in ("media", "text"):
            raise JournalError("kind must be media or text.")
        card["kind"] = kind
    if idea:
        by, text = idea
        if by not in ("person", "agent"):
            raise JournalError("An idea is by person or agent.")
        if not text.strip():
            raise JournalError("The idea is empty.")
        card["ideas"].append({"by": by, "when": _today(), "text": text})
    if references is not None:
        used = [r for r in card["references"] if r.get("use")]
        new = [_reference(r) for r in references]
        if len(new) > MAX_REFERENCES:
            raise JournalError(f"Bring the best {MAX_REFERENCES} references at most: the person reads them between other work.")
        card["references"] = used + [r for r in new if r["url"] not in {u["url"] for u in used}]
    if use is not None:
        if not 1 <= use <= len(card["references"]):
            raise JournalError(f"There is no reference {use}; the story has {len(card['references'])}.")
        card["references"][use - 1]["use"] = True
    if fact:
        claim, url = fact
        if not _is_link(url):
            raise JournalError("A fact needs the link it was read at.")
        card["facts"].append({"claim": claim, "url": url, "checked": _today()})
    if qualifies:
        rule, why = qualifies
        if rule not in RULES:
            raise JournalError(f"A rule is one of {', '.join(RULES)}.")
        card["qualifies"] = [q for q in card["qualifies"] if q["rule"] != rule] + [{"rule": rule, "why": why}]
    new = [x for x in leave_out or [] if x not in card["leaveOut"]["items"]]
    if new:
        card["leaveOut"] = {"items": card["leaveOut"]["items"] + new, "reviewed": False}
    if reviewed:
        card["leaveOut"]["reviewed"] = True
    if platforms is not None:
        card["platforms"] = [p.lower() for p in platforms]
    if export:
        platform, files = export
        card["exports"][platform.lower()] = [str(f).replace("\\", "/") for f in ([files] if isinstance(files, (str, Path)) else files)]
    if post:
        platform = post["platform"].lower()
        known = next((p for p in card["posts"] if p["platform"] == platform), None)
        if known is None:
            card["posts"].append(known := {"platform": platform})
        known.update(post, platform=platform)
    if skip_reason:
        card["skipReason"] = skip_reason
    if status:
        if status not in STATUSES:
            raise JournalError(f"status must be one of {', '.join(STATUSES)}.")
        if status == "skipped" and not card.get("skipReason"):
            raise JournalError("Skipping a story needs a reason.")
        if status == "ready" and check(card):
            raise JournalError("The story is not ready: " + " ".join(check(card)))
        if status == "posted" and not any(p.get("url") for p in card["posts"]):
            raise JournalError("A posted story needs the link of a post.")
        card["status"] = status
    elif card["status"] == "ready" and check(card):
        card["status"] = "making"
    save_card(root, card)
    return card


def check(card):
    """What is still missing before the story may go out; empty when nothing is."""
    problems = []
    for by in ("person", "agent"):
        if not any(i["by"] == by and i["text"].strip() for i in card["ideas"]):
            problems.append(f"No idea from the {by}.")
    if not any(r.get("use") for r in card["references"]):
        problems.append("The person has not picked a reference to borrow from.")
    if not card["leaveOut"]["reviewed"]:
        problems.append("The person has not reviewed leaveOut (what must not be public).")
    if not card["platforms"]:
        problems.append("No platform chosen.")
    for platform in card["platforms"] if card.get("kind") != "text" else []:
        files = card["exports"].get(platform) or []
        if not files:
            problems.append(f"No export for {platform}.")
        for f in files:
            if not os.path.isfile(f):
                problems.append(f"The {platform} export is not there: {f}.")
            elif os.path.getsize(f) > UPLOAD_LIMIT:
                problems.append(f"The {platform} export is over 100 MB: {f}.")
    return problems


def stories(root):
    """A summary per story, the one worked on last first."""
    by_key = {}
    for e in steps(root)[0]:
        if e.get("project") and e.get("feature"):
            by_key.setdefault(_story_of(root, e["project"], e["feature"]), []).append(e)
    out = []
    for es in by_key.values():
        card = load_card(root, es[-1]["project"], es[-1]["feature"])
        out.append({"project": card["project"], "feature": card["feature"], "title": card["title"], "status": card["status"],
                    "steps": len(es), "first": step_date(es[0]), "last": step_date(es[-1]), "qualifies": card["qualifies"]})
    return sorted(out, key=lambda s: s["last"], reverse=True)


def used_references(root):
    """Every reference a story borrowed from, oldest first, with how the posts of that story did."""
    out = []
    for path in sorted((Path(root) / "cards").glob("*.json")):
        card = read_json(path)
        numbers = {p["platform"]: p["numbers"] for p in card["posts"] if p.get("numbers")}
        out += [{**r, "story": f"{card['project']} / {card['feature']}", "numbers": numbers}
                for r in card["references"] if r.get("use")]
    return sorted(out, key=lambda r: r["when"])


def digest(root, month):
    """Markdown notes of the skipped stories with a step in the month, for the agent to write a devlog post from."""
    lines = [f"# Devlog notes, {month}"]
    for s in stories(root):
        es = [e for e in story_steps(root, s["project"], s["feature"]) if step_date(e).startswith(month)]
        if s["status"] != "skipped" or not es:
            continue
        lines.append(f"\n## {s['project']}: {s['title']}")
        for e in es:
            lines.append(f"- {step_date(e)} {e.get('title') or e.get('making') or ''}")
            lines += [f"  - {k}: {e[k]}" for k in ("achieved", "hurdle", "trick") if e.get(k)]
    return "\n".join(lines) + "\n"


# -------------------------------------------------------------------------------------------------------- repair

def fix_json(text):
    """(the data, how it was fixed). Text that parses is returned as it is. Otherwise Windows paths written with single
    backslashes become forward slashes first: in D:\\new\\take.mp4 the \\n and \\t would pass for a line break and a tab."""
    try:
        return json.loads(text), ""
    except ValueError:
        pass
    slashes = lambda m: re.sub(r"\\+", "/", m.group(0))  # noqa: E731
    fixed = re.sub(r'"[A-Za-z]:\\[^"\n]*"', slashes, text)
    fixed = re.sub(r'(?<![A-Za-z])[A-Za-z]:(?:\\+[^\\"\s,;]+)+', slashes, fixed)
    fixed = re.sub(r'\\\\|\\(?!["\\/bfnrtu])', lambda m: "\\\\", fixed)
    return json.loads(fixed), "Windows paths"


def propose(root):
    """A mapping for repair to fill in: the steps with no project or feature, and project names that look alike."""
    names, entries = set(), {}
    for folder in sorted(p for p in Path(root).iterdir() if (p / "entry.json").exists()):
        try:
            e, _ = fix_json((folder / "entry.json").read_text(encoding="utf-8-sig"))
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("project"):
            names.add(e["project"])
        if not e.get("project") or not e.get("feature"):
            entries[folder.name] = {"project": e.get("project") or "", "feature": e.get("feature") or "",
                                    "about": (e.get("title") or e.get("making") or "")[:120]}
    ordered = sorted(names)
    alike = [[a, b] for i, a in enumerate(ordered) for b in ordered[i + 1:] if _alike(key(a), key(b))]
    return {"projects": {}, "confirm": [], "alike": alike, "entries": entries}


def repair(root, mapping, apply=False):
    with locked(root) if apply else contextlib.nullcontext():
        return _repair(root, mapping, apply)


def _repair(root, mapping, apply):
    """Fix broken files, project names and missing features. Returns the changes; writes them only with apply, after
    copying the whole journal beside itself."""
    root = Path(root)
    changes, writes, features = [], [], {}
    renames = {key(old): new for old, new in (mapping.get("projects") or {}).items()}
    wanted = dict(mapping.get("entries") or {})
    for folder in sorted(p for p in root.iterdir() if (p / "entry.json").exists()):
        raw = (folder / "entry.json").read_bytes()
        notes = []
        if raw.startswith(b"\xef\xbb\xbf"):
            notes.append("byte order mark removed")
        try:
            e, how = fix_json(raw.decode("utf-8-sig"))
            if not isinstance(e, dict):
                raise ValueError("not an object")
        except ValueError as err:
            changes.append(f"{folder.name}: cannot be fixed automatically ({err})")
            wanted.pop(folder.name, None)
            continue
        if how:
            notes.append(f"{how} fixed, the file is readable again")
        given = wanted.pop(folder.name, {})
        old = e.get("project"), e.get("feature")
        for field in ("project", "feature"):
            value = given.get(field) or e.get(field) or ""
            if field == "project" and key(value) in renames and value:
                value = renames[key(value)]
            if value and value != e.get(field):
                notes.append(f"{field}: {e.get(field) or '(none)'} -> {value}")
                e[field] = value
        if all(old):
            features.setdefault(_story_of(root, *old), set()).add((e["project"], e["feature"]))
        if notes:
            changes.append(f"{folder.name}: " + "; ".join(notes))
            writes.append((folder / "entry.json", e))
    changes += [f"{name}: in the mapping but not in the journal" for name in wanted]
    if apply and (writes or renames or mapping.get("confirm")):
        shutil.copytree(root, root.with_name(f"{root.name}-backup-{datetime.datetime.now():%Y%m%d-%H%M%S}"),
                        ignore=shutil.ignore_patterns(".lock"))
        for path in (root / "cards").glob("*.json"):  # a card follows its steps when they all went to one story
            card = read_json(path)
            went = features.get(_story_of(root, card["project"], card["feature"]), set())
            if len({(key(p), key(f)) for p, f in went}) == 1:
                card["project"], card["feature"] = next(iter(went))
                write_json(path, card)
        for path, e in writes:
            write_json(path, e)
        for name in mapping.get("confirm") or []:
            add_project(root, name)
        for old, new in (mapping.get("projects") or {}).items():
            add_project(root, new, aliases=[old])
        _settle_cards(root)
    return changes


# -------------------------------------------------------------------------------------------------- command line

# --------------------------------------------------------------------------------------------------------- sync

STAYS_HERE = ".lock\n*.partial\npending/\n"  # the lock, half written files, and notes about sessions that ran on this PC
NOT_SHARED = "This journal is not shared. Make a private repository, then: sync --share <its url>"
QUIET = {"creationflags": 0x08000000} if os.name == "nt" else {}  # no console window from a background run


def _git(root, *args, ok=(0,)):
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=120, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, **QUIET)
    except FileNotFoundError:
        raise JournalError("Sharing the journal needs git, which is not installed here.") from None
    except subprocess.TimeoutExpired:
        raise JournalError(f"git {args[0]} took too long; the journal here is as it was.") from None
    if done.returncode not in ok:
        raise JournalError(f"git {args[0]} failed: {(done.stderr or done.stdout).strip()}")
    return done


def _join(root, name):
    """Put a file both PCs changed together where nothing can be lost: the project list, or a card one side left empty."""
    ours, theirs = (_git(root, "show", f":{side}:{name}", ok=(0, 128)).stdout for side in (2, 3))
    if not ours or not theirs or not (name == "projects.json" or re.fullmatch(r"cards/[^/]+\.json", name)):
        return False
    ours, theirs = json.loads(ours), json.loads(theirs)
    if name != "projects.json":
        if not _is_blank(ours) and not _is_blank(theirs):
            return False
        both = theirs if _is_blank(ours) else ours
    else:
        known = {key(p["name"]): p for p in ours["projects"]}
        for p in theirs["projects"]:
            mine = known.setdefault(key(p["name"]), p)
            mine["aliases"] = list(dict.fromkeys((mine.get("aliases") or []) + (p.get("aliases") or [])))
            mine["confirmed"] = bool(mine.get("confirmed") or p.get("confirmed"))
        both = {**ours, "projects": list(known.values())}
    write_json(root / name, both)
    _git(root, "add", name)
    return True


def _problem(root, text):
    """The error to raise, also left as a note: a background sync has nobody to tell."""
    (root / "pending").mkdir(exist_ok=True)
    (root / "pending" / "sync-problem.txt").write_text(text + "\n", encoding="utf-8")
    return JournalError(text)


def sync(root, share=None):
    """Save this journal, take in what the other PC sent, and send the result. A clash is left for a person or an agent:
    the merge is undone, both sides are kept, and pending/sync-problem.txt says which files."""
    root = Path(root)
    if not share and not (root / ".git").exists():
        raise JournalError(NOT_SHARED)
    if not (root / ".git").exists():
        root.mkdir(parents=True, exist_ok=True)
        _git(root, "init", "-q", "-b", "main")
    known = _git(root, "config", "--get", "remote.origin.url", ok=(0, 1)).stdout.strip()
    if not known and not share:
        raise JournalError(NOT_SHARED)
    if known and share and share != known:
        raise JournalError(f"This journal is already shared with {known}; change that with git, on purpose.")
    if not known:
        _git(root, "remote", "add", "origin", share)
        try:
            _git(root, "fetch", "-q", "origin")
        except JournalError:
            _git(root, "remote", "remove", "origin")
            raise
    info = root / ".git" / "info"
    info.mkdir(exist_ok=True)
    (info / "exclude").write_text(STAYS_HERE, encoding="utf-8", newline="\n")
    # Bytes as they are, and never a line by line merge: two halves of two JSON files are not a JSON file.
    (info / "attributes").write_text("* -text -merge\n", encoding="utf-8", newline="\n")

    for attempt in range(3):  # the other PC may send something between our fetch and our push
        _git(root, "fetch", "-q", "origin")
        with locked(root):
            if (root / ".git" / "MERGE_HEAD").exists():  # saving now would keep this side only, without a word
                raise _problem(root, "An unfinished merge is in the way. Finish it with git commit, or undo it with git merge --abort.")
            _git(root, "add", "-A")
            born = _git(root, "rev-parse", "-q", "--verify", "HEAD", ok=(0, 1)).returncode == 0
            if not born or _git(root, "diff", "--cached", "--quiet", ok=(0, 1)).returncode:
                _git(root, "commit", "-q", "--allow-empty", "-m", "Journal")
            if _git(root, "rev-parse", "-q", "--verify", "origin/main", ok=(0, 1)).returncode == 0:
                merge = _git(root, "merge", "-q", "--allow-unrelated-histories", "-m", "Journal from both PCs", "origin/main", ok=(0, 1))
                both = _git(root, "-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=U").stdout.splitlines()
                if merge.returncode and not both:
                    raise JournalError(f"git merge failed: {(merge.stderr or merge.stdout).strip()}")
                clash = [name for name in both if not _join(root, name)]
                if both and not clash:
                    _git(root, "commit", "-q", "--no-edit")
                if clash:
                    _git(root, "merge", "--abort")
                    raise _problem(root, "Changed on both PCs, so not put together; this PC keeps its own version: " + ", ".join(clash))
        sent = _git(root, "push", "-q", "-u", "origin", "HEAD:main", ok=(0, 1))
        if sent.returncode == 0:
            return (root / "pending" / "sync-problem.txt").unlink(missing_ok=True)
    raise JournalError(f"git push failed: {sent.stderr.strip()}")


def sync_later(root):
    """Sync a shared journal without waiting for it. What goes wrong shows at the next sync by hand, or as a note."""
    if (Path(root) / ".git").exists():
        subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--journal", str(root), "sync"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd=str(root),
                         env={**os.environ, "GCM_INTERACTIVE": "never"}, **QUIET)


def _given(file):
    text = sys.stdin.buffer.read().decode("utf-8-sig") if file == "-" else Path(file).read_text(encoding="utf-8-sig")
    try:
        return json.loads(text)
    except ValueError as err:
        raise JournalError(f"That is not valid JSON ({err}). Write paths with forward slashes.") from None


def _refs_command(root, args):
    if not args.project:
        for r in used_references(root):
            did = "; ".join(f"{p}: " + ", ".join(f"{k} {v}" for k, v in n.items()) for p, n in r["numbers"].items())
            print(f"{r['when']}  {r['who']}  [{r['story']}]\n  borrowed: {r['borrow']}\n  {r['url']}\n  result: {did or 'no numbers yet'}")
        return
    if not args.feature:
        raise JournalError("Name the story: its project and its feature.")
    card = change_card(root, args.project, args.feature, references=_given(args.file)) if args.file else \
        load_card(root, args.project, args.feature)
    for n, r in enumerate(card["references"], 1):
        print(f"{n}. {r['who']} ({r['kind']}{'' if r['seen'] else ', read about, not seen'}){'  [picked]' if r['use'] else ''}\n"
              f"   why it works: {r['why']}\n   borrow: {r['borrow']}\n   {r['url']}")


def _step_command(root, args):
    data = _given(args.file)
    session = args.session or os.environ.get("CLAUDE_CODE_SESSION_ID")
    measured = None
    if session:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import kionjo_hooks
        measured = kionjo_hooks.measure_session(session)
    folder, warnings = write_step(root, data, session, measured)
    if session:
        (root / "pending" / f"{slug(session)}.json").unlink(missing_ok=True)
    sync_later(root)
    print(folder)
    for w in warnings:
        print("warning:", w)


def _post(a):
    post = {"platform": a.post[0], "url": a.post[1]} if a.post else None
    if a.numbers:
        try:
            numbers = {k: int(v) for k, v in (n.split("=") for n in a.numbers[1:])}
        except ValueError:
            raise JournalError("Write numbers as a platform, then name=count: linkedin reactions=40 comments=6") from None
        if not numbers or (post and post["platform"].lower() != a.numbers[0].lower()):
            raise JournalError("Give the numbers of one post: a platform, then name=count.")
        post = {**(post or {"platform": a.numbers[0]}), "numbers": numbers}
    return post


def _card_command(root, a):
    given = dict(title=a.title, kind=a.kind, use=a.use, fact=a.fact, qualifies=a.qualifies,
                 leave_out=a.leave_out, reviewed=a.reviewed, platforms=a.platforms, status=a.status, skip_reason=a.skip_reason,
                 export=(a.export[0], a.export[1:]) if a.export else None,
                 post=_post(a))
    for by, text in (("person", a.idea_person), ("agent", a.idea_agent)):
        if text:
            change_card(root, a.project, a.feature, idea=(by, text))
    changed = any(v not in (None, False) for v in given.values())
    card = change_card(root, a.project, a.feature, **given) if changed else load_card(root, a.project, a.feature)
    print(json.dumps(card, indent=2, ensure_ascii=False))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="kionjo_journal", description=__doc__.split("\n\n")[0])
    parser.add_argument("--journal", help="the journal folder (default: KIONJO_JOURNAL, else ~/KionjoJournal)")
    verbs = parser.add_subparsers(dest="verb", required=True)
    p = verbs.add_parser("step", help="write or update a step")
    p.add_argument("file", help="a JSON file, or - for stdin")
    p.add_argument("--session", help="the session that did the work (default: CLAUDE_CODE_SESSION_ID)")
    p = verbs.add_parser("projects", help="list the project names, or confirm one")
    p.add_argument("--add", metavar="NAME")
    p.add_argument("--alias", action="append", default=[], metavar="OTHER")
    p = verbs.add_parser("stories", help="every story and its status")
    p.add_argument("--digest", metavar="YYYY-MM")
    p = verbs.add_parser("card", help="show or change a story's card")
    p.add_argument("project")
    p.add_argument("feature")
    p.add_argument("--title")
    p.add_argument("--kind", choices=("media", "text"))
    p.add_argument("--idea-person", help="the person's own words, exactly as they gave them")
    p.add_argument("--idea-agent")
    p.add_argument("--use", type=int, metavar="N", help="the person picked reference N to borrow from")
    p.add_argument("--fact", nargs=2, metavar=("CLAIM", "URL"), help="a claim the post makes, and its source")
    p.add_argument("--qualifies", nargs=2, metavar=("RULE", "WHY"), help=", ".join(RULES))
    p.add_argument("--leave-out", action="append", metavar="THING")
    p.add_argument("--reviewed", action="store_true", help="the person has reviewed what is left out")
    p.add_argument("--platforms", nargs="+")
    p.add_argument("--export", nargs="+", metavar="PLATFORM FILE")
    p.add_argument("--post", nargs=2, metavar=("PLATFORM", "URL"))
    p.add_argument("--numbers", nargs="+", metavar="PLATFORM NAME=COUNT", help="how a post did: linkedin reactions=40 comments=6")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--skip-reason")
    p = verbs.add_parser("refs", help="set a story's references, best first; alone, list the ones used so far")
    p.add_argument("project", nargs="?")
    p.add_argument("feature", nargs="?")
    p.add_argument("file", nargs="?", help="a JSON list of {kind, who, url, why, borrow, seen}, or - for stdin")
    p = verbs.add_parser("check", help="what is missing before the story may go out")
    p.add_argument("project")
    p.add_argument("feature")
    p = verbs.add_parser("pending", help="sessions that closed with unrecorded work")
    p.add_argument("--drop", metavar="SESSION")
    p = verbs.add_parser("repair", help="clean up an existing journal")
    p.add_argument("--propose", action="store_true", help="print a mapping file to fill in")
    p.add_argument("--mapping", help="the filled in mapping file")
    p.add_argument("--apply", action="store_true", help="write the changes, after a backup")
    p = verbs.add_parser("sync", help="bring this journal and its private git repository together")
    p.add_argument("--share", metavar="URL", help="start sharing with this private repository, or join it")
    args = parser.parse_args(argv)
    root = journal_root(args.journal)
    try:
        if args.verb == "step":
            _step_command(root, args)
        elif args.verb == "projects":
            if args.add:
                add_project(root, args.add, args.alias)
            for proj in _projects(root):
                also = f" (also {', '.join(proj['aliases'])})" if proj.get("aliases") else ""
                print(proj["name"] + also + ("" if proj.get("confirmed") else "  [not confirmed]"))
        elif args.verb == "stories":
            if args.digest:
                print(digest(root, args.digest), end="")
            else:
                found = stories(root)
                if not found:
                    print(f"No stories yet in {root}. The first step written there starts one.")
                for s in found:
                    rules = ", ".join(q["rule"] for q in s["qualifies"]) or "not judged"
                    print(f"{s['last']}  {s['status']:8} {s['steps']:3} steps  {s['project']} / {s['feature']}  [{rules}]")
            for w in steps(root)[1]:
                print("warning:", w, file=sys.stderr)
        elif args.verb == "card":
            _card_command(root, args)
        elif args.verb == "refs":
            _refs_command(root, args)
        elif args.verb == "check":
            problems = check(load_card(root, args.project, args.feature))
            print("\n".join(problems) or "Ready to go out, once the person says so.")
            return 1 if problems else 0
        elif args.verb == "pending":
            if args.drop:
                (root / "pending" / f"{slug(args.drop)}.json").unlink(missing_ok=True)
            for path in sorted((root / "pending").glob("*.json")):
                print(json.dumps(read_json(path), ensure_ascii=False))
        elif args.verb == "sync":
            sync(root, args.share)
            print(f"In step with the other PCs: {len(steps(root)[0])} steps here.")
        elif args.verb == "repair":
            if args.propose:
                print(json.dumps(propose(root), indent=2, ensure_ascii=False))
            else:
                changes = repair(root, read_json(args.mapping) if args.mapping else {}, args.apply)
                print("\n".join(changes) or "Nothing to change.")
                if changes and not args.apply:
                    print(f"\n{len(changes)} changes, none written. Add --apply to write them.")
    except (JournalError, OSError) as err:
        print(err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
