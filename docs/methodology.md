# Methodology

The goal is a *small, honest* dataset: for each country, the titles of subjects
taught in secondary/high school. Not lessons, not standards, not syllabi.

## Scope

- **Level:** lower secondary and upper secondary (ISCED 2–3, roughly ages 11–18).
  Primary and tertiary are excluded.
- **Granularity:** subject or course title, as named by the source.
  "Physics" and "Physical Education" are distinct titles; a school track
  ("science stream") is not a subject.
- **Language:** `title_local` keeps the wording of the source (English when the
  source is English); `title_en` is the English title. Where a curriculum is
  published in another language, both are recorded.
- **Level labels:** `lower_secondary`, `upper_secondary`, or `secondary` when
  the source does not distinguish them.

## Source tiers

Every row carries a `source_url`. The `source_type` says what kind of source it is:

| tier | meaning | trust |
|---|---|---|
| `official` | ministry, curriculum authority, or examination board page/document | high |
| `encyclopedia` | Wikipedia article on education in that country | indicative |

Wikipedia rows are a *starting point*, not a guarantee of current policy. They
were extracted only where the article explicitly names secondary-school
subjects, and every extracted title was checked to appear verbatim in the cited
article on the retrieval date.

## Extraction rules

1. A title is included only if the source names it as a subject/course taught at
   secondary level. Inferred curriculums are forbidden.
2. Titles keep the source's wording and spelling; translations go in `title_en`.
3. No row without a `source_url`.
4. Exam names, school types, grades and pedagogical terms are not subjects.
5. Federal systems are recorded per jurisdiction (e.g. `England`, `CBSE`,
   `Ontario`); a country row is only added when the source is national.
6. Regional examination councils are recorded like a jurisdiction
   (`CXC CSEC`). An exam board's published subject list counts only when that
   board is the terminal secondary certification for the country.
7. Where a country calls lower secondary the "second stage of elementary school"
   (Czechia, Slovenia), those years are recorded as `lower_secondary` because
   they are ISCED 2.
8. When a country has no usable source yet, it gets zero rows. The country still
   appears in the database with `subject_count = 0`. Gaps are visible, never filled
   with guesses.

## Known limitations

- Coverage is incomplete and uneven. Official sources exist for far more
  countries than this first pass covers; adding them is mostly clerical work.
- Wikipedia-derived lists reflect what the article said on the retrieval date,
  and English Wikipedia is biased toward English-speaking systems.
- Federal countries (US, Germany, India, Canada, Australia, UK, …) have no single
  national curriculum. This dataset records only jurisdictions that were sourced.
- Titles are not deduplicated across tracks: the same subject may appear once
  with a track label.
- "Secondary" is used when a source does not split lower/upper secondary.

## LIFE-OS compatibility

The LIFE-OS export (`dist/lifeos.sql`) is generated from the same CSV. It maps
`lower_secondary`, `upper_secondary`, and `secondary` to the app's grade rows.
It does not invent lessons: the `lessons` table is empty on purpose. The app
imports subject names only and lets the learner build the topic tree.

## Rebuilding

```sh
python3 build.py
```

`build.py` validates the CSV (ISO codes, enums, source URLs, duplicates) and
fails loudly on bad input. It writes `dist/study.db`, `dist/study.json` and
`dist/countries.csv`.
