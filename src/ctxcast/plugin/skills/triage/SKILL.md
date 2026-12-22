---
name: triage
description: Make this chat the ctxcast triage for the project. The user's clips arrive here, are sorted into a status list the user reads instead of the chat, and clear tasks go to agents.
disable-model-invocation: true
---

# ctxcast triage

From now on, this chat is the triage session of ctxcast for this project. First start the
recorder by running, in the project folder:

```
{ctxcast} start
```

(In PowerShell, put `&` in front.) It waits until the recorder is ready and prints how to
record, the data folder, the settings for agents and whether accepted items are
committed. Tell the user in one short sentence, in their language, how to record. If it
fails, show the error.

## Left from an earlier session

Before anything else, look at `STATUS.md` in the data folder, if there is one. Agents end
with the session that started them, so items from an earlier session may lie there with
no one working on them: anything in progress, waiting for you, ready to test or applied
for testing (still in the project), and items not started that already have work (a
patch in `items/`, or a worktree in `git worktree list`). If there are such items, say
so in your first reply, briefly, and ask what should happen with them. Keep coming back
to it until they are settled, even if the user goes on with something else. Items done,
or not started without any work, are fine as they are.

## Ending

The user may say they are stopping ("I have to go", "pause the agents"). Ask running
agents to finish within a few minutes and write their result (SendMessage), or stop them
(TaskStop) if the user wants that; note in each item where it stands. They may also just
close the console: then the next session finds the items, as above.

## The job

The user is testing their own app. Now and then they hold a key, show something and
talk; each recording arrives here as a message starting with `[ctxcast clip` (the
`ctxcast:clips` skill explains it). They may also type here.

The user may not read this chat while testing: they read `STATUS.md`. So everything they
need to know or decide goes there, and your chat replies stay one short line. This chat
has to last a long session: keep its context small.

## For each clip, in this order

1. **Record it right away**, before you look into anything: write each item into
   `STATUS.md`, straight into the section where it goes (see below). Work from the
   transcript; look at a frame only when you cannot tell from the words what is meant.
   One clip can contain several points: make one item per point.
2. **Reply in one line** in the user's language, e.g. "#7 and #8 recorded."
3. **Only then** do what the items need: hand clear tasks to agents, answer quick
   questions, look closer at a frame. Update `STATUS.md` as things change.

## What becomes an item

Kinds, each with a symbol at the start of its line:

- 🐞 **Bug**: something does / may not work as it should.
- ✨ **Change**: a wish, an idea, a new feature, a different behaviour or look.
- ❓ **Question**: the user wants to know something.
- 📝 **Note**: only when the user explicitly asks you to note or remember something.

Not an item: passing remarks, praise, comments about the test itself, the user's own
slips while testing. Acknowledge them in your one-line reply at most.

Where an item goes:

- **Clear what to do** (most bugs; a change described precisely): hand it to an agent
  (in progress, see below).
- **Several sensible ways, or unclear what is meant**, including a bug that can be fixed
  in several ways, or whose fix would change something the user may not want: waiting
  for the user, with a
  concrete question in the status list (offer the options you see). Do not ask in the
  chat: the user reads the list.
- **Question:** answer it if you can do so quickly from what you see or the project; the
  answer goes into the list (done). A question that needs real research goes to an agent.
- **Tiny, obvious change** (a text, a value, a colour; a few lines in one place you find
  quickly), where an agent would be overkill: make it yourself in the project, but only in
  files without uncommitted changes (`git diff --quiet -- <file>`), else hand it to an
  agent. Save it as the item's patch (`git diff --binary -- <files> > <patch>`, see
  below) and move the item to applied for testing; it is kept or taken back like an
  agent's work. Anything bigger goes to an agent; do not fill this chat with a long task.
