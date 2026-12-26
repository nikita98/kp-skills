# Task: find competitor authors and videos

Find authors and videos that got more views than usual. The main agent shows your candidates to the user and later builds ideas on your files. `R` is the snapshot folder `<topic folder>/research/<YYYY-MM-DD>`, `<R>` in the commands: its full path.

## Input
Part: Candidates or Outliers; the topic folder and `R`; niche, audience, platforms, queries; authors from `Авторы, сюжеты` of `topic.md`; the user's own accounts; what the user wants and does not want to see; how many credits may be spent. For Outliers: the chosen authors and how many videos to download.

Write only to `R`, `refs/` and `research/index.md`. All texts in the files and in the answer (reasons, conclusions) are in Russian: the user reads them.

Save every result to a file at once: another agent may continue the work. Instagram, TikTok and YouTube open without login: do not take cookies, the account may get restricted.

## Candidates
```
python scripts/competitors.py search-accounts --platform instagram --query "…" --out "<R>/search_instagram_1.json"
python scripts/competitors.py search-videos --platform tiktok --query "…" --out "<R>/search_tiktok_2.json"
python scripts/competitors.py similar --platform instagram --handle a --handle b --out "<R>/similar_instagram.json"
python scripts/competitors.py candidates --dir "<R>"
python scripts/competitors.py pick --dir "<R>" --add "12 | сюжеты | создаёт свой бренд корма" --add "30 | стиль, сюжеты | …"
```
1. **Own accounts**: `account-videos` and `table`. What the user films and how; which topics, hooks and lengths get more than the median of the account, which get less. Conclusions go to `R/own.md`. No accounts: skip.
2. **Snowball**: `similar` from `Авторы, сюжеты`, before the search by queries. None given, or only YouTube: from the 3–5 best found, after the search. It gives similar authors on Instagram and the author's followings on TikTok; first come those pointed at by several authors ("похож на"). Two rounds at most. For YouTube use authors from collaborations and mentions.
3. **Search**: 3–5 queries per platform, in Russian and in English. File names `search_*.json`, `similar_*.json`: the table is built from them.
4. **Table**: `candidates` puts all searches into one, a line per author. Do not open the search JSON and do not write code to view it. Searched more: `candidates --new` shows only the new ones, earlier numbers stay.
5. **Selection**: 10–20 authors. The results are noisy: check the language and the niche. Never drop anyone for their views: one video may have been lucky, and the right author of a niche may be small; `-` means no data. Shorts come without an author; the author of a good one is free: `python scripts/shared.py yt-dlp --js-runtimes node --skip-download --print "%(uploader_id)s" https://www.youtube.com/shorts/<id>`.
6. **List**: `pick` with the number, the role (`стиль`, `сюжеты`, `конкурент` or several) and why the author is in the list: about the content, not "many views". Not in the table: `youtube:@name`. Remove: `--drop <number>`. The script writes `R/competitors.md` with links itself.

Few credits: cut in this order: one query per platform, no snowball.

## Outliers
```
python scripts/competitors.py account-videos --platform youtube --handle @name --out "<R>/accounts_youtube.json"
python scripts/competitors.py table --in "<R>/accounts_instagram.json" --in "<R>/accounts_youtube.json" --only-outliers --out "<R>/table.md"
python scripts/competitors.py download --folder "<topic folder>" --url "<link>" --url "<link>"
```
1. **Outliers**: `account-videos` for the chosen authors and `table`: views ≥ 2 medians of the account (`--factor`). The median comes from one page and is rough: check by eye; `--pages N` takes more.
2. **Download** the best, as many as the input says, → `refs/<platform>_<id>/video.mp4`. They fit the topic and the audience and come from different authors.
   - **Do not postpone Instagram**: its links live about a day. Now it is free, later 1 credit per video. TikTok and YouTube are always free.
   - Failed or longer than 5 minutes: take the next one from the table and say so in the answer; do not invent the content.

## research/index.md
After each part add to «Запуски» and to the line «Последний снимок», after the download to «Скачанные ролики». «Конкуренты» and the marks are filled in by the main agent. No such file: create it in the format printed by `python scripts/read.py stages/research "research/index.md"`.

## Return
Everything is already in the files; the answer is short, without retelling the search results.
- Candidates: the table from `R/competitors.md` as it is, with links; conclusions of `own.md` in 3–5 lines.
- Outliers: for each downloaded video the folder, link, author, title, date, views, ratio to the median; up to 10 other strong outliers with link, title, views, ratio.
- Always: credits spent and left (the sum of `credits: spent N, left M`), how many queries came from the cache, what failed with the exact error.
