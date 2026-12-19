# Визуальная система и бренд-кит (точка A1)

Что нужно: палитра, шрифты, логотип, подача аватара и субтитров, постоянные элементы серии. Всё хранится в `brand.json` и дальше берётся без вопросов, меняется только по просьбе.
- `brand.json` уже есть — предложи сохранённую систему на подтверждение.
- Нет — страница настроек. По умолчанию стиль «Бордо»: #450D20, #79253F, #F3E8DC, #171315; светящийся акцент #FF496C — только по согласованию.

## Страница настроек
HTML с нуля не пиши.
1. `python scripts/setup_page.py prepare --project <проект> --topic <тема> --hook "<хук>"` собирает страницу в `<проект>/setup/`: «Бордо», стили конкурентов из `research/styles.json`, текущий выбор. Открой её: `python -m http.server 8770 --directory <проект>/setup`. Превью 9:16 меняется сразу.
2. Есть свой браузер — пользователь выбирает и жмёт «Готово», ты читаешь `#kp-settings` (`data-ready="1"`) или `window.kpSettings`. Нет — он жмёт «Готово», «Скопировать» и вставляет текст в чат. Страницу открыть негде — предложи в чате 2–3 стиля одним списком (палитра пятью цветами, пара шрифтов, вид субтитров).
3. `python scripts/setup_page.py apply --project <проект> --settings <файл или ->` (JSON с `kp_settings: 1`) раскладывает выбор по `brand.json`, `brief.md` и `topic.md`. Это и есть ответ по точке A1. Что осталось пустым и нужно этапу — спроси одним сообщением.

Своя палитра или шрифты: впиши в `brand.json` до `prepare` — страница покажет их первыми; или пользователь выберет «Своя» и «Свои» на странице. `НЕТ ФАЙЛА ШРИФТА` после `apply` — попроси файл и положи в `<проект>/fonts/`.

`Скиллы Remotion: да` (официальные `remotion-dev/skills`, выбор на странице) — один раз на проект `npx remotion skills add` в `<проект>/remotion/`; для нестандартных сцен. При расхождении главнее наш шаблон.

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
