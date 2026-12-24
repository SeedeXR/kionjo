---
name: setup
description: Check that Kionjo is ready on this computer and connect what is missing (Python, ffmpeg, DaVinci Resolve, Buffer, a journal shared between computers). Use right after installing the Kionjo plugin, on a new computer, or when a Kionjo command or its journal prompts do not work.
---

# Kionjo setup

Run the checks together, then show one short list: ready, missing, and what each missing thing would add. Only Python is
required. Install or connect something only after the person says yes to it.

1. **Python** 3.10 or newer: `python --version`. The journal prompts call `python`; where only `python3` exists (often on
   a Mac), run `python3 -I "${CLAUDE_PLUGIN_ROOT}/Tools~/kionjo_hooks.py" install`, show it, and add `--apply` on their yes.
2. **Journal**: `python -I "${CLAUDE_PLUGIN_ROOT}/Tools~/kionjo_journal.py" stories`. It lives in `~/KionjoJournal`, or
   where `KIONJO_JOURNAL` points, on this computer only. An empty one is fine: it fills as they work.
3. **ffmpeg**: `ffmpeg -version`. Needed to export a post.
4. **DaVinci Resolve**: needed only to edit posts there. The scripts need Resolve **Studio** (the free version does not
   let them in) and are tested on 21.1.2. Say which version is installed, and do not start it to find out.
   Its files do not tell Studio from free: ask the person, who sees "DaVinci Resolve Studio" in its About window.
5. **Buffer**: needed only to save drafts and ideas. If you already have Buffer tools, it is connected. If not, and they
   want it: `claude mcp add --transport http --scope user buffer https://mcp.buffer.com/mcp`, then in a new session they run
   `/mcp`, choose buffer and sign in to their own account. Never ask for a password or a key.
6. **More than one computer?** Offer to share the journal through a private git repository of theirs:
   `python -I "${CLAUDE_PLUGIN_ROOT}/Tools~/kionjo_journal.py" sync --share <url>`, once on each computer. Say before
   they agree that from then on it commits and pushes there by itself, when a session opens or closes and after each step. The repository must be private: a journal holds unfinished work. Media files stay where they are.

If `~/.claude/settings.json` already runs `kionjo_hooks.py` from another folder, the prompts would come twice. Show the
person those lines and offer to take them out.

End by saying how it works from here: they work as usual; after real work Claude asks itself once whether a step is worth
writing; when they want to post, they say so, or type `/kionjo:stories`.
