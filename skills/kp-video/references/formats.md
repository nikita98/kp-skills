# Файлы проекта и ролика

Имена папок и файлов — латиницей без пробелов (их читают ffmpeg, Remotion и скрипты). Тексты — UTF-8. Время — секунды с тремя знаками от начала `voice.wav`. Версии не перезаписываются: `_v1`, `_v2`.

## Папка проекта
Одна папка на эксперта; у каждой темы роликов — своя папка в `topics/`, чтобы исследования, идеи и ролики разных тем (например, готовка и программирование) не смешивались.
```
<project>/
  brief.md               эксперт, общее для всех тем: кто он и в чём эксперт, id голоса и аватара HeyGen,
                         обращение «ты/вы», аккаунты на площадках, ограничения; строки «Правила удержания»,
                         «Аватар на экране», «Скиллы Remotion», «Поиск: платный | бесплатный»
  preferences.md         память о правках пользователя
  brand.json             визуальная система (на все темы; переопределение на ролик — kit в remotion/videos.json)
  setup/                 страница настроек (setup_page.py prepare): index.html, options.json; settings.json — последний выбор
  pronunciation.json     словарь произношения брендов: {"HeyGen": "Хэйджен"}
  remotion/              один проект Remotion на все темы и ролики (копия assets/remotion-template):
                         videos.json — реестр роликов, public/<video_id>/ — данные ролика (кладёт npm run sync)
                         node_modules — ССЫЛКА на общий Remotion ~/.kp-video/remotion/<версии>/ (shared.py remotion)
                         venv, node_modules-папок и моделей в проекте нет: они общие на компьютер (rules.md)
  topics/<topic>/        тема роликов; <topic> — латиницей, например cooking, python-basics
    topic.md             ниша, аудитория, цель роликов, CTA и продукт, площадки, поисковые запросы,
                         «Авторы, стиль и монтаж», «Авторы, сюжеты» (research.md),
                         «Ритм монтажа», «Вставки из роликов: да | нет»; дата создания
    research/
      index.md           точка входа в исследование темы (формат ниже)
      <YYYY-MM-DD>/      снимок исследования на дату; не перезаписывается, новое исследование — новая папка
        search_<platform>_<n>.json   выдача search-accounts и search-videos (`--out`)
        similar_<platform>.json      снежный ком (similar `--out`)
        competitors.md   список конкурентов, который выбрал пользователь, с ролью: стиль | сюжеты | конкурент
        accounts.json    ролики аккаунтов с просмотрами и выбросами (account-videos `--out`)
        table.md         таблица выбросов (table `--out`)
        research.md      разбор лучших роликов
    refs/<platform>_<id>/   скачанный ролик-образец: video.mp4, субтитры, frames/, rhythm.json, rhythm.md, meta.json, analysis.md (разбор ролика);
                         одна копия на ролик для всех снимков, не удалять
    ideas.json           банк идей темы с отзывами пользователя
    videos/<YYYY-MM-DD>_<slug>/   ролик
```
Общее на компьютер, вне папки проекта: `~/.kp-video/` (`KP_HOME`) — `venv/`, `remotion/<версии>/`, `keys.env` — ключи сервисов строками `ИМЯ=<ключ>` (пользователь вставляет ключи в Блокноте — `keys.py --open`; читают все скрипты; `.env` проекта и переменные окружения главнее). Ключей в папке проекта нет, кроме `.env`, если у проекта свой ключ.
- **Ничего не удалять.** Файлы в папке проекта — снимки исследования, скачанные ролики, кадры, версии сценариев, аудио, рендеры, папки старой структуры — не удаляй и не предлагай удалить сам. Удалять — только по прямой просьбе пользователя. Вместо этого говори, что и где уже лежит (`research/index.md`, «Скачанные ролики»).
- Работу с темой начинай с `topics/<topic>/topic.md` и `research/index.md`. Новая тема — новая папка в `topics/`; данные другой темы в неё не переноси и для неё не используй, кроме `brief.md`, `brand.json`, `preferences.md`, `pronunciation.json`.
- `topic.md` — строки «Поле: значение», как в `brief.md`. Поле с тем же названием в `topic.md` перекрывает `brief.md` (например, «Обращение» или «CTA» для одной темы).
- `video_id` = `<topic>_<YYYY-MM-DD>_<slug>`: так ролики разных тем с одной датой и slug не совпадут в общем проекте Remotion. `npm run sync` выводит его из пути сам.
- **Старая структура** (до 03.12.2026): `research.md`, `refs/`, `ideas.json` или `videos/` лежат в корне проекта, папки `topics/` нет. Скажи пользователю и предложи перенос в одну тему; после «да»: создать `topics/<topic>/` и `topic.md` (поля темы скопировать из `brief.md`), переместить `ideas.json`, `videos/`, `refs/<slug>/` (в `refs/`, папки можно не переименовывать) и `research.md` → `research/<дата изменения файла>/research.md`, заполнить `research/index.md` по тому, что есть; затем `npm run sync` для каждого ролика заново (у ролика сменится `video_id`, старые записи из `remotion/videos.json` убрать). Перемещать, не удалять.

