# Publish sheet — step 11

Uploading is the user's step. The deliverable here is a sheet they can paste from without
thinking, so every box on the upload page has exactly one block in the file.

Write `<media>/final/YOUTUBE.txt`. Header first, stating what goes where and the settings that are
identical for every episode:

```
<SERIES> <YEAR> — YouTube upload sheet
Each episode below has exactly three blocks. Each block goes into ONE box:
  [TITLE]        -> the Title box (one line; a <language> alternative follows if wanted)
  [DESCRIPTION]  -> the Description box (paste whole; chapters and credit are already inside)
  [TAGS]         -> the Tags box under "Show more" (paste the line; YouTube splits on commas)
Same for all: Playlist "<series>" · Category Travel & Events · Video language <lang>
· Not made for kids · Subtitles: upload <project>/renders/subtitles/eNN.<lang>.srt
· Thumbnail: <media>/final/thumbnails/<Series>-ENN.jpg · Visibility: <choice>
· End screen: add "next video" in the last 5 s (the end card is built for it)
Files: <media>/final/<Series>-ENN.mp4 (<geometry>, <fps> fps)
```

Then one block per episode, separated by a rule, headed with the episode number, title, measured
runtime and bed name:

- **`[TITLE]`** — `<Series> EP.N — <episode title> | <place> → <place>`, plus a translated
  alternative when the audience is not English-first.
- **`[DESCRIPTION]`** — a short paragraph in the diary's own voice, then chapter timestamps (one
  per beat, `M:SS Beat name · Place`), then the series line, then
  `Original audio throughout. <Language> captions available (CC).`, then the music credit with the
  licence URL, then hashtags. Chapter times come from the episode's
  `eNN.chapters.json` (`beats[].start_seconds` with its `card` and `stamp`), which the render wrote
  off the same frame grid as the file.
- **`[TAGS]`** — places first, then the day, then the series and generic travel tags, in both
  languages. One comma-separated line.

Order the episodes so the first few are contiguous on the channel; YouTube's end-screen "next
video" works best when the neighbours are already up.

Keep names consistent across the sheet, the end cards and the channel. If the series is renamed
after the episodes render, the end cards keep the old name — say so plainly rather than
re-rendering ten 4K episodes for a title.

A film gets the same three blocks once: the title carries no `EP.N`, the header drops the
playlist and the "next video" end screen, and the files are `<Series>.mp4` and `<Series>.jpg`.
Its chapter timestamps do the work the episode list does for a series, so check each one lands
on its beat's first frame.

## At the upload

The user may ask you to fill in the upload page. These are the steps that went wrong or were easy to miss:

1. **Private first.** Wait until processing and the copyright check have both finished, report the
   result, and make it public only on the user's word. Quality badges that appear early do not mean processing is done.
2. **Category and video language** come from the channel's last upload, so a gaming channel offers Gaming. Set both.
3. **Paid promotion and AI use** are the user's own statements. Explain what each asks and let them answer.
4. **A second title language** is added on the video's Languages page after the upload.
5. **Posting time** moves the result by a few percent at most. Name a good slot, and do not hold a finished film for it.
6. A published video's file cannot be replaced. Have the user listen to the last changed scenes before it goes public.

**Titles and thumbnails.** Plain titles with the place, the length of the trip and where they stayed. For the thumbnail draw
two or three finished options from different ideas, with large people and few words. A plain frame with text on it was
turned down, and so was a brighter version of the chosen one. Judge them at the size of a phone list.

Append the teaser's own block at the end of the same file (`social-reel`, `reference/audio-modes.md`).
