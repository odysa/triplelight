"""Optional differential smoke test on a private three-triple fixture."""
import json
import os
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import owned_releases as releases

from owned_bench import ObservedWorker, request
from owned_protocol import ARMS, BINARY
from prepare import Case, digest
from run import canonical
from worker import session

ENGINES = {key: os.getenv("WDBENCH_" + key.upper()) for key in BINARY}


def example(text, names, rows):
    case = Case("fixture", 1, f"SELECT * WHERE {{ {text} }}".encode())
    body = json.dumps(dict(head=dict(vars=names), results=dict(bindings=rows))).encode()
    return case, (["fixture"], canonical(body, False))


@unittest.skipUnless(all(ENGINES.values()), "set WDBENCH_HTTP, WDBENCH_IDS, WDBENCH_OWNED")
class ResultInterfaces(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        nt, base = root / "input.nt", root / "base"
        nt.write_text('<urn:a> <urn:p> <urn:b> .\n<urn:a> <urn:p> <urn:c> .\n<urn:b> <urn:q> "foo"@en .\n')
        subprocess.run([ENGINES["http"], "build-disk", nt, base, "--build-external"],
                       check=True, capture_output=True, timeout=60)
        self.options = dict(cache_mb=16, memory_mb=128, timeout=30, grace=2, startup_timeout=30,
                            store=base, expected_triples=3, max_rows=100, max_bytes=4096)

    def test_exact_bags_unbound_zero_width_paths_and_duplicates(self):
        names = ["x1", "x2"]
        first, second = (dict(x1=dict(type="uri", value="urn:" + v)) for v in ("b", "c"))
        literal = dict(x2={"type": "literal", "value": "foo", "xml:lang": "en"})
        cases = [
            example("<urn:a> <urn:p> <urn:b>", [], [{}]),
            example("<urn:a> <urn:p> <urn:d>", [], []),
            example("<urn:a> <urn:p>+ ?x1", ["x1"], [first, second]),
            example("<urn:a> <urn:p> ?x1 OPTIONAL { ?x1 <urn:q> ?x2 }", names, [first | literal, second]),
            example("{ <urn:a> <urn:p> ?x1 } UNION { <urn:a> <urn:p> ?x1 }", ["x1"], [first, second] * 2),
        ]
        for arm, switches in ARMS.items():
            opts = SimpleNamespace(**self.options, **switches)
            for mode, binary in ENGINES.items():
                with self.subTest(arm=arm, mode=mode), session(mode, binary, opts, worker_type=ObservedWorker) as w:
                    for index, (q, reference) in enumerate(cases):
                        sample = request(w, q, reference, opts.max_rows)
                        self.assertEqual(sample["reference"], "match", sample)
                        self.assertEqual("startup_ns" in sample, index == 0)
                        self.assertLessEqual(sample[mode + "_ns"], sample["wall_ns"])

    @unittest.skipUnless(sys.platform == "linux", "live /proc attestation requires Linux")
    def test_release_controls_reach_each_process(self):
        expected = dict(x1=dict(type="uri", value="urn:b"))
        case, answer = example("<urn:a> <urn:p> ?x1 FILTER(?x1 = <urn:b>)", ["x1"], [expected])
        lexical = releases.options(json.loads(Path(__file__).with_name("lexical.json").read_bytes()))
        with patch.dict(os.environ, {"RAYON_NUM_THREADS": "4", "TL_CRJ_TRACE": "must-not-escape"}):
            for flags in ({}, {"TL_CRJ": "paired", "TL_PACKED_SOURCE": "all", "TL_REPR_INTERSECT": "packed"},
                          {"TL_CRJ_SELECT": "bound"}, lexical):
                for mode, binary in ENGINES.items():
                    pin = digest(Path(binary).read_bytes()) if "TL_CRJ_SELECT" in flags else None
                    options = SimpleNamespace(**self.options, release_settings=flags, startup_binary=pin)
                    with self.subTest(mode=mode, flags=flags), session(mode, binary, options,
                                                                      worker_type=ObservedWorker) as w:
                        first = request(w, case, answer, options.max_rows)
                        self.assertEqual(first["reference"], "match", first)
                        self.assertEqual(first["settings_sha256"], releases.checksum(flags))
                        self.assertEqual(first.get("worker_sha256"), pin)
                        again = request(w, case, answer, options.max_rows)
                        self.assertEqual(again["reference"], "match", again)
                        self.assertNotIn("settings_sha256", again)
                        self.assertNotIn("worker_sha256", again)

    def test_capped_answers_are_never_verified(self):
        case, answer = example("<urn:a> <urn:p>+ ?x1", ["x1"], [])
        for mode, binary in ENGINES.items():
            for cap in ("rows", "bytes"):
                opts = SimpleNamespace(**(self.options | {"max_" + cap: 1}), **ARMS["base"])
                with self.subTest(mode=mode, cap=cap), session(mode, binary, opts, worker_type=ObservedWorker) as w:
                    sample = request(w, case, answer, opts.max_rows)
                    self.assertEqual(sample["status"], "oversized_" + cap)
                    self.assertEqual(sample["reference"], "incomplete")
                    self.assertNotIn("typed", sample)


if __name__ == "__main__":
    unittest.main()
