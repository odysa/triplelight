"""Selector-specific checks on synthetic journals and private Linux workers."""
from copy import deepcopy
import io
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import owned_audit as audit
import owned_install as install
import owned_protocol as protocol
import owned_releases as release
from owned_report import analyze
from owned_selection import derive
from prepare import digest
from test_owned_releases import SETTINGS, as_panel, declaration, seal

POLICIES = derive(release.canonical(SETTINGS), release.checksum(SETTINGS))


def questions():
    checked, _ = protocol.anchor_inputs()
    hashes = {
        "paths/510": "ef87049b47d650487348c567fe1b933fa3cce5ffb8384753792670dd2097444d",
        "paths/213": "741eedd211ac4abca4df99bca335e57f52a5e205acfbc02fc06835c8beaea0e1",
        "c2rpqs/272": "046492905e1a36cf90596ab9b90486ac107899d4ec47b49b5c40499ab1b71aca",
    }
    return {k: (hashes | checked["query_sha256"])[k] for k in protocol.BOUND}


def selector_panel(same=True):
    panel = declaration()
    if same:
        panel["releases"]["base"] = deepcopy(panel["releases"]["integrated"])
        panel["releases_sha256"] = release.checksum(panel["releases"])
    panel["settings"] = deepcopy(POLICIES["selection" if same else "bound"])
    panel["settings_sha256"] = release.checksum(panel["settings"])
    return panel


def journal(mode, panel, time=1):
    job = as_panel(mode, time)
    hashes = questions()
    design = protocol.Design("bound7", mode, "mirror")
    answers = design.questions(hashes)
    job["manifest"].update(release.bind(design.contract(hashes), panel))
    samples = []
    for index, arm in enumerate(protocol.MIRROR):
        del job["workers"][index]["residency"]
        for j, (key, (origins, typed)) in enumerate(answers.items()):
            row = deepcopy(job["samples"][index * 2 + int(j > 0)])
            row.update(case=key, typed=typed, origins=origins, repeat=0)
            if mode != "http":
                row["id_rows" if mode == "ids" else "owned_rows"] = typed[0]
            if not j:
                row["settings_sha256"] = release.checksum(job["manifest"]["settings"][arm])
                row["worker_sha256"] = release.startup_binary(panel, arm, mode)
            samples.append(row)
    job["samples"] = samples
    seal(job)
    return job


