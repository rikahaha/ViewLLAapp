"""Import only CC BY-SA 4.0 JMdict/Tomoshi Chinese gloss and reading tables."""
import hashlib,json,sqlite3,sys
from pathlib import Path
from build_open_dictionaries import norm,s2t
ROOT=Path("dictionary-packs/v3")
SOURCE=Path(sys.argv[1])
RAW_SHA="86d95f8f0760ce6cc8505c467c6b5613010a3ba8a0ea4c9e9427eb521f0e29bc"
RELEASE="https://github.com/tomoshi-app/tomoshi-dict-data/releases/tag/v2026-11-16"
with SOURCE.open("rb") as f: assert hashlib.file_digest(f,"sha256").hexdigest()==RAW_SHA

def glosses(value):
    return "；".join(dict.fromkeys(
        g["text"].strip() for g in value.get("glosses",[])
        if isinstance(g,dict) and isinstance(g.get("text"),str) and g["text"].strip()
    ))

def rows(db):
    for eid, payload, cn, tw in db.execute("""
        SELECT e.id,e.data,c.data,t.data FROM entries e
        JOIN zh_defs c ON c.entry_id=e.id AND c.locale='zh-CN'
        LEFT JOIN zh_defs_zhtw t ON t.entry_id=e.id AND t.locale='zh-TW'
        ORDER BY e.is_common DESC,e.id
    """):
        entry, chinese = json.loads(payload), json.loads(cn).get("senses",{})
        trad = json.loads(tw).get("senses",{}) if tw else {}
        senses = entry.get("senses",[])
        # Keep actual written forms and kana; never collapse homonyms or infer
        # a reading that is restricted to a different written form.
        kanji=[x["text"] for x in entry.get("kanji",[]) if x.get("text")]
        kana=[x for x in entry.get("kana",[]) if x.get("text")]
        forms=list(dict.fromkeys(kanji+[x["text"] for x in kana]))
        for i, sense in enumerate(senses):
            meaning=glosses(chinese.get(str(i),{}))
            if not meaning or len(meaning)>12000: continue
            traditional=glosses(trad.get(str(i),{})) or s2t.convert(meaning)
            pos=" | ".join(sense.get("pos",[])) or None
            for word in forms:
                if len(word)>256 or not norm(word): continue
                # Preserve restrictions when present in the source JSON.
                restricted_kanji=sense.get("restricted_to_kanji") or sense.get("stagk") or []
                restricted_kana=sense.get("restricted_to_kana") or sense.get("stagr") or []
                if word in kanji and restricted_kanji and word not in restricted_kanji: continue
                if word not in kanji and restricted_kana and word not in restricted_kana: continue
                readings=[x["text"] for x in kana if (word==x["text"] or
                    (word in kanji and (not x.get("restricted_to") or word in x["restricted_to"])))]
                pronunciation=" | ".join(dict.fromkeys(readings)) or None
                yield norm(word),word,meaning,traditional,None,pos,pronunciation,"tomoshi"

def main():
    path=ROOT/"ja-zh.sqlite3"
    with sqlite3.connect(path) as out, sqlite3.connect(f"file:{SOURCE}?mode=ro",uri=True) as db:
        licenses=dict(db.execute("SELECT table_name,license FROM table_licenses"))
        for table in ("entries","zh_defs","zh_defs_zhtw"):
            assert licenses[table]=="CC-BY-SA-4.0",(table,licenses[table])
        out.execute("DELETE FROM entries WHERE origin='tomoshi'")
        out.execute("CREATE TEMP TABLE direct_keys(lookup TEXT PRIMARY KEY) WITHOUT ROWID")
        out.execute("INSERT OR IGNORE INTO direct_keys SELECT lookup FROM entries WHERE origin='direct'")
        # Retain existing direct WikDict entries, augment absent headwords using
        # the source's AI-assisted Chinese glosses. Reverse entries yield to Tomoshi.
        out.executemany("""INSERT OR IGNORE INTO entries
            SELECT ?,?,?,?,?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM direct_keys WHERE lookup=?)""",
            ((*row,row[0]) for row in rows(db)))
        out.execute("""DELETE FROM entries WHERE origin='reverse-zh-ja' AND EXISTS(
            SELECT 1 FROM entries e WHERE e.lookup=entries.lookup AND e.origin='tomoshi')""")
        out.execute("DELETE FROM aliases WHERE EXISTS(SELECT 1 FROM entries e WHERE e.lookup=aliases.lookup)")
        out.execute("UPDATE metadata SET value='WikDict + Tomoshi' WHERE key='dataset'")
        out.execute("INSERT OR REPLACE INTO metadata VALUES('tomoshiUpstream',?)",(RELEASE,))
        out.execute("INSERT OR REPLACE INTO metadata VALUES('tomoshiDigest',?)",(RAW_SHA,))
        heads=out.execute("SELECT count(DISTINCT lookup) FROM entries").fetchone()[0]
        senses=out.execute("SELECT count(*) FROM entries").fetchone()[0]
        aliases=out.execute("SELECT count(*) FROM aliases").fetchone()[0]
        pos=out.execute("SELECT count(*) FROM entries WHERE pos IS NOT NULL AND pos<>''").fetchone()[0]
        pron=out.execute("SELECT count(*) FROM entries WHERE pronunciation IS NOT NULL AND pronunciation<>''").fetchone()[0]
        imported=out.execute("SELECT count(*) FROM entries WHERE origin='tomoshi'").fetchone()[0]
        assert imported>100000 and heads>100000,(imported,heads)
        for word in ["水","人","犬","食べる","学校"]:
            assert out.execute("SELECT meaning FROM entries WHERE lookup=?",(word,)).fetchone(), word
        assert out.execute("PRAGMA quick_check").fetchone()==("ok",)
        out.commit()
        out.execute("VACUUM")
    size=path.stat().st_size
    assert size<100_000_000,(size,heads)
    with path.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
    manifest=json.loads((ROOT/"manifest.json").read_text())
    pack=next(p for p in manifest["packs"] if p["id"]=="ja-zh")
    pack.update(entries=heads+aliases,headwords=heads,aliases=aliases,senses=senses,
                posRows=pos,pronunciationRows=pron,bytes=size,sha256=digest,
                dataset="WikDict + Tomoshi",tomoshiRows=imported,
                tomoshiUpstream=RELEASE,tomoshiDigest=RAW_SHA)
    (ROOT/"manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n")
    print("JA-ZH",heads,"headwords",imported,"imported rows",size,"bytes",flush=True)
if __name__=="__main__": main()