## research/index.md
```
# Исследование: <topic>
Последний снимок: 2026-12-03 (research/2026-12-03/)
Обновлять, если снимок старше: 30 дней

## Запуски
| Дата | Площадки | Запросы | Кредиты | Найдено | Папка |
|---|---|---|---|---|---|
| 2026-12-03 | instagram, tiktok, youtube | «контент-завод», «нейросети для рилс» | 14 | 23 аккаунта, 9 выбросов | research/2026-12-03/ |

## Конкуренты (выбраны пользователем)
| Аккаунт | Площадка | Подписчики (дата) | Роль: стиль, сюжеты, конкурент | Почему в списке | Утверждён |
|---|---|---|---|---|---|

## Скачанные ролики
| Папка | Ссылка | Автор | Дата ролика | Просмотры (на дату) | Хук | Отметки пользователя |
|---|---|---|---|---|---|---|
| refs/tiktok_7664377190338891028/ | https://www.tiktok.com/@…/video/… | @… | 2026-11-20 | 120 000 (2026-12-03) | «…» | 0:12 — переход маской |
```
Агент дописывает запуск, конкурентов и ролики сразу после каждого шага исследования — по этому файлу через месяц или из другого агента видно, что собрано, когда и сколько стоило. «Обновлять, если снимок старше» — по умолчанию 30 дней, пользователь может сменить.

## refs/<platform>_<id>/meta.json
```json
{"url": "https://www.tiktok.com/@author/video/7664377190338891028", "platform": "tiktok", "id": "7664377190338891028",
 "account": "author", "date": "2026-11-20", "views": 120000, "views_at": "2026-12-03",
 "duration": 69.8, "video": "video.mp4", "quality": "576x1024 h264", "subs": null,
 "downloaded": "2026-12-03", "snapshot": "research/2026-12-03/",
 "liked": [{"at": 12.4, "what": "переход маской по линии", "use": "приём"}]}
```
`liked` — что пользователь отметил при просмотре (`research.md`): таймкод, что именно, как берём — приём, структура, монтажный ход. Чужие кадры в свой ролик не вставляем.

