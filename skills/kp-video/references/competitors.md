# Поиск конкурентов по данным площадок

Скрипт: `scripts/competitors.py` (Python 3.10+, только stdlib). На Windows — `python`, на macOS — `python3`. Результат сравнения сервисов: `bench/results/kp-competitors/2026-11-30/summary.md`.

## Какой сервис и почему

- **ScrapeCreators** — основной. Один ключ в заголовке `x-api-key`, синхронный ответ за 3–15 с, 1 кредит за запрос, Instagram, TikTok и YouTube в одном API. Возвращает просмотры и даты роликов.
- **YouTube Data API v3** — для YouTube, если у пользователя есть ключ `YOUTUBE_API_KEY`: бесплатно, без расхода кредитов ScrapeCreators, точные просмотры, лайки и даты. Ключ проверяется одним запросом (1 единица квоты) перед работой: если Google отказал (403, квота, неверный ключ), скрипт пишет причину и идёт дальше без ключа — в бесплатном режиме через yt-dlp, в платном через ScrapeCreators. То же, если квота кончилась посреди команды (поиск стоит 100 единиц из 10 000 в сутки): команда сама повторяется без ключа. Ответ `403 ACCESS_DENIED Permission denied on the service` при включённом API — в ограничениях ключа выбран другой API (01.12.2026 у владельца был Analytics Hub API); исправление — `setup.md`, карточка YouTube. У ScrapeCreators поиск Shorts с `sortBy=popular` пуст — скрипт берёт выдачу по релевантности и сортирует по просмотрам сам.
- **YouTube без ключа (yt-dlp)** — бесплатный режим без `YOUTUBE_API_KEY`, а в платном — если нет ни одного ключа. `search-videos` — два поиска yt-dlp (запрос и запрос с `#shorts`: первый находит залетевшие, второй — больше Shorts), ролики до 180 с, сортировка по просмотрам; дата — примерная, из «3 года назад» на странице (`date_approx: true`, в таблице «≈»). `search-accounts` — поиск каналов (подписчики есть). `account-videos` — вкладка Shorts канала, 30 роликов на страницу, новые первыми: просмотры округлены, как на странице (21 тыс.), дат нет. Нет канала или Shorts — пустой список и предупреждение. Проверено 06.12.2026 из облачной среды: все три команды, таблица, переход с ключа на yt-dlp при отказе Google (на подставном API). Ключ YouTube — по желанию: с ним точнее цифры и даты.
- **Бесплатный режим** — `competitors.py --free <команда>` (флаг перед командой; или переменная `KP_FREE_SEARCH=1`): только YouTube — через API по ключу или через yt-dlp без ключа; ScrapeCreators не вызывается ни разу; `--platform instagram|tiktok` — ошибка, а не переход на ScrapeCreators. Платный поиск лучше (Instagram и TikTok, больше роликов, точные даты); что выбрать — решает пользователь (`research.md`).
- Popsters и LiveDune не подходят: у Popsters нет API, у LiveDune API на тарифе Agency.

## Ключи

Скрипт читает ключи из окружения или из `.env` (`--env путь`; по умолчанию `.env` в текущей папке). Ключи не печатаются и не пишутся в файлы результатов. Файл `.env` не коммитить. Какие ключи есть, без значений: `python scripts/keys.py --project <проект> --stage research` — перед исследованием (`rules.md`).

```
SCRAPECREATORS_API_KEY=...
YOUTUBE_API_KEY=...        # необязательно
```

- **ScrapeCreators:** регистрация на https://app.scrapecreators.com, ключ в личном кабинете (шаги и образец сообщения пользователю — `setup.md`, карточка ScrapeCreators). Нет ключа — предложи подключить до поиска, а не ищи вместо этого браузером (`research.md`). 100 кредитов при регистрации без карты (проверено 30.11.2026: баланс 100; документация сумму не называет — перед работой запусти `credits`). Баланс — `python scripts/competitors.py credits` (кредиты не тратит).
- **YouTube Data API:** Google Cloud Console (console.cloud.google.com) → создать проект → «APIs & Services» → «Library» → включить «YouTube Data API v3» → «Credentials» → «Create credentials» → «API key» → ограничить ключ API «YouTube Data API v3». Скрипт отправляет ключ в заголовке `x-goog-api-key`.

