# Task: take a sample video apart

Find out how one downloaded video is made and why it may have worked. The script and the storyboard will be based on your analysis.

## Input
The folder `refs/<platform>_<id>/` with `video.mp4`; link, author, date, views (and the date they were counted); the snapshot folder of the research. Write only to the folder of the video. `analysis.md` and the answer are in Russian; quotes stay in the language of the video.

## Steps
1. **Text.** YouTube: subtitles, `python scripts/shared.py yt-dlp --js-runtimes node --skip-download --write-subs --write-auto-subs --sub-langs "ru,ru-orig" -o "<folder>/video" "<link>"`; no Russian ones: again with `en,en-orig`. One language per request, otherwise error 429; the pattern `ru.*` pulls machine translations. Keep them in `.vtt`. Instagram, TikTok and anything without subtitles: `python scripts/transcribe.py files "<folder>/video.mp4"`.
2. **Rhythm.** `python scripts/rhythm.py --video "<folder>/video.mp4" --out "<folder>"` (there are subtitles: `--subs "<file>.vtt"`) → `rhythm.json`, `rhythm.md`, `frames/NNN.jpg` (a frame from the middle of each shot). Open the frames and write the type of every shot into `rhythm.json` (field `type`) and into the table: `avatar`, `motion`, `broll`, `text`. The script misses smooth transitions and fast zooms: lower `--threshold` (default 0.2); it takes flashes for cuts: raise it. `speech: null` means unknown, not "no speech".
3. **Frames by seconds**, if there are few shots: `ffmpeg -i <folder>/video.mp4 -vf "fps=1,scale=360:-1" <folder>/frames/sec_%03d.jpg`.
4. **Watch.** If you can watch video with sound, watch it whole: delivery, intonation, music. If not, use the frames and the text.
5. **`analysis.md`:** the hook word for word; the structure by seconds; editing techniques with timecodes; what is on the screen and what is said; the subtitles in words; the palette (5 HEX: background, two plates, text, accent) and similar fonts; a hypothesis why it worked, apart from the facts.
6. **`meta.json`:**
```json
{"url": "https://…", "platform": "tiktok", "id": "7664377190338891028", "account": "author", "date": "2026-11-20",
 "views": 120000, "views_at": "2026-12-03", "duration": 69.8, "hook": "первая фраза дословно", "video": "video.mp4", "quality": "576x1024 h264",
 "subs": null, "downloaded": "2026-12-03", "snapshot": "research/2026-12-03/", "liked": []}
```
   Without `hook` the video does not get into the list of hooks; not heard and not seen: `null`. The main agent fills in `liked`: `{"at": 12.4, "what": "переход маской", "use": "приём"}`; the studio sets `favorite: true` when the user likes the video.

What you did not see or hear, say so; do not invent numbers.

## Return
The hook word for word, the structure in 3–5 lines, 2–4 timecodes of notable moments, the median shot length and the number of shots in the first 3 s, palette, fonts, look of the subtitles, the hypothesis, what failed.