## research/styles.json
```json
{"styles": [
  {"name": "Тёмные плашки (как @author)", "source": "https://www.tiktok.com/@author/video/…", "frames": "refs/tiktok_…/frames/004.jpg",
   "palette": {"bg": "#121218", "primary": "#22282F", "secondary": "#2C343C", "light": "#FCFCFC", "accent": "#C0FC74"},
   "fonts": {"display": "Montserrat", "hand": "Caveat", "body": "Inter", "mono": "JetBrains Mono"},
   "captions": "белый жирный текст на тёмной скруглённой плашке, акцентное слово жёлтым"}]}
```
Стили конкурентов темы для страницы настроек (`setup_page.py prepare --topic`). `palette` — пять ролей HEX `#RRGGBB` с кадров: `bg` — фон, `primary` и `secondary` — плашки и подложки, `light` — основной текст, `accent` — акцент; у светлого стиля `light` — тёмный текст. `fonts` — Google Fonts с кириллицей (`montage.md`, «Шрифты»): похожий бесплатный, если шрифт конкурента не определить, он платный или без кириллицы. `captions` — словами, для раскадровки. Логотипы, водяные знаки, персонажей не берём.

## Папка ролика
```
topics/<topic>/videos/<date>_<slug>/
  progress.json          этап, контрольные точки A–E, утверждённые версии, журнал (scripts/progress.py)
  work/<задача>/         черновики субагентов (rules.md, «Субагенты»); главный агент переносит нужное в папки ролика
  .kp-lock.json          какой чат ведёт ролик (scripts/guard.py): token, note, since, updated
  report.md              отчёт по итогам ролика
  script/                script_vN.md, script_vN.json
  audio/                 voice.wav, tts_request.json, tts_response.json, words.json, captions.json,
                         probe.json, probe_N.wav; old/<время>/ — прежние озвучки (heygen.py voice переносит, не удаляет)
  avatar/                segments.json, v1.wav, v1.mp4|webm …
  raw/                   копии файлов пользователя (своя запись) и их расшифровки (transcribe.py files)
  mask/                  человек без фона и координаты лица для эффектов (scripts/mask.py)
  self/                  своя запись (selfrec.py prepare; до неё tidy.py пишет <файл>_tidy.<расш> и <файл>_tidy.cuts.json рядом с исходником): take_v1.mp4 (1080×1920, 30 к/с), take.json — исходные файлы, длительность;
                         только голос (selfrec.py voice): voice.json — исходные файлы, длительность (звук — audio/voice.wav)
  storyboard/            storyboard.md, storyboard.json
  assets/                материалы, assets.json, stock_candidates.json; sources/ — скачанные оригиналы роликов (footage.py)
  out/                   test_vN.mp4, final_vN.mp4
  qa/                    report.json, report.md, contact_sheet.png, safe_zone.png, lipsync.json (scripts/lipsync.py), shares.json (scripts/shares.py),
                         final_check.json (scripts/check_final.py)
  publish/               post.json (что и куда публиковать), log.json (журнал публикаций), upload.mp4 (тот же ролик с moov
                         в начале) — scripts/publish.py
```

## progress.json
```json
{
  "video_id": "neuro-content_2026-12-01_skolko-stoit-rolik",
  "stage": "voice",
  "mode": "avatar",
  "start": "full",
  "checkpoints": {
    "A": {"status": "approved", "at": "2026-12-01", "what": "идея #8, brand.json v1"},
    "B": {"status": "approved", "at": "2026-12-01", "file": "script/script_v2.json",
          "files": {"script/script_v2.json": "<sha256>"}},
    "C": {"status": "pending"},
    "D": {"status": "pending"},
    "E": {"status": "pending"}
  },
  "log": [{"at": "2026-12-01T14:05", "stage": "script", "note": "v2: правки 1–3"}]
}
```
Пишет и читает `scripts/progress.py` (`init`, `next`, `stage`, `point`); руками не правится. `files` — контрольные суммы утверждённых файлов, пишет `progress.py point … approved --file` (или `guard.py approve`); их проверяют `guard.py verify` и сами скрипты перед кредитами, sync, проверкой и публикацией. Точки со статусом `pending` и `skipped` не проверяются; `guard.py reset --point` возвращает точку в `pending` и снимает суммы.
`log` — запись при каждом переходе этапа и правке, время до минут: по нему отчёт считает, сколько занял этап.
`stage`: research → visual → ideas → script → voice → avatar → storyboard → test → final → done.
`mode` — режим (`SKILL.md`, «Режимы»): `avatar` | `self` | `custom` (тогда `"scenario": "<slug>"` — файл `~/.kp-video/scenarios/<slug>.md`). `start` — как задана задача (`start.md`): `full` — с исследования; `topic` — тема задана, без банка идей; `fast` — по готовому сценарию, начинается со `script`. Пропущенная точка — `"status": "skipped"`. Точка `F` (публикация) — по желанию.

