# Study Database

High-school subject titles by country — a small, sourced SQLite database.

**Scope:** secondary education only (lower and upper secondary, roughly ages 11–18).
Subject and course **titles**, not lessons, syllabi, standards or exams.
Every row cites the page or document it came from.

## What's here

| Path | What it is |
|---|---|
| `dist/study.db` | SQLite database: `countries` + `subjects` |
| `data/subjects.csv` | the source of truth (plain CSV, one row per subject) |
| `dist/countries.csv` | coverage per country |
| `dist/study.json` | the same data as JSON |
| `dist/lifeos.sql` | MariaDB dump in the LIFE-OS curriculum schema |
| `dist/lifeos-countries.json` | country coverage with LIFE-OS display aliases |
| `build.py` | validates the CSV and rebuilds `dist/` |

Current size: **220 KB** — 1,245 subject rows across **82 of 195 countries**.

## Use it

```sh
sqlite3 dist/study.db
```

```sql
-- every upper-secondary subject recorded for Japan
SELECT title_local, title_en, is_core
FROM subjects WHERE iso2 = 'JP' AND level = 'upper_secondary';

-- countries with at least one subject titled like physics
SELECT DISTINCT c.name
FROM subjects s JOIN countries c USING (iso2)
WHERE s.title_local LIKE '%physics%';

-- coverage per country, biggest first
SELECT name, subject_count FROM countries ORDER BY subject_count DESC;
```

The `subjects` table:

| column | meaning |
|---|---|
| `iso2` | country code (ISO 3166-1 alpha-2) |
| `jurisdiction` | subnational system or board when relevant (`England`, `CBSE`, `Ontario`); empty for national curricula |
| `level` | `lower_secondary`, `upper_secondary`, or `secondary` when the source doesn't split them |
| `track` | track the subject belongs to (`science`, `vocational`, …), empty if none named |
| `title_local` | title as the source writes it |
| `title_en` | English title |
| `is_core` | `1` core/compulsory, `0` elective, `NULL` unknown |
| `source_url` | the page/document the title was taken from |
| `source_type` | `official` (ministry/curriculum authority) or `encyclopedia` (Wikipedia) |
| `retrieved` | date the source was read (`YYYY-MM-DD`) |

## Coverage is honest, not complete

82 countries have at least one sourced title. The rest have zero rows —
they are still in the `countries` table, so the gaps are visible. Nothing is
filled in from memory.

Two source tiers:

- **`official`** — ministry, curriculum authority or examination board.
  16 countries so far.
- **`encyclopedia`** — the English Wikipedia article on education in that country.
  Every extracted title was checked to appear verbatim in the cited article on
  the retrieval date. Good starting points, not a guarantee of current policy.

Federal systems (US, Germany, India, Canada, Australia, UK, …) have no single
national curriculum. Rows are recorded per jurisdiction where a source existed.

See [`docs/methodology.md`](docs/methodology.md) for the extraction rules and
known limitations.

## Rebuild

```sh
python3 build.py     # stdlib only, no dependencies
```

It validates ISO codes, enums, URLs and duplicates, then writes `dist/study.db`,
`dist/study.json` and `dist/countries.csv`.

## LIFE-OS export

`dist/lifeos.sql` targets the standalone database that LIFE-OS reads through
`CURRICULUM_DB_NAME`. It uses the app's `countries → grades → subjects → lessons`
schema:

- `countries` and `country_aliases` map the dataset's ISO codes to display names
  used by LIFE-OS.
- `grades` are the three broad stages present in the CSV: `Lower secondary`,
  `Upper secondary`, and `Secondary`.
- `subjects` use `title_en` when present, otherwise `title_local`.
- `lessons` is deliberately **empty**. This dataset has subject titles, not
  lesson titles; LIFE-OS imports the subject list and the user adds topics.

Load it on the app server:

```sh
mysql -u root < dist/lifeos.sql
```

Then point LIFE-OS at it:

```env
CURRICULUM_DB_NAME=study-database
```

Grant the app user read access:

```sql
GRANT SELECT ON `study-database`.* TO 'lifeos'@'localhost';
```

The app falls back to the country's education level when the user's exact
grade name does not match a catalogue grade, so `Grade 11` can import
`Upper secondary`. A country with no subject rows imports nothing.

`dist/lifeos-countries.json` is the same coverage data with the aliases, for a
country picker or a public coverage page.

## Add a country

1. Find an official curriculum page or document that names secondary subjects.
2. Append rows to `data/subjects.csv` with the exact title and the source URL.
3. Run `python3 build.py`.

Prefer `official` sources; mark anything else as `encyclopedia`.

## License

Data: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Code: MIT.
Each row links to its source; official documents remain © their governments.
