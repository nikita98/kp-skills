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
                         venv, node_modules-папок и моделей в проекте нет: они общие на компьютер (additions.md, раздел 0)
  topics/<topic>/        тема роликов; <topic> — латиницей, например cooking, python-basics
    topic.md             ниша, аудитория, цель роликов, CTA и продукт, площадки, поисковые запросы,
                         «Ритм монтажа», «Вставки из роликов: да | нет»; дата создания
    research/
      index.md           точка входа в исследование темы (формат ниже)
      <YYYY-MM-DD>/      снимок исследования на дату; не перезаписывается, новое исследование — новая папка
        search_<platform>_<n>.json   выдача search-accounts и search-videos (`--out`)
        competitors.md   список конкурентов, который утвердил пользователь
        accounts.json    ролики аккаунтов с просмотрами и выбросами (account-videos `--out`)
        table.md         таблица выбросов (table `--out`)
        research.md      разбор лучших роликов
    refs/<platform>_<id>/   скачанный ролик-образец: video.mp4, субтитры, frames/, rhythm.json, rhythm.md, meta.json;
                         одна копия на ролик для всех снимков, не удалять
    product.md           только у рекламы товара (additions.md, раздел 1): карточка товара, формат ниже
    product/             фото и видео товара от пользователя
    ideas.json           банк идей темы с отзывами пользователя
    videos/<YYYY-MM-DD>_<slug>/   ролик
```
Общее на компьютер, вне папки проекта: `~/.kp-video/` (`KP_HOME`) — `venv/`, `remotion/<версии>/`, `keys.env` — ключи сервисов строками `ИМЯ=<ключ>` (пишет `connect.py`; читают все скрипты; `.env` проекта и переменные окружения главнее). Ключей в папке проекта нет, кроме `.env`, если у проекта свой ключ.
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

## Конкуренты (утверждены пользователем)
| Аккаунт | Площадка | Подписчики (дата) | Почему в списке | Утверждён |
|---|---|---|---|---|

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
 "duration": 69.8, "video": "video.mp4", "quality": "576x1024 h264", "subs": null, "login": false,
 "downloaded": "2026-12-03", "snapshot": "research/2026-12-03/",
 "liked": [{"at": 12.4, "what": "переход маской по линии", "use": "приём"}]}
```
`liked` — что пользователь отметил при просмотре (`additions.md`, раздел 2): таймкод, что именно, как берём — приём, структура, монтажный ход. Чужие кадры в свой ролик не вставляем.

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
  progress.json          этап, контрольные точки A–E, утверждённые версии, журнал
  .kp-lock.json          какой чат ведёт ролик (scripts/guard.py): token, note, since, updated
  report.md              отчёт по итогам ролика
  script/                script_vN.md, script_vN.json
  audio/                 voice.wav, tts_request.json, tts_response.json, words.json, captions.json,
                         probe.json, probe_N.wav; old/<время>/ — прежние озвучки (tts переносит, не удаляет)
  avatar/                segments.json, v1.wav, v1.mp4|webm …
  self/                  своя запись (selfrec.py prepare; до неё tidy.py пишет <файл>_tidy.<расш> и <файл>_tidy.cuts.json рядом с исходником): take_v1.mp4 (1080×1920, 30 к/с), take.json — исходные файлы, длительность;
                         только голос (selfrec.py voice): voice.json — исходные файлы, длительность (звук — audio/voice.wav)
  storyboard/            storyboard.md, storyboard.json
  assets/                материалы, assets.json, stock_candidates.json; sources/ — скачанные оригиналы роликов (footage.py)
  out/                   test_vN.mp4, final_vN.mp4
  qa/                    report.json, report.md, contact_sheet.png, safe_zone.png, lipsync.json (scripts/lipsync.py), shares.json (scripts/shares.py)
  publish/               post.json (что и куда публиковать), log.json (журнал публикаций), upload.mp4 (тот же ролик с moov
                         в начале), telegram.mp4 (сжатая копия, если ролик больше 50 МБ) — scripts/publish.py