## brand.json
```json
{
  "palette": {"bg": "#171315", "primary": "#450D20", "secondary": "#79253F", "light": "#F3E8DC", "accent": "#FF496C"},
  "accent_approved": false,
  "fonts": {"display": "Oswald", "hand": "Caveat", "body": "Montserrat", "mono": "JetBrains Mono"},
  "fonts_checked": {"cyrillic": true},
  "font_files": {"display": "fonts/MyFont-Bold.ttf"},
  "logo": null,
  "avatar_look": "<look id>",
  "voice_id": "<voice id>",
  "font_weights": {"display": ["400","500","700"], "hand": ["400","700"], "body": ["400","600","800"], "mono": ["400","700"]},
  "kit": {
    "captions":   {"enabled": true, "font": "display", "weight": 700, "size": 84, "uppercase": true, "color": "light", "highlight": "accent", "stroke": "bg", "stroke_px": 10, "bottom_px": 40, "bottom_layout": "seam", "combine_ms": 800, "hold_ms": 600},
    "intro":      {"enabled": false, "duration": 1.0, "title": "", "subtitle": "", "logo": true, "bg": "bg", "color": "light", "sfx": null},
    "outro":      {"enabled": false, "duration": 2.0, "title": "", "subtitle": "", "logo": true, "bg": "bg", "color": "light", "sfx": null},
    "author_tag": {"enabled": false, "name": "", "role": "", "from": 0.5, "duration": 3.5, "position": "top", "bg": "primary", "color": "light", "accent": "accent"},
    "transition": {"enabled": true, "duration": 0.5, "colors": ["accent","primary","bg"], "sfx": null, "gain_db": -10},
    "avatar":     {"layout": "full", "zoom": 1.0, "focus_x": 0.5, "focus_y": 0.35, "circle_px": 560, "border": "light"}
  }
}
```
`font_files` — необязательно: свой файл шрифта для роли, путь от `brand.json`; имя семейства — в `fonts` (`montage.md`, «Шрифты»).
`kit` — бренд-кит серии; все поля необязательные, выше — значения по умолчанию. Цвета — роль из `palette` или HEX; пути `logo` и `sfx` — от папки `brand.json`. Переопределение для одного ролика — `kit` в записи ролика в `remotion/videos.json`.

## topics/<topic>/ideas.json
```json
[{"id": 8, "title": "…", "hook": "…", "plot": "…", "inspiration": "https://… | гипотеза",
  "goal": "…", "visual": "…", "duration_s": 45, "status": "proposed|chosen|done|rejected", "feedback": "почему"}]
```

## Сценарий
`script_vN.md` — для чтения: варианты хука, текст, факты. `script_vN.json` — для скриптов:
```json
{
  "hooks": [{"id": "h1", "text": "Этот ролик сделала нейросеть.", "chosen": true}],
  "blocks": [{"id": "b1", "text": "Аватар в HeyGen — от {29|двадцати девяти} долларов в месяц."}],
  "facts": [{"claim": "HeyGen Creator — $29/мес", "source": "https://www.heygen.com/pricing", "checked": "2026-11-30"}],
  "duration_estimate_s": 47
}
```
Хук хранится только в `hooks[]`: озвучка ставит выбранный хук перед блоками, поэтому первый блок начинается с фразы после хука. Повтор хука в начале первого блока `heygen.py text` не пропустит. До точки B хук не выбран (`chosen` у всех `false`): `heygen.py text` показывает объём для каждого варианта.