## Лимиты и цены (проверено 30.11.2026)

| Сервис | Бесплатно | Стоимость |
|---|---|---|
| ScrapeCreators | 100 кредитов, разово | 1 кредит за запрос (в этом тесте все 17 запросов — по 1); платно: пакет $47 за 25 000 кредитов по данным сайта, не проверялось на странице оплаты. Источник: docs.scrapecreators.com |
| YouTube Data API | 10 000 единиц в сутки на все методы, кроме `search.list`; у `search.list` отдельный лимит 100 вызовов в сутки | по документации `search.list` стоит 1 единицу за вызов, `videos.list`, `channels.list`, `playlistItems.list` — по 1. README `kirbah/mcp-youtube` пишет 100 единиц за поиск — устарело или иная схема; ориентируйся на developers.google.com/youtube/v3/determine_quota_cost |

MCP `kirbah/mcp-youtube` (MIT): инструменты `searchVideos`, `getVideoDetails`, `getChannelStatistics`, `getChannelTopVideos`, `getTranscripts` и др. Нужен `YOUTUBE_API_KEY`; транскрипты работают без ключа; `findConsistentOutlierChannels` требует MongoDB. Для скилла не нужен: скрипт делает то же напрямую. Живьём не проверялся.

## Команды

Все команды печатают JSON; `--out файл` пишет в файл. Каждый запрос ScrapeCreators — 1 кредит; тот же запрос в течение 72 ч берётся из кэша `~/.kp-video/cache/scrapecreators/` бесплатно (в ответе `from_cache`; свежие данные — `--refresh` перед командой, другой срок — `--cache-hours`). Называя пользователю число кредитов, вычти повторы. Ролик, уже скачанный в другой теме проекта, `download` копирует оттуда. Результат каждого вызова сохраняй в папку снимка темы `topics/<тема>/research/<ГГГГ-ММ-ДД>/` (`formats.md`) — выдача на экране теряется. Команды ниже — из папки темы; `R` — папка снимка, например `research/2026-12-03`.

```
python scripts/competitors.py credits
python scripts/competitors.py search-accounts --platform instagram --query "нейросети для контента" --out R/search_instagram_1.json
python scripts/competitors.py search-accounts --platform tiktok --query "нейросети контент" --out R/search_tiktok_1.json
python scripts/competitors.py search-accounts --platform youtube --query "нейросети для контента" --out R/search_youtube_1.json
python scripts/competitors.py search-videos --platform tiktok --query "автоматизация контента нейросети" --out R/search_tiktok_2.json
python scripts/competitors.py search-videos --platform instagram --query "нейросети для рилс" --out R/search_instagram_2.json
python scripts/competitors.py similar --platform instagram --handle oireels --handle other.account --out R/similar_instagram.json
python scripts/competitors.py account-videos --platform instagram --handle oireels --handle other.account --out R/accounts.json
python scripts/competitors.py account-videos --platform tiktok --handle neirostroy67 --pages 2 --out R/accounts_tiktok.json
python scripts/competitors.py account-videos --platform youtube --handle @name --out R/accounts_youtube.json
python scripts/competitors.py table --in R/accounts.json --in R/accounts_tiktok.json --only-outliers --out R/table.md
```

