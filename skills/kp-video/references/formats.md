# Файлы проекта и ролика

Справка: где что лежит и что пишут скрипты. Формат того, что пишешь ты, — в файле своего этапа: `user/user.md` и `topic.md` — `stages/start.md`; `research/*` — `stages/research.md`; `meta.json` образца — `tasks/ref-video.md`; `user/brand.json` — `stages/style.md`; `ideas.json`, `hooks.json` — `stages/ideas.md`; сценарий — `stages/script.md`; `storyboard.json` и `assets.json` — `stages/storyboard.md`; `report.md` — `stages/check.md`; `post.json` — `stages/publish.md`; `user/preferences.md` — `rules.md`; свой сценарий — `modes/custom.md`.

Время — секунды с тремя знаками от начала `voice.wav`.

## Папки
```
<проект>/                     один эксперт или бренд
  user/                       всё о пользователе
    user.md                   кто он, чем занимается, что хочет и не хочет видеть в роликах, аккаунты, каналы публикации
    preferences.md            правила и журнал его правок
    brand.json  fonts/        цвета, шрифты, логотип, бренд-кит; свои файлы шрифтов
    pronunciation.json        как произносить его бренды и имена
  remotion/                   проект Remotion: videos.json — реестр, public/<video_id>/ — данные роликов (npm run sync),
                              node_modules — ссылка на общий Remotion
  topics/<тема>/
    topic.md  ideas.json  hooks.json   хуки, которые понравились пользователю
    research/
      index.md  styles.json
      <ГГГГ-ММ-ДД>/           снимок: search_*.json, similar_*.json, accounts*.json, table.md, competitors.md, own.md (свои аккаунты), research.md;
                              не перезаписывается
    refs/<площадка>_<id>/     ролик-образец: video.mp4, субтитры, frames/, rhythm.json, rhythm.md, analysis.md, meta.json;
                              один на все снимки
    videos/<ГГГГ-ММ-ДД>_<slug>/
      progress.json  .kp-lock.json  report.md
      script/                 script_vN.md, script_vN.json
      raw/                    копии записей пользователя и расшифровки
      self/                   своя запись: take_vN.mp4, take.json (или voice.json — только голос)
      audio/                  voice.wav, words.json, captions.json, probe*.*, tts_*.*, old/<время>/ — прежние озвучки;
                              своя запись после clean_voice.py: voice.wav — обработанный голос, voice_raw.wav — как записано,
                              voice_before.wav — без обработки на той же громкости, voice_clean.json — настройки
      avatar/                 segments.json, <сцена>.wav, <сцена>.webm|mp4; old/ — прежние клипы
      storyboard/             storyboard.md, storyboard.json
      assets/                 материалы, assets.json; sources/ — оригиналы роликов, в рендер не идут
      mask/                   человек без фона и лицо для слов и картинок за ним (mask.py)
      out/                    test_vN, draft_vN, render_vN, final_vN.mp4, cover_vN.png
      qa/                     report.*, contact_sheet.png, safe_zone.png, shares.json, final_check.json; draft/ — то же по черновику
      publish/                post.json, log.json, upload.mp4
      work/<задача>/          черновики субагентов; sheets/ — листы кадров (sheet.py)
~/.kp-video/                  общее на компьютер (KP_HOME): keys.env, venv/, remotion/<версии>/, scenarios/<slug>.md,
                              projects.json — проекты для студии, app-address.json (постоянный адрес), app-server.json и app.html — сама студия
```
`video_id` = `<тема>_<папка ролика>`; id композиции Remotion — он же с `-` вместо `_`, обложка — `<id>-cover`.

## progress.json — `progress.py`
```json
{"video_id": "neuro-content_2026-12-01_skolko-stoit-rolik", "title": "Сколько стоит ролик с аватаром", "stage": "voice", "mode": "avatar", "start": "full",
 "checkpoints": {"A1": {"status": "approved", "at": "2026-12-01", "what": "brand.json v1"},
                 "A2": {"status": "approved", "at": "2026-12-01", "what": "идея #8"},
                 "B": {"status": "approved", "at": "2026-12-01", "files": {"script/script_v2.json": "<sha256>"}},
                 "C": {"status": "pending"}, "D": {"status": "pending"}, "E": {"status": "pending"}},
 "log": [{"at": "2026-12-01T14:05", "stage": "script", "note": "v2: правки 1–3"}]}
```
Этапы: research → visual → ideas → script → voice → storyboard → avatar → test → final → done. Нет сцен с человеком — `avatar` пропускается сам. Статус точки: `pending`, `approved`, `skipped`. `files` — контрольные суммы утверждённого, их сверяют скрипты. `title` — под каким именем ролик виден в студии, пока не выбран хук. `scenario` — свой сценарий при `mode: custom`.

