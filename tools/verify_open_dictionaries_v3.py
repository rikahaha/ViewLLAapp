"""Verify shipped SQLite files against the manifest and lookup invariants."""
import hashlib, json, sqlite3
from pathlib import Path
from build_open_dictionaries_v3 import PAIRS
root = Path("dictionary-packs/v3")
manifest = json.loads((root/"manifest.json").read_text())
assert manifest["schemaVersion"] == 3
assert {p["id"] for p in manifest["packs"]} == set(PAIRS)
for pack in manifest["packs"]:
    path = root/pack["filename"]
    assert path.stat().st_size == pack["bytes"]
    with path.open("rb") as f: assert hashlib.file_digest(f,"sha256").hexdigest() == pack["sha256"]
    with sqlite3.connect(f"file:{path}?mode=ro",uri=True) as db:
        assert db.execute("PRAGMA quick_check").fetchone()==("ok",)
        meta = dict(db.execute("SELECT key,value FROM metadata"))
        assert (meta["schemaVersion"],meta["source"],meta["target"])==("3",pack["source"],pack["target"])
        assert db.execute("SELECT count(DISTINCT lookup) FROM entries").fetchone()[0] == pack["headwords"]
        assert db.execute("SELECT count(*) FROM aliases").fetchone()[0] == pack["aliases"]
        assert db.execute("SELECT count(*) FROM entries").fetchone()[0] == pack["senses"]
        assert not db.execute("SELECT lookup FROM aliases GROUP BY lookup HAVING count(*)>1 LIMIT 1").fetchone()
        assert not db.execute("SELECT a.lookup FROM aliases a WHERE NOT EXISTS (SELECT 1 FROM entries e WHERE e.lookup=a.headword) LIMIT 1").fetchone()
        assert not db.execute("SELECT a.lookup FROM aliases a JOIN entries e ON a.lookup=e.lookup LIMIT 1").fetchone()
        assert pack["entries"] == pack["headwords"]+pack["aliases"]
        assert db.execute("SELECT count(*) FROM entries WHERE pos IS NOT NULL AND pos<>''").fetchone()[0] == pack["posRows"] > 0
        if pack["id"] == "ja-zh": assert pack["headwords"] > pack["direct"] >= 1000
        if pack["source"] in {"en","es","fr","de"}:
            samples = db.execute("SELECT a.lookup,a.headword,e.meaning FROM aliases a JOIN entries e ON a.headword=e.lookup LIMIT 3").fetchall()
            assert len(samples)==3
            print(pack["id"], "attested forms", samples)
    print(pack["id"], pack["entries"], "verified")