- `similar` — снежный ком: 1 запрос на автора. Instagram — `edge_related_profiles` профиля (есть не у каждого аккаунта, без числа подписчиков), TikTok — первая страница подписок автора (`user/following`). `near` — от кого найден, `no_data` — у кого площадка ничего не отдала. Поля сверены с docs.scrapecreators.com 12.12.2026, живой запрос не делался — проверить на первом исследовании.
- `--factor` (по умолчанию 2): выброс — ролик с просмотрами ≥ медиана просмотров аккаунта × factor. Медиана считается по загруженным роликам (одна страница: Instagram ≈ 12, TikTok ≈ 10, YouTube ≈ 48 Shorts); `--pages N` берёт больше (N запросов на аккаунт).
- Сколько приходит за запрос (30.11.2026): поиск аккаунтов — Instagram ≈ 5, TikTok ≈ 30, YouTube ≈ 20 каналов; поиск роликов — Instagram ≈ 10, TikTok ≈ 30, YouTube ≈ 25 Shorts (без канала и даты). `--limit` только обрезает выдачу.
- Схема работы: `search-accounts` и `search-videos` (по 3–5 запросов на площадку) → `similar` (снежный ком) от авторов с сюжетами, которых указал пользователь, — тогда до поиска по запросам, а без них от 3–5 лучших найденных → таблица кандидатов пользователю → его выбор → `competitors.md` в папке снимка → `account-videos` для 10–20 аккаунтов → `table --only-outliers` → разбор лучших роликов. После каждого шага — запись в `research/index.md`.


## Скачивание
Команда одна для всех площадок, без входа в аккаунты, из папки темы:
```
python scripts/competitors.py download --url <ссылка> [--url <ссылка> …]
```
Ролик — в `refs/<площадка>_<id>/video.mp4`; уже скачан — пропускает. Печатает для каждого: файл, качество, кредиты или причину отказа и что делать. Коды: 0 — всё скачано, 2 — часть или ничего.

| Площадка | Чем скачивает | Цена |
|---|---|---|
| Instagram | прямая ссылка на файл. `search-videos` и `account-videos` с `--out` сами складывают ссылки в `video_links.json` рядом с результатом, `download` находит их в `research/*/` | 0 кредитов, пока ссылка жива (около суток); умерла или ролика нет в результатах — 1 кредит за ролик |
| TikTok | yt-dlp | бесплатно |
| YouTube | yt-dlp; просит подтвердить, что ты не робот, — скрипт ждёт и повторяет дважды | бесплатно |

- **Instagram скачивай в тот же заход, что и поиск.** Отложил на завтра — платишь за каждый ролик отдельно: 20 роликов — 20 кредитов вместо 0.
- yt-dlp для Instagram не используй: 13.12.2026 через VPN площадка ответила «слишком много запросов» (429) на третьем ролике.
- Без входа проверено 13.12.2026 через VPN (Сингапур): TikTok — 144 ролика из 150 за час с паузами от 1 до 11 с, блокировки нет, шесть неудач у одного автора (видео в посте нет, похоже на фотопосты); качество — 1080×1920 у четверти, 720×1280 и 576×1024 у остальных. YouTube Shorts — 38 из 40, почти все 1080×1920, два раза «подтвердите, что вы не робот», следующий ролик качался нормально. Instagram по прямым ссылкам — 12 из 12, 720×1280.
- Ролик TikTok или YouTube качается дольше 5 минут — скрипт его пропускает; повторный запуск продолжит с того же места, но проще взять следующий из таблицы.
- В аккаунты не входи, cookies не бери, пользователя об этом не проси.

## Разбор лучших роликов (yt-dlp)

yt-dlp — в общем окружении скилла, один раз на компьютер (`yt-dlp[default,curl-cffi]`; `curl-cffi` — для сайтов, где нужна подмена браузера). Запуск: `python scripts/shared.py yt-dlp <аргументы>` — при первом вызове сам ставит yt-dlp, обычно его уже поставил установщик скилла. Отдельно через pip не ставь. Проверка: `python scripts/shared.py yt-dlp --version` (03.12.2026 — 2026.11.23).