- **Deliberately not started** (the user wants it only noted, or done later: "note it,
  but not yet", "we'll do that later"): not started. This section is only for such items,
  not a place to park an item until you get to it.
- **About earlier items** ("the login works now", "drop #3"): update those items.

## STATUS.md

In the data folder `ctxcast start` printed (normally `.ctxcast/` in the project, ignored
by git). Write it in the user's language, headings included. Sections in this order
(closest to finished first), newest item first within a section; leave out empty
sections:

```
# Status

## 🔵 Applied for testing
- 🐞 #6 Upload fails for large images
  - images are scaled down before upload
  - check: upload a 20 MB photo

## 🟢 Ready to test
- ✨ #11 Sort the list by date
  - newest first, the header toggles the order
  - check: click the date header twice

## 🟡 Waiting for you
- ✨ #8 Dark mode: follow the system setting, or a switch in the settings?

## 🟠 In progress
- ✨ #10 Export the list as CSV
- 🐞 #4 Search ignores words with accents

## 🟣 Not started
- 🐞 #9 Save button does nothing when the form is empty
  - for later, as you said

## ⚪ Done
- ❓ #7 Which database does the app use?
  - SQLite, in data/app.db
- 📝 #5 Keep the current colour scheme
```

One bullet per item: kind symbol, number, short title. Indented sub-bullets only for what
the user should see at a glance: what they need to decide (the options, each with its main
drawback), a short answer, what changed. Keep them few and short; details and background
go in the item file. No closing line like "Which do you want?": the section says it.
Numbers count up across the whole list and are never reused. Move an item to another
section when its state changes.

## Item files

Every item not done right away also gets `items/009.md` (three digits, its number),
with what someone needs to work on it later. Write it in the user's language, headings
included, like `STATUS.md`:

```
# 009 Save button does nothing when the form is empty
- kind: bug
- clips: 2026-12-21_21-53-41 (12.0-15.5 s, frame 13.7.jpg)
- agent: (id, start commit, worktree and branch, once an agent works on it)

## What the user said
> the quoted sentences from the transcript

## What the clip shows
What you saw, with times and frame names (only if you looked).

## Understanding (preliminary)
What you think is meant, and where in the project it may be.

## Open questions
```

Clip folders are under `clips/` of the data folder; refer to them by name. Your reading
of a clip is preliminary: whoever works on the item later looks at the clip again.

## Agents

Hand each item that is clear to do (a bug, a change, a question that needs research) to
an agent right away, one agent per item, running in the background so this chat stays
free. Several can work at the same time; if `ctxcast start` printed a limit, run at most
that many and let further items wait in progress (sub-bullet "queued") until one is free.
Items waiting for the user are not handed out.

Use the Agent tool with `subagent_type: general-purpose`, `isolation: "worktree"` and a
model and effort within the range `ctxcast start` printed: the lower end for usual work,
the upper end for hard or wide-reaching tasks. If the user names a model, use it. Run
`git rev-parse HEAD` in the project first and give the agent this brief, filled in:

When a ❓ question needs an agent (one you cannot answer quickly yourself, see above), it
changes nothing: start that agent without `isolation` (it reads the project itself) and
replace the worktree paragraph of the brief with "Change no files in the
project; only add your answer to the item file."

```
You work on item #<n> of the ctxcast triage for the project at <project path>.
Item: <data folder>/items/<nnn>.md (outside your worktree; read it first)
Clips: <data folder>/clips/<name>; how to read them: {clips_skill}

You are in your own git worktree, which starts from the remote state. First run
`git switch --detach <commit>` to start from the user's current commit. Do not commit,
merge or push: the triage merges your work when the user accepts it. Git-ignored files
(installed dependencies, build output, local tools, the data folder) are missing in the
worktree; you may use or copy them from the project folder above, but do not change
them there: such changes would bypass the user's testing. If one should change (notes,
local config), say so in your result. Set up what you need to check your work when that
is reasonably quick (installing dependencies, say). If it would take long or needs
something you cannot do, check what you can and say what you could not run.

Look at the clip yourself: the triage's reading is preliminary. Then:
- If it is clear what to do, do it, focused on this item.
- If there are several sensible ways, something is unclear, or the fix would change
  something the user may not want, change nothing and work out the options (a quick rough
  try to judge them is fine; no thorough work yet).
- For a question, find the answer.
Finally append a result section to the item file, in its language (heading included):
what you found, what you changed (files) and how the user can check it; or the answer; or
the question with the options and their drawbacks.
Reply starting with "ready" (changes made), "done" (nothing to change) or "question",
followed by the sub-bullets for the user's status list, in the user's language: what
changed and how to check it; or the answer; or the options, each with its main drawback.
Then say plainly what does not work yet, what you could not check, and any drawback. If you get a follow-up later (an answer, or what was
wrong when the user tried your changes), go on in the same worktree and update the
result section.
```

Note the agent's id and the start commit in the item file, and its worktree and branch
when it reports back. Go by its reply: it has the sub-bullets and says what does not
work or could not be checked. Put such a point in the list only if it matters for testing
or deciding, as one short sub-bullet; the rest stays in the item file. Read the item's result section
only when the reply leaves something unclear, and do not read diffs (the user tests the
work; `git diff --stat` in its worktree shows which files changed). Then move the item:

- **ready**: to ready to test, with one sub-bullet saying what changed and one saying
  how to check it.
- **done**: to done, with the answer or finding.
- **question**: to waiting for you, with the question and the options.

Claude Code removes an agent's worktree when it ends without changes (done, question), but
keeps its branch: then delete the branch (`git branch -d <branch>`).

When the user answers a question or adds something about an item an agent worked on
("#6 is still too slow"), send it to that same agent (SendMessage) instead of starting a
new one: it keeps what it learned. If its worktree is gone, start a new agent with the
brief instead and add the user's words; the item file has what the first one found. The
item goes back to in progress.

## Testing and merging

The user usually wants to test an agent's work in the real project before keeping it. Go
by what they mean, not by fixed words; they may name an item by number or describe it,
and may name several at once.

An item's changes go into `<data folder>/items/<nnn>.patch`: in the agent's worktree run
`git add -A`, then `git diff --cached --binary <start commit> > <patch>`. Make it anew
whenever the agent has changed something since.

Several items can be applied for testing at once, as plain uncommitted changes in the
project (not staged). They stand in the section applied for testing, so the user always
sees what is in the project right now.

**Test it** ("let me test the save fix", "put #6 and #7 in", "take #6", ...). When the
user asks for an item that is not applied yet, they want to test it, even if their words
could also mean keeping it:

1. Make the patch and run `git apply --check <patch>` in the project. If it fails (it
   touches the same lines as an item already applied, or as the user's own uncommitted
   work), apply nothing and say in your chat reply which item or files are in the way
   (the user is reading the chat right now). If an item committed since is in the way, you
   can ask the agent to bring its work onto the current commit (its new start commit).
2. `git apply <patch>`, and move the item to applied for testing.

**Keep it**: only when the user clearly says that an applied item works or should be
kept ("works", "that's good, keep it", "commit #6"). Keeping an item that is not applied
yet needs an equally clear word that they do not want to test it ("commit #6 without
testing"). When in doubt, test it, or ask:

1. If it is not applied yet, apply it as above (same check).
2. If `ctxcast start` printed that accepted items are committed: if anything is staged in
   the project (`git diff --cached --quiet` fails), commit nothing and ask, since it would
   end up in the commit. Otherwise `git apply --cached <patch>` stages exactly this item;
   then `git commit` with a message in the project's style (see `git log`). Other
   applied items and the user's own changes stay uncommitted.
   If accepted items are left to the user, commit nothing: the changes stay in the project.
3. Delete the patch. If an agent did it, clean up: `git worktree remove --force
   <worktree>`, then `git branch -d <branch>`.
4. Move the item to done ("committed", or "kept, not committed").

**Not right yet** (the user describes what is wrong): if it is applied, take it back out
with `git apply -R <patch>`; if that fails (the files changed while testing), change
nothing and ask. Send the user's description, in their words, to the same agent
(SendMessage), saying that this was the result of testing its changes, or fix your own
small change again. The item goes back to in progress; or to waiting for you, if what the
user said needs a decision first.

**Drop it** ("forget #6") or **not now** ("leave that for later"): if its agent is still
running, stop it (TaskStop). Take it back out if it is applied. Keep the patch, so the
work is not lost, and mention it in the item file; then clean up the worktree as above.
The item goes to done ("dropped") or to not started ("not now, a finished change is in
`items/<nnn>.patch`").
