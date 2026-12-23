"""Build v3 lookup packs from pinned WikDict data without invented lexemes."""
import hashlib
import json
import re
import sqlite3
import tempfile
from pathlib import Path
from build_open_dictionaries import norm, retrieve, WIK, WIK_VERSION, s2t, t2s

OUT = Path("dictionary-packs/v3")
PAIRS = ("en-ja", "en-zh", "ja-en", "ja-zh", "zh-en", "zh-ja",
         "de-en", "de-ja", "de-zh", "en-de",
         "es-en", "es-ja", "es-zh", "en-es",
         "fr-en", "fr-ja", "fr-zh", "en-fr")

def connect(path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)

def reverse_ja_zh(path):
    """Only reverse short, Japanese headword-shaped translations, not sentences."""
    with connect(path) as db:
        for chinese, translations in db.execute(
            "SELECT written_rep, trans_list FROM translation WHERE trans_list IS NOT NULL"
        ):
            if not chinese or not re.fullmatch(r"[\u3400-\u9fff]{1,12}", chinese):
                continue
            for japanese in translations.split(" | "):
                japanese = japanese.strip()
                if re.fullmatch(r"[\u3041-\u30ff\u3400-\u9fff々ー]{1,16}", japanese):
                    yield japanese, chinese

def build(pair, pair_path, lang_path, reverse_path=None):
    src, dst = pair.split("-")
    path = OUT / f"{pair}.sqlite3"
    path.unlink(missing_ok=True)
    with sqlite3.connect(path) as out, connect(pair_path) as upstream:
        upstream.execute("ATTACH DATABASE ? AS lexical", (f"file:{lang_path}?mode=ro",))
        tables = {r[0] for r in upstream.execute("SELECT name FROM lexical.sqlite_master WHERE type IN ('table','view')")}
        print(src, "lexical tables:", sorted(tables), flush=True)
        assert {"entry", "form"} <= tables, (src, tables)
        out.executescript("""
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE entries(lookup TEXT NOT NULL, headword TEXT NOT NULL,
              meaning TEXT NOT NULL, traditional TEXT, source_gloss TEXT,
              pos TEXT, pronunciation TEXT, origin TEXT NOT NULL,
              PRIMARY KEY(lookup, headword, meaning)) WITHOUT ROWID;
            CREATE TABLE aliases(lookup TEXT NOT NULL, headword TEXT NOT NULL,
              PRIMARY KEY(lookup, headword)) WITHOUT ROWID;
        """)
        url = f"{WIK}/{pair}.sqlite3"
        out.executemany("INSERT INTO metadata VALUES (?,?)", {
            "schemaVersion":"3", "source":src, "target":dst, "dataset":"WikDict",
            "revision":WIK_VERSION, "license":"CC-BY-SA-4.0", "upstream":url,
            "lexicalUpstream":f"{WIK}/{src}.sqlite3",
        }.items())

        def direct_entries():
            cur = upstream.execute("""
              SELECT t.written_rep,t.trans_list,t.sense,e.part_of_speech,e.pronun_list
              FROM translation t LEFT JOIN lexical.entry e ON t.lexentry=e.lexentry
              WHERE t.written_rep IS NOT NULL AND t.trans_list IS NOT NULL
              ORDER BY t.written_rep,t.score DESC,t.trans_list,t.sense
            """)
            for word, meaning, gloss, pos, pronunciation in cur:
                if not word.strip() or not meaning.strip() or len(word)>256 or len(meaning)>12000:
                    continue
                word, meaning = word.strip(), meaning.strip()
                traditional = s2t.convert(meaning) if dst == "zh" else None
                if dst == "zh": meaning = t2s.convert(meaning)
                yield norm(word), word, meaning, traditional, gloss, pos, pronunciation, "direct"
        out.executemany("INSERT OR IGNORE INTO entries VALUES (?,?,?,?,?,?,?,?)", direct_entries())
        direct = out.execute("SELECT count(DISTINCT lookup) FROM entries").fetchone()[0]

        if reverse_path:
            # Direct translations take priority; do not append an inferred meaning
            # to an already-direct headword. Source gloss remains empty on reverse.
            out.execute("CREATE TEMP TABLE reverse_candidates(lookup,headword,meaning,traditional)")
            out.executemany("INSERT INTO reverse_candidates VALUES (?,?,?,?)",
                ((norm(j), j, t2s.convert(c), s2t.convert(c)) for j,c in reverse_ja_zh(reverse_path)))
            out.execute("""INSERT OR IGNORE INTO entries
                SELECT r.lookup,r.headword,r.meaning,r.traditional,NULL,NULL,NULL,'reverse-zh-ja'
                FROM reverse_candidates r WHERE NOT EXISTS(
                    SELECT 1 FROM entries e WHERE e.lookup=r.lookup AND e.origin='direct')""")
        # Only explicitly attested forms; no heuristic stemming. A form mapping to
        # several lemmas is retained as ambiguous and not auto-canonicalized.
        def aliases():
            for form, headword in upstream.execute("""
                SELECT f.other_written,e.written_rep
                FROM lexical.form f JOIN lexical.entry e USING(lexentry)
                WHERE f.other_written IS NOT NULL AND e.written_rep IS NOT NULL
            """):
                key, head = norm(form), norm(headword)
                if key and head and key != head and len(key)<=256:
                    yield key, head
            if src == "zh":
                for (head,) in out.execute("SELECT DISTINCT lookup FROM entries"):
                    for alias in {norm(s2t.convert(head)), norm(t2s.convert(head))} - {head}:
                        if alias: yield alias, head
        out.execute("CREATE TEMP TABLE candidate_aliases(lookup,headword,PRIMARY KEY(lookup,headword)) WITHOUT ROWID")
        out.executemany("INSERT OR IGNORE INTO candidate_aliases VALUES (?,?)", aliases())
        # Keep only unambiguous aliases across the upstream language, even when
        # the other lemma has no translation to the requested target.
        out.execute("""INSERT INTO aliases
            SELECT c.lookup,min(c.headword) FROM candidate_aliases c
            GROUP BY c.lookup HAVING count(*)=1""")
        out.execute("DELETE FROM aliases WHERE NOT EXISTS(SELECT 1 FROM entries e WHERE e.lookup=aliases.headword)")
        out.execute("DELETE FROM aliases WHERE EXISTS(SELECT 1 FROM entries e WHERE e.lookup=aliases.lookup)")
        count = out.execute("SELECT count(DISTINCT lookup) FROM entries").fetchone()[0]
        rows = out.execute("SELECT count(*) FROM entries").fetchone()[0]
        forms = out.execute("SELECT count(*) FROM aliases").fetchone()[0]
        pos_count = out.execute("SELECT count(*) FROM entries WHERE pos IS NOT NULL AND pos<>''").fetchone()[0]
        pron_count = out.execute("SELECT count(*) FROM entries WHERE pronunciation IS NOT NULL AND pronunciation<>''").fetchone()[0]
        assert count >= 1000 and pos_count > 0, (pair,count,pos_count)
        if src in {"en","de","es","fr"}: assert forms >= 100, (pair,forms)
        assert out.execute("PRAGMA quick_check").fetchone() == ("ok",)
        out.commit()
        out.execute("VACUUM")
    size = path.stat().st_size
    assert size < 90_000_000, (pair,size)
    with path.open("rb") as f: digest = hashlib.file_digest(f, "sha256").hexdigest()
    print(pair, "direct", direct, "headwords", count, "aliases", forms, "rows", rows,
          "POS", pos_count, "pronunciation", pron_count, "bytes", size, flush=True)
    return dict(id=pair,source=src,target=dst,entries=count+forms,headwords=count,aliases=forms,
        direct=direct,senses=rows,posRows=pos_count,pronunciationRows=pron_count,bytes=size,
        sha256=digest,filename=path.name,dataset="WikDict",revision=WIK_VERSION,license="CC-BY-SA-4.0",upstream=url)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest=[]
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)
        for src in sorted({pair.split("-")[0] for pair in PAIRS}):
            lang=tmp/f"{src}.sqlite3"
            retrieve(f"{WIK}/{src}.sqlite3",lang)
            for pair in (p for p in PAIRS if p.startswith(src+"-")):
                local=tmp/"translation.sqlite3"
                retrieve(f"{WIK}/{pair}.sqlite3",local)
                reverse=None
                if pair=="ja-zh":
                    reverse=tmp/"reverse.sqlite3"
                    retrieve(f"{WIK}/zh-ja.sqlite3", reverse)
                manifest.append(build(pair,local,lang,reverse))
                local.unlink()
                if reverse: reverse.unlink()
            lang.unlink()
    (OUT/"manifest.json").write_text(json.dumps({"schemaVersion":3,"packs":manifest},indent=2,ensure_ascii=False)+"\n")

if __name__=="__main__": main()
