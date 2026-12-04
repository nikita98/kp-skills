# HeyGen: озвучка и аватар

Проверено по документации 30.11.2026 (developers.heygen.com, API v3). Перед первым использованием в проекте сверить с документацией: API меняется. Живые вызовы скриптом не проверялись (нужен ключ) — проверить на первом запуске.

## Доступ
- Ключ API: настройки HeyGen → API, переменная окружения `HEYGEN_API_KEY`. Заголовок `x-api-key`.
- Справка, откуда берутся кредиты: ключ API списывает свои кредиты отдельно от тарифа сайта (по README `heygen-com/skills`); MCP HeyGen (`https://mcp.heygen.com/mcp/v1/`, вход через OAuth) тратит кредиты тарифа сайта. Кредиты API покупаются отдельно от подписки сайта, бесплатных кредитов API с февраля 2026 нет (справка HeyGen, обновлена 09.11.2026); пользователя об этом предупреждают (решение 49). Скрипт суммы не считает и согласования не требует; при `insufficient_credit` (402) останавливается с подсказкой, где купить кредиты.
- Официальные скиллы `heygen-com/skills` (MIT) идут через Video Agent и не умеют аватар по готовому аудио — для нашего пути не подходят. Video Agent вместо монтажа не используем.
- Проверка без ключа: `heygen.py check` сообщает, чего не хватает, и завершается с кодом 1. `--dry-run` (probe, tts, avatar) и `segments` ключа не требуют; `tts --dry-run` до выбора хука показывает объём для каждого варианта, повтор хука в первом блоке — предупреждение.

## Голоса и аватары
- Свои голоса: `GET /v3/models/audio/voices?type=private` → `voice_id`, `mode` (instant / professional), `status` (нужен ACTIVE). Скрипт: `heygen.py voices`.
- Аватары: `GET /v3/avatars/looks?ownership=private` → `id` (это `avatar_id`), `avatar_type`, `preferred_orientation`, `supported_api_engines`. Скрипт: `heygen.py looks`.

## Озвучка (TTS)
`POST /v3/models/audio/tts` — https://developers.heygen.com/docs/reference/generate-model-speech (проверено 30.11.2026)
- Поля: `voice_id`, `text` (1–10 000 символов), `model` (`heygen-voice-1` по умолчанию; также `heygen-voice-1-turbo` — только instant, professional отклоняет; `heygen-voice-1-turbo-free`), `language` (`ru`, ISO 639-1 без региона), `with_timestamps`, `speed`, `expressiveness_boost`. Без `output_format` — WAV, моно, 44,1 кГц.
- `speed`: число 0,75–1,25, instant и professional.
- `expressiveness_boost`: число 0–1, **только instant-голоса**, для professional не передавать; при пропуске считается 1,0; не действует, если в тексте есть аудио-тег, кроме `[pause]`. Поля `expressiveness` в TTS нет — именно `expressiveness_boost`.
- Другие поля, которые мы не используем: `pitch_shift` (−4…4), `pitch_variance` (0,5–2), `seed` (0…4294967295, повтор best effort), `apply_text_normalization` (`auto`/`on`/`off`), `previous_request_ids`/`next_request_ids` (только instant).
- Ответ: `data.audio_url`, `data.duration`, `data.original_characters[]` и `data.original_words[]` (`text`, `start_time`, `end_time`, секунды).
- `pronunciation_dictionary` — словарь «термин → IPA» вида `"/ˈækmi/"`, до 100 записей, только instant-голоса; наш `pronunciation.json` другой формат (произносимый текст), поэтому произношение задаём разметкой `{видно|звучит}` в тексте.
- Ограничение: 30 запросов в минуту (проверить, нет ли его в актуальной документации).

Скрипт `heygen.py tts` собирает текст из выбранного хука и блоков, применяет разметку и словарь. С `--dry-run` показывает текст и параметры, ничего не отправляет. Без него сохраняет `voice.wav`, `tts_request.json`, `tts_response.json`, `words.json` (слова исходного текста с таймкодами, использованные `speed` и `expressiveness_boost`) и `captions.json`. Параметры: `--speed`, `--expressiveness` (в API это `expressiveness_boost`).

Если голос professional, скрипт (при наличии ключа) не передаёт `expressiveness_boost` и пишет об этом; режим голоса берётся из `GET /v3/models/audio/voices`.

