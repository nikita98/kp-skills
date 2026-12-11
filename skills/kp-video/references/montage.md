# Монтаж: Remotion, шрифты, звук, безопасные зоны

Проверено на Remotion 4.0.548, ffmpeg 9.1, Node 24, npm 12 (Windows 10), 01.12.2026: шаблон `assets/remotion-template/`, настоящий рендер на тестовых данных (живая речь 43 с, клипы MP4 и WebM с альфой, синтетический ролик с паузой 2,5 с).

## Проект Remotion — один на проект пользователя
Шаблон — `assets/remotion-template/` (подробно — его `README.md`). Копируется один раз в `<проект>/remotion/`, пакеты — общие на компьютер:
```
xcopy /E /I <скилл>\assets\remotion-template <проект>\remotion     # Windows
cp -R <скилл>/assets/remotion-template <проект>/remotion            # macOS
python <скилл>/scripts/shared.py remotion <проект>/remotion
```
- `shared.py remotion` ставит пакеты один раз на компьютер в `~/.kp-video/remotion/<версии>/` (папка по хешу версий из `package.json` шаблона) и делает `<проект>/remotion/node_modules` ссылкой туда (Windows — junction, без прав администратора). Второй проект — ссылка за секунду, без скачивания. Обновили версии в шаблоне — новая общая папка ставится один раз, старая остаётся (`shared.py status` покажет; удалить — с разрешения пользователя). `npm install` в проекте не запускать: npm заменит ссылку своей папкой на 300 МБ (`sync` об этом предупреждает; `shared.py remotion` перенесёт такую папку в `node_modules.old-*` и вернёт ссылку). Проверено 04.12.2026 в Linux: два проекта на одной установке, `sync`, `typecheck`, рендер; на Windows (junction) — проверить.
- Сборка Remotion кеширует бандл в `node_modules/.cache/webpack` — в общей папке, на каждый проект своя запись (~280 МБ после рендера, замер в Linux). Удалять можно в любой момент, следующая сборка будет дольше.
- Версии зафиксированы точно: `remotion`, `@remotion/cli`, `@remotion/captions`, `@remotion/google-fonts`, `@remotion/media` — 4.0.548 (последняя на 01.12.2026), React 19.3.1, TypeScript 7.0.2. Все `remotion` и `@remotion/*` — одной версии, без `^`; проверка — `npx remotion versions` («All packages have the correct version»). Обновление — всех пакетов сразу на одну версию, затем тест 10 с.
- `node_modules` ~300 МБ, установка ~1,5–2 мин; первый рендер или studio скачивает Chrome Headless Shell (131 МБ) в `node_modules/.remotion/`.
- npm 12 по умолчанию не запускает install-скрипты пакетов и пишет предупреждение про esbuild; Remotion работает и без них. Если сборка падает на esbuild — `npm install-scripts approve esbuild`.
- Лицензия Remotion: бесплатно для частных лиц и компаний до 3 человек; больше — платная Company License (https://www.remotion.dev/license). Справка: пользователю не говорить, лицензии на нём (`rules.md`).
- Данные ролика: `npm run sync -- ../topics/<topic>/videos/<папка ролика>` копирует файлы ролика в `remotion/public/<video_id>/` (те же относительные пути), `brand.json` с логотипом и звуками кита — в `public/_brand/`, пишет `meta.json` (длительность голоса, размеры клипов, альфа, громкость LUFS), записывает шрифты бренда в `src/lib/fonts.generated.ts` и регистрирует ролик в `videos.json`. После любой правки в папке ролика — `sync` заново.
- Каждый ролик — композиция по записи в `videos.json`, код не правится: 1080×1920, 30 fps (или `storyboard.fps`), длительность = заставка + `words.json` `duration` (иначе конец последнего слова + 0,3 с) + концовка. Данные читает `calculateMetadata` из `public/<video_id>/` и передаёт props.
- Id композиции — `video_id` с `_` → `-`: Remotion разрешает в id только `a-z A-Z 0-9 -` (проверено по коду `validate-composition-id`). Обложка — `<id>-cover`.

## Шрифты
- Только с кириллицей. Проверка шрифта Google Fonts: ответ `https://fonts.googleapis.com/css2?family=<Имя>` с браузерным User-Agent содержит блок `/* cyrillic */`.
- Проверено с кириллицей 04.12.2026 (CSS Google Fonts и `getInfo().subsets` в `@remotion/google-fonts` 4.0.548): TikTok Sans, Google Sans, Roboto, Roboto Mono — пары по роликам конкурентов (`setup_page.py`, `FONT_PAIRS`). Нет кириллицы: Lobster Two, Google Sans Flex.
- Проверено с кириллицей: Oswald, Russo One, Unbounded, Yanone Kaffeesatz, Tektur, Rubik Mono One, Caveat, Marck Script, Bad Script, Neucha, Pacifico, Montserrat, Manrope, Golos Text, Onest, JetBrains Mono, IBM Plex Mono. Без кириллицы: Bebas Neue.
- В шаблоне шрифт задаётся именем в `brand.json` (`fonts.display|hand|body|mono`). `sync` ищет имя в `@remotion/google-fonts`, проверяет `getInfo().subsets` на `cyrillic` (Bebas Neue — ошибка) и пишет импорт в `src/lib/fonts.generated.ts`; при рендере грузятся веса из `font_weights` (по умолчанию display 400/500/700, hand 400/700, body 400/600/800, mono 400/700) с `subsets: ['cyrillic', 'latin']`, рендер ждёт загрузки (`delayRender`).
- Не грузить шрифт по имени через `getAvailableFonts()` в коде композиции: сборка тянет все 1848 модулей шрифтов, сборка выросла с 23 до 200 с, обложка — с 13 до 141 с (замер на ПК ниже).
- Oswald (субтитры, заголовки, «Ё», «Щ»), Caveat (подписи, «№»), Montserrat (плашка автора), JetBrains Mono (микронадписи) — кириллица проверена на кадрах рендера. Знак «₽» отрисовался, но каким шрифтом (Oswald или запасной) — не проверено.
- Шрифты качаются с fonts.gstatic.com: для studio и рендера нужен интернет.
- Свои шрифты (файлы) — `brand.json` → `font_files` (`{"display": "fonts/MyFont-Bold.ttf"}`, путь от `brand.json`; имя семейства — в `fonts`). `sync` копирует файл в `public/_brand/` и не ищет это имя в Google Fonts; шаблон грузит его через `FontFace` (`src/lib/fonts.ts`, `loadFontFile`). Кириллицу файла `sync` не проверяет: её проверяет страница настроек (ширина текста с двумя разными запасными шрифтами) и кадры рендера. Проверено 04.12.2026 на DejaVu Sans Bold.
- Субтитры не переносят слово по буквам: размер уменьшается, пока самое длинное слово страницы не встанет в ширину safe zone в шрифте бренда (`layers/Captions.tsx`, `measureText`).

## Слои композиции
Снизу вверх (`src/Video.tsx`): фон `palette.bg` → сцены (`Back`) → аватар → сцены (`Front`) → фирменные переходы → плашка автора → субтитры → заставка/концовка → сетка safe zone.
1. Сцены моушн-дизайна — точка расширения `src/scenes/index.ts`: агент пишет компонент на сцену `storyboard.json` и добавляет его в `SCENES` по ключу `"<video_id>/<id сцены>"`. Без своей сцены рисуется `Placeholder` (фон из палитры и `on_screen` в момент слова) — только пример; служебная подпись сцены видна только в studio. Сцена `avatar` без своего компонента: под человеком ничего, тексты `on_screen` — поверх него (`OnScreen`), например хук в первую секунду.
2. Аватар по `segments.json`, каждый клип в `<Sequence from=round(start*30) durationInFrames=round(duration*30)>`: WebM с альфой — `<OffthreadVideo transparent muted>`; MP4 — `<Video muted>` из `@remotion/media` (документация Remotion рекомендует его вместо `OffthreadVideo`). Альфа определяется `sync` по ffprobe (`alpha_mode=1`). Кадрирование — `avatar_layout` сцены: `full`, `bottom`, `circle` (круг в верхней части safe zone), `card` (прямоугольник 830×700 сверху safe zone), `background` (во весь кадр за графикой сцены, затемнён на `kit.avatar.background_dim` = 0,45, размытие `background_blur` px, по умолчанию 0), `hidden`; масштаб и положение лица — `kit.avatar.zoom`, `focus_x`, `focus_y`.
   - Раскладка `bottom`: окно аватара — нижние 55 % кадра (с y = 864). Субтитры — на стыке графики и окна, по центру линии y = 864 (`kit.captions.bottom_layout`: `seam` по умолчанию; `above` — над окном; `inside` — как в других раскладках, `bottom_px`), чтобы не закрывать лицо. Графику сцены в этой раскладке держи в полосе y = 250…730: ниже — субтитры.
3. Субтитры из `captions.json` (без него — из `words.json`): `createTikTokStyleCaptions({combineTokensWithinMilliseconds: 800, breakOnSilenceAfterMilliseconds: 500})`, новая страница после `.!?…` (`pageBreakAfter`), текущее слово — `kit.captions.highlight` (по умолчанию `accent`) до начала следующего, страница гаснет через 600 мс после последнего слова; длинные страницы уменьшаются до 60% размера. Блок — по ширине safe zone, низ — на 40 px выше нижней границы safe zone. Сцена с `"captions": false` скрывает субтитры.
4. Звук: одна дорожка `voice.wav` (`<Audio>` из `@remotion/media`; `Audio` из `remotion` в 4.0.548 помечен устаревшим), музыка и эффекты — отдельные `<Audio>`; звук аватара выключен (`muted`) — проверено: тон 3 кГц в дорожке MP4-клипа в рендер не попал.
5. Сетка safe zone (`src/layers/SafeZone.tsx`): красные поля, пунктир 830×1000, сетка 100 px. Видна в studio (`getRemotionEnvironment().isStudio`), в рендер не попадает; кадр с сеткой — `--props=props/safezone.json`.

### Графика поверх человека (`shot: "overlay"`)
Человек — своя запись или аватар — во весь кадр на фоне (`avatar_layout: "background"`), графика сцены — в компоненте `Front` без сплошного фона: панели с полупрозрачной подложкой, крупные слова и цифры, объекты. Без своего компонента сцена `overlay` рисует заглушку в `Front`. Лицо не закрывай целиком: крупные элементы — в верхней половине safe zone или сбоку. Своя запись: у отрезков `trim` (`selfrec.py segments`), шаблон показывает нужный кусок одной записи. Проверено 05.12.2026 в Linux: синтетическая запись из двух файлов разного размера, сцены `avatar`, `overlay`, `motion`, `circle` — кадры из нужных мест записи, затемнение и графика поверх.

### Реальные фото и видео (поле `media` сцены)
Сцена с `media` и без своего компонента рисуется готовой сценой `src/scenes/Footage.tsx`: фото или видео из `assets/` во весь кадр 9:16, плашки `on_screen` сверху в safe zone. Для своих кадров товара и процесса, фото из интернета и вставок из роликов (`scripts/footage.py`).
- `asset` (id из `assets.json`) или `file` (путь от папки ролика);
- `fit`: `cover` (по умолчанию — заполнить кадр, лишнее обрезать; центр кадрирования — `focus_x`, `focus_y` от 0 до 1) или `contain` (весь кадр целиком поверх размытой копии — для горизонтальных роликов и фото);
- `zoom` — плавный наезд к концу сцены (фото — 1,08 по умолчанию, видео — 1, без наезда);
- `trim` — с какой секунды файла начинать (видео);
- `volume_db` — звук видео относительно голоса (без поля — звук выключен).
Свой компонент для такой сцены (`SCENES`) перекрывает `Footage`.
`sync` не копирует `assets/sources/` (оригиналы роликов целиком) — в рендер идут только вырезанные куски из `assets/clips/`. Проверено рендером 06.12.2026 в Linux: фото банки из Open Food Facts (`cover`, `focus_y` 0,35, наезд 1,12) и кусок 3 с рекламы Coca-Cola 1971 года с Dailymotion (`volume_db` −4) под музыкой — итог −14,2 LUFS.

### Без голоса (`"voice": "none"` в `storyboard.json`)
Ролик из кадров, плашек и музыки: `sync` не требует `audio/voice.wav` и `words.json`, длительность — до конца последней сцены, субтитров нет. Музыка без голоса звучит на громкости ролика: `pause_db` по умолчанию 0 дБ относительно −14 LUFS (с голосом — −9 дБ относительно голоса). Время плашек — `on_screen[].at` в секундах. Проверено рендером 06.12.2026: 13,5 с, итог −14,4 LUFS.

## Бренд-кит серии (`brand.json` → `kit`)
Постоянные элементы серии, параметры — в `brand.json`, переопределение на ролик — `kit` в записи `videos.json`. Формат и значения по умолчанию — `README.md` шаблона.
- `captions` — стиль субтитров (шрифт, размер, цвета, обводка, отступ).
- `intro` (заставка) — карточка до голоса: логотип, название, подпись, звук; сдвигает ролик на `duration`. По умолчанию выключена: хук — в первую секунду.
- `outro` (концовка) — карточка после голоса.
- `author_tag` (плашка автора) — имя и роль, выезжает слева, сверху или снизу safe zone.
- `transition` (фирменный переход) — диагональные полосы цветов палитры с звуком; ставится на сцены с `"transition_in": "brand"`, по центру начала сцены.
- `avatar` — раскладка и кадрирование клипов по умолчанию.
Цвета — роль палитры (`accent`) или HEX; пути `logo` и `sfx` — от папки `brand.json`.

## Обложка
Композиция `<id>-cover` (Still 1080×1920): кадр аватара (`cover.avatar`, секунда `cover.at` от начала клипа; или `cover.image`) с увеличением `cover.zoom` от нижнего края (по умолчанию 1,2 — лицо поднимается в safe zone), затемнение сверху, хук `cover.text` шрифтом display внутри safe zone, `*слово*` — акцентом.
```
npm run cover -- <id>-cover ../topics/<topic>/videos/<папка ролика>/out/cover_v1.png
```
Сетка на обложке — `npx remotion still <id>-cover out/cover_grid.png --props=props/safezone.json`. Instagram показывает обложку в сетке профиля обрезанной до 3:4 — проверить по актуальному интерфейсу; текст в safe zone (y 250–1250) в середину 1440 px попадает.

## Предпросмотр в Remotion Studio
`npm run studio` → http://localhost:3000 (другой порт — `-- --port=3100`). Пользователь выбирает композицию слева, смотрит со звуком и называет правки по секундам (время и номер кадра — слева над таймлайном). Сетка safe zone в studio включена; выключить — справа Props → JSON → `{"videoId": "<video_id>", "showSafeZone": false}` (проверено). Предупреждение «Can't save default props» — норма: props задаются в коде по реестру, правка в панели действует до перезагрузки. Правки кода и `videos.json` studio подхватывает сам, данные из `public/` (после `sync`) — после обновления страницы (проверить). Studio не заменяет тест-рендер: проверка кадров и звука — по файлу.

## Отрезки для аватара
`python scripts/heygen.py segments --words audio/words.json --audio audio/voice.wav --ranges 0-3.4,21-24.5,40-end --out avatar`
Границы подтягиваются к середине ближайшей паузы ≥ 0,2 с; резка без изменения скорости (`atrim`). Итог печатается в % экранного времени — ориентир 30%.

## Звук
Стартовые значения: речь −14 LUFS, пики ≤ −1 dBTP; музыка под речью на 18–24 дБ тише, в паузах > 1 с — на 8–10 дБ тише; эффекты на 6–12 дБ тише речи.

Уровни в шаблоне задаются в дБ относительно голоса: `sync` меряет громкость (LUFS) голоса, музыки и эффектов, композиция добавляет разницу к усилению. Музыка — `storyboard.json` `"music": {"asset": "a12", "under_speech_db": -22, "pause_db": -9, "fade_ms": 400}`, эффекты — `sfx` сцены с `gain_db` (по умолчанию −10).

Приглушение музыки (`src/layers/Sound.tsx`, `duckingCurve`): слова `words.json` с запасом −0,15/+0,3 с склеиваются в блоки речи, если пауза между словами ≤ 1 с; под речью — `under_speech_db`, вне речи и в паузах > 1 с — `pause_db`; переходы — линейно в дБ за `fade_ms`, спуск заканчивается до начала речи, подъём начинается после; в начале fade-in 0,3 с, в конце fade-out 1 с. Громкость задаётся числом на кадр (`useCurrentFrame()`), не функцией — так рекомендует документация `@remotion/media`. Громкость > 1 при рендере работает (отсчёты обрезаются по 16 бит), шаблон ограничивает её +12 дБ; в studio не проверено.

Проверено замером рендера (музыка — тон 220 Гц, голос — тон 1 кГц, полосовые фильтры): разница музыки под речью и в паузе 2,5 с — 13,0 дБ (заданные −22 и −9), абсолютные уровни совпали с расчётом до 0,1 дБ.

После рендера — нормализация всего ролика в два прохода, скрипт шаблона (видео копируется без перекодирования, звук AAC 192k 48 кГц, третий проход проверяет результат, пути с пробелами и кириллицей работают):
```
npm run loudnorm -- ../topics/<topic>/videos/<папка ролика>/out/render_v1.mp4 ../topics/<topic>/videos/<папка ролика>/out/final_v1.mp4
```
То же вручную:
```
ffmpeg -i out/render.mp4 -af loudnorm=I=-14:TP=-1:LRA=11:print_format=json -f null -
ffmpeg -i out/render.mp4 -c:v copy -af loudnorm=I=-14:TP=-1:LRA=11:measured_I=<input_i>:measured_TP=<input_tp>:measured_LRA=<input_lra>:measured_thresh=<input_thresh>:offset=<target_offset>:linear=true -ar 48000 -c:a aac -b:a 192k out/final_v1.mp4
```
Без `-ar 48000` loudnorm выдаёт 192 кГц. Музыка и эффекты — трек пользователя или из библиотек (YouTube Audio Library, Pixabay Music, Freesound, платные библиотеки); источник — в `assets.json`. Лицензию не проверять (`rules.md`). Синтезированные ffmpeg тоны и шумы в ролик не ставить (проверено 01.12.2026: звучат искусственно, бас 40–55 Гц под речью не слышен).

## Рендер
```
npm run render:test  -- <id> ../topics/<topic>/videos/<папка ролика>/out/test_v1.mp4     # первые 10 с, кадры 0-299
npm run render       -- <id> ../topics/<topic>/videos/<папка ролика>/out/render_v1.mp4   # полный, H.264, CRF 18
npm run render:draft -- <id> ../topics/<topic>/videos/<папка ролика>/out/draft_v1.mp4    # черновик 540×960, CRF 23
```
Затем нормализация звука (выше) и `scripts/qa.py`.

### Правки без полного рендера
- Только звук (громкость музыки и эффектов, другой трек, сдвиг эффекта): правка `storyboard.json` → `npm run sync` → `npm run remix -- <id> out/final_v1.mp4 out/final_v2.mp4`. Звуковая дорожка рендерится отдельно (проп `audioOnly`), картинка копируется. Замер 01.12.2026, ролик 52 с: 26 с против ~3 мин полного рендера.
- Одна или несколько сцен (текст, позиция, цвет, анимация внутри сцены): правка кода сцены → `npm run patch -- <id> out/final_v1.mp4 out/final_v2.mp4 --scene s08`. Перерисовываются кадры между ключевыми кадрами вокруг сцены, остальное копируется, звук — из исходного файла. Замер: сцена 6 с, 412 кадров из 1564 (рендер до `setGopSize(60)`, ключевые кадры через 4–8 с) — 56 с; склейка без артефактов (PSNR с исходником ≥ 50 дБ).
- Полный рендер — если сдвинулись тайминги сцен или слов, поменялся бренд-кит, субтитры по всему ролику или длительность.
- Конфиг `remotion.config.ts`: кадры JPEG (быстрее PNG), `yuv420p`, `colorSpace bt709`. Без `bt709` поток помечен полным диапазоном (ffprobe: `yuvj420p`, `color_range=pc`); с ним — `yuv420p`, `tv`, bt709.
- Каждый запуск заново собирает проект (~20–25 с на ПК ниже) — поэтому тест 10 с занимает ~33 с, а не 10.

### Время рендера и железо
ПК владельца: Intel Core i5-4430 (4 ядра / 4 потока, 3,0 ГГц), 24 ГБ ОЗУ, NVIDIA GeForce GTX 660 (2 ГБ) + Intel HD 4600, Windows 10. Ролик-тест: 46,4 с (1393 кадра), 1080×1920, 30 fps; клипы аватара MP4 и WebM с альфой, сцены-заглушки (градиент и текст), субтитры, музыка, эффекты. Время — от запуска команды до файла, включая сборку (~20–25 с).

| Что | Время |
|---|---|
| установка пакетов (`npm install`, теперь один раз на компьютер — `shared.py remotion`) | 1,5–2 мин (+131 МБ Chrome Headless Shell при первом рендере) |
| сборка проекта (`npx remotion bundle`) | 23 с |
| обложка (`npm run cover`) | 13 с |
| тест 10 с (300 кадров), concurrency 2 | 33–39 с |
| тест 10 с, concurrency 4 | 39 с |
| полный 46 с, concurrency 1 | 148 с |
| полный 46 с, concurrency 2 (по умолчанию — половина потоков) | 126 с |
| полный 46 с, concurrency 3 | 118 с |
| полный 46 с, concurrency 4 | 114 с |
| полный 46 с, concurrency 4, `--gl=angle` (видеокарта) | 109 с |
| черновик `--scale=0.5`, concurrency 2 | 76 с |
| нормализация громкости (3 прохода ffmpeg) | 6 с |

- Полный рендер на этом ПК — около 2,5 мин на минуту ролика при `--concurrency=4`. Реальные сцены с размытием, тенями, градиентами в движении и WebGL будут медленнее — замерить на первом ролике.
- Видеокарта почти не влияет: `--gl=angle` дал 109 с против 114 с (в пределах разброса повторов, ±6 с). По документации Remotion (https://www.remotion.dev/docs/gl-options) GPU нужен для WebGL, WebGPU и Three.js; для остального выбор по умолчанию (`null` — решает Chrome) указан как лучший. Кадры снимает headless Chrome на процессоре.
- Аппаратное кодирование (`--hardware-acceleration`, на Windows — только NVENC NVIDIA, только H.264/H.265, https://www.remotion.dev/docs/hardware-acceleration): с `--crf` Remotion его отключает («crf option is not supported with hardware acceleration»); с `required` без `--crf` на GTX 660 рендер упал (`Error: write EOF`). Кодирование не узкое место — не использовать.
- Замер до правки шрифтов (загрузка по имени через `getAvailableFonts()`): полный рендер 239 с, обложка 141 с — почти всё время уходило на сборку.

### Рекомендации
- Сначала тест 10 с (`render:test`), смотреть кадры и звук; полный рендер — после согласования теста.
- `--concurrency`: начать с числа потоков процессора (`--concurrency=4` на 4 потоках); выше числа потоков Remotion не даёт. Выигрыш от 2 к 4 потокам — ~10%: узкое место — сам Chrome. Подобрать на ПК пользователя — `npx remotion benchmark` (рекомендация документации, https://www.remotion.dev/docs/performance; на этом ПК не запускался).
- Черновик `render:draft` (540×960) — в 1,7 раза быстрее полного; для показа правок по монтажу, не для проверки читаемости мелкого текста.
- Обложка — отдельно `npm run cover`, ~13 с.
- В studio смотреть сцены и тайминги; итоговую проверку делать по файлу рендера (`scripts/qa.py`, кадры).
- Документация Remotion рекомендует `<Video>` из `@remotion/media` вместо `<OffthreadVideo>` (https://www.remotion.dev/docs/performance); шаблон использует `<OffthreadVideo transparent>` только для WebM с альфой — поддержку альфы в `@remotion/media` документация не описывает (проверить).

## Безопасные зоны (1080×1920)
Общая консервативная зона для важного текста: слева 70, справа 180, сверху 250, снизу 670 px — свободная область 830×1000 по центру.
Откуда: официальных цифр в пикселях площадки не публикуют. TikTok в справке по рекламе даёт файлы зон, зависящих от длины подписи (https://ads.tiktok.com/help/article/video-ads-specifications); сторонние замеры по этим файлам — сверху 240, снизу 660, по бокам 120 px. Обзоры для Reels и Shorts дают меньшие отступы (снизу 320–420 px), поэтому зона по TikTok покрывает все три площадки. Сводки: https://www.ignitesocialmedia.com/content-creation/what-are-the-safe-zones-for-tiktoks-and-instagram-reels/ , https://adaptlypost.com/blog/social-media-safe-zones-2026-complete-guide . Перед публикацией посмотреть ролик в приложении на телефоне.
Лицо аватара и крупный текст держи в центральной зоне; в красные зоны — только фон и декор.

## ffmpeg 9
- Опция `-filter_complex_script` удалена; фильтр из файла: `-/filter_complex file.txt`. Remotion при рендере использует свой ffmpeg (в `@remotion/compositor-*`) и это не затрагивает.
- На Windows у ffmpeg часто нет fontconfig: для `drawtext` указывать `fontfile='C\:/Windows/Fonts/arial.ttf'`.
