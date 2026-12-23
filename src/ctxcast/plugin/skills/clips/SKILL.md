---
name: clips
description: How to read ctxcast clips, messages that start with "[ctxcast clip": the user's spoken feedback with screen frames and cursor positions, and how to get more frames or zoomed crops from the clip's video.
user-invocable: false
---

# ctxcast clips

While using their app or game, the user held a key, showed something on screen and talked.
On release, ctxcast transcribed the speech, saved the recording and sent this message.
Treat the transcript as the user's own message, spoken instead of typed: expect filler
words and some misheard words (speech recognition), and read it in context. Answer in the
language they spoke.

## The message

```
[ctxcast clip 2026-12-21_21-49-34, 6.3 s]
folder: <absolute path of the clip folder>
transcript:
    1.0-  3.1  Okay, this button here.
    3.2-  5.6  It should be bigger.
frames:
  frames/00.0.jpg  cursor 828,644
  frames/02.0.jpg  cursor hidden
```

- Times are seconds from the start of the clip, the same for speech and video.
- Prepared frames (in `frames/` of the folder): the start, the middle of each sentence and
  the end, at most 5 s apart. Their longest edge is at most 1280 px.
- `cursor x,y` is the mouse pointer in those frame pixels. "Here" or "this" usually means
  where the cursor is at that moment. `hidden`: the pointer was not visible (games often
  hide it) or was on another monitor.

## Looking at it

Every image you read stays in the context for the rest of the conversation and costs
about as much as a page of text. Look at what answers the user's point, not at everything:

- Read only the prepared frames at the times the user refers to; often one or two are
  enough. Use the Read tool with the full path (`<folder>/frames/02.0.jpg`).
- For movement or a sequence, make one overview sheet (below) instead of reading many
  single frames.
- For small details, cut out a region (below) instead of reading the whole frame again.

The folder also holds:

- `clip.mp4`: the video with the user's voice (for the user; you see it through frames).
- `transcript.json`: one line per sentence, with each word as `[start, end, text]`, and
  the detected language.
- `meta.json`: monitor and video size, and the cursor track at video frame rate (in
  screen pixels; multiply by `frame_scale` for frame pixels).

Clip folders sit in ctxcast's data folder in the project (normally `.ctxcast/`). It has
its own `.gitignore`, so git ignores it already: do not add it to the project's
`.gitignore`.

## More frames

```
{ctxcast} frames <folder> --at 3.2 4.75
{ctxcast} frames <folder> --from 10 --to 12 --fps 6 --sheet
{ctxcast} frames <folder> --at 4 --crop X Y W H [--scale 3]
```

- `--at`: single moments. `--from/--to/--fps`: a range (at most 100 images per call).
- `--sheet`: all requested moments in one grid image, each cell labelled with its time,
  for the cost of one image (at most 36 cells). Cells are small: use it to follow motion
  or find the moment that matters, then look at that moment alone. `--cols` sets the
  columns.
- `--crop X Y W H`: a region in the prepared frames' pixels (as you saw them), cut from
  the video, which has more detail than the prepared frames. `--scale N` enlarges it to N
  image pixels per frame pixel, helpful for tiny details. Works with `--sheet` too.
- `--max-px N`: the longest edge of each image or sheet (default 1280). Larger costs more.
- The command prints each image's path (relative to the clip folder), its size, its scale
  (image pixels per prepared-frame pixel) and the cursor in frame pixels. When an image
  was "reduced to fit", its scale tells by how much: use it when you measure positions.
- In PowerShell, put `&` in front.

The video is recorded at a fixed frame rate, but the screen may change less often (for
example when a game renders slower); then consecutive frames are identical. Treat times
as accurate to about 0.1 s.

## Replying

Act on the clip as on a typed message. Keep replies short: the user is usually still
testing and reads them later.
