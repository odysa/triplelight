# DuckDB R2RML and experimental SQLite adapter: tiny qualification

**Neither tested profile is admitted to a full-workload timing comparison.** In the fixed nine-term graph, DuckDB's plain projection returns eight rows and both COUNT(*) and COUNT(DISTINCT ?o) return eight instead of nine. SQLite rejects ten of thirteen generated queries. These are untimed, version-specific qualification observations, not performance scores or a statement about all RDF mappings or SQLite implementations.

## What ran

Thirteen fixed queries ran once through each of two in-process profiles: DuckDB's native execute_sparql function, and SQLite executing the identical sparql_to_sql output with an explicitly supplied Python url_encode function. No SQL was rewritten. All thirteen translations succeeded, yielding 26 preserved engine observations. Version 2 completed normally within its 120-second supervisory cap and closed both connections; source/input/extension postflight hashes match. No dataset import or full benchmark was attempted.

Runtime: macOS ARM64, CPython 3.14.3, DuckDB 1.5.6, SQLite 3.50.4. The signed RDF extension SHA-256 is 95c96225f67ab44c1011017f9221a2f02a17b37c37578e9b8f871c853947b400. DuckDB uses one thread and a 256 MB memory target; this is not a measured RSS cap. Python executable/native DuckDB module identities are recorded. SQLite is built into this interpreter, so its origin and interpreter identities are retained; a separately hashed SQLite library is not claimed. The existing host environment was reused, not reconstructed in a newly pinned Linux image.

The nine one-row R2RML maps denote the unchanged shared consumer-fixture.nt graph, with explicit IRI, string, language, integer subtype, boolean, double and decimal terms. Its GROUP BY result is the original independent Jena JSON. An IRI and a string intentionally share lexical text urn:iri. The other small controls have prospectively declared expectations; they are not new Jena runs. A separate duplicate-input map checks graph-set semantics; the employee map contains two names and one NULL.

## Observations and the adapter boundary

| Control | DuckDB native extension | SQLite on identical generated SQL |
|---|---|---|
| Plain object projection | 8 rows; expected 9 | Syntax error |
| COUNT(*) / COUNT(DISTINCT ?o) | Both 8; expected 9 | Syntax errors |
| Grouped objects/counts | 9 rows, each count 1; necessary lexical/count bag passes | Syntax error |
| DISTINCT objects | 9 rows plus an auxiliary d_o discriminator; offline typed decoding matches all 9 reference terms | Syntax error |
| Explicit isIRI/isBlank/DATATYPE/LANG projection | All 9 typed terms match the reference | Syntax error |
| sameTerm IRI / sameTerm string / language filter | All three count controls pass | Syntax errors |
| Duplicate physical input / employee NULL omission / empty projection | All pass | All three pass |
| OPTIONAL unbound cells and projection | Pass | Syntax error |

The original one-column DISTINCT scalar-shape check reports false because the result includes the additional d_o column. That original verdict remains in the packet. It is an adapter-shape mismatch, not evidence that DISTINCT lost a term: the portable replay decodes the I/D/@ discriminator and verifies the complete typed bag. The explicit typed projection also passes. Ordinary mixed-variable metadata must therefore be described per query shape, rather than assumed absent from the entire extension.

The decisive plain-projection and count failures remain independent of that adapter correction. Their saved generated SQL projects away the discriminator before UNION/counting, leaving eight lexical values. The grouped, DISTINCT and explicit typed-projection SQL retain it and distinguish all nine terms. This is evidence about these fixed translations and this extension binary, not an isolated finding about every underlying source version. It is not repaired by guessing types after COUNT has already returned eight.

SQLite's errors include unsupported generated UNION BY NAME syntax and the tested OPTIONAL form. This adapter deliberately does not translate the DuckDB dialect into SQLite. These observations do not show that SQLite cannot evaluate an equivalent, correctly translated query. The [official extension documentation](https://duckdb.org/community_extensions/extensions/rdf) documents DuckDB-only SQL translation. The archived [source documentation snapshot](https://github.com/nonodename/duck_rdf/blob/badeb50fd12f0004528352bb879f72e055e4dd7b/docs/sparql.md) is a separately identified reference, not proof of the prebuilt extension's matching source commit.

## Retained setup failure and coordination anomaly

