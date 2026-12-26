# Task: find photos and pieces of videos

Find real materials for the scenes: a product, a logo, a person, a place, a well-known video. Everything is done by `footage.py`, it is free.

## Input
The video folder; a list: the scene, what is needed, for which phrase, a photo or a piece of a video, how many seconds. Write only to `<video folder>/assets/`: the script puts files there itself and records them in `assets.json`.

## Photos
1. `python scripts/footage.py search-images --query "<what; brands in English>" --folder "<video folder>"`: Pixabay (if the keys have `PIXABAY_API_KEY`), web image search without a key, Openverse, Wikimedia Commons, Open Food Facts (food packages). Queries in English only.
2. Look at `assets/footage_sheet.jpg`: all previews in the order of their numbers. You need a clean shot: the object is large, no foreign text, no watermarks. An amateur photo can be cropped: suggest `focus_x`, `focus_y`, `zoom`.
3. Nothing fits or 429: your own web search: the brand's site, press photos, shops.
4. `python scripts/footage.py image --folder "<video folder>" --url "<file or page>" --name <name>`. Code 3: less than 700 px, look for a larger one.

## Pieces of videos
1. `python scripts/footage.py find-videos --query "<title, year, commercial>" --folder "<video folder>"`. You need the original: more views, the brand's channel or an archive; not a retelling, a reaction or a compilation.
2. `python scripts/footage.py fetch --folder "<video folder>" --url "<video>"`: the video goes to `assets/sources/`, with a sheet of 24 frames, their time and the shot changes. Look at it. Not the original: the next one; a closer look at a place: the same `fetch` with `--from` and `--to`.
3. The moment: 1–4 s inside one shot, the thing being talked about is in the frame, no dissolve at the edges. `python scripts/footage.py clip --folder "<video folder>" --url "<video>" --from <s> --to <s> --name <name>`.
4. Horizontal: suggest `fit: "cover"` with `focus_x`, or `fit: "contain"`.

YouTube asks to confirm you are not a robot: the script retries itself; no luck: another video or `find-videos` with `--site dailymotion`. Do not log in anywhere. Any page yt-dlp can read will do. Do not download again what is already there (`python scripts/footage.py list --folder "<video folder>"`).

## Return
In Russian, for each scene: the id in `assets.json`, the file, the source, which moment and why this one, the fields for `media` (`fit`, `focus_x`, `focus_y`, `zoom`); what you did not find and what you suggest instead.
