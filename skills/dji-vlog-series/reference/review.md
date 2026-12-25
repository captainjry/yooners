# Review — step 8, and again on the final at step 10

Read this when a draft exists. Everything here happens **before** the final render: a fault found
after it costs a second render, and after the upload it costs the video's address and comments.

## 1. Look at every shot

```
python scripts/check_draft.py --config <project>/series.json 01 <draft>.mp4 --out <review>/draft-check
```

It writes labelled sheets and prints measured findings, in about two and a half minutes for a 15-minute 4K file. Open **every** sheet as an image. Sampling a
frame each 20 s, as the contact sheet does, passes over most shots, and a five-second one can hold
the detail that matters.

| Sheet | Look for |
|---|---|
| `shots-NN.jpg` | private details; bad framing; a colour or brightness that jumps between neighbours |
| `cuts-NN.jpg` | text or picture of the last shot left on the first frame of the next; a shot ending in a camera swing or out of focus |
| `captions-NN.jpg` | spelling, contrast, a caption over a face, a print or other text |

**Private details** are Wi-Fi cards, QR codes, number plates, phone screens, room numbers, papers,
name tags. When one turns up in a clip, search every other clip of the same scene for it: the
clip with the close-up gets banned while the same card stands in the background of the next shot. Open the 4K
frame at that time to decide whether it is readable. Report the time and what kind of thing it is,
never the value. Reframing, trimming, `blur` (`reference/film-style.md`) or leaving it is the
user's decision, unless they already made it.

The findings are prompts to look, not verdicts:

- **Repeated frames** mean the film rate differs from the camera's: fix the rate (`reference/build.md`).
- **Short captions**, under a second, cannot be read: merge with the next one or start earlier.
- **Level jumps** are fine where a quiet view is meant to be quiet. Otherwise even them with `gain`.
- **The same stretch, or the same view, twice**: right for an opening preview or a closing look back, a mistake elsewhere.
- **A `grade` that crops, blurs or overlays** hides something. A request to remove all blurs covers it
  too, and searching for the `blur` key misses it.

## 2. Listen, or say that you cannot

**If you can hear audio**, listen to every clip with its own sound before cutting (step 3) and to the
draft in windows of a minute or less. Write down, with times: laughs and lines worth keeping, words
lost under the music, noises near the microphone, wrong captions.

**If you cannot**, tell the user so in plain words; levels are the only thing you can report. Ask them
to watch the draft once with headphones and give times for three things:

1. a noise that bothers them, such as a lip smack or a tongue click near the microphone;
2. words they cannot make out under the music;
3. a caption that differs from what was said.

Expect to do this twice. One pass, by ear or by machine, finds the loud noises and leaves the quiet.

**If you can watch video**, watch the draft in short windows as well. It adds rhythm and motion to the
sheets and does not replace them: video input samples frames, and a one-frame fault falls between.

### Cover a noise

1. `python scripts/check_draft.py --config <project>/series.json 01 --at 0:38` turns a time in the
   draft into a clip and a time in it.
2. `python scripts/cover_noises.py --source <source> --find <clip> 40.5 43` lists the sharp sounds
   there. It cannot tell a click from a consonant, so compare with the transcript's word times.
3. Put the ones that are noise into `<review>/noises.json`, then run the script with `--proxies` and
   `--list`. It lays quiet background of the same clip over each one.

A noise on top of a word stays: covering it takes the word too. Where a shot has no speech worth
keeping, `"gain": 0` is simpler, but only under music; without music it leaves a silent hole, so trim
the shot past the noise instead.

## 3. A fresh pair of eyes

Give the draft to a reviewer who has not seen the edit: a subagent, or a new session when the harness
has none. The one who made the cut reads past its faults. Hand over the draft, `BRIEF.md`, the cut
list with its `why` and `left_out`, the raw clips or the notes on them, and this file. A reviewer who
sees only the film cannot know whether a weak shot was the best one there was. Say:

- report only, change nothing, write only into its own folder;
- what the user has already decided, so it is not reopened on taste;
- judge everything: story, pace, picture, text, music and sound. A prompt that stresses one area gets
  a review of that area only;
- give no scores, which look firmer than they are, and state which parts were looked at closely and
  which only as thumbnails;
- for each finding the time, the evidence, the exact fix, and how sure it is;
- say so when nothing needs fixing.

Check each finding against the frames before passing it on, then give the user one short list: must fix,
worth fixing, optional.