Разметка произношения: `{как видно в субтитрах|как произносит голос}`. Слова из `pronunciation.json` скрипт размечает сам. Голос получает правую часть, субтитры и `words.json` — левую.

Когда размечать: числа (падеж: «от {29|двадцати девяти}»), бренды и латиница, сокращения («{ИИ|И-И}»), омографы, если голос ошибся. Ударение — заглавной буквой или пробой на слух: как HeyGen читает знак ударения U+0301, не проверено.

## audio/words.json
```json
{"source": "voice.wav", "tts": "heygen connector create_speech", "duration": 47.2,
 "speed": 1.0, "expressiveness_boost": 1.0,
 "words": [{"i": 0, "text": "Этот", "start": 0.12, "end": 0.38}]}
```
`text` — слово исходного текста с пунктуацией. `captions.json` — те же слова в формате `Caption` из `@remotion/captions`. Озвучка без HeyGen (`transcribe.py voice`): `"tts": "recognized:faster-whisper <модель>"`, `voice_id`, `speed`, `expressiveness_boost` — `null`; слова сценария, которых распознавание не услышало, — с `"interpolated": true`. Рядом `audio/words_check.json`: `matched_share` (доля слов сценария, найденных в речи), `not_heard`, `heard_differently` («слово сценария → как услышано (время)»), `not_in_script`, `interpolated`.

Расшифровка ролика (`transcribe.py files`): рядом с роликом `<имя>.transcript.json` (`source`, `language`, `duration`, `model`, `segments[]` с `start`, `end`, `text`, `words[]` — `text`, `start`, `end`, `p`), `<имя>.srt`, `<имя>.txt`.

## avatar/segments.json
```json
[{"id": "v1", "start": 0.0, "end": 3.67, "duration": 3.67, "audio": "avatar/v1.wav", "text": "…",
  "clip": "avatar/v1.webm", "clip_duration": 3.68, "service": "heygen", "job": "<video_id>",
  "look": null, "motion_prompt": null, "engine": null}]
```
Своя запись (`selfrec.py segments`): `{"id": "s01", "start": 0.0, "end": 3.2, "duration": 3.2, "clip": "self/take_v1.mp4", "trim": 0.0, "text": "…", "service": "self"}` — один файл записи на все отрезки, `trim` — откуда в записи начинается отрезок (равен `start`: звук ролика — звук этой записи). `id` отрезка = `id` сцены.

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

## storyboard/storyboard.json
```json
{"fps": 30, "size": [1080, 1920], "audio": "audio/voice.wav", "voice": null,
 "music": {"asset": "a12", "under_speech_db": -22, "pause_db": -9, "fade_ms": 400, "loop": true},
 "cover": {"text": "Хук с *акцентом*", "avatar": "v1", "at": 1.2, "image": null, "zoom": 1.2},
 "scenes": [{"id": "s01", "start": 0.0, "end": 3.67, "phrase": "…", "shot": "avatar|overlay|motion|broll|image|product|clip",
   "avatar": "v1", "layout": "…", "assets": ["a03"], "motion": "mask reveal, stagger 40ms",
   "transition_in": "cut|wipe|zoom", "on_screen": [{"text": "29 $", "at_word": 18}],
   "sfx": [{"asset": "a10", "at": 3.6, "gain_db": -10}], "notes": "",
   "avatar_layout": "full|bottom|circle|card|background|hidden", "captions": true,
   "media": {"asset": "a07", "fit": "cover|contain", "trim": 0, "zoom": 1.08, "focus_x": 0.5, "focus_y": 0.5,
             "volume_db": null},
   "effects": [{"name": "text-behind", "at_word": 8, "to_word": 12, "text": "ХОББИ"}]}]}
```
`"voice": "none"` — ролик без голоса (музыка и плашки): нет `voice.wav` и `words.json`, длительность — до конца последней сцены, `on_screen[].at` — в секундах. `effects` — эффекты сцены (`effects.md`; имена — `scripts/effects.py --list`). `media` — настоящее фото или видео сцены из `assets/` (шаблон, `Footage`; `montage.md`, «Реальные фото и видео»). `clip` — вставка из чужого ролика (`footage.py clip`).
Уровни в дБ — относительно голоса. `transition_in: "brand"` — фирменный переход из `kit`. `captions: false` скрывает субтитры в сцене. `shot` — что главное в кадре сцены, по нему считаются доли экранного времени (`scripts/shares.py`, `storyboard.md`): `image` — статичные картинки (фото, скриншоты, иллюстрации), `product` — кадры товара, `broll` — видео-перебивки, `overlay` — графика поверх человека на фоне (`avatar_layout: "background"`: во весь кадр, затемнён по `kit.avatar.background_dim`, графика сцены — в `Front`). `cover` — обложка (`npm run cover`): текст хука, `*слово*` — акцентом, кадр аватара на секунде `at`.

