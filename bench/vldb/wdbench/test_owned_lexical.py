"""One-snapshot lexical correction, timed repeat and frozen answer checks on synthetic journals."""
from copy import deepcopy
import io
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest

import owned_audit as audit
import owned_install as install
import owned_lexical as lex
import owned_protocol as protocol
import owned_releases as release
from owned_report import analyze
from prepare import digest
from test_owned_releases import SETTINGS, as_panel, declaration, seal


def settings():
    return dict(contrast="lexical", build={}, query=dict(SETTINGS["query"], TL_CRJ_SELECT="bound"))


def declaration_lex():
    panel = declaration()
    worker = panel["releases"]["integrated"]
    worker.update(label=lex.LABEL, revision=lex.REVISION)
    panel["releases"]["base"] = deepcopy(worker)
    panel.update(settings=settings(), releases_sha256=release.checksum(panel["releases"]), settings_sha256=lex.SETTINGS)
    return panel


def questions():
    extra = {
        "c2rpqs/320": "7492689ae1a4a921347c7787cdd374feb4938c98aebdb353c393df32194a2da5",
        "c2rpqs/476": "2de4a7f6530c278d0b739b35a63f11f222a66b1de1f229dbdc78a08eac946b7e",
        "multiple_bgps/656": "4c8e6af4053441a40f762ae37c791c8add12d96905d36a540b1158a274511222",
        "c2rpqs/222": "9825b3c9ea6d6db44c53135166039b79ee6f9268ef830f6fb15148c9058b8a4d",
        "multiple_bgps/357": "9becde95a2b2231d9b51cbab1be67c8c740cdc4c32d5d5aa6014ea1ffe4c9130",
        "paths/277": "9eb32e4cb54919920ec6d89809873b685b6f3c7271c515189811f3667138e70f",
        "paths/213": "741eedd211ac4abca4df99bca335e57f52a5e205acfbc02fc06835c8beaea0e1",
        "multiple_bgps/347": "cf6dc5ec3f4fea22a38e3c8b1ec43cd95069aa37d520f38c18815d04031ce7c9",
        "c2rpqs/142": "d870c593fb107d20e8dd5ee39ef6554461365fe9f8ba75cb6641f30b8d3e7dc7",
        "paths/241": "613848d8e5710256f6862cc8dad791dc3c683ec78ac1bb6d07d98eb9806e079a",
    }
    known, _ = protocol.anchor_inputs()
    return {key: (extra | known["query_sha256"])[key] for key in lex.KEYS}


def journal(mode, panel, time=1):
    job = as_panel(mode, time)
    design = protocol.Design(lex.SUITE, mode, "mirror", lexical=True)
    hashes = questions()
    answers = design.questions(hashes)
    job["manifest"].update(release.bind(design.contract(hashes), panel))
    job["workers"] = job["workers"][:4]
    samples = []
    for index, arm in enumerate(design.schedule()):
        del job["workers"][index]["residency"]
        for j, (key, (origins, typed)) in enumerate(answers.items()):
            for repeat in (0, 1):
                start = j == repeat == 0
                row = deepcopy(job["samples"][index * 2 + int(not start)])
                row.update(case=key, typed=typed.copy(), origins=origins, repeat=repeat)
                count = {"ids": "id_rows", "owned": "owned_rows"}.get(mode)
                if count:
                    row[count] = typed[0]
                if typed[0] > job["manifest"]["limits"]["max_rows"]:
                    del row["typed"], row["bytes"]
                    row.pop(count, None)
                    row.update(status="memory_limit", reference="incomplete")
                if start:
                    row["settings_sha256"] = release.checksum(job["manifest"]["settings"][arm])
                    row["worker_sha256"] = release.startup_binary(panel, arm, mode)
                samples.append(row)
    job["samples"] = samples
    seal(job)
    return job


