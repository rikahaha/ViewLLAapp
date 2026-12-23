# ViewLLA open dictionary downloads (v2)

These downloadable lookup databases are not training lists. All lexical data is imported; no new meanings are synthesized.

* WikDict — https://www.wikdict.com/page/about — derived from Wiktionary / DBnary contributors; CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). Source snapshot: https://download.wikdict.com/dictionaries/sqlite/2_2026-11/. Adaptations: normalized lookup keys, SQLite schema, simplified/traditional Chinese conversion using OpenCC. The adapted WikDict database files remain CC BY-SA 4.0.
* Kengdic — Joe Speigle, ezcorean and Kengdic contributors — https://github.com/garfieldnate/kengdic/tree/793de2369c9a98b944154eb4695d26854d2de59b — MPL 2.0 (https://www.mozilla.org/MPL/2.0/). Modified data is available in the SQLite files and can be reconstructed using the upstream TSV and public conversion script. English-to-Korean is a limited reverse index of single-word glosses, not an independent English-Korean dictionary. Kengdic files are independently licensed; no mixture with WikDict data.

The generator is at tools/build_open_dictionaries.py. The manifest lists actual unique lookup keys, rows, byte lengths and SHA-256 digests. Source glosses are retained separately from translations. Lookup may miss inflected words or context-specific meanings; ViewLLA uses its translation fallback for missing entries.