## assets/assets.json
```json
[{"id": "a03", "file": "assets/heygen_logo.svg", "kind": "logo|photo|video|music|sfx|font",
  "source": "https://…", "license": "…", "attribution": "…", "real": true}]
```
`kind` у материала из интернета (`footage.py`): `photo` — `assets/img/…`, `url` — прямая ссылка на файл, `width` и `height`; `clip` — `assets/clips/…`, `title` ролика, `from` и `to` — секунды фрагмента в оригинале, `source_file` — скачанный оригинал. Кандидаты поиска фото — `assets/footage_candidates.json`, найденные ролики — `assets/footage_videos.json`. `assets/sources/` — оригиналы роликов целиком (`index.json` — ссылка → файл), листы кадров `<id>_sheet*.jpg` и `.json` (время ячеек `cell_times`, смены планов `cuts`: `[t]` — склейка, `[t1, t2]` — наплыв); в рендер не копируются, после выдачи ролика их можно удалить с согласия пользователя. `source` — откуда взят материал. `license` и `attribution` заполняет `stock.py`; у остальных материалов можно не писать, лицензию агент не проверяет (`rules.md`). Сток пишет сюда `stock.py download`; кандидаты поиска — `assets/stock_candidates.json`. `real: false` — сгенерированное изображение, не выдавать за реальное.

## refs/<platform>_<id>/rhythm.json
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

## preferences.md
```
# Предпочтения: <проект>

## Правила
- Субтитры не крупнее 64 px — 2026-12-03, повторилось в 2 роликах.

## Журнал
### 2026-12-01 · neuro-content_2026-12-01_skolko-stoit-rolik
- Поправил: хук длиннее 6 слов → сократить.
- Понравилось: переход «маска по линии» в 0:12.
- Вывод: хуки до 6 слов.
```
Один файл на эксперта, для всех тем. Агент читает файл перед роликом; дописывает журнал после правок на точке и в конце ролика; повторившуюся правку переносит в «Правила».

## publish/post.json
Пишет агент перед публикацией (`publish.md`). Площадки — те ключи, что есть в файле; лишние не добавляй.
```json
{
 "file": "out/final_v2.mp4",
 "service": "smmbox",
 "youtube": {"channel": "201", "title": "Серьги за 3 шага #shorts", "description": "…", "tags": ["серьги", "украшения"],
             "privacy": "public", "category": "22", "made_for_kids": false},
 "instagram": {"channel": "101", "caption": "…", "share_to_feed": true, "thumb_offset_ms": 1500},
 "tiktok": {"channel": "301", "caption": "…", "privacy": "PUBLIC_TO_EVERYONE"}
}
```
- `file` — путь от папки ролика. MP4 загружается в сервис один раз, посты на площадки создаются отдельно и выходят сразу.
- `service`: `buffer` | `smmbox`; без поля — SmmBox, если подключён его ключ, иначе Buffer.
- `channel` — id аккаунта из `publish.py status`; обязателен, если у сервиса несколько аккаунтов одной площадки. Постоянные каналы проекта — строка `Каналы публикации` в `brief.md`.
- Длина текста: Instagram и TikTok — до 2200 знаков, название YouTube — до 100.
- `youtube.privacy`: `public` | `unlisted` | `private`; `category` — ID категории YouTube (по умолчанию `22`).
- `tiktok.privacy` (SmmBox): `PUBLIC_TO_EVERYONE` (по умолчанию) | `MUTUAL_FOLLOW_FRIENDS` | `FOLLOWER_OF_CREATOR` | `SELF_ONLY`. В Buffer TikTok выходит публично.
- `thumb_offset_ms` — кадр обложки в миллисекундах (Buffer).
- Личный Instagram в Buffer получает напоминание вместо автоматического выхода.

