# HeyGen: озвучка и аватар через коннектор

HeyGen работает только через коннектор (MCP `https://mcp.heygen.com/mcp/v1/`, вход OAuth в браузере). Ключ API не нужен; тратятся кредиты подписки HeyGen. Подключение — `setup.md`, карточка HeyGen. Сетевые вызовы делает агент инструментами коннектора; `scripts/heygen.py` готовит текст, разбирает ответы, режет аудио и загружает файлы по выданным ссылкам — сам к HeyGen не обращается.

Сверено по описаниям инструментов коннектора 12.12.2026. Форма ответов (имена полей) скриптом берётся в нескольких написаниях; живой прогон через коннектор — проверить на первом ролике и поправить этот файл.

## Правила коннектора
- Инструменты, которые создают озвучку, видео или загрузку, после ошибки или таймаута не вызывай повторно без вопроса пользователю. Исключение — одна повторная попытка после 429 «free capacity is full» (retryable).
- Видео в процессе — `get_video` раз в 30 с; не готово за 20 мин — скажи статус и проверь позже. Новое создание для проверки статуса не вызывай.
- Файлы в HeyGen — только по `asset_id` или публичной https-ссылке, не локальным путём.
- Ответ каждого инструмента, который нужен скрипту, сохраняй в файл целиком, как пришёл (JSON), — имена файлов ниже.

## Голоса и образы
- Свои голоса: `list_voices` с `type: private` → `voice_id`, режим (instant / professional), статус (нужен ACTIVE).
- Образы аватара: `list_avatar_looks` (или `show_avatars` в клиенте с виджетами) → id образа — это `avatarId`.
- Клон голоса: `clone_voice` — только с согласия владельца голоса; обычно пользователь создаёт клон сам на сайте.

## Озвучка — `create_speech`
- Параметры: `voiceId`, `text` (до 10 000 символов), `withTimestamps: true` (таймкоды слов и символов — для субтитров), `language: "ru"`, `speed` 0,75–1,25, `expressivenessBoost` 0–1 (только instant-голоса; для professional не передавать). `model` не задавай — сервер выбирает по тарифу. Ответ — ссылка на аудио (WAV) и длительность.
- `create_speech_without_player` — то же без плеера в чате: для проб и когда плеер не нужен.
- Произношение задаём разметкой `{видно|звучит}` в тексте сценария (`formats.md`); `pronunciationDictionary` (IPA) не используем.

Порядок:
```
python heygen.py text --script script/script_v1.json --out audio [--pron ../../../../pronunciation.json] [--probe audio/probe.json --pick 2] [--professional]
```
— пишет `audio/tts_text.txt` (текст для голоса — передай в `text` дословно) и `audio/tts_next.json`, печатает параметры. До выбора хука печатает объём каждого варианта и ничего не пишет; повтор хука в первом блоке — ошибка.
Ответ `create_speech` сохрани в `audio/tts_new.json`, затем:
```
python heygen.py voice --response audio/tts_new.json --out audio
```
— скачивает аудио в `voice.wav`, пишет `words.json` (слова сценария с таймкодами), `captions.json`, `tts_request.json`, `tts_response.json`. Прежняя озвучка уходит в `audio/old/<время>/`.

### Проба голоса
До полной озвучки — короткие пробы одного абзаца с разными параметрами:
1. `python heygen.py text --script script/script_v1.json --block 1` — текст абзаца (или `--text "…"`).
2. На каждый вариант — `create_speech_without_player` с этим текстом и своими `speed` / `expressivenessBoost` (отправная точка: `1.0 / 1.0` и `1.1 / 0.6`), ответ — `audio/probe_<n>.json`.
3. `python heygen.py probe-save --response audio/probe_<n>.json --n <n> --speed <…> --expressiveness <…>` → `audio/probe_<n>.wav`, `audio/probe.json`.
4. Пользователь слушает и называет номер; полная озвучка — `heygen.py text … --probe audio/probe.json --pick <n>`. `voice` записывает выбор в `probe.json`.

## Аватар по готовому аудио
1. Отрезки: `python heygen.py segments --words audio/words.json --audio audio/voice.wav --ranges 0-3.4,21-24.5,40-end --out avatar` → `avatar/v1.wav…`, `avatar/segments.json`.
2. `python heygen.py upload-list --segments avatar/segments.json --look <id> [--motion-prompt "…"] [--engine …] [--only v1,v3]` — список файлов для загрузки и план клипов. Отказывает, если отрезки длиннее 60% озвучки (`--allow-long` — только по просьбе пользователя).
3. `create_asset_upload_batch` со списком `files` из вывода; ответ — `avatar/upload_batch.json`.
4. `python heygen.py upload --batch avatar/upload_batch.json --segments avatar/segments.json` — PUT каждого файла по его `upload_url` с заголовками из ответа, `asset_id` — в `segments.json`.
5. `complete_asset_batch` (batchId из ответа шага 3), `get_asset_batch` до готовности файлов.
6. `create_video_from_avatar` на каждый отрезок: `avatarId`, `audioAssetId` из `segments.json`, `aspectRatio: "9:16"`, `resolution: "1080p"`; `outputFormat: "webm"` — прозрачный фон (только у аватаров с отделением фона, иначе MP4); `motionPrompt` — жесты текстом; `engine` — всегда из плана `upload-list`, по умолчанию `{"type": "heygen-avatar-6-turbo"}` (Avatar 6 Turbo): без него HeyGen берёт другой движок и тратит больше кредитов. Если в ответе `list_avatar_looks` у образа есть `supported_api_engines` и Turbo там нет — до генерации скажи об этом пользователю и предложи другой образ или движок из списка (`upload-list --engine <type>`). `heygen-avatar-6` — дороже, только по просьбе. Звук аватара — готовое аудио, `script` и `voiceId` не передавай.
7. `get_video` каждые 30 с до `completed`; ссылка временная — сразу `python heygen.py clip --segments avatar/segments.json --id v1 --url <ссылка> --job <video_id>`: скачивает клип, пишет его длительность в `segments.json`.

Аватар — 25 кадров/с, ролик — 30: на стыках сверяем длительность (`qa.py`).

### Образы и жесты по отрезкам
- В `segments.json` у отрезка можно задать `look`, `motion_prompt` и `engine` — они перекрывают `--look`, `--motion-prompt`, `--engine` в `upload-list`. Ни `look`, ни `--look` — ошибка.
- Разные образы на разных отрезках — способ менять кадр и одежду между отрезками.
- `motionPrompt` на Avatar 6 перекрывает `motionExpressiveness` (`default` / `less`); Avatar III его игнорирует. Насколько слушается текст — проверить на коротком клипе.

## Логотип HeyGen
Бесплатный тариф — видео с водяным знаком. Перед обещанием «без логотипа» — сделать один короткий клип и посмотреть.

## Ошибки
- Кредиты или тариф (`plan_upgrade_required`, нехватка кредитов) — окончательно: скажи пользователю, не повторяй.
- 429 лимита дня Turbo Free — до сброса лимита, не повторяй; 429 «free capacity is full» — одна повторная попытка с паузой.
- Видео `failed` — объясни `failure_message`, заново не создавай без «да».