class Selector(unittest.TestCase):
    def test_exactly_one_changed_flag_on_same_release(self):
        self.assertEqual(release.checksum(POLICIES["bound"]),
                         "105b933cdb4f4ee840e0776fb3d2c2e492a2261754f5bf3b7dadc00c02ce111a")
        self.assertEqual(release.checksum(POLICIES["selection"]),
                         "a45a09ebf3f9b028a4f1e66f04dc2e08934978b8d55d1e96f1225157b4060d15")
        for same in (True, False):
            template = {"schedule": protocol.MIRROR}
            panel = selector_panel(same)
            arms = release.bind(template, panel)["settings"]
            self.assertEqual(arms["base"], SETTINGS["query"] if same else {})
            self.assertEqual(arms["integrated"], dict(SETTINGS["query"], TL_CRJ_SELECT="bound"))
            if not same:
                panel["settings"]["contrast"] = "selection"
                panel["settings_sha256"] = release.checksum(panel["settings"])
                with self.assertRaisesRegex(ValueError, "identical binaries"):
                    release.bind(template, panel)
        with self.assertRaisesRegex(ValueError, "unknown bound"):
            release.options(dict(build={}, query={"TL_CRJ_SELECT": "auto"}))
        with self.assertRaisesRegex(ValueError, "invalid selection"):
            release.options(dict(SETTINGS, contrast="selection"))
        with self.assertRaisesRegex(ValueError, "already present"):
            full = POLICIES["bound"]
            derive(release.canonical(full), release.checksum(full))
        with self.assertRaisesRegex(ValueError, "identity"):
            derive(release.canonical(SETTINGS), "a" * 64)

    def test_bound7_exact_requests_answers_and_cross_mode_pairs(self):
        for same in (True, False):
            jobs = [audit.audit(journal(m, selector_panel(same), 1 + 200_000 * n))
                    for n, m in enumerate(protocol.BINARY)]
            report = analyze(jobs)
            self.assertEqual(report["assigned_ids"], 7)
            self.assertEqual(report["failed_checks"], [])
            for values in report["policy_pairs"].values():
                self.assertEqual((values["paired"], values["equal"], values["common_ids"]), (28, 28, 7))
            for job in report["jobs"].values():
                for arm in job["arms"].values():
                    self.assertEqual(arm["coverage"], {"jena": 12, "hdt": 16})
        amended = questions()
        amended["paths/510"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "bound request"):
            protocol.Design("bound7", "ids", "mirror").questions(amended)

    def test_startup_evidence_required_on_both_arms_only_at_launch(self):
        for index in (0, 1, 7):
            job = journal("ids", selector_panel())
            job["samples"][index]["worker_sha256"] = "b" * 64
            seal(job)
            with self.assertRaises(ValueError):
                audit.audit(job)

    def test_after_exec_uses_actual_inode_content_and_clean_environment(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "99"
            proc.mkdir()
            binary = root / "worker"
            binary.write_bytes(b"frozen")
            (proc / "exe").symlink_to(binary)
            env = b"RAYON_NUM_THREADS=4\0TL_CRJ_SELECT=bound\0"
            env += b"TRIPLELIGHT_HOST=127.0.0.1\0TRIPLELIGHT_SCRATCH_DIR=spill=1\0"
            flags = {"TL_CRJ_SELECT": "bound"}
            with patch.object(release, "Path", return_value=root):
                for extra in (b"TL_CRJ_SELECT=bound\0", b"TRIPLELIGHT_TRACE=1\0", b"RAYON_NUM_THREADS=8\0"):
                    (proc / "environ").write_bytes(env + extra)
                    with self.assertRaisesRegex(ValueError, "controls"):
                        release.child_hash(99, binary, flags, digest(b"frozen"), scratch="spill=1")
                (proc / "environ").write_bytes(env)
                attested = release.child_hash(99, binary, flags, digest(b"frozen"), scratch="spill=1")
                self.assertEqual(attested, release.checksum(flags))
                for altered in (env.replace(b"127.0.0.1", b"0.0.0.0"), env.replace(b"spill=1", b"spill=2"),
                                env + b"TRIPLELIGHT_HOST=127.0.0.1\0", env.split(b"TRIPLELIGHT_HOST")[0]):
                    (proc / "environ").write_bytes(altered)
                    with self.assertRaisesRegex(ValueError, "controls"):
                        release.child_hash(99, binary, flags, digest(b"frozen"), scratch="spill=1")
                binary.write_bytes(b"altered")
                with self.assertRaisesRegex(ValueError, "digest"):
                    release.child_hash(99, binary, flags, digest(b"frozen"), scratch="spill=1")

    def test_older_binary_and_revision_drift_fail_before_running(self):
        for revision, target in (("a", None), ("b", None), *(("a", m) for m in protocol.BINARY)):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                settings = root / "selection.json"
                settings.write_bytes(release.canonical(POLICIES["selection"]))
                archive = root / "sys1.tar.gz"
                with tarfile.open(archive, "w:gz") as tar:
                    members = {"revision": (revision * 40 + "\n").encode()}
                    for mode, name in protocol.BINARY.items():
                        members[name] = b"\x7fELF" + (b"TL_CRJ_SELECT" if mode != target else b"")
                    for name, payload in members.items():
                        item = tarfile.TarInfo("sys1/" + name)
                        item.size = len(payload)
                        tar.addfile(item, io.BytesIO(payload))
                (root / "sys1.ready").write_text("a"*40 + " " + digest(archive.read_bytes()))

                def prepare():
                    return install.prepare(root, root / "result", "sys1", settings, digest(settings.read_bytes()))

                if revision == "a" and target is None:
                    self.assertEqual(prepare(), digest((root / "result/releases.json").read_bytes()))
                else:
                    with self.assertRaisesRegex(ValueError, "selector key" if target else "revision drift"):
                        prepare()