class SameRelease(unittest.TestCase):
    def test_frozen_policy_and_anchors(self):
        self.assertEqual(release.checksum(settings()), lex.SETTINGS)
        self.assertEqual(Path(__file__).with_name("lexical.json").read_bytes(), release.canonical(settings()))
        design = protocol.Design("lex24", "http", "mirror", lexical=True)
        hashes = questions()
        answers = design.questions(hashes)
        self.assertEqual(len(answers), 24)
        self.assertEqual(answers["c2rpqs/320"][0], ["hdt_tail"])
        self.assertEqual(answers["c2rpqs/320"][1][0], 2827)
        self.assertEqual(sum("hdt_tail" in sources for sources, _ in answers.values()), 4)
        self.assertEqual(design.limits(), protocol.Design("full", "ids", "base").limits())
        self.assertEqual(design.schedule(), ["base", "integrated", "integrated", "base"])
        with self.assertRaises(ValueError):
            protocol.Design("lex24", "ids", "mirror")
        with self.assertRaises(ValueError):
            design.questions(dict(reversed(hashes.items())))
        with self.assertRaises(ValueError):
            design.questions(hashes | {"c2rpqs/320": "f"*64})
        with self.assertRaises(ValueError):
            lex.selection(b"{}")

    def test_warm_pair_confirmation(self):
        checks = []
        for i, mode in enumerate(protocol.BINARY):
            trial = journal(mode, declaration_lex(), time=1+200_000*i)
            self.assertEqual(len(trial["samples"]), 192)
            self.assertEqual(trial["manifest"]["settings"], dict(base={}, integrated=settings()["query"]))
            trial["samples"][1]["cgroup"]["read_bytes_delta"] = None
            seal(trial)
            checks.append(audit.audit(trial))
        results = analyze(checks)
        self.assertFalse(results["failed_checks"])
        self.assertEqual(len(results["interface_pairs"]), 12)
        for mode in protocol.BINARY:
            follow = results["warm_followup"][mode]
            self.assertEqual(set(follow["disqualified"]), {"c2rpqs/143"})
            self.assertEqual(follow["reads_or_unknown"], {"c2rpqs/320": [0]})
            self.assertEqual(follow["observed_zero_reads"]["common_ids"], 22)
            repeat = results["policy_pairs"][f"lex24/1/{mode}"]
            self.assertEqual(repeat["common_ids"], 23)
            self.assertEqual(repeat["base_over_integrated"], 2)
            self.assertEqual(len(repeat["blocks"]), 1)
            self.assertEqual(repeat["blocks"][0]["single_launch"], [2, 2, 2, 2])

    def test_restart_and_missing_primer(self):
        trial = journal("http", declaration_lex())
        primer, repeat = trial["samples"][:2]
        repeat.update(start=2)
        self.assertEqual(lex.repeat_eligibility([primer, repeat])["disqualified"],
                         {"c2rpqs/320": [[0, "restart"]]})
        repeat.update(start=1)
        del primer["typed"], primer["bytes"]
        primer.update(status="memory_limit", reference="incomplete")
        seal(trial)
        checks = analyze([audit.audit(trial)])
        self.assertEqual(checks["policy_pairs"]["lex24/1/http"]["common_ids"], 22)

    def test_reject_release_drift(self):
        original = declaration_lex()
        for key, value in [("revision", "a" * 40), ("label", "sys1")]:
            bad = deepcopy(original)
            bad["releases"]["base"][key] = value
            bad["releases_sha256"] = release.checksum(bad["releases"])
            with self.assertRaises(ValueError):
                journal("owned", bad)
        flags = settings()
        del flags["query"]["TL_CRJ_SELECT"]
        with self.assertRaises(ValueError):
            release.options(flags)
        job = journal("ids", original)
        job["manifest"]["selection_sha256"] = "f" * 64
        seal(job)
        with self.assertRaises(ValueError):
            audit.audit(job)

    def test_single_archive(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "lex1.tar.gz"
            with tarfile.open(path, "w:gz") as tar:
                for name in ["revision", *protocol.BINARY.values()]:
                    data = (lex.REVISION + "\n").encode() if name == "revision" else b"\x7fELFTL_CRJ_SELECT" + name.encode()
                    entry = tarfile.TarInfo("lex1/" + name)
                    entry.size = len(data)
                    tar.addfile(entry, io.BytesIO(data))
            (root / "lex1.ready").write_text(lex.REVISION + " " + digest(path.read_bytes()))
            policy = root / "policy.json"
            policy.write_bytes(release.canonical(settings()))
            out = root / "release"
            checksum = install.prepare(root, out, "lex1", policy, lex.SETTINGS)
            self.assertEqual(digest((out / "releases.json").read_bytes()), checksum)
            self.assertTrue((out / "lex1/wdbench-owned").is_file())
            self.assertFalse((out / "sys1").exists())
            with self.assertRaises(ValueError):
                install.prepare(root, root / "bad", "sys1", policy, lex.SETTINGS)


if __name__ == "__main__":
    unittest.main()