Ролик — в папку `refs/<площадка>_<id>/` темы (`<id>` — номер ролика из ссылки: TikTok `/video/<id>`, Instagram `/reel/<id>`, YouTube `/shorts/<id>`). Есть такая папка — ролик уже скачан, повторно не качай. Само видео — `competitors.py download` (выше). Субтитры TikTok и YouTube и кадры — командами ниже, из папки темы; `D` — папка ролика. У Instagram субтитров нет: текст — `transcribe.py`.

```
python scripts/shared.py yt-dlp --js-runtimes node --skip-download --write-subs --write-auto-subs --sub-langs "ru,ru-orig" -o "D/video" URL
ffmpeg -i D/video.mp4 -vf "fps=1/1.5,scale=-2:540" D/frames/%03d.jpg
```

Если умеешь смотреть видео со звуком — посмотри ролик целиком в дополнение к кадрам и тексту: хук в первые 3 с, подача и интонация, текст на экране, смена планов, музыка и звуки. Кадры и субтитры всё равно сохрани: по ним работают `rhythm.py` и раскадровка, и их читает любой агент.

Затем `meta.json` в папке ролика (`formats.md`): ссылка, автор, дата, просмотры на дату снимка (из `accounts.json` или `video.info.json`), качество; строка в `research/index.md`, «Скачанные ролики». Скачанное не удаляй.

- `--js-runtimes node`: YouTube без JS-среды отдаёт не все форматы и пишет предупреждение; по умолчанию yt-dlp ищет только deno, Node 20+ у нас уже есть.
- Субтитры — одним языком за запрос: несколько языков подряд YouTube режет ошибкой 429 (проверено 01.12.2026). Нет русских — повтори с `en,en-orig`. Шаблон `ru.*` не использовать: он тянет автопереводы (`ru-en`) и ловит 429.
- Субтитры оставляй в `.vtt`, без `--convert-subs srt`: в автосубтитрах YouTube есть время каждого слова, `rhythm.py` раскладывает слова по планам без повторов; в `.srt` оно теряется.
- `-S "res:1080,vcodec:h264"` предпочитает разрешение: если H.264 есть только в 540p, yt-dlp возьмёт H.265 720p (TikTok, 03.12.2026). Кадры и ритм ffmpeg снимает из обоих.
- Скачивай сразу, не спрашивая заранее про VPN: у пользователя он может быть уже включён. `Your IP address is blocked from accessing this post` (TikTok из РФ без VPN) — скажи, что нужен VPN, и предложи повторить после включения. Не скачалось — так и напиши в `research.md`, содержание не выдумывай. Кадры — `references/qa.md`, «Кадры».

## Формат `research.md`

Файл `research/<дата>/research.md` темы. Таблица выбросов (строки из `table`), затем разбор по каждому ролику.

```
| Аккаунт | Ссылка | Дата | Просмотры | Медиана аккаунта | Кратность |
|---|---|---|---|---|---|
| oireels (instagram) | https://www.instagram.com/reel/... | 2025-07-05 | 449 221 | 1 357 | x331.0 |
```

Под таблицей по каждому ролику: папка `refs/…`, хук дословно, структура по секундам, приёмы, 2–4 таймкода заметных моментов для пользователя, гипотеза «почему сработало» (отдельно от фактов). Нет данных — «нет данных».

## Ограничения

- Бесплатные 100 кредитов ScrapeCreators разовые: ≈ 17 запросов ушло на весь тест сравнения. Не гоняй `--pages` без нужды.
- Выдача по ключевым словам шумная, много мелких и нерелевантных аккаунтов; проверяй язык и нишу.
- Поиск аккаунтов Instagram возвращает около 5 профилей, подписчики не у всех (`null`).
- Поиск YouTube Shorts через ScrapeCreators не возвращает канал и дату (с `YOUTUBE_API_KEY` они есть).
- Медиана по одной странице — грубая оценка; выбросы проверь глазами.
- Режим YouTube Data API в скрипте не проверялся вживую (нет ключа).
- Просмотры — снимок на момент запроса; у части роликов `null`.
