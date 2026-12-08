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


def main():
    countries = load_countries()
    rows = load_subjects(countries)
    path = write_sqlite(countries, rows)
    write_exports(countries, rows)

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


if __name__ == "__main__":
    main()
