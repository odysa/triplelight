"""Synthetic evidence only. Exercise the public CLI without query files, processes or a database."""
from contextlib import redirect_stderr
import copy
from io import StringIO
import json
from unittest.mock import patch
import unittest

import audit
import audit_pack as evidence
from prepare import cases, digest, manifest
import run
from test_protocol import Fixture


SECRET = "do-not-publish.example"
SHA = digest(b"worker")
CONTROLS = {"memory.max": 128 << 20, "memory.swap.max": 0, "memory.oom.group": 1}


def write(root, files):
    for name, data in files.items():
        if name.endswith(".jsonl"):
            raw = b"".join(json.dumps(row).encode() + b"\n" for row in data)
        else:
            raw = evidence.encoded(data)
        (root / name).write_bytes(raw)


class Campaign(Fixture):
    def setUp(self):
        super().setUp()
        self.patterns(*([b"?x1 <urn:p> ?x2"] * 7))
        self.queries = {suite: cases(self.root, suite) for suite in ("gate", "full")}
        self.ids = [c.key for c in self.queries["full"]]
        self.labels = {k: "anchored_fragment" if i % 2 else "affected_predicate" for i, k in enumerate(self.ids)}
        values = {suite + "_manifest_sha256": digest(evidence.encoded(manifest(selected, suite)))
                  for suite, selected in self.queries.items()}
        values["cases_sha256"] = digest(evidence.encoded(self.labels))
        for override in (patch.dict(evidence.SUPPORT, values),
                         patch.object(audit, "WIDTHS", digest(evidence.encoded(dict.fromkeys(self.ids, 2))))):
            override.start()
            self.addCleanup(override.stop)
        self.java, self.tl = self.root / "java", self.root / "tl"
        self.java.mkdir()
        self.tl.mkdir()

    def receipts(self, jena=False, suite="gate", mapped=False, prior=None):
        selected = self.queries[suite]
        support = evidence.SUPPORT
        meta = dict(manifest(selected, suite), dataset=run.DATASET, expected_triples=run.TRIPLES,
                    boot=SECRET, **evidence.LIMITS)
        rows, leaves, records = [], [], {}
        if jena:
            artifacts = {"classes/HdtReference.class", "classes/HdtIndex.class", "lib/hdt-jena-3.0.10.jar",
                         "lib/jena-arq-4.3.2.jar", SECRET}
            if mapped:
                artifacts.add("classes/HdtVariant.class")
                meta.update(graph_variant=evidence.DERIVED, mapped_terms=55, mapped_triples=56,
                            mapping_sha256=support["mapping_sha256"])
            meta.update(hdt_sha256=support["hdt_sha256"], index_sha256=support["index_sha256"],
                        expected_subjects=support["expected_subjects"],
                        artifacts_sha256=dict.fromkeys(artifacts, SHA),
                        engine="Apache Jena ARQ 4.3.2 / hdt-jena 3.0.10", heap_mib=128)
            modes = ["jena"]
            statuses = ["ok", "ok", "unsupported_bnode", "transport_error", "oversized_rows", "ok", "ok"]
        else:
            modes = ["http", "ids"]
            meta.update(run.graph(False), manifest_sha256=evidence.STORE, graph_check="cardinality only",
                        stats=False, cache_mib=1, memory_mib=8, rayon_num_threads="2",
                        cgroup_v2=CONTROLS.copy(), binaries=dict.fromkeys(modes, SHA))
            statuses = ["ok", "ok", "unsupported_bnode", "worker_oom", "ok", "memory_limit", "ok"]
            if prior:
                meta.update(reference_sha256=prior["inputs_sha256"]["reference.json"],
                            reference_variant=prior["graph"],
                            cross_variant=prior["graph"] == evidence.ORIGINAL)
        for mode in modes:
            records[mode] = {}
            for i, case in enumerate(selected):
                state = statuses[i]
                row = dict(case=case.key, status=state, start=1 + int(i > 3), wall_ns=10, host=SECRET)
                if state == "ok":
                    n = int(i != 1)
                    row.update(typed=[n, digest(str(i).encode())], bytes=15)
                    row[mode + "_ns"] = 5
                    if mode != "http":
                        row["jena_rows" if jena else "id_rows"] = n
                if i == 3:
                    row["aborted"] = True
                if not jena:
                    answer = prior["modes"]["jena"]["outcomes"].get(case.key) if prior else None
                    row.update(mode=mode, reference=run.compare(row, answer if isinstance(answer, list) else None),
                               cgroup=dict(peak_bytes=50, oom_kill_delta=int(i == 3)))
                    if mode == "ids":
                        row["cross_mode"] = run.agreement(records["http"][case.key], row)
                    if i in (3, len(selected) - 1):
                        final = dict(peak_bytes=55, oom_kill=int(i == 3), oom=int(i == 3), max_events=1,
                                     read_bytes=None, pgmajfault=4, host=SECRET)
                        leaves.append(dict(mode=mode, start=row["start"], reason=state if i == 3 else "complete",
                                           ready=dict(peak_bytes=5), controls=CONTROLS.copy(), final=final))
                records[mode][case.key] = row
                rows.append(row)
        if jena:
            counts = dict(ok=len(rows)-3, unsupported_bnode=1, transport_error=1, oversized_rows=1)
            meta.update(answers={r["case"]: r["typed"] for r in rows if r["status"] == "ok"},
                        coverage={"all": counts, "fixture": counts})
            return {"reference.json": meta, "samples.jsonl": rows}
        return {"receipt.json": meta, "samples.jsonl": rows, "coverage.json": run.coverage(selected, records),
                "cgroups.jsonl": leaves}


