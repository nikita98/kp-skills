# Files of a project and of a video

Where every file lies. The format of what you write yourself is in the instruction of its stage. Files written by the scripts are read by the scripts too: do not edit them by hand. Time is in seconds from the start of `voice.wav`, three decimals.

## Folders
```
<project>/                    one expert or brand
  user/                       everything about the user
    user.md                   who they are, what they do, what they want and do not want in videos, accounts, publishing channels
    preferences.md            rules and the log of their edits
    brand.json  fonts/        colours, fonts, logo, brand kit; their own font files
    pronunciation.json        how to pronounce their brands and names
  remotion/                   Remotion project: videos.json is the registry, public/<video_id>/ the data of videos; all of it is run by render.py,
                              node_modules a link to the shared Remotion
  topics/<topic>/
    topic.md  ideas.json  hooks.json   hooks.json: hooks the user liked
    research/
      index.md  styles.json
      <YYYY-MM-DD>/           snapshot, never overwritten: search_*.json, similar_*.json, accounts*.json, candidates.json (numbers of
                              the authors), table.md, competitors.md, own.md (own accounts), research.md
    refs/<platform>_<id>/     sample video: video.mp4, subtitles, frames/, rhythm.json, rhythm.md, analysis.md, meta.json;
                              one for all snapshots
    videos/<YYYY-MM-DD>_<slug>/
      progress.json  .kp-lock.json  report.md
      script/                 script_vN.md, script_vN.json
      raw/                    copies of the user's recordings, transcripts (*.transcript.json|srt|txt), *.speech.json, *.cuts.json
      self/                   own recording: take_vN.mp4, take.json (or voice.json: voice only)
      audio/                  voice.wav, words.json, captions.json, words_check.json, probe*.*, tts_*.*; old/<time>/ earlier voices;
                              own recording after clean_voice.py: voice.wav processed, voice_raw.wav as recorded,
                              voice_before.wav unprocessed at the same loudness, voice_clean.json settings
      avatar/                 segments.json (parts with the person: id = id of the scene), <scene>.wav, <scene>.webm|mp4; old/ earlier clips
      storyboard/             storyboard.json
      assets/                 materials, assets.json; sources/ originals of videos, not rendered
      mask/                   the person without background and the face, for words and pictures behind them (mask.py)
      out/                    test_vN, draft_vN, render_vN, final_vN.mp4, cover_vN.png
      qa/                     report.*, contact_sheet.png, safe_zone.png, shares.json, final_check.json; draft/ the same for the draft
      publish/                post.json, log.json
      work/                   look/ sheets of scenes drawn from the code (render.py), sheets/ sheets of seconds of a video (sheet.py), render.log, drafts of subagents
~/.kp-video/                  shared by the computer (KP_HOME): keys.env, venv/, remotion/<versions>/, scenarios/<slug>.md,
                              projects.json (projects for the studio), app-address.json, app-server.json, app.html (the studio)
```
`video_id` = `<topic>_<video folder>`; the id of the Remotion composition is the same with `-` instead of `_`, the cover is `<id>-cover`.