## audio/words.json
```json
{"source": "voice.wav", "tts": "heygen connector create_speech", "duration": 47.2,
 "speed": 1.0, "expressiveness_boost": 1.0,
 "words": [{"i": 0, "text": "Этот", "start": 0.12, "end": 0.38}]}
```
`text` — слово исходного текста с пунктуацией. `captions.json` — те же слова в формате `Caption` из `@remotion/captions`. Озвучка без HeyGen (`transcribe.py voice`): `"tts": "recognized:faster-whisper <модель>"`, `voice_id`, `speed`, `expressiveness_boost` — `null`; слова сценария, которых распознавание не услышало, — с `"interpolated": true`. Рядом `audio/words_check.json`: `matched_share` (доля слов сценария, найденных в речи), `not_heard`, `heard_differently` («слово сценария → как услышано (время)»), `not_in_script`, `interpolated`.

Расшифровка ролика (`transcribe.py files`): рядом с роликом `<имя>.transcript.json` (`source`, `language`, `duration`, `model`, `segments[]` с `start`, `end`, `text`, `words[]` — `text`, `start`, `end`, `p`), `<имя>.transcript.srt`, `<имя>.transcript.txt`.

Нарезка записи (`tidy.py`): `read` пишет `<имя>.speech.json` — слова, паузы и звуки с номерами; `<имя>.cuts.json` пишешь ты (`modes/self.md`); `cut` пишет `<имя>_tidy.<расширение>`.

## avatar/segments.json
```json
[{"id": "s01", "start": 0.0, "end": 3.67, "duration": 3.67, "audio": "avatar/s01.wav", "text": "…",
  "clip": "avatar/s01.webm", "clip_duration": 3.68, "service": "heygen", "job": "<video_id>",
  "look": null, "motion_prompt": null, "engine": null}]
```
Своя запись (`selfrec.py segments`): `{"id": "s01", "start": 0.0, "end": 3.2, "duration": 3.2, "clip": "self/take_v1.mp4", "trim": 0.0, "text": "…", "service": "self"}` — один файл записи на все отрезки, `trim` — откуда в записи начинается отрезок (равен `start`: звук ролика — звук этой записи). 
`id` отрезка = `id` сцены, пути — от папки ролика.

`look`, `motion_prompt`, `engine` перекрывают общие `--look`, `--motion-prompt`, `--engine` команды `heygen.py upload-list`; `null` — взять общий. `asset_id` — загруженное аудио отрезка (`heygen.py upload`), `job` — `video_id` из `create_video_from_avatar`.

## mask/<id сцены>.json, mask/<id сцены>.webm
Пишет `scripts/mask.py` для сцен с `effects`: `face` — по кадрам центр лица и ширина, `top` — верх головы (доли кадра); `cutout` — видео человека без фона или `null`; `clip`, `clip_mtime`, `first`, `frames`, `fps` — по ним `sync` проверяет, что маска не устарела. Руками не править.

## audio/probe.json
```json
{"variants": [{"n": 1, "speed": 1.0, "expressiveness_boost": 1.0, "audio": "probe_1.wav", "duration": 7.9},
              {"n": 2, "speed": 1.1, "expressiveness_boost": 0.6, "audio": "probe_2.wav", "duration": 7.2}],
 "chosen": null}
```
Пишет `heygen.py probe-save`, выбор (`chosen`) — `heygen.py voice`. Параметр, который не передавался (например, `expressiveness_boost` у professional-голоса), — `null`.

## refs/<площадка>_<id>/rhythm.json
```json
{"video": "video.mp4", "duration": 10.5, "threshold": 0.2, "min_gap": 0.2,
 "subs": "video.ru.vtt", "has_audio": true,
 "summary": {"plans": 6, "mean_s": 1.75, "median_s": 1.75, "min_s": 0.8, "max_s": 2.5,
             "plans_in_first_3s": 2, "cuts_in_first_3s": 1},
 "plans": [{"n": 1, "start": 0.0, "end": 2.0, "duration": 2.0, "frame": "frames/001.jpg",
            "type": "?", "text": "…",
            "sound": {"label": "тишина|тихо|звук|нет звука", "rms_db": -21.1, "active_ratio": 1.0, "speech": true}}]}
```
`type` скрипт ставит «?», агент вписывает `avatar|motion|broll|text` по кадрам. `speech` — `true` только при тексте субтитров, иначе `null`.

## publish/log.json
Пишет `publish.py`: список записей, по одной на публикацию.
```json
[{"platform": "youtube", "file": "out/final_v2.mp4", "sha256": "…", "at": "2026-12-06T14:05:11+03:00",
  "via": "buffer", "channel_id": "yt1", "status": "published", "id": "post123", "url": "https://youtube.com/shorts/VID123"}]
```
`via` — `buffer` | `smmbox`; `channel_id` — аккаунт. `status`: `processing` (сервис принял пост) | `published` (вышел, после `check`) | `sent` (личный Instagram в Buffer: напоминание отправлено, ждёт пользователя) | `failed` (с `error`) | `unknown` (связь оборвалась, вышел ли пост — неизвестно). Файл с тем же `sha256` на ту же площадку, в том числе со статусом `unknown`, повторно не публикуется без `--again`.