```

## progress.json
```json
{
  "video_id": "neuro-content_2026-12-01_skolko-stoit-rolik",
  "stage": "voice",
  "mode": "full",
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
`files` — контрольные суммы утверждённых файлов, пишет `guard.py approve`, проверяет `guard.py verify`.
`log` — запись при каждом переходе этапа и правке, время до минут: по нему отчёт считает, сколько занял этап.
`stage`: research → visual → ideas → script → voice → avatar → storyboard → test → final → done.
`mode`: `full` — с исследования; `topic` — тема задана пользователем, без банка идей; `fast` — по готовому сценарию пользователя, начинается со `script` (`additions.md`, раздел 1). Пропущенная точка — `"status": "skipped"`.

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
Хук хранится только в `hooks[]`: озвучка ставит выбранный хук перед блоками, поэтому первый блок начинается с фразы после хука. Повтор хука в начале первого блока `heygen.py tts` не пропустит (с `--dry-run` — предупреждение). До точки B хук не выбран (`chosen` у всех `false`): `tts --dry-run` показывает объём для каждого варианта.

Разметка произношения: `{как видно в субтитрах|как произносит голос}`. Слова из `pronunciation.json` скрипт размечает сам. Голос получает правую часть, субтитры и `words.json` — левую.

Когда размечать: числа (падеж: «от {29|двадцати девяти}»), бренды и латиница, сокращения («{ИИ|И-И}»), омографы, если голос ошибся. Ударение — заглавной буквой или пробой на слух: как HeyGen читает знак ударения U+0301, не проверено.

## audio/words.json
```json
{"source": "voice.wav", "tts": "heygen-voice-1", "voice_id": "…", "duration": 47.2,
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

`look`, `motion_prompt`, `engine` перекрывают общие `--look`, `--motion-prompt`, `--engine` команды `heygen.py avatar`; `null` — взять общий.

## audio/probe.json
```json
{"source": "block 1", "text": "<размеченный текст>", "tts_text": "<текст для голоса>",
 "voice_id": "…", "model": "heygen-voice-1", "language": "ru",
 "variants": [{"n": 1, "speed": 1.0, "expressiveness_boost": 1.0, "audio": "probe_1.wav", "duration": 7.9},
              {"n": 2, "speed": 1.1, "expressiveness_boost": 0.6, "audio": "probe_2.wav", "duration": 7.2}],
 "chosen": null}
```
Параметр, который не передавался (например, `expressiveness_boost` у professional-голоса), — `null`.

## topics/<товар>/product.md
Карточка товара для рекламы (`additions.md`, раздел 1). Строки «Поле: значение», всё — со слов пользователя; неизвестное — «нет данных», не выдумывать.
```
Товар: Серьги «Капля», серебро 925, ручная работа
Для кого: женщины 25–45, носят каждый день
Цена: 4 900 ₽
Где купить: https://… (ссылка из профиля), Ozon — артикул …
Оффер: −15% по промокоду KAPLYA до 31.12.2026
Отличия: гипоаллергенно, вес 3 г, замок-английский
Отзывы: «не снимаю уже месяц» — Анна, 12.11.2026 (скриншот product/review1.png)
Цифры: продано 340 пар (со слов владельца, 04.12.2026)
Нельзя обещать: лечебные свойства
Материалы: product/ — 6 фото, 2 видео на модели
Маркировка: нужна, текст «Реклама. ИП …, erid …» | не нужна | не ответил
Ручная работа: да
Подача: голос в кадре | голос за кадром | музыка | другое (по желанию)
```
`Ручная работа: да` — режим ручной работы (`additions.md`, раздел 1): что снимать, решает пользователь; скилл даёт анализ конкурентов, идеи, текст вместе и небольшой монтаж (`tidy.py`); `shares.py` долей не требует. `Подача` — по желанию, если пользователь сам её назвал.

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
             "volume_db": null}}]}
```
`"voice": "none"` — ролик без голоса (музыка и плашки): нет `voice.wav` и `words.json`, длительность — до конца последней сцены, `on_screen[].at` — в секундах. `media` — настоящее фото или видео сцены из `assets/` (шаблон, `Footage`; `montage.md`, «Реальные фото и видео»). `clip` — вставка из чужого ролика (`footage.py clip`).
Уровни в дБ — относительно голоса. `transition_in: "brand"` — фирменный переход из `kit`. `captions: false` скрывает субтитры в сцене. `shot` — что главное в кадре сцены, по нему считаются доли экранного времени (`scripts/shares.py`, `additions.md`, раздел 8): `image` — статичные картинки (фото, скриншоты, иллюстрации), `product` — кадры товара, `broll` — видео-перебивки, `overlay` — графика поверх человека на фоне (`avatar_layout: "background"`: во весь кадр, затемнён по `kit.avatar.background_dim`, графика сцены — в `Front`). `cover` — обложка (`npm run cover`): текст хука, `*слово*` — акцентом, кадр аватара на секунде `at`.

## assets/assets.json
```json
[{"id": "a03", "file": "assets/heygen_logo.svg", "kind": "logo|photo|video|music|sfx|font",
  "source": "https://…", "license": "…", "attribution": "…", "real": true}]
```
`kind` у материала из интернета (`footage.py`): `photo` — `assets/img/…`, `url` — прямая ссылка на файл, `width` и `height`; `clip` — `assets/clips/…`, `title` ролика, `from` и `to` — секунды фрагмента в оригинале, `source_file` — скачанный оригинал. Кандидаты поиска фото — `assets/footage_candidates.json`, найденные ролики — `assets/footage_videos.json`. `assets/sources/` — оригиналы роликов целиком (`index.json` — ссылка → файл), листы кадров `<id>_sheet*.jpg` и `.json` (время ячеек `cell_times`, смены планов `cuts`: `[t]` — склейка, `[t1, t2]` — наплыв); в рендер не копируются, после выдачи ролика их можно удалить с согласия пользователя. `source` — откуда взят материал. `license` и `attribution` заполняет `stock.py`; у остальных материалов можно не писать, лицензию агент не проверяет (`additions.md`, раздел 0). Сток пишет сюда `stock.py download`; кандидаты поиска — `assets/stock_candidates.json`. `real: false` — сгенерированное изображение, не выдавать за реальное.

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
Пишет агент перед публикацией (`additions.md`, раздел 13). Площадки — те ключи, что есть в файле; лишние не добавляй.
```json
{
 "file": "out/final_v2.mp4",
 "youtube": {"title": "Серьги за 3 шага #shorts", "description": "…", "tags": ["серьги", "ручная работа"],
             "privacy": "public", "made_for_kids": false, "publish_at": null},
 "instagram": {"caption": "…", "share_to_feed": true, "thumb_offset_ms": 1500, "video_url": null},
 "tiktok": {"caption": "…", "mode": "inbox"}
}
```
- `file` — путь от папки ролика. Обложку площадки берут из кадра: Instagram — `thumb_offset_ms` (или `cover_url` — публичная ссылка на картинку), TikTok `direct` — `cover_ms`.
- Длина текста: Telegram — до 1024 знаков, Instagram и TikTok — до 2200, название YouTube — до 100.
- `youtube.privacy`: `public` | `unlisted` | `private`; `publish_at` — время выхода в ISO 8601 (ролик приватный до него).
- `tiktok.mode`: `inbox` (в черновики приложения, по умолчанию) | `direct` (сразу; тогда обязателен `privacy`, его выбирает пользователь: `PUBLIC_TO_EVERYONE`, `MUTUAL_FOLLOW_FRIENDS`, `FOLLOWER_OF_CREATOR`, `SELF_ONLY`; ещё `disable_comment`, `disable_duet`, `disable_stitch`, `brand_content`, `brand_organic`).
- `instagram.video_url` — публичная ссылка на этот же файл (раздел 13, «Instagram: ссылка на файл»).

Маршрут для `youtube`, `instagram`, `tiktok`: `via: "buffer" | "direct"` внутри объекта площадки. Без поля используется Buffer при наличии `BUFFER_API_KEY`, иначе прежний маршрут. `telegram` добавляется только по прямому запросу владельца, через Bot API: `"telegram": {"caption": "Подпись"}`. `buffer_channel_id` — ID канала из `publish.py status`; укажи явно, если доступно несколько каналов одной площадки. Например:
```json
{"file": "out/final_v2.mp4", "youtube": {"via": "buffer", "buffer_channel_id": "CHANNEL_ID", "title": "Название", "description": "Описание", "category": "22"}, "instagram": {"via": "buffer", "caption": "Подпись", "share_to_feed": true, "thumb_offset_ms": 1500}}
```
Buffer: MP4 загружается один раз, посты создаются отдельно с `shareNow`. Для YouTube `category` — строка с ID категории (по умолчанию `22`); тип — `short`; `privacy` и `made_for_kids` также поддерживаются. `thumb_offset_ms` (или `thumbnail_offset`) — кадр обложки в миллисекундах для Buffer. Для личного Instagram используется уведомление вместо автоматического выхода. `publish_at` в маршруте Buffer отклоняется: этот маршрут публикует сразу. `tiktok.mode` и публичная `instagram.video_url` предназначены для прямого маршрута. `--go` обязателен и для Buffer. Проверено 08.12.2026 на аккаунтах владельца: YouTube (`privacy: "private"` соблюдена), Instagram Reels (бизнес-аккаунт), TikTok (публично сразу). `check` записывает публичную ссылку поста в `url` (поле `externalLink` Buffer). Личный Instagram и macOS не проверены.

## publish/log.json
Пишет `publish.py`: список записей, по одной на публикацию.
```json
[{"platform": "youtube", "file": "out/final_v2.mp4", "sha256": "…", "at": "2026-12-06T14:05:11+03:00",
  "status": "published", "id": "VID123", "url": "https://youtube.com/shorts/VID123", "privacy": "public", "note": "Shorts"}]
```
`status`: `published` | `scheduled` (YouTube с `publish_at`) | `sent` (TikTok: в черновиках, ждёт пользователя) | `processing` | `failed` (с `error`). Файл с тем же `sha256` на ту же площадку повторно не публикуется без `--again`.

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