### Проба голоса
До полной озвучки — короткие пробы одного абзаца с разными параметрами:
```
python heygen.py probe --script script/script_v1.json --voice <voice_id> --out audio --variants "speed=1.0,expr=1.0;speed=1.1,expr=0.6"
```
- Текст: блок сценария `--block N` (по умолчанию 1-й из `blocks[]`, без хука) или произвольный `--text`. Разметка и `--pron` применяются как в `tts`.
- `--variants`: варианты через `;`, параметры через `,`: `speed` (0,75–1,25), `expr` (0–1). По умолчанию два варианта: `speed=1.0,expr=1.0` и `speed=1.1,expr=0.6` — это отправная точка, а не рекомендация. Один вариант — один вызов TTS.
- Результат: `audio/probe_<n>.wav` и `audio/probe.json`. Пользователь слушает и называет номер.
- Полная озвучка с выбранной пробой: `heygen.py tts … --probe audio/probe.json --pick 2` (явные `--speed`/`--expressiveness` перекрывают пробу). В `probe.json` записывается `chosen`.
- Пробы с `expressiveness_boost` не имеют смысла для professional-голоса: там меняется только `speed`.

## Аватар по готовому аудио
1. Загрузка аудио: `POST /v3/assets` (multipart, поле `file`; WAV/MP3 до 50 МБ) → `data.asset_id`.
2. Создание: `POST /v3/videos` — https://developers.heygen.com/docs/reference/create-video (проверено 30.11.2026)
   `{"type": "avatar", "avatar_id": "<look id>", "audio_asset_id": "…", "aspect_ratio": "9:16", "resolution": "1080p"}`
   - `output_format: "webm"` — прозрачный фон, только у аватаров, обученных с отделением фона (matting); иначе ошибка «does not support webm output».
   - `engine`: объект `{"type": …}`: `avatar_iv` (по умолчанию), `avatar_v`, `avatar_iii`, `heygen-avatar-6` (есть и `heygen-avatar-6-turbo`); какие поддерживает аватар — `supported_api_engines`. Скрипт передаёт `{"type": <engine>}`.
   - `motion_prompt` (строка, жесты и движение текстом; отдельного поля «жесты» нет): photo-аватары — с `avatar_iv` и `avatar_v`; video-аватары — **только** с `engine.type = avatar_v`, на `avatar_iv` по умолчанию отклоняется; photo-аватар на `avatar_v` отклоняется, если у группы нет animation reference; `avatar_iii` не поддерживает. Для `heygen-avatar-6` в описании поля не упомянут — проверить; там есть своё `engine.motion_expressiveness` (`default`/`less`), скриптом не задаётся.
   - `expressiveness` (`high`/`medium`/`low`) — другое поле: только photo-аватары и только `avatar_iv`; скриптом не задаётся.
   - Аудио до 10 минут. Аватар — 25 кадров/с; ролик — 30: на стыках сверяем длительность.
   - `resolution`: `720p` (по умолчанию в API), `1080p`, `4k` (только Avatar III digital twin и studio). В описании Avatar 6 упомянуто `2k`, которого нет в enum — проверить. На тарифе Creator через OAuth/MCP потолок 1080p; на бесплатном — 720p.
3. Статус: `GET /v3/videos/{video_id}` → `data.status` (pending / processing / completed / failed), `data.video_url` (ссылка временная), `failure_message`.

Скрипт: `heygen.py avatar --segments avatar/segments.json --look <id> [--motion-prompt "…"] [--engine avatar_v] [--webm] [--only v1,v3] [--dry-run]` — загружает отрезки, ждёт, скачивает клипы, пишет их длительность в `segments.json`. `--dry-run` показывает образ, engine и `motion_prompt` каждого клипа, ничего не отправляет.

### Образы и жесты по отрезкам
- В `segments.json` у отрезка можно задать `look` (id образа), `motion_prompt` и `engine`. Они перекрывают `--look`, `--motion-prompt` и `--engine`. Если ни `look`, ни `--look` не заданы — ошибка до отправки.
- Разные образы на разных отрезках — способ менять кадр и одежду между отрезками; образ должен поддерживать выбранный engine (`supported_api_engines`, см. `heygen.py looks`).
- `motion_prompt` с video-аватаром требует `engine: "avatar_v"`: скрипт предупреждает, если указано иное. Действие `motion_prompt` на практике (насколько слушается текст) — проверить на коротком клипе.

## Логотип HeyGen
Документация API не описывает водяной знак на платных тарифах. Бесплатный тариф сайта — видео с водяным знаком. Перед обещанием «без логотипа» — сделать один короткий клип и посмотреть.

## Ошибки
Формат: `{"error": {"code", "message", "param", "request_id"}}`. Частые: `insufficient_credit` (402) — нет кредитов API; `rate_limit_exceeded` (429); `avatar_not_found`, `voice_not_found` (404); `voice_not_ready` (409).
