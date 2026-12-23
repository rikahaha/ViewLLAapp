import hashlib, json, sqlite3
from pathlib import Path
root = Path("dictionary-packs/v2")
manifest = json.loads((root / "manifest.json").read_text())
assert manifest["schemaVersion"] == 2
samples = {"en-ja":"water", "ja-en":"水", "en-zh":"water", "zh-en":"水", "ja-zh":("水", "日本", "学校", "人", "猫", "犬", "東京"), "zh-ja":"水", "ko-en":"물", "en-ko":"water"}
assert {p["id"] for p in manifest["packs"]} == set(samples)
for pack in manifest["packs"]:
    path = root / pack["filename"]
    assert path.stat().st_size == pack["bytes"]
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == pack["sha256"]
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert db.execute("SELECT count(DISTINCT lookup) FROM entries").fetchone()[0] == pack["entries"] >= 1000
        assert db.execute("SELECT count(*) FROM entries").fetchone()[0] == pack["senses"]
        candidates = samples[pack["id"]]
        if isinstance(candidates, str): candidates = (candidates,)
        matches = [word for word in candidates if db.execute("SELECT meaning FROM entries WHERE lookup=?", (word,)).fetchone()]
        assert matches, (pack["id"], candidates)
        print("sample hits:", pack["id"], matches, "missing:", sorted(set(candidates) - set(matches)))
        metadata = dict(db.execute("SELECT key,value FROM metadata"))
        assert metadata["source"] == pack["source"] and metadata["target"] == pack["target"]
        assert metadata["license"] == pack["license"]
    print(pack["id"], pack["entries"], "verified")
