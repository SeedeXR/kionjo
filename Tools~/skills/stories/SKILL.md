---
name: stories
description: Turn work into posts with the person, using their Kionjo journal. Use when they want to post about, show or share something they made, ask what is worth posting, have a content idea to keep, want to cut or answer an edit in DaVinci Resolve for a post, or ask for a journal step, story, card, devlog or digest.
---

# Kionjo stories

Read the "Stories" section of `${CLAUDE_PLUGIN_ROOT}/Documentation~/AgentGuide.md` first and follow it: it has the seven
steps, the commands and the rules. `<kionjo package>` in it is `${CLAUDE_PLUGIN_ROOT}`. For effects, titles, sound and
layouts in Resolve, read `${CLAUDE_PLUGIN_ROOT}/Documentation~/ResolveRecipes.md` before scripting anything.

What must hold every time:

- A post carries an idea from each of you. Bring technique and a clear opinion; leave room for theirs.
- References are searched afresh for this idea, ranked, with the reason and what to borrow.
- Save drafts only. Nothing is published or scheduled until the person says go for that post.
- Their journal, accounts and style are their own. Ask which platforms they use; never assume a company account.

Nothing to work from yet? `stories` lists what the journal holds; propose the one most worth telling and say why.

## With Buffer connected

- An idea to keep: `create_idea`, in their own words, with the picture or link if there is one. Confirm in one line.
- Choosing what to post: `list_ideas` and the journal's stories, together. Old ideas are easy to forget; bring back one
  that fits what they are making now.
- Drafts: one per platform with `create_post`, `saveToDraft` true. Then read it back and check that it is a draft.
- `get_channel` shows a channel's weekly posting goal. When a week is at risk, offer one finished story, once.

Without Buffer, put the words and the files in one folder, ready to paste, and offer `/kionjo:setup`.
