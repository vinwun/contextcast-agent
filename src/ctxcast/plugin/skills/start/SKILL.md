---
name: start
description: Start ctxcast in this chat, so the user can hold a key, talk and show something on screen, and each clip arrives here as a message.
disable-model-invocation: true
---

Start the ctxcast recorder for this session by running, in the project folder:

```
{ctxcast} start
```

(In PowerShell, put `&` in front.) The command waits until the recorder is ready; loading
the speech model takes a few seconds, the first time minutes while it downloads.

Then tell the user in one short sentence, in their language, how to record (the command
prints the key and whether to hold it or press it twice) and that their clips will arrive
here. If the command fails, show its error.

From now on, messages that start with `[ctxcast clip` are the user's recordings: use the
`ctxcast:clips` skill to read them. `/ctxcast:stop` ends the recording.
