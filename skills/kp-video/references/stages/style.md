# Визуальная система и бренд-кит (точка A1)

Что нужно: палитра, шрифты, логотип, подача аватара и субтитров, постоянные элементы серии. Всё хранится в `user/brand.json` и дальше берётся без вопросов, меняется только по просьбе.
- В `brand.json` есть `approved` (дата) — пользователь сам выбрал и сохранил стиль в приложении: это и есть «да»: отметь точку A1 (`progress.py point … A1 approved`), не переспрашивай.
- `brand.json` есть, `approved` нет — предложи сохранённую систему на подтверждение.
- Нет — выбор в приложении. По умолчанию стиль «Бордо»: #450D20, #79253F, #F3E8DC, #171315, акцент #FF496C.

## Выбор в приложении
HTML с нуля не пиши.
1. `python scripts/app.py --open --tab style --project <проект> --topic <тема>` (где открыть — `setup.md`, «Приложение»). Там «Бордо» и другие готовые стили, стили конкурентов из `research/styles.json`, текущий выбор и пример кадра, который меняется сразу.
2. Попроси выбрать, нажать «Сохранить стиль» и написать в чат. Приложение само пишет `user/brand.json` (с `approved`), в `user/user.md` — `Обращение`, `Кто в кадре`, `Аватар на экране`, `Правила удержания`, в `topic.md` — `Ритм монтажа`.
3. Пользователь вернулся — перечитай эти файлы. `approved` появилось или обновилось — отметь A1. Нет — он не нажал «Сохранить стиль».

Приложение не открылось или пользователю удобнее в чате — предложи 2–3 стиля одним списком (палитра пятью цветами, пара шрифтов, вид субтитров) и запиши выбор в `brand.json` сам.

Своя палитра или шрифты: впиши в `brand.json`, приложение покажет их первыми. Файл шрифта — в `<проект>/user/fonts/` и в `font_files`. Имя и подпись на плашке автора, текст концовки — тоже по просьбе в чате, в `kit`.

## Шрифты
- Предлагай несколькими наборами, только с кириллицей, молча не подменяй. Пара: узкий жирный гротеск и рукописный акцент; для графики — Montserrat и моноширинный. По умолчанию Oswald + Caveat + Montserrat + JetBrains Mono.
- С кириллицей в Google Fonts: Oswald, Russo One, Unbounded, Yanone Kaffeesatz, Tektur, Rubik Mono One, Caveat, Marck Script, Bad Script, Neucha, Pacifico, Montserrat, Manrope, Golos Text, Onest, JetBrains Mono, IBM Plex Mono, TikTok Sans, Google Sans, Roboto, Roboto Mono. Без неё: Bebas Neue, SignPainter, Lobster Two, Google Sans Flex. Каталог — https://fonts.google.com/?subset=cyrillic.
- Другой шрифт Google проверит `npm run sync`. Файл пользователя (`font_files`) он не проверяет: смотри кадры.

## brand.json
```json
{
  "palette": {"bg": "#171315", "primary": "#450D20", "secondary": "#79253F", "light": "#F3E8DC", "accent": "#FF496C"},
  "accent_approved": false,
  "fonts": {"display": "Oswald", "hand": "Caveat", "body": "Montserrat", "mono": "JetBrains Mono"},
  "font_files": {"display": "fonts/MyFont-Bold.ttf"},
  "logo": null, "avatar_look": "<id образа>", "voice_id": "<id голоса>",
  "kit": {"author_tag": {"enabled": true, "name": "Имя Фамилия", "role": "кто это"}}
}
```
`font_files` — только для своих файлов; имя семейства — в `fonts`. Пути — от `brand.json`.

**`kit` — бренд-кит серии**: `captions` (субтитры), `intro` и `outro` (заставка, концовка), `author_tag` (плашка автора), `transition` (фирменный переход), `avatar` (кадрирование). Пиши только отличия; все поля и значения по умолчанию — `assets/remotion-template/README.md`, «Бренд-кит». Заставка выключена: хук должен быть в первую секунду. Переопределить для одного ролика — `kit` в его записи `remotion/videos.json`.
