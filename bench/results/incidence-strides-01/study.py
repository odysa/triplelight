"""Immutable input checks and geometry. No contact with full graph images."""

from __future__ import annotations
import hashlib
import csv
import io
import sys

from pins import ROOT, HISTORY, E, read, small, sha as small_sha, manifest

KIT = HISTORY / "incidence-coarse-source-01" / "core"
OLD = HISTORY / "incidence-coarse-01" / "evidence"
CENSUS = HISTORY / "incidence-reversible-01" / "evidence"
EXTENTS = HISTORY / "incidence-extents-01"
LIMIT = 2_500_000_000
SPECS = {998: (1024, 4096), 1749: (512, 4096)}
SMALL = {2: (64, 128), 7: (64, 512)}


PINS = manifest(E / "pair.seal")["inputs.sha256"]
_before = sys.path.copy()
sys.path[:0] = [str(KIT), str(KIT / "access")]
import driver as d
from access import Reader as Reader
from wire import Image as Image

sys.path[:] = _before


def records(p):
    with p.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def tsv(rows, fields=d.META):
    f = io.StringIO()
    out = csv.DictWriter(f, fields, delimiter="\t", lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return f.getvalue().encode()


def anchor(p, r):
    q = 1 + ((p["n"] - 1) >> p["b"])
    interior = (p["g"] - 1) // r
    return 8 * interior, d.packed((p["b"] + 1) * q * interior)


def change(p, t, strides):
    a, b = strides
    assert p["mode"] == "I" and a == p["R"] < b <= 4096 and b % a == 0
    old = anchor(p, a)
    assert old == (t["walk"], t["samples"]) and sum(old) == p["anchors"]
    walk, samples = anchor(p, b)
    saving = sum(old) - walk - samples
    result = dict(p, R=b, anchors=walk + samples, frame_max=p["frame_max"] - saving)
    body = dict(t, R=b, walk=walk, samples=samples, actual=t["actual"] - saving)
    return result, body


def directory(layout):
    import struct

    out = bytearray()
    at = rows = 0
    for t in layout:
        out.extend(struct.pack("<4Q", t["p"], t["n"], at, t["actual"]))
        at += t["actual"]
        rows += t["n"]
    out.extend(struct.pack("<8s3Q", b"TLCRS001", len(layout), rows, at))
    return bytes(out)


class Study:
    def __init__(self, tiny=False):
        self.tiny = tiny
        self.targets = SMALL if tiny else SPECS
        src = KIT / "tiny" if tiny else OLD
        self.old = None  # only an acquisition receives an explicit real image
        self.a = d.table((src if tiny else KIT) / "plan.tsv", d.META)
        self.pa = d.table(src / "pack.tsv", d.ACTUAL)
        self.truth = records(src / "streams.tsv")
        self.b, self.pb = self.a[:], self.pa[:]
        self.old_sha = (
            read(src / "passed.json")["image"]
            if tiny
            else read(src / "verified.json")["image_sha256"]
        )
        self.seg_sha = read(KIT / "tiny/passed.json")["source"] if tiny else d.IMAGE
        self.seg_bytes = 97296 if tiny else d.EXPECTED["bytes"]
        self.rows = sum(p["n"] for p in self.a)
        self.view = []
        self.directory_bytes = 32 * (1 + len(self.a))
        self.before = self.directory_bytes + sum(t["actual"] for t in self.pa)
        truth = self.truth if tiny else records(CENSUS / "digests.tsv")
        self.selected = []
        self.audit = []
        for i, (p, t, u, v) in enumerate(
            zip(self.a, self.pa, self.truth, truth, strict=True)
        ):
            assert i == p["i"] == t["i"] == int(u["i"]) == int(v["i"])
            assert all(p[k] == t[k] for k in ("p", "n", "mode", "b", "R"))
            assert all(int(u[k]) == t[k] for k in ("p", "n"))
            assert all(u[k] == v[k] for k in ("PSO", "POS"))
            assert (
                t["actual"]
                == 192 + p["axes"] + t["hist_bytes"] + p["anchors"] + p["residual"]
            )
            assert t["hist_bytes"] == d.packed(t["hist_bits"])
            if i in self.targets:
                self.b[i], self.pb[i] = change(p, t, self.targets[i])
                self.selected.append(dict(self.b[i], i=len(self.selected)))
                self.audit.append(dict(self.pb[i], i=len(self.audit)))
                self.view.append(
                    dict(
                        frame=i,
                        n=p["n"],
                        g=p["g"],
                        b=p["b"],
                        q=1 + ((p["n"] - 1) >> p["b"]),
                        **{
                            k: [t[k], self.pb[i][k]]
                            for k in ("R", "walk", "samples", "actual")
                        },
                    )
                )
        assert len(self.selected) == 2
        self.after = self.directory_bytes + sum(t["actual"] for t in self.pb)
        self.pair = 96 + sum(t["actual"] for t in self.audit)
        self.same = self.after - self.directory_bytes - (self.pair - 96)
        assert self.pair + (64 << 20) < LIMIT
        if not tiny:
            baseline, proof = d.reference(CENSUS.parent)
            assert self.a == baseline and truth == proof
            assert (KIT / "plan.tsv").read_bytes() == tsv(self.a)
            assert [
                i for i, (a, b) in enumerate(zip(self.a, self.b, strict=True)) if a != b
            ] == list(SPECS)
            ext = read(EXTENTS / "all.json")["summary"]
            assert (
                self.rows == ext["rows"] == d.EXPECTED["rows"]
                and ext["seg_bytes"] == self.seg_bytes
            )
            self.pos = ext["orders"]["pos"]["size"]
            assert self.pos == 4_723_253_938 and self.pos - self.after == 4_556_130
            assert read(CENSUS / "registration.json")["expected"] == d.EXPECTED
            assert self.before == read(OLD / "verified.json")["bytes"] == 4_814_939_928
            assert self.after == 4_718_697_808
            assert len(self.pa) == 8604
            assert small_sha(src / "streams.tsv") == d.STREAMS
            assert small_sha(src / "orders.json") == d.ORDERS
        self.candidate = tsv(self.b)
        self.chosen = tsv(self.selected)

    def design(self):
        return dict(
            pins=PINS,
            selection=self.view,
            planned_numeric_bytes=self.after,
            prior_bytes=self.before,
            planned_ceiling=self.directory_bytes + sum(p["frame_max"] for p in self.b),
            predicted_saving=self.before - self.after,
            unmodified_body=self.same,
            unchanged_count=len(self.pa) - 2,
            directory=self.directory_bytes,
            selected_with_local_directory=self.pair,
            selected_rows=sum(p["n"] for p in self.selected),
            total_rows=self.rows,
            source_sha256=self.seg_sha,
            baseline_image_sha256=self.old_sha,
            reference_pos_bytes=None if self.tiny else self.pos,
            full_plan_sha256=hashlib.sha256(self.candidate).hexdigest(),
            subset_plan_sha256=hashlib.sha256(self.chosen).hexdigest(),
            disk_budget=LIMIT,
        )


def sources(mode):
    # Reconstruct the original adapter from the public SEG reader.
    assert mode in ("pair", "single")
    raw = small(CENSUS.parent / "src/base.rs").decode()
    base = raw.split("// Low-cardinality test oracle")[0]
    base = base.replace("pub(crate) mod whole;", "").replace(
        "whole::HELD", "crate::FOOTER"
    )
    base += '\ninclude!("axes.rs");\n'
    assert (
        hashlib.sha256(base.encode()).hexdigest()
        == "422852add8fa8680776f08774e6d770da52a9cd5f3383d735141ee45b7380b18"
    )
    result = {
        k: small(KIT / "native" / k)
        for k in ("main.rs", "pack.rs", "audit.rs", "axes.rs")
    }
    for old, new in (
        ("Self::open_kind(path, false)", "Self::open_kind(path, false)?.selected()"),
        (
            "fn bytes(&self) -> u64 {\n        self.bytes\n    }",
            "fn bytes(&self) -> u64 {\n        self.view_bytes()\n    }",
        ),
    ):
        assert base.count(old) == 1
        base = base.replace(old, new)
    result["base.rs"] = (base + '\ninclude!("selector.rs");\n').encode()
    result["selector.rs"] = small(ROOT / (mode + ".rs"))
    return result
