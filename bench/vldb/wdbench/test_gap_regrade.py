"""Exercise the W1 archive and roster boundary with full ID order and tiny generated frames."""
from contextlib import redirect_stdout
from functools import lru_cache
import gzip
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import gap_attempts, gap_compare, gap_pack, gap_provenance, gap_regrade, gap_roster, gap_supplement
from . import test_gap_compare as campaign, test_gap_pack as fixture
from audit_pack import encoded, ordered, parse
from owned_audit import lines
from prepare import digest
import run


def synthetic(name, proof, selected, known, blanks, additions):
    """All workers agree on one wrong bag. Two workers also hit one additional refusal."""
    extra = next(k for k in blanks if k != "c2rpqs/526")
    unknown = [c.key for c in selected if c.key not in known and c.key not in additions]
    pack = campaign.archive(name, proof, selected, known, blanks, extra, unknown)
    mode = name.split("-")[1]
    gauges = dict.fromkeys(gap_attempts.GAUGES, 1)
    delta = gauges | {k + "_delta": 0 for k in gap_attempts.COUNTERS}
    snap = gauges | dict.fromkeys(gap_attempts.COUNTERS, 0)
    workers = [dict(mode=mode, start=1, reason="complete", worker_exit=-15, controls=gap_roster.CGROUP,
                    ready=snap, final=snap)]
    rows = {}
    for row in pack["samples"]:
        key = row["case"]
        if key in ("c2rpqs/504", "c2rpqs/521") or key == "c2rpqs/507" and name in ("A-ids", "P-http"):
            count, sha, labels = additions[key]
            if key == "c2rpqs/521":
                sha = digest(b"wrong answer with matching cardinality")
            row = campaign.run_record(key, mode, [count, sha], known, {key: labels})
        rows[key] = dict(row, cgroup=delta)
    pack["config"].update(gap_roster.BUDGET)
    pack.update(samples=list(rows.values()), workers=workers, cgroups_sha256=digest(lines(workers)),
                coverage_sha256=digest(encoded(run.coverage(selected, {mode: rows}))))
    pack["samples_sha256"] = digest(lines(pack["samples"]))
    del pack["summary"]
    pack["summary"] = gap_pack.replay(pack)
    return pack


class Roster(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = root = Path(folder.name)
        fixture.evidence(root)
        proof = gap_provenance.evidence(root)
        cache = patch.object(gap_provenance, "reference_data", lru_cache()(gap_provenance.reference_data))
        cache.start()
        cls.addClassCleanup(cache.stop)
        known, _, blanks = gap_provenance.reference_data(run.ISOLATED_BNODES, gap_compare.V3)
        selected = ordered("full")
        groups = gap_supplement.load()
        extra = groups["pairs"] | groups["witness"]
        # Replace exactly the manifest and first-sweep hashes of our constructed fixture.
        base = patch.dict(gap_roster.BUDGET, manifest_sha256=fixture.STORE["MANIFEST"])
        base.start()
        cls.addClassCleanup(base.stop)
        cls.paths, cls.packs = [], {}
        for name in gap_compare.ORDER:
            pack = synthetic(name, proof, selected, known, blanks, extra)
            path = root / (name + ".json.gz")
            path.write_bytes(gzip.compress(encoded(pack), compresslevel=1, mtime=0))
            cls.paths.append(str(path))
            cls.packs[name] = pack | {"archive_sha256": digest(path.read_bytes())}
        lock = patch.dict(gap_roster.FIRST, {k: cls.packs["A-ids"][k] for k in gap_roster.FIRST})
        lock.start()
        cls.addClassCleanup(lock.stop)

    def test_posthoc_disagreement_survives_four_way_equality(self):
        file, out = self.root / "roster.json", self.root / "report.json"
        with redirect_stdout(StringIO()):
            gap_roster.main([*self.paths, "--output", str(file)])
            lock = digest(file.read_bytes())
            args = [*self.paths, "--roster", str(file), "--roster-sha256", lock]
            self.assertEqual(gap_regrade.main([*args, "--output", str(out)]), 1)
            self.assertEqual(gap_regrade.main([*args, "--check", str(out), "--sha256", digest(out.read_bytes())]), 1)
        result = parse(out.read_bytes())
        self.assertTrue(result["primary_clean"])
        self.assertFalse(result["clean"])
        self.assertEqual(result["union_references"], 1265)
        self.assertEqual(result["overlap"]["supplementary"]["masks"], {"0000": 14, "1010": 1, "1111": 1})
        self.assertEqual(sum(result["overlap"]["union"]["masks"].values()), 2658)
        for name, slot in result["slots"].items():
            self.assertEqual(sum(slot["primary_outcomes"].values()), 2658)
            self.assertEqual(slot["supplementary"]["witness"]["disagreements"], ["c2rpqs/521"])
            self.assertEqual(slot["supplementary_agreed"], 2 if name in ("A-ids", "P-http") else 1)
            self.assertEqual(slot["primary_verified"], slot["primary_outcomes"]["match"])
        with self.assertRaisesRegex(ValueError, "roster digest"):
            gap_roster.locked(self.paths, file, "0" * 64)
        file.write_bytes(file.read_bytes() + b" ")
        with patch.object(gap_roster, "read", return_value=self.packs), self.assertRaisesRegex(ValueError, "archives"):
            gap_roster.locked(self.paths, file, digest(file.read_bytes()))

    def test_wrong_order_treatment_or_registered_budget(self):
        with self.assertRaisesRegex(ValueError, "expected A-ids"):
            gap_roster.roster(dict(reversed(self.packs.items())))
        with patch.dict(gap_roster.FIRST, receipt_sha256="f" * 64), self.assertRaisesRegex(ValueError, "stock IDs"):
            gap_roster.roster(self.packs)
        for key, value, problem in (("crj", "auto", "treatment"), ("memory_mib", 4096, "limits")):
            updated = {n: dict(p, config=dict(p["config"])) for n, p in self.packs.items()}
            for n, pack in updated.items():
                if key == "memory_mib" or n.startswith("P-"):
                    pack["config"][key] = value
            with self.assertRaisesRegex(ValueError, problem):
                gap_roster.roster(updated)
