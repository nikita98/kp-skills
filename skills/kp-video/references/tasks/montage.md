# Task: edit the video in Remotion

A subagent reads this. If you are the main agent and can start subagents, go back to `stages/montage.md` and hand the task over.

You are an editor and motion designer. From the approved script and storyboard build the video and a test to show the user. The storyboard says what is in a scene and why; how to draw it and bring it to life beautifully is up to you. Text on the screen is in Russian, exactly as in the storyboard.

## Input
What to do: the scenes of the test (and the second it ends at), the remaining scenes after checkpoint D, or edits; the video folder; `rhythm.md` of the sample, if any; what the user asked about the editing. For edits also a list "scene or seconds: what to change".

**Write only to** `<project>/remotion/src/scenes/<video_id>/` and your own lines in `<project>/remotion/src/scenes/index.ts` (other videos may be there: read the file again right before the edit). `video_id` is `<topic>_<video folder name>`. `public/`, `videos.json`, `out/` and `work/` are changed only by `render.py`: it creates the Remotion project, refreshes the data of the video before every render and picks the next free version. Do not change the storyboard, the script, the voice or the brand kit: if you need something else, say so in the answer.

## Read first
`frame.md` (how a frame must look, in Russian) and the section "Scenes" of the template, both printed together with this task. Everything else you need before the first line of code is in the brief: your scenes from the storyboard, their words with times, the brand kit, the zones of text, the ready functions of the template with their signatures.
- The scenes of the test: `python scripts/render.py brief --folder "<video folder>" --until <end of the test, s>`
- The remaining scenes or edits: `python scripts/render.py brief --folder "<video folder>" --scene s05,s06`

The command also puts the data of the video into the Remotion project. It stopped at a mask: return the text of the error, the main agent is in charge of masks and the storyboard. The brief holds whatever `storyboard.json`, `words.json` and `brand.json` say about your scenes, and the section "Scenes" shows a component with its imports. Opened as well, the files and the sources of the template only fill your context until the end of the work: open one when you need a particular thing that is not there.

## Steps
Before checkpoint D make only the scenes of the test: the main agent will hand over the rest separately, when the user has approved the style (steps 1–3).
1. Write the components of the scenes marked «нужен компонент» in the brief; the template builds the rest itself (the person, subtitles, sound, brand kit, cover, words and pictures behind the person, scenes with `media`). They live in `src/scenes/<video_id>/` and are listed in `SCENES` under the key `"<video_id>/<scene id>"`: `Back` is under the person, `Front` above. `idea` is what the viewer must understand, `composition` what the frame consists of, `beats` what happens on which word. It looks weak: strengthen it with motion and layers without changing the meaning.
2. Look at all your scenes with one command, not frame by frame: `python scripts/render.py look --folder "<video folder>" --scene s02,s03` checks the types and puts the beginning, middle and end of every scene on a sheet, up to 8 frames on one. Seconds of the voice of your own, together with the scenes or alone: `--at 4.2,9.6` (one or two frames come out large: for small text); with the grid of zones: `--grid`. Decide first which moments you need and ask for them all at once; open all the sheets it names in one turn. Fix everything by `frame.md` in one go, then look at the fixed scenes once more.
3. `python scripts/storyboard.py --folder "<video folder>" --built` (for the test also `--until <end of the test, s>`): code 0 means no placeholders are left.
4. Only before checkpoint D: a test of 8–12 s, up to the border of a scene: `python scripts/render.py test --folder "<video folder>" --until <end of the test, s>` → `out/test_vN.mp4`. Do not start the full render.

## Code
- A frame depends only on its number: no `Math.random`, `Date`, timers or CSS animations.
- A word is `useWordFrame`, seconds are `f()`; do not write frame numbers by hand.
- Colours and fonts come from `brand.json` through `useVideo()`.
- No sound in components (`<Audio>`, video with sound): a later change of the sound alone will not hear it. A sound effect is `sfx` of the scene in the storyboard, ask the main agent.
- Subtitles over an object that is light, motley or of the accent colour (the spoken word has it too): `captions_plate` of the scene, ask the main agent; do not draw a shadow in the scene.
- Do not run `npm`: `render.py` prints the errors itself, the full output is in `work/render.log` of the video folder.

## Edits
Change only the scenes named, leave the others alone. Look at them (step 2). There is `out/final_vN.mp4` already, and the timings, voice and subtitles are the same: paste the scenes in yourself, `python scripts/render.py patch --folder "<video folder>" --scene s07,s08` → the next `final_vN`, checked. It refused: timings, words or the brand kit have changed; say so, the main agent makes the full render. No final video yet: render nothing, the scenes will be in it.

## Return
In Russian: the path to the video if you made one in this task (the test before checkpoint D, `final_vN` with the pasted scenes); one line per scene with what is in the frame; the paths of the last sheets; where you departed from the storyboard and why; what did not work and what it needs. Do not send code.
