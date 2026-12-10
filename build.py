#!/usr/bin/env python3
"""Build study.db + exports from data/subjects.csv.

Usage: python3 build.py
"""
import csv
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
DIST = os.path.join(ROOT, "dist")
SUBJECTS = os.path.join(DATA, "subjects.csv")
BASELINE = os.path.join(DATA, "countries_baseline.json")
LEVELS = {"lower_secondary", "upper_secondary", "secondary"}
SOURCE_TYPES = {"official", "encyclopedia"}
FIELDS = ["iso2", "jurisdiction", "level", "track", "title_local", "title_en",
          "is_core", "source_url", "source_type", "retrieved"]
LIFEOS_DB = "study-database"
LEVEL_NAMES = {
    "lower_secondary": ("Lower secondary", 1),
    "upper_secondary": ("Upper secondary", 2),
    "secondary": ("Secondary", 3),
}
LIFEOS_ALIASES = {
    "BN": ["Brunei"],
    "BO": ["Bolivia"],
    "CD": ["Congo (Democratic Republic of the)"],
    "CG": ["Congo (Brazzaville)"],
    "CI": ["Ivory Coast"],
    "FM": ["Micronesia"],
    "GB": ["United Kingdom"],
    "IR": ["Iran"],
    "KP": ["Korea (North)"],
    "KR": ["Korea (South)"],
    "LA": ["Laos"],
    "MD": ["Moldova"],
    "PS": ["Palestine"],
    "RU": ["Russia"],
    "SY": ["Syria"],
    "TR": ["Turkey"],
    "TZ": ["Tanzania"],
    "US": ["United States"],
    "VA": ["Vatican City"],
    "VE": ["Venezuela"],
    "VN": ["Vietnam"],
}


def fail(msg):
    print("ERROR:", msg, file=sys.stderr)
    sys.exit(1)


def load_countries():
    raw = json.load(open(BASELINE, encoding="utf-8"))["countries"]
    return {c["iso_alpha2"]: c for c in raw}


def load_subjects(countries):
    with open(SUBJECTS, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if list(rows[0].keys()) != FIELDS:
        fail(f"subjects.csv header must be: {','.join(FIELDS)}")
    seen = set()
    for i, r in enumerate(rows, 2):
        where = f"subjects.csv line {i}"
        if r["iso2"] not in countries:
            fail(f"{where}: unknown iso2 {r['iso2']!r}")
        if not r["title_local"].strip():
            fail(f"{where}: empty title_local")
        if r["level"] not in LEVELS:
            fail(f"{where}: level must be one of {sorted(LEVELS)}")
        if not r["source_url"].startswith(("http://", "https://")):
            fail(f"{where}: source_url must be http(s)")
        if r["source_type"] not in SOURCE_TYPES:
            fail(f"{where}: source_type must be one of {sorted(SOURCE_TYPES)}")
        if len(r["retrieved"]) != 10:
            fail(f"{where}: retrieved must be YYYY-MM-DD")
        key = (r["iso2"], r["jurisdiction"], r["level"], r["track"],
               r["title_local"].casefold())
        if key in seen:
            fail(f"{where}: duplicate row {key}")
        seen.add(key)
    return rows


def write_sqlite(countries, rows):
    os.makedirs(DIST, exist_ok=True)
    path = os.path.join(DIST, "study.db")
    if os.path.exists(path):
        os.remove(path)
    counts = Counter(r["iso2"] for r in rows)
    db = sqlite3.connect(path)
    db.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE countries (
            iso2 TEXT PRIMARY KEY,
            iso3 TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            subject_count INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE subjects (
            id INTEGER PRIMARY KEY,
            iso2 TEXT NOT NULL REFERENCES countries(iso2),
            jurisdiction TEXT NOT NULL DEFAULT '',
            level TEXT NOT NULL CHECK (level IN ('lower_secondary','upper_secondary','secondary')),
            track TEXT NOT NULL DEFAULT '',
            title_local TEXT NOT NULL,
            title_en TEXT NOT NULL DEFAULT '',
            is_core INTEGER,  -- 1 core, 0 elective, NULL unknown
            source_url TEXT NOT NULL,
            source_type TEXT NOT NULL CHECK (source_type IN ('official','encyclopedia')),
            retrieved TEXT NOT NULL
        );
        CREATE INDEX idx_subjects_iso2 ON subjects(iso2);
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)
    db.executemany(
        "INSERT INTO countries VALUES (?, ?, ?, ?)",
        [(iso, c["iso_alpha3"], c["name_en"], counts.get(iso, 0))
         for iso, c in sorted(countries.items())],
    )
    db.executemany(
        "INSERT INTO subjects (iso2, jurisdiction, level, track, title_local, title_en,"
        " is_core, source_url, source_type, retrieved) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(r["iso2"], r["jurisdiction"], r["level"], r["track"], r["title_local"],
          r["title_en"], {"1": 1, "0": 0}.get(r["is_core"]), r["source_url"],
          r["source_type"], r["retrieved"]) for r in rows],
    )
    db.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("version", "1"),
        ("generated", rows[0]["retrieved"] if rows else ""),
        ("countries_covered", str(len(counts))),
        ("subjects", str(len(rows))),
    ])
    db.commit()
    db.execute("VACUUM")
    db.close()
    return path


