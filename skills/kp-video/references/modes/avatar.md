# Режим: аватар HeyGen

Голос — клон HeyGen, в кадре — аватар. Человек в кадре — 30% ролика, монтаж — 70%.

HeyGen работает только через коннектор (MCP), тратятся кредиты подписки пользователя. Инструменты коннектора вызываешь ты; `scripts/heygen.py` готовит текст, режет звук, загружает файлы и разбирает ответы. Нет инструментов HeyGen — `setup.md`, карточка HeyGen; пока делай то, что HeyGen не требует.

**Правила коннектора**
- Перед тратой назови объём: символы текста или секунды аватара.
- Ответ каждого инструмента сохраняй в файл целиком, как пришёл. Скрипт не разобрал — посмотри сам и передай поля вручную.
- После ошибки или таймаута ничего, что создаёт озвучку, видео или загрузку, повторно не вызывай без вопроса. Исключение — одна попытка после 429 «free capacity is full».
- Кончились кредиты или нужен другой тариф (`plan_upgrade_required`), 429 дневного лимита — не повторяй, скажи пользователю (https://www.heygen.com/pricing).

Команды ниже — из папки ролика, `heygen.py` — с полным путём: `python <папка скилла>/scripts/heygen.py …`. Есть `<проект>/user/pronunciation.json` — добавляй `--pron <путь к нему>` ко всем вызовам `heygen.py text`, и для пробы тоже.

## Озвучка (точка C)
Голос, образ и параметры речи выбирают один раз: после точки C запиши в `user/user.md` строку `HeyGen: voice_id …, образ …, speed …, expressiveness …`. Строка есть — шаги 1–2 пропусти, пробу не делай, параметры бери из неё: `--speed … --expressiveness …` вместо `--probe … --pick …`.
1. **Голос** — `list_voices` (`type: private`): `voice_id`, тип (instant или professional), статус ACTIVE. Новый клон (`clone_voice`) — только с письменного согласия владельца голоса.
2. **Проба** на одном абзаце: `heygen.py text --script script/script_vN.json --block 1`, затем два вызова `create_speech_without_player` с разными `speed` и `expressivenessBoost` (начни с `1.0/1.0` и `1.1/0.6`; у professional — только `speed`). Ответы — `audio/probe_<n>.json`, затем `heygen.py probe-save --response audio/probe_<n>.json --n <n> --speed … --expressiveness …`. Пользователь слушает `audio/probe_<n>.wav` и выбирает.
3. **Весь текст — одним вызовом.** `heygen.py text --script script/script_vN.json --out audio --probe audio/probe.json --pick <n> [--professional]` пишет `audio/tts_text.txt` и параметры. `create_speech`: этот текст дословно, `withTimestamps: true`, `language: "ru"`, `model` не задавай. Ответ — в `audio/tts_new.json`, затем `heygen.py voice --response audio/tts_new.json --out audio` → `voice.wav`, `words.json`, `captions.json`. Прежняя озвучка уходит в `audio/old/`.
4. **Точка C** — дай файл и список рискованных мест с таймкодами: числа, бренды, разметка, омографы. Ошибку исправляй разметкой и озвучивай весь текст заново, не кусок.

Дальше — раскадровка (`stages/storyboard.md`), аватар — после неё.

## Человек в кадре — после раскадровки
Видео генерируй только там, где человек в кадре: сцены `avatar` и `overlay`, вместе около 30% озвучки. Обычно это хук, смысловые переходы и финал.
1. **Отрезки** — `heygen.py segments --folder .`: по одному на каждую сцену с человеком, id отрезка = id сцены. Граница попала внутрь слова — скрипт передвинет её в ближайшую паузу и поправит раскадровку. На бесплатном тарифе — не больше 3 таких сцен.
2. **План** — `heygen.py upload-list --segments avatar/segments.json --look <id образа> [--motion-prompt "…"] [--only s01,s05]`. Id образа — из `list_avatar_looks`. Больше 60% озвучки скрипт не пропустит; `--allow-long` — только по просьбе пользователя.
3. **Загрузка** — `create_asset_upload_batch` со списком из вывода → ответ в `avatar/upload_batch.json` → `heygen.py upload --batch avatar/upload_batch.json --segments avatar/segments.json` → `complete_asset_batch` → `get_asset_batch` до готовности.
4. **Генерация** — `create_video_from_avatar` на каждый отрезок: `avatarId`, `audioAssetId`, `engine` и `motionPrompt` из плана, `aspectRatio: "9:16"`, `resolution: "1080p"`, `outputFormat: "webm"` (прозрачный фон; образ не умеет — MP4). `script` и `voiceId` не передавай: звук готовый.
5. **Забрать** — `get_video` раз в 30 с до `completed` (дольше 20 мин — скажи статус и проверь позже), сразу `heygen.py clip --segments avatar/segments.json --id s01 --url <ссылка> --job <video_id>`: ссылка временная. `failed` — объясни `failure_message`, заново только после «да».
6. **Маски** — есть слова или картинки за человеком: после `clip` запусти `python scripts/mask.py --folder <папка ролика>` (`effects.md`).

- **Движок** — Avatar 6 Turbo, всегда передавай явно: без него HeyGen берёт дороже. У образа в `supported_api_engines` его нет — скажи до генерации и предложи другой образ или `--engine`. `heygen-avatar-6` — только по просьбе.
- **Живость** — разные `look` и `motion_prompt` у отрезков в `segments.json` (перекрывают `--look` и `--motion-prompt`); новый жест пробуй на коротком клипе.
- **Водяной знак** есть на бесплатном тарифе. «Без логотипа» не обещай, пока не посмотрел короткий клип.

## Проверка клипов
Скрипта для губ нет. Длину клипов сверяет `check_final.py` (`avatar_*`): не равна отрезку — губы разойдутся со звуком, проверь отрезок и нарезку. Застывший рот и губы не в такт ловят пользователь на точке D и проверяющий субагент (`tasks/watch-video.md`). Одинаковый сдвиг во всех клипах — ошибка в нарезке, а не в клипах, не перегенерируй; один клип явно не в такт — перегенерируй только его, после «да».
