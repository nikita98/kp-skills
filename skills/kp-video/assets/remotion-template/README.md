# Проект Remotion для kp-video

Один проект на проект пользователя: `<проект>/remotion/`. Каждый ролик — две композиции (видео и обложка) по записи в `videos.json`; данные ролика копируются из `<проект>/topics/<topic>/videos/<папка ролика>/` в `public/<video_id>/`. Код для нового ролика не правится, кроме сцен моушн-дизайна (`src/scenes/`).

Лицензия Remotion: бесплатно для частных лиц и компаний до 3 человек, больше — платная Company License (https://www.remotion.dev/license).

## Установка (один раз на проект; пакеты — один раз на компьютер)
```
xcopy /E /I <скилл>\assets\remotion-template <проект>\remotion      (Windows)
cp -R <скилл>/assets/remotion-template <проект>/remotion             (macOS)
python <скилл>/scripts/shared.py remotion <проект>/remotion
```
`node_modules` проекта — ссылка на общую установку `~/.kp-video/remotion/<версии>/node_modules`. `npm install` в проекте не запускать.
- Node 20+, ffmpeg и ffprobe в PATH (для `sync` и `loudnorm`).
- Общая `node_modules` — около 300 МБ; первый рендер скачивает Chrome Headless Shell (~131 МБ) в `node_modules/.remotion/`.
- npm 12 блокирует install-скрипт esbuild и пишет предупреждение; рендер работает и без него. Если сборка падает на esbuild — `npm install-scripts approve esbuild`.
- Для шрифтов (Google Fonts) в studio и при рендере нужен интернет.

## Данные ролика
```
npm run sync -- ../topics/<topic>/videos/<папка ролика>
```
Копирует в `public/<video_id>/` (те же относительные пути, что в папке ролика): `audio/voice.wav`, `audio/words.json`, `audio/captions.json`, `avatar/segments.json` и клипы, `storyboard/storyboard.json`, всю папку `assets/`. `brand.json` (по умолчанию ближайший выше папки ролика: папка темы, если у темы свой, иначе `<проект>/user/`; или `--brand <путь>`), его логотип и звуки бренд-кита — в `public/_brand/`. Пишет `public/<video_id>/meta.json`: длительность голоса, размеры клипов, наличие альфа-канала, громкость (LUFS) голоса, музыки и эффектов. Проверяет шрифты `brand.json` (есть в Google Fonts, есть кириллица) и записывает их импорты в `src/lib/fonts.generated.ts` — в сборку попадают только эти шрифты. Добавляет ролик в `videos.json` и печатает команды рендера.

Запускать заново после любой правки в папке ролика или `brand.json` (неизменённые файлы пропускаются).

`video_id` = `<topic>_<папка ролика>` для папки `topics/<topic>/videos/<папка ролика>`: ролики разных тем с одной датой и slug не совпадают. В `videos.json` у записи есть `topic` — studio показывает ролики папками по темам.

Id композиции — `video_id` с `_` → `-` (Remotion разрешает в id только латиницу, цифры и `-`): `cooking_2026-12-01_slug` → `cooking-2026-12-01-slug`, обложка — `cooking-2026-12-01-slug-cover`.

Обязательны только `audio/voice.wav` и `audio/words.json`; без них — только ролик без голоса: `"voice": "none"` в `storyboard.json` (музыка и плашки, длительность — до конца последней сцены, субтитров нет, музыка на громкости ролика −14 LUFS). Без `captions.json` субтитры строятся из `words.json`; без `segments.json` — нет аватара; без `storyboard.json` — нет сцен, музыки и эффектов.

## Что берётся из файлов
| Файл | Что делает |
|---|---|
| `words.json` | длительность ролика (`duration`, иначе конец последнего слова), приглушение музыки |
| `captions.json` | субтитры по словам (`createTikTokStyleCaptions`), активное слово — `kit.captions.highlight` |
| `segments.json` | клипы аватара на своих таймкодах; `.webm` с альфой — `<OffthreadVideo transparent>`, MP4 — `<Video>` из `@remotion/media`; звук клипов выключен |
| `storyboard.json` | сцены (`src/scenes/`), `avatar_layout`, `transition_in: "brand"`, `captions: false`, `sfx`, `music`, `cover` |
| `brand.json` | палитра, шрифты (`@remotion/google-fonts`, кириллица), логотип, `kit` |

Поля `storyboard.json` — `references/stages/storyboard.md` скилла. Подробности, которых там нет: `cover.at` — секунда от начала клипа, `cover.zoom` — увеличение от нижнего края, поднимает лицо под хук; `avatar_layout: background` — человек во весь кадр под `Front`, затемнён. Ещё шаблон читает:
- `brand.json`: `"kit"` (ниже), `"font_weights": {"display": ["700"]}` (необязательно).
- `videos.json`: `[{"id": "<video_id>", "kit": {...}}]` — `kit` переопределяет бренд-кит для одного ролика.

## Бренд-кит (`brand.json` → `kit`)
```json
"kit": {
  "captions":   {"enabled": true, "font": "display", "weight": 700, "size": 84, "uppercase": true,
                 "color": "light", "highlight": "accent", "stroke": "bg", "stroke_px": 10,
                 "bottom_px": 40, "bottom_layout": "seam", "combine_ms": 800, "hold_ms": 600},
  "intro":      {"enabled": false, "duration": 1.0, "title": "Название серии", "subtitle": "выпуск №1",
                 "logo": true, "bg": "bg", "color": "light", "sfx": null},
  "outro":      {"enabled": false, "duration": 2.0, "title": "Подпишись", "subtitle": "…",
                 "logo": true, "bg": "bg", "color": "light", "sfx": null},
  "author_tag": {"enabled": false, "name": "Имя Фамилия", "role": "кто это", "from": 0.5, "duration": 3.5,
                 "position": "top", "bg": "primary", "color": "light", "accent": "accent"},
  "transition": {"enabled": true, "duration": 0.5, "colors": ["accent", "primary", "bg"], "sfx": null, "gain_db": -10},
  "avatar":     {"layout": "full", "zoom": 1.0, "focus_x": 0.5, "focus_y": 0.35, "circle_px": 560, "border": "light", "background_dim": 0.45, "background_blur": 0}
}
```
Цвета — имя роли палитры или HEX. Пути (`logo`, `sfx`) — относительно папки `brand.json`. Значения выше — значения по умолчанию (`src/lib/kit.ts`), в `brand.json` пишутся только отличия.
- Заставка (`intro`) идёт до голоса и сдвигает весь ролик; концовка (`outro`) — после голоса. По умолчанию выключены: хук должен быть в первую секунду.
- Плашка автора — с `from` по `from + duration` секунд от начала голоса, сверху или снизу окна текста.
- Субтитры в раскладке `bottom` (`captions.bottom_layout`): `seam` — на стыке графики и окна аватара, `above` — над окном, `inside` — как в других раскладках, по `bottom_px`.
- Фирменный переход — на сценах с `"transition_in": "brand"`, по центру начала сцены.
- Аватар: `layout` по умолчанию для всех клипов; `zoom` > 1 кадрирует края (например, логотип сервиса), `focus_y` — где лицо по высоте клипа (0 — верх); `background_dim` (0…1) и `background_blur` (px) — затемнение и размытие человека под графикой в раскладке `background`. Своя запись (`selfrec.py`): у отрезков `segments.json` есть `trim` — с какой секунды записи начинать отрезок.

## Сцены — точка расширения
`src/scenes/index.ts`: объект `SCENES`, ключ — `"<video_id>/<id сцены>"`, `"<id сцены>"` или тип кадра (`shot`). Значение — `{Back, Front}`: `Back` рисуется под аватаром, `Front` — над ним и под субтитрами. Сцена живёт в `<Sequence>` от `start` до `end`; `useCurrentFrame()` считает от начала сцены. Данные — `useVideo()` (слова, бренд, шрифты `fonts.display`, цвета `c('accent')`, файлы `file('assets/x.png')`, секунды → кадры `f(1.2)`), `useWordFrame()(i)` — кадр слова. Без своей сцены: у сцены есть `media` — `Footage` (`src/scenes/Footage.tsx`: фото или видео из `assets/` во весь кадр, `cover` с центром `focus_x/focus_y` или `contain` поверх размытой копии, плавный наезд `zoom`, звук видео по `volume_db`, иначе выключен; `on_screen` — плашками сверху в окне текста); иначе `Placeholder` — пример-заглушка: фон из палитры и `on_screen` в момент слова.

Текст и цифры — в `SAFE_BOX`, предметы, фото и фигуры — по всему кадру, `FRAME_BOX` (`src/lib/kit.ts`).

## Команды
```
npm run studio                                                    # предпросмотр http://localhost:3000
npm run render:test  -- <comp_id> ../topics/<topic>/videos/<папка ролика>/out/test_v1.mp4    # первые 10 с (кадры 0-299)
npm run render       -- <comp_id> ../topics/<topic>/videos/<папка ролика>/out/render_v1.mp4  # полный, H.264 CRF 18
npm run render:draft -- <comp_id> ../topics/<topic>/videos/<папка ролика>/out/draft_v1.mp4   # черновик 540x960
npm run cover        -- <comp_id>-cover ../topics/<topic>/videos/<папка ролика>/out/cover_v1.png
npm run loudnorm     -- ../topics/<topic>/videos/<папка ролика>/out/render_v1.mp4 ../topics/<topic>/videos/<папка ролика>/out/final_v1.mp4
npm run remix        -- <comp_id> ../topics/<topic>/videos/<папка ролика>/out/final_v1.mp4 ../topics/<topic>/videos/<папка ролика>/out/final_v2.mp4   # только звук
npm run patch        -- <comp_id> ../topics/<topic>/videos/<папка ролика>/out/final_v1.mp4 ../topics/<topic>/videos/<папка ролика>/out/final_v2.mp4 --scene s08
npm run typecheck
```
- Studio: пользователь смотрит ролик, называет правки по секундам (таймлайн внизу, текущее время — слева над ним). После правки файлов ролика — `npm run sync`, studio подхватывает изменения кода и `videos.json` сам; данные из `public/` — после обновления страницы (проверить).
- Сетка зоны текста (слева 70, справа 180, сверху 250, снизу 670 px) видна в studio и не попадает в рендер. Выключить в studio — справа Props → JSON → `{"videoId": "<video_id>", "showSafeZone": false}`; предупреждение «Can't save default props» — норма. Кадр с сеткой из рендера: `npx remotion still <comp_id> out/grid.png --frame=60 --props=props/safezone.json`.
- Видеокарта — `render`, `render:test`, `render:draft`, `cover`, `patch`, `remix` запускаются с `--gl=angle` (`scripts/render.mjs`, `scripts/util.mjs`); не получилось — один повтор в обычном режиме, сам. Другой режим — `--gl=<режим>` после `--`, тогда без повтора. Известное ограничение `angle` — утечка памяти на длинных рендерах (https://www.remotion.dev/docs/gl-options): сбой посреди рендера тоже кончается повтором.
- Время, i5-4430 (4 потока) и GTX 660, ролик 52 с: полный рендер — 3 мин 20 с, без видеокарты — 6 мин 25 с; отрезок 4 с в половинном размере — 30 с вместо 42, из них ~20 с — подготовка. На других компьютерах не замерено.
- `--concurrency` не меняй: 3 и 4 потока на 4-поточном процессоре не быстрее двух, по умолчанию — половина потоков.
- `loudnorm` — два прохода ffmpeg loudnorm (−14 LUFS, −1 dBTP, LRA 11), видео копируется без перекодирования, звук AAC 192k 48 кГц; третий проход проверяет результат. Ключи `--i`, `--tp`, `--lra`, `--bitrate`, `--audio <файл>` (звук из другого файла, видео из первого).

- Свои команды ffmpeg: в новых версиях нет `-filter_complex_script`, вместо него `-/filter_complex file.txt`; для `drawtext` на Windows указывай `fontfile='C\:/Windows/Fonts/arial.ttf'`.

### Правки без полного рендера
- `remix` — только звук: музыка, эффекты, громкости из `storyboard.json` и звуки бренд-кита. Remotion рендерит одну звуковую дорожку с `--props={"audioOnly":true}` (сцены, аватар и субтитры не монтируются), `loudnorm --audio` кладёт её на готовую картинку без перекодирования видео. Ролик 52 с — 26 с (замер без видеокарты). Длительность ролика должна совпасть, иначе ошибка.
- `patch` — одна сцена или отрезок: `--scene s08` (несколько — `--scene s07,s08`) или `--from 28.7 --to 34.9` (секунды как в `storyboard.json`, интро бренда учитывается само). Перерисовываются кадры между ближайшими ключевыми кадрами вокруг каждой сцены (+15 кадров запаса, `--margin`), остальное видео и звук копируются; проверяются число кадров и декодирование. `--crf` должен совпадать с базовым рендером (по умолчанию 18). Режим (видеокарта или нет) — как у последнего полного рендера этой композиции (`.render-modes.json`), чтобы не было шва; записи нет — обычный. Две сцены ролика 52 с без видеокарты — 2 мин 45 с. Ключевые кадры — не реже раза в 2 с (`setGopSize(60)` в `remotion.config.ts`); в рендерах до этой настройки отрезок шире.
- Полный рендер уже есть, тайминги сцен, голос и субтитры всего ролика те же — `patch`, а не второй полный рендер.
- Когда нужен полный рендер: сдвинулись тайминги сцен или слов, изменились субтитры по всему ролику, бренд-кит (шрифты, цвета), длительность. Правка картинки и звука сразу — `patch`, потом `remix`.

## Файлы
```
package.json, remotion.config.ts, tsconfig.json
videos.json                реестр роликов
props/safezone.json        {"showSafeZone": true} для --props
scripts/sync-video.mjs     данные ролика -> public/, meta.json, videos.json
scripts/loudnorm.mjs       нормализация громкости в два прохода
scripts/remix.mjs          пересборка только звука на готовой картинке
scripts/patch.mjs          перерендер сцены и вклейка в готовый ролик
scripts/render.mjs         render и still на видеокарте, с повтором без неё
scripts/util.mjs           общие функции скриптов (ffmpeg, ffprobe, Remotion)
src/Root.tsx               композиции по реестру
src/Video.tsx              слои ролика
src/Cover.tsx              обложка
src/layers/                Avatar, Effects, Captions, Sound, SafeZone
src/effects/               слово и картинка за человеком (поле effects; описание — `references/effects.md` скилла)
src/kit/                   BrandCard (заставка, концовка), AuthorTag, BrandTransition
src/scenes/                точка расширения для сцен + Placeholder
src/lib/                   загрузка данных, шрифты (fonts.generated.ts пишет sync), бренд-кит, пути
```