def write_exports(countries, rows):
    cov = defaultdict(lambda: Counter())
    for r in rows:
        cov[r["iso2"]][r["level"]] += 1
    with open(os.path.join(DIST, "countries.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso2", "iso3", "name", "subjects", "lower_secondary",
                    "upper_secondary", "secondary"])
        for iso, c in sorted(countries.items()):
            c2 = cov[iso]
            w.writerow([iso, c["iso_alpha3"], c["name_en"], sum(c2.values()),
                        c2["lower_secondary"], c2["upper_secondary"], c2["secondary"]])
    with open(os.path.join(DIST, "study.json"), "w", encoding="utf-8") as f:
        json.dump({
            "meta": {"countries_total": len(countries), "countries_covered": len(cov),
                     "subjects": len(rows)},
            "countries": [{"iso2": iso, "iso3": c["iso_alpha3"], "name": c["name_en"],
                           "subjects": sum(cov[iso].values())}
                          for iso, c in sorted(countries.items())],
            "subjects": rows,
        }, f, ensure_ascii=False, indent=1)



def sql_str(value):
    if value is None:
        return "NULL"
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def write_lifeos_sql(countries, rows):
    """Write a MariaDB dump in the schema LIFE-OS expects.

    LIFE-OS imports countries -> grades -> subjects -> lessons. This dataset
    only has subject titles, so grades are the three broad secondary levels and
    lessons stay empty on purpose. The app imports the subject list and the user
    adds topics; do not invent lesson rows here.
    """
    source_map = {}
    for r in rows:
        key = (r["iso2"], r["source_url"])
        if key not in source_map:
            source_map[key] = {
                "id": len(source_map) + 1,
                "country": r["iso2"],
                "url": r["source_url"],
                "type": r["source_type"],
            }

    name_counts = defaultdict(int)
    for src in source_map.values():
        base = ("Official curriculum source" if src["type"] == "official"
                else "Encyclopedia source")
        name_counts[(src["country"], base)] += 1
        n = name_counts[(src["country"], base)]
        src["name"] = base if n == 1 else f"{base} {n}"
        src["kind"] = "ministry" if src["type"] == "official" else "aggregator"
        src["verified"] = 1 if src["type"] == "official" else 0

    levels = defaultdict(set)
    for r in rows:
        levels[r["iso2"]].add(r["level"])

    grade_map = {}
    grade_id = 0
    for iso in sorted(countries):
        for level in ("lower_secondary", "upper_secondary", "secondary"):
            if level in levels[iso]:
                grade_id += 1
                grade_map[(iso, level)] = {
                    "id": grade_id,
                    "name": LEVEL_NAMES[level][0],
                    "ordinal": LEVEL_NAMES[level][1],
                }

    official_url = {}
    for src in source_map.values():
        if src["type"] == "official" and src["country"] not in official_url:
            official_url[src["country"]] = src["url"]

    seen = set()
    subjects = []
    subject_id = 0
    for r in rows:
        title = (r["title_en"].strip() or r["title_local"].strip())
        key = (r["iso2"], r["level"], title.casefold())
        if not title or key in seen:
            continue
        seen.add(key)
        subject_id += 1
        source = source_map[(r["iso2"], r["source_url"])]
        note = " · ".join(part for part in [
            f"Track: {r['track'].strip()}" if r["track"].strip() else "",
            f"Jurisdiction: {r['jurisdiction'].strip()}" if r["jurisdiction"].strip() else "",
        ] if part)
        subjects.append({
            "id": subject_id,
            "grade_id": grade_map[(r["iso2"], r["level"])]["id"],
            "name": title[:120],
            "language": "en" if r["title_en"].strip() else "und",
            "source_id": source["id"],
            "note": note[:500],
        })

    lines = [
        "-- Generated by build.py — do not edit by hand.",
        "-- LIFE-OS curriculum schema, subject titles only (no lessons).",
        "SET NAMES utf8mb4;",
        f"CREATE DATABASE IF NOT EXISTS `{LIFEOS_DB}`",
        "  CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;",
        f"USE `{LIFEOS_DB}`;",
        "",
        "DROP TABLE IF EXISTS `lessons`;",
        "DROP TABLE IF EXISTS `subjects`;",
        "DROP TABLE IF EXISTS `sources`;",
        "DROP TABLE IF EXISTS `grades`;",
        "DROP TABLE IF EXISTS `country_aliases`;",
        "DROP TABLE IF EXISTS `countries`;",
        "",
        "CREATE TABLE `countries` (",
        "  `code` char(2) NOT NULL,",
        "  `name` varchar(100) NOT NULL,",
        "  `region` varchar(60) NULL DEFAULT NULL,",
        "  `official_education_url` varchar(500) NULL DEFAULT NULL,",
        "  PRIMARY KEY (`code`),",
        "  UNIQUE KEY `country_name` (`name`)",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;",
        "",
        "CREATE TABLE `country_aliases` (",
        "  `country_code` char(2) NOT NULL,",
        "  `alias` varchar(100) NOT NULL,",
        "  PRIMARY KEY (`country_code`, `alias`),",
        "  CONSTRAINT `country_alias_fk`",
        "    FOREIGN KEY (`country_code`) REFERENCES `countries` (`code`) ON DELETE CASCADE",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;",
        "",
        "CREATE TABLE `sources` (",
        "  `id` int(11) NOT NULL AUTO_INCREMENT,",
        "  `country_code` char(2) NOT NULL,",
        "  `name` varchar(120) NOT NULL,",
        "  `url` varchar(500) NOT NULL,",
        "  `kind` varchar(24) NOT NULL DEFAULT 'lesson-portal',",
        "  `licence_note` varchar(500) NULL DEFAULT NULL,",
        "  `verified` tinyint(1) NOT NULL DEFAULT 0,",
        "  PRIMARY KEY (`id`),",
        "  UNIQUE KEY `country_source` (`country_code`, `name`),",
        "  CONSTRAINT `source_country_fk`",
        "    FOREIGN KEY (`country_code`) REFERENCES `countries` (`code`) ON DELETE CASCADE",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;",
        "",
        "CREATE TABLE `grades` (",
        "  `id` int(11) NOT NULL AUTO_INCREMENT,",
        "  `country_code` char(2) NOT NULL,",
        "  `level` varchar(24) NOT NULL,",
        "  `name` varchar(120) NOT NULL,",
        "  `ordinal` smallint(5) unsigned NOT NULL DEFAULT 0,",
        "  PRIMARY KEY (`id`),",
        "  UNIQUE KEY `country_level_name` (`country_code`, `level`, `name`),",
        "  CONSTRAINT `grade_country_fk`",
        "    FOREIGN KEY (`country_code`) REFERENCES `countries` (`code`) ON DELETE CASCADE",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;",
        "",
        "CREATE TABLE `subjects` (",
        "  `id` int(11) NOT NULL AUTO_INCREMENT,",
        "  `grade_id` int(11) NOT NULL,",
        "  `name` varchar(120) NOT NULL,",
        "  `language` varchar(16) NOT NULL DEFAULT 'en',",
        "  `source_id` int(11) NULL DEFAULT NULL,",
        "  `status` varchar(24) NOT NULL DEFAULT 'partial',",
        "  `note` varchar(500) NULL DEFAULT NULL,",
        "  PRIMARY KEY (`id`),",
        "  UNIQUE KEY `grade_subject` (`grade_id`, `name`),",
        "  CONSTRAINT `subject_grade_fk`",
        "    FOREIGN KEY (`grade_id`) REFERENCES `grades` (`id`) ON DELETE CASCADE,",
        "  CONSTRAINT `subject_source_fk`",
        "    FOREIGN KEY (`source_id`) REFERENCES `sources` (`id`) ON DELETE SET NULL",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;",
        "",
        "CREATE TABLE `lessons` (",
        "  `id` int(11) NOT NULL AUTO_INCREMENT,",
        "  `subject_id` int(11) NOT NULL,",
        "  `term` varchar(8) NOT NULL DEFAULT 's1',",
        "  `unit` varchar(200) NULL DEFAULT NULL,",
        "  `title` varchar(220) NOT NULL,",
        "  `position` smallint(5) unsigned NOT NULL DEFAULT 0,",
        "  PRIMARY KEY (`id`),",
        "  UNIQUE KEY `subject_term_title` (`subject_id`, `term`, `title`),",
        "  KEY `subject_term_position` (`subject_id`, `term`, `position`),",
        "  CONSTRAINT `lesson_subject_fk`",
        "    FOREIGN KEY (`subject_id`) REFERENCES `subjects` (`id`) ON DELETE CASCADE",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;",
        "",
        "CREATE OR REPLACE VIEW `v_curriculum` AS",
        "SELECT c.code AS country_code, c.name AS country, g.level AS level,",
        "       g.name AS grade, s.name AS subject, s.language AS language,",
        "       l.term AS term, l.unit AS unit, l.position AS position,",
        "       l.title AS lesson, src.name AS source, src.url AS source_url",
        "FROM `lessons` l",
        "JOIN `subjects` s ON s.id = l.subject_id",
        "JOIN `grades` g ON g.id = s.grade_id",
        "JOIN `countries` c ON c.code = g.country_code",
        "LEFT JOIN `sources` src ON src.id = s.source_id",
        "ORDER BY c.name, g.ordinal, s.name, l.term, l.position, l.title;",
        "",
        "-- Countries",
    ]

    for iso, c in sorted(countries.items()):
        lines.append(
            "INSERT INTO `countries` (`code`, `name`, `region`, `official_education_url`) VALUES ("
            f"{sql_str(iso)}, {sql_str(c['name_en'])}, NULL, {sql_str(official_url.get(iso))});"
        )

    lines.append("")
    lines.append("-- LIFE-OS display-name aliases")
    for iso in sorted(LIFEOS_ALIASES):
        for alias in LIFEOS_ALIASES[iso]:
            lines.append(
                "INSERT INTO `country_aliases` (`country_code`, `alias`) VALUES ("
                f"{sql_str(iso)}, {sql_str(alias)});"
            )

    lines.append("")
    lines.append("-- Sources")
    for src in sorted(source_map.values(), key=lambda row: row["id"]):
        licence = ("study-database CC BY 4.0; official source"
                   if src["type"] == "official"
                   else "study-database CC BY 4.0; encyclopedia source")
        lines.append(
            "INSERT INTO `sources` (`id`, `country_code`, `name`, `url`, `kind`, `licence_note`, `verified`) VALUES ("
            f"{src['id']}, {sql_str(src['country'])}, {sql_str(src['name'])}, {sql_str(src['url'])}, "
            f"{sql_str(src['kind'])}, {sql_str(licence)}, {src['verified']});"
        )

    lines.append("")
    lines.append("-- Grades")
    for key in sorted(grade_map, key=lambda item: grade_map[item]["id"]):
        g = grade_map[key]
        lines.append(
            "INSERT INTO `grades` (`id`, `country_code`, `level`, `name`, `ordinal`) VALUES ("
            f"{g['id']}, {sql_str(key[0])}, {sql_str(key[1])}, {sql_str(g['name'])}, {g['ordinal']});"
        )

    lines.append("")
    lines.append("-- Subjects (title-only; lessons intentionally empty)")
    for subject in subjects:
        lines.append(
            "INSERT INTO `subjects` (`id`, `grade_id`, `name`, `language`, `source_id`, `status`, `note`) VALUES ("
            f"{subject['id']}, {subject['grade_id']}, {sql_str(subject['name'])}, "
            f"{sql_str(subject['language'])}, {subject['source_id']}, 'partial', {sql_str(subject['note'])});"
        )

    lines.append("")
    path = os.path.join(DIST, "lifeos.sql")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def write_lifeos_countries(countries, rows):
    coverage = defaultdict(Counter)
    for r in rows:
        coverage[r["iso2"]][r["level"]] += 1
    path = os.path.join(DIST, "lifeos-countries.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({
            "meta": {"countries_total": len(countries),
                     "countries_covered": len(coverage),
                     "subjects": len(rows)},
            "countries": [
                {"iso2": iso, "name": c["name_en"],
                 "aliases": LIFEOS_ALIASES.get(iso, []),
                 "subjects": sum(coverage[iso].values()),
                 "lower_secondary": coverage[iso]["lower_secondary"],
                 "upper_secondary": coverage[iso]["upper_secondary"],
                 "secondary": coverage[iso]["secondary"]}
                for iso, c in sorted(countries.items())
            ],
        }, f, ensure_ascii=False, indent=1)
    return path


def main():
    countries = load_countries()
    rows = load_subjects(countries)
    path = write_sqlite(countries, rows)
    write_exports(countries, rows)
    lifeos_path = write_lifeos_sql(countries, rows)
    lifeos_countries = write_lifeos_countries(countries, rows)

    # Self-check: the DB must round-trip exactly what the CSVs contain.
    db = sqlite3.connect(path)
    assert db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == len(rows)
    assert db.execute("SELECT COUNT(*) FROM countries").fetchone()[0] == len(countries)
    db.close()

    covered = len({r["iso2"] for r in rows})
    by_level = Counter(r["level"] for r in rows)
    by_type = Counter(r["source_type"] for r in rows)
    print(f"countries: {covered}/{len(countries)} covered")
    print(f"subjects:  {len(rows)}  ({dict(by_level)})")
    print(f"sources:   {dict(by_type)}")
    print(f"database:  {path} ({os.path.getsize(path) // 1024} KB)")
    print(f"lifeos:    {lifeos_path} ({os.path.getsize(lifeos_path) // 1024} KB)")
    print(f"countries: {lifeos_countries}")


if __name__ == "__main__":
    main()