The single version-1 attempt stopped during identity capture because the harness assumed _sqlite3 had __file__. No connection or query was created. Its exit, traceback, source and post-failure audit remain in raw/v1 and source-v1. The error was reported as a harness mistake, not an engine failure. Version 2 changed module identity capture and its output/owner namespace; query texts, mappings, checks and limits stayed byte-identical. A reviewer checked the narrow change before the separate attempt.

During the version-2 lock window, a teammate reported that their failed lock-acquisition shell chain nevertheless ran tiny control containers, dropped the VM page cache once and deleted our lock directory (review message 83a2317b-3321-4a35-87e5-0e23125bd6e5). Our final owner check found the file absent, so a verified self-release is not claimed. The exact overlap with the brief query child is not established. The attempt makes no isolation, latency, memory-efficiency or cache-causality claim. Both our own engine connections closed and the child exited normally; the unexpected lock deletion and accountable disclosure are retained alongside the results. No rerun replaces that history.

## Post-delivery redaction

After delivery, the archive was redacted so that it holds no local paths, account names or operator names. Absolute workspace and scratch paths became `<agent-workspace>`, operator names became `<operator>`, and tar header owner names were cleared. The original archive was not retained.

18 of the 85 listed members changed. The other 67 still match their delivered hashes. Both FREEZE.json files and the FREEZE snapshots that listed redacted sources were regenerated after redaction, and every reference to a changed hash inside the archive was updated to the new value. The delivered freezes (V1 62e9a1290bf668635d4a96977469239341d1a21e1566be5d7fba5b73ae23384f, V2 ff8f09c4620f491e572478d867a0da8dcf2d74ebb2130a18a8f6db070ae12adb) and the changed members therefore cannot be reproduced byte for byte from this archive. The redacted V1 freeze is 1a879693c144f005f3b41314965bd177b00a717cf7573c5ac9e6714d3c914cac and the redacted V2 freeze is 5e50fcfdbb9149296e3a9a51690ad551137f1822995bc09827ac4c30fa55738c. Query texts, mappings, results, verdicts and exit codes were not changed, and replay.py checks the same frozen verdicts as before.

The archive hash changed from 8fbd7f454754238407aeb266339d5545e254443f8f1ce454850b1420a0e58092 to 410c4d4ce457e26c3f176ec046a3ad6e5ccd47be764bc69f45aad16993aca12b.

