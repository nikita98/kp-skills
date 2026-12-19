# Публикация (точка F)

Только `out/final_vN.mp4` после точки E. Без «да» на предпросмотр ничего не выходит; «да» — на эту публикацию и эти площадки. Сервис ещё не подключён — `setup.md`, «Публикация».

1. **`publish/post.json`** — тексты под каждую площадку, из сценария и `brief.md`, без несогласованных CTA и ссылок. Пиши только нужные площадки.
```json
{"file": "out/final_v2.mp4", "service": "smmbox",
 "youtube": {"channel": "201", "title": "Серьги за 3 шага #shorts", "description": "…", "tags": ["серьги"],
             "privacy": "public", "category": "22", "made_for_kids": false},
 "instagram": {"channel": "101", "caption": "…", "share_to_feed": true, "thumb_offset_ms": 1500},
 "tiktok": {"channel": "301", "caption": "…", "privacy": "PUBLIC_TO_EVERYONE"}}
```
   - `channel` — id из `publish.py status`, нужен при нескольких аккаунтах площадки; постоянные — строка `Каналы публикации` в `brief.md`.
   - `service` — `buffer` или `smmbox`; без поля — SmmBox, если подключён, иначе Buffer.
   - Подписи Instagram и TikTok — до 2200 знаков, название YouTube — до 100. `youtube.privacy`: `public`, `unlisted`, `private`. `tiktok.privacy` (только SmmBox): `PUBLIC_TO_EVERYONE`, `MUTUAL_FOLLOW_FRIENDS`, `FOLLOWER_OF_CREATOR`, `SELF_ONLY`. `thumb_offset_ms` — кадр обложки (Buffer).
2. **Предпросмотр** — `python scripts/publish.py post --folder <папка ролика>`. Покажи: куда, от какого аккаунта, какие тексты; TikTok выходит публично сразу. Спроси «публикуем?».
3. **После «да»** — та же команда с `--go`. Ошибка одной площадки не останавливает другие (код 5). Повторный `--go` уже вышедшее не дублирует; заново — `--again` и отдельное «да».
4. **Через 1–2 мин** — `publish.py check --folder …`. «Опубликовано» говори только при `published`; ссылки — в `report.md`. Личный Instagram в Buffer приходит напоминанием: пользователь выкладывает сам.
5. Выложил вручную — попроси ссылку: `python scripts/results.py link --folder <папка ролика> --url <ссылка>`.
6. **Просмотры через 3–7 дней.** Скажи, что посмотришь их при следующем запуске и учтёшь в новых идеях (`stages/ideas.md`, «Свои результаты»). Умеешь ставить задачи по расписанию — предложи напоминание; не умеешь — не обещай.

**Первая публикация через SmmBox** не проверена на живом аккаунте: предложи закрытую — `"privacy": "private"` на YouTube и `"SELF_ONLY"` на TikTok — и посмотрите результат вместе.