class Audit(Campaign):
    def test_public_gate_overlap_and_status_partition(self):
        write(self.java, self.receipts(jena=True))
        write(self.root, {"labels": self.labels})
        self.assertEqual(audit.main(["scope", str(self.root), str(self.root/"labels"), str(self.root/"scope")]), 0)
        pack = self.root / "pack"
        self.assertEqual(audit.main(["pack", str(self.java), str(pack)]), 0)
        prior = json.loads(pack.read_bytes())
        write(self.tl, self.receipts(suite="full", prior=prior))
        output = self.root / "candidate"
        self.assertEqual(audit.main(["pack", str(self.tl), str(output), "--reference", str(pack)]), 0)
        result = self.root / "pairs"
        args = ["compare", str(pack), str(output), str(result), "--scope", str(self.root/"scope")]
        self.assertEqual(audit.main(args), 0)
        doc = json.loads(result.read_bytes())
        self.assertTrue(doc["cross_graph"] and doc["gate_overlap_only"])
        self.assertEqual(doc["selected"], 6)
        self.assertEqual(doc["pairs"]["jena/http"]["mapping_insensitive"]["selected"], 3)
        self.assertEqual(doc["pairs"]["jena/ids"]["columns_2"]["counts"],
                         dict(match=2, mismatch=0, match_rows=1, match_empty=1, neither=2, left_only=1, right_only=1))
        self.assertEqual(doc["pairs"]["jena/ids"]["all"]["incomplete_status_pairs"]["transport_error/worker_oom"], 1)
        for path in (result, pack, output):
            self.assertNotIn(SECRET, path.read_text())
        self.assertRaises(SystemExit, self.quiet, args)
        scope = json.loads((self.root / "scope").read_bytes())
        scope["labels"][self.ids[0]] = "anchored_fragment"
        self.assertRaises(ValueError, audit.dimensions, scope)
        scope["labels"] = self.labels
        scope["columns"][self.ids[0]] = 3
        self.assertRaises(ValueError, audit.dimensions, scope)
        write(self.java, self.receipts(jena=True, mapped=True))
        self.assertFalse(audit.compare(evidence.pack(self.java), json.loads(output.read_bytes()))["cross_graph"])

    def test_mismatch_is_saved_and_fails(self):
        write(self.tl, self.receipts())
        doc = evidence.pack(self.tl)
        doc["modes"]["ids"]["outcomes"][self.ids[0]] = [1, SHA]
        write(self.root, {"pack": doc})
        args = ["compare", str(self.root/"pack"), str(self.root/"pack"), str(self.root/"result")]
        self.assertEqual(audit.main(args), 1)
        pair = json.loads((self.root / "result").read_bytes())["pairs"]["http/ids"]
        self.assertEqual(pair["all"]["mismatch_ids"], self.ids[:1])

    def test_reject_forged_reference_and_ledger(self):
        for tamper in (
            lambda m: m.update(graph_variant=evidence.DERIVED),
            lambda m: m["query_sha256"].pop(self.ids[0]),
            lambda m: m["answers"].pop(self.ids[1]),
            lambda m: m["answers"].update({self.ids[0]: [True, digest(b"0")]}),
            lambda m: m.update(index_sha256=SHA),
            lambda m: m.update(coverage={}),
            lambda m: m.update(blank_node_check="isolated-v1"),
        ):
            docs = self.receipts(jena=True)
            tamper(docs["reference.json"])
            write(self.java, docs)
            self.assertRaises(ValueError, evidence.pack, self.java)
        write(self.java, self.receipts(jena=True))
        prior = evidence.pack(self.java)
        write(self.tl, self.receipts(prior=prior))
        self.assertRaises(ValueError, evidence.pack, self.tl)
        prior["inputs_sha256"]["reference.json"] = SHA
        self.assertRaises(ValueError, evidence.pack, self.tl, prior)

    def test_reject_bad_attempts_and_resource_claims(self):
        for tamper in (
            lambda r, s: r.pop(),
            lambda r, s: r.reverse(),
            lambda r, s: r[0].update(typed="timeout"),
            lambda r, s: r[0].update(typed=[False, SHA]),
            lambda r, s: r[0].update(typed=[1, "z"*64]),
            lambda r, s: r[0].update(bytes=1 << 28),
            lambda r, s: r[0].update(aborted=True),
            lambda r, s: r[0].update(http_status=503),
            lambda r, s: r[0].update(reference="match"),
            lambda r, s: r[2].update(typed=[1, SHA]),
            lambda r, s: r[6].update(id_rows=3),
            lambda r, s: r[6].update(cross_mode="incomplete"),
            lambda r, s: r[3].update(start=2),
            lambda r, s: s[0]["controls"].update({"memory.swap.max": 1024}),
            lambda r, s: s[0]["final"].update(peak_bytes=6),
            lambda r, s: s[0]["final"].update(oom_kill=0),
            lambda r, s: s[1]["final"].update(oom_kill=1),
            lambda r, s: s.pop(),
        ):
            docs = self.receipts()
            tamper(docs["samples.jsonl"], docs["cgroups.jsonl"])
            write(self.tl, docs)
            self.assertRaises(ValueError, evidence.pack, self.tl)

    def quiet(self, args):
        output = StringIO()
        with redirect_stderr(output):
            try:
                audit.main(args)
            finally:
                self.assertNotIn(SECRET, output.getvalue())

    def test_closed_public_schema_and_redacted_failures(self):
        write(self.tl, self.receipts())
        good = evidence.pack(self.tl)
        for attack in (
            lambda data: data.update(boot=SECRET),
            lambda data: data["modes"]["ids"]["segments"][0].update(path=SECRET),
            lambda data: data["modes"]["ids"]["outcomes"].update({self.ids[0]: SECRET}),
            lambda data: data["modes"]["ids"].update(worker_sha256=SECRET),
            lambda data: data["budgets"]["cgroup_v2"].update({"memory.oom.group": True}),
        ):
            bad = copy.deepcopy(good)
            attack(bad)
            self.assertRaises(ValueError, audit.compare, good, bad)
        sample = self.tl / "samples.jsonl"
        for raw in (sample.read_bytes().rstrip(), b'{"x": 1, "x": 2}\n', b'[NaN]', b'[1e309]', SECRET.encode()):
            sample.write_bytes(raw)
            self.assertRaises(SystemExit, self.quiet, ["pack", str(self.tl), str(self.root/"bad")])
            self.assertFalse((self.root / "bad").exists())
        for raw in (b'{"x":1,"x":2}', b'[NaN]', b'[1e309]'):
            self.assertRaises(ValueError, evidence.parse, raw)


if __name__ == "__main__":
    unittest.main()