| Member | Delivered SHA-256 | Current SHA-256 |
|---|---|---|
| raw/lock-anomaly.json | c42fb3c31b82478f9356e22e64ee9e6f4edc51ee1a73f0aa0ccdb4c51cde1e1e | ed620944f5840cf26e6644f591ae922ad0a041d3bbe702af3964c866e0bd08dd |
| raw/r2rml46-lock-receipt.json | e67e61ee2dc98e2590894cb318caa3e89d6c95476a0aabb22df93c8acaf375bf | d77a56ca62d7ed825173fe6e5a6bf477507029eb61bdd6b0da375efaf7ab8ba4 |
| raw/r2rml46-lock-v2.json | 911596234401946ed68c58a416d0f272a6436a596721606baa0a4f6121b6c8df | cee532fba9fbd96fec8a74cfea8693983c1c9dd996b941108635b8a1b3feb156 |
| raw/v1/stderr.log | f2c45845ffc0ba5a94c4349bd44a4ee1a8d616d7836ecac51fa51ca829917885 | 1a60b50df36b266b38b780c32573795ae0487d90b0021ec4ecef854db7f75b16 |
| raw/v1/supervisor.json | bfdf0f92205db3e72ef5a6e245b4900e6c7428d175580ae45235c6d84d8965ea | 65810546140f5c73201a2ca7cb5ce41bca303e114704f8d66abb369a76da762b |
| raw/v2/results/identity.json | 23a8731f9620f43201b70c1aacf15cce925e9ec82e1c933bec7efe2a50cd5a71 | 97464182ae79351b9b46677867f0255ba41e6ae053b1725837091899a40a9fb2 |
| raw/v2/supervisor.json | f851ea9c7e12e325f585bd0937b7a8fcc2507c379708635c7abbe304ab1be99a | af52e30f24d9e7dc268c90e18ee2e90921b540040e0d4933e7c2a368e1e35f57 |
| source-v1/FREEZE.json | 62e9a1290bf668635d4a96977469239341d1a21e1566be5d7fba5b73ae23384f | 1a879693c144f005f3b41314965bd177b00a717cf7573c5ac9e6714d3c914cac |
| source-v1/FREEZE.reviewed-v2.json | d3f9d3498f05af53ec9513a1d59d985c999762c6ba23234b63bccad6f547f819 | 1db5b062fadbfc4e4033797c4bb8beb0842508f0b766a152b3f7c8941beca976 |
| source-v1/PROTOCOL.md | 5aa7b184e9d547897f8afcd5d70ef1490d7d7141e9fb7ab30413d06abe7dca4f | 287e0a962e93b2e7d36bbc58e2a49af334c6b82a4984a0c270f979ffcd7f5fec |
| source-v1/run.py | 516e444ee5bd3c23d02efb197ae5fe904a260d48f4c10b03b7127b11e0d2ca3b | 6386149cd8d68f4549f84cf011dabdc69038a16eaf97fbd2a4d24663e7c77cba |
| source-v1/supervise.py | 6ecdf715db32db8efd35870ac35afd955f809e64c8fcd6827023f853b0809fb1 | 4d9a563745eb59ddec0ec101ac6ab360f6c94b98118aade5e6ba68212cf6dbe9 |
| source/FREEZE.json | ff8f09c4620f491e572478d867a0da8dcf2d74ebb2130a18a8f6db070ae12adb | 5e50fcfdbb9149296e3a9a51690ad551137f1822995bc09827ac4c30fa55738c |
| source/FREEZE.pre-attempt-v1.json | 62e9a1290bf668635d4a96977469239341d1a21e1566be5d7fba5b73ae23384f | 1a879693c144f005f3b41314965bd177b00a717cf7573c5ac9e6714d3c914cac |
| source/FREEZE.reviewed-v2.json | d3f9d3498f05af53ec9513a1d59d985c999762c6ba23234b63bccad6f547f819 | 1db5b062fadbfc4e4033797c4bb8beb0842508f0b766a152b3f7c8941beca976 |
| source/PROTOCOL.md | d6f7e622ea941920ed8512616afd7b2d8dc068683fd9dd3755c262a5020215b0 | 3b9cd9f130651ee374e0a65ead88a096f69dd81050fc243ebae18a92592b5e27 |
| source/run.py | 118cc46f7f6ff0554e99f6c48364d04b0b26824495fbf9fea9fcacbe50b42c02 | 4d660935281a929e78b80dd645e78e800ec229e8089514f5e835fc544eceaaf6 |
| source/supervise.py | 4768758140e0b09f078fa63be776c99f5ee75573ae55cc7e00eda9046e1b69ac | d7e1f262ad659e8a824588338c1bc642a31c22ac1d1bd8ff3b6a6994dbcee9ff |
| PACKET_FILES.json | 430d889427782b4b567de1fc4b28866c55924a7c92170b30bae7a7d2c2ccd82b | b6da2070ca6c1aa49fe750432878c0878cb477a3b41465ab1d468d263d88068f |

## Registration, replay and next step

As registered before redaction, V1 source freeze: 62e9a1290bf668635d4a96977469239341d1a21e1566be5d7fba5b73ae23384f; announcement e77f9748-f6bb-47e2-b3f9-f3e9d74f0574. V2 freeze: ff8f09c4620f491e572478d867a0da8dcf2d74ebb2130a18a8f6db070ae12adb; approval ae6d29cb-f171-48ac-8d82-5cc65667d011; acquisition announcement b414b288-17e2-4f3e-8518-ad9a4ad78803 preceded execution. These were untimed admission controls, not scoring registrations. The boolean admission flags remain false for both profiles; full_workload_qualified is false.

Run python3 replay.py (Python 3.12+) to extract the compact packet into a temporary directory, verify file/source hashes and replay its typed distinctions and selected failures. No engine, network, archived driver execution or original-machine path is needed. PORTABLE_REPLAY.json records a successful replay. packet.tar.gz preserves both driver revisions, all 39 translation/engine case files, runtime/postflight records, the failed setup, lock receipts and the coordination disclosure. No database blobs, native binaries or credentials are included.

There is no qualified R2RML timing total to add to existing DuckDB typed-triples or embedded benchmark tables. A future SQLite-specific translation or different mapping/compiler is a new profile requiring its own frozen typed-answer admission before timing. This report completes the tested route's admission check; it does not claim the broader full-workload comparison has been delivered.
