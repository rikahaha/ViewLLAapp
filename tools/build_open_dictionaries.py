"""Reproducibly convert upstream dictionaries; no generated lexical content."""
import csv
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import urllib.request
from pathlib import Path
from opencc import OpenCC

OUT = Path("dictionary-packs/v2")
WIK_VERSION = "2_2026-11"
KENG_REV = "793de2369c9a98b944154eb4695d26854d2de59b"
WIK = f"https://download.wikdict.com/dictionaries/sqlite/{WIK_VERSION}"
KENG = f"https://raw.githubusercontent.com/garfieldnate/kengdic/{KENG_REV}/kengdic.tsv"
PAIRS = ("en-ja", "ja-en", "en-zh", "zh-en", "ja-zh", "zh-ja")
s2t, t2s = OpenCC("s2t"), OpenCC("t2s")

def norm(text):
    return " ".join(text.strip().lower().split())

def retrieve(url, dest):
    print("Downloading", url, flush=True)
    with urllib.request.urlopen(url, timeout=120) as response, open(dest, "wb") as f:
        shutil.copyfileobj(response, f)

def export(pair, rows, source, revision, license_id, url):
    src, dst = pair.split("-")
    dbpath = OUT / f"{pair}.sqlite3"
    dbpath.unlink(missing_ok=True)
    with sqlite3.connect(dbpath) as db:
        db.executescript("""
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE entries(lookup TEXT NOT NULL, headword TEXT NOT NULL,
              meaning TEXT NOT NULL, traditional TEXT, source_gloss TEXT,
              PRIMARY KEY(lookup, headword, meaning)) WITHOUT ROWID;
        """)
        db.executemany("INSERT INTO metadata VALUES (?,?)", {
            "schemaVersion":"2", "source":src, "target":dst,
            "dataset":source, "revision":revision, "license":license_id,
            "upstream":url,
        }.items())
        def converted():
            for word, meaning, gloss in rows:
                if not word or not meaning or not norm(word) or not meaning.strip():
                    continue
                word, meaning = word.strip(), meaning.strip()
                if len(word) > 256 or len(meaning) > 12000:
                    continue
                aliases = {norm(word)}
                if src == "zh":
                    aliases.update((norm(s2t.convert(word)), norm(t2s.convert(word))))
                traditional = s2t.convert(meaning) if dst == "zh" else None
                if dst == "zh":
                    meaning = t2s.convert(meaning)
                for alias in sorted(aliases):
                    yield alias, word, meaning, traditional, gloss
        db.executemany("INSERT OR IGNORE INTO entries VALUES (?,?,?,?,?)", converted())
        count = db.execute("SELECT count(DISTINCT lookup) FROM entries").fetchone()[0]
        senses = db.execute("SELECT count(*) FROM entries").fetchone()[0]
        assert count >= 1000, (pair, count)
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        db.commit()
        db.execute("VACUUM")
    size = dbpath.stat().st_size
    assert size < 90_000_000, (pair, size)
    print(pair, count, senses, size, flush=True)
    return dict(id=pair, source=src, target=dst, entries=count, senses=senses,
        bytes=size, sha256=hashlib.file_digest(dbpath.open("rb"), "sha256").hexdigest(),
        filename=dbpath.name, dataset=source, revision=revision, license=license_id,
        upstream=url)

def wik_rows(path):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        yield from db.execute("""SELECT written_rep, trans_list, sense FROM translation
                 WHERE written_rep IS NOT NULL AND trans_list IS NOT NULL
                 ORDER BY written_rep, score DESC, trans_list, sense""")

def keng_rows(path, reverse=False):
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            word, gloss = row["surface"], row["gloss"]
            if not word or not gloss:
                continue
            if not reverse:
                yield word, gloss, None
            # Reverse only single, unambiguous English headword-shaped glosses;
            # do not treat explanatory sentences as English vocabulary.
            elif re.fullmatch(r"[A-Za-z][A-Za-z'-]{1,60}", gloss.strip()):
                yield gloss, word, None

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        for pair in PAIRS:
            url = f"{WIK}/{pair}.sqlite3"
            local = tmp / "wik.sqlite3"
            retrieve(url, local)
            manifest.append(export(pair, wik_rows(local), "WikDict", WIK_VERSION,
                "CC-BY-SA-4.0", url))
            local.unlink()
        local = tmp / "kengdic.tsv"
        retrieve(KENG, local)
        for pair in ("ko-en", "en-ko"):
            manifest.append(export(pair, keng_rows(local, pair == "en-ko"),
                "Kengdic", KENG_REV, "MPL-2.0", KENG))
    (OUT / "manifest.json").write_text(json.dumps({"schemaVersion":2, "packs":manifest},
        indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
