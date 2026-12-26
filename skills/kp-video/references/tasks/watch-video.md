# Task: check the video

You see the video for the first time, as a viewer and as a picky editor. Find defects; fix nothing.

## Input
MP4: a draft of the whole video at half size, do not judge its size or loudness; `qa/draft/contact_sheet.png` (a frame per second); `qa/draft/safe_zone.png` (a frame every 3 s, the interface zones in red); `qa/draft/final_check.json`; the approved `script_vN.json`; `audio/words.json`; `storyboard.json`; `brand.json`; `rhythm.md` of the sample, if any. Put your own frames into `work/watch/` of the video folder.

Open both sheets. Look at suspicious places on one sheet, not frame by frame: `python scripts/sheet.py --folder "<video folder>" --video "<video>" --at 12.4,13.0,31.5 --out work/watch/look.png` (writes `look_1.png`, `look_2.png`…; seconds from the start of the voice; the video has a brand intro: `--from -<its length>`); small text as a separate frame: `ffmpeg -ss <s> -i <video> -frames:v 1 <file>.png`. If you can watch video with sound, watch it whole, but open the sheets anyway: they give the timecodes.

## What to look for
How a frame must look is in `frame.md` (in Russian), printed together with this task.
- **Text:** the spelling of every Russian caption against the script; cut-off text; contrast; is it readable on a phone; words do not repeat the subtitles for no reason; text and eyes are not in the red.
- **Frame:** an empty lower third or an empty frame; an object that is small and hangs in the middle; graphics covering the face; scenes with the same composition; placeholders.
- **Motion:** jerks, frozen shots, animation cut off at a join, extra or empty frames.
- **Sync:** subtitles and large words appear together with the speech: compare 3–4 places with `words.json`; the avatar's lips: 3–4 frames of every clip at vowels: the mouth is open, not frozen, not late.
- **Brand:** colours and fonts from `brand.json`; foreign logos, watermarks; real products look right.
- **Sound**, if you hear it: stress in numbers and brands, clicks at the joins, music drowning the speech, repeated phrases.
- **As a viewer:** is it clear in the first 2 seconds what the video is about; where does it get boring.

## Return
In Russian, a list "timecode, what is wrong, how much it matters (исправить обязательно / лучше исправить), suggestion". Separately, what you could not check. No defects: say so, do not invent any.