## publish/log.json
Пишет `publish.py`: список записей, по одной на публикацию.
```json
[{"platform": "youtube", "file": "out/final_v2.mp4", "sha256": "…", "at": "2026-12-06T14:05:11+03:00",
  "via": "buffer", "channel_id": "yt1", "status": "published", "id": "post123", "url": "https://youtube.com/shorts/VID123"}]
```
`via` — `buffer` | `smmbox`; `channel_id` — аккаунт. `status`: `processing` (сервис принял пост) | `published` (вышел, после `check`) | `sent` (личный Instagram в Buffer: напоминание отправлено, ждёт пользователя) | `failed` (с `error`). Файл с тем же `sha256` на ту же площадку повторно не публикуется без `--again`.

## ~/.kp-video/scenarios/<slug>.md
Свой сценарий пользователя (`mode-custom.md`). Строки «Поле: значение» читают агент и `shares.py`; текст под заголовками — для агента.
```
# Процесс с голосом за кадром
Когда: «покажи, как я делаю», «ролик-процесс», «как в прошлый раз с вышивкой»
Основа: своя запись | аватар HeyGen | без голоса (музыка)
Пропустить: исследование, банк идей
Длительность: 20–35 с
Доли: нет | в кадре 40%, товар 30%, картинки 15%
Создан: 2026-12-11 из topics/vyshivka/videos/2026-12-10_process
Правки: 2026-12-15 — хук короче, до 6 слов

## Структура
0–2 с — готовая вещь крупно, хук-вопрос плашкой; 2–25 с — процесс 4–6 планов по 3–4 с, голос за кадром; последние 3 с — вещь и где купить.
## Монтаж
Ритм: смена плана каждые 3 с; субтитры по словам снизу; музыка −22 дБ под голосом; переходы — резкие склейки.
## Спросить у пользователя
Видео процесса (5–8 планов), фото готовой вещи, цена и где купить.
## Образец
topics/vyshivka/videos/2026-12-10_process/out/final_v2.mp4, storyboard/storyboard.json
```
`Доли: нет` — без целей, `shares.py` только показывает доли; числа — цели вместо стандартных (`в кадре` — человек или аватар, `товар` — минимум, `картинки` — максимум).

## report.md
```
# Отчёт: <video_id>
Файл: out/final_v1.mp4 (47,2 с, 1080×1920, 30 fps); обложка: out/cover_v1.png
## Этапы
| Этап | Начало | Конец | Заняло | Версий |
## Проверено скриптом (qa/report.md)
## Проверено глазами
## Не проверено
## Замены и ограничения
```

## ~/.kp-video/effects/<имя>/
Эффект пользователя, общий для всех проектов компьютера: `effect.json` (название, когда брать, пометки, параметры), `Effect.tsx` (код), `preview.mp4`. Поля и порядок — `effects-add.md`; пишет `scripts/effects.py --save`. `"archived": true` — убран из списка. В проект (`remotion/src/effects/user/<имя>/`) его копирует `npm run sync`, если эффект стоит в раскадровке.
