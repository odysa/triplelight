"""Replay terminal scalar evidence with adversarial grammar, worker replies and telemetry."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from . import product_capture as capture, product_fixture as fixture, product_score as score, terminal_products as products
from budget_report import FIELDS
from factor_diagnostic import encoded
from factor_panel import LIMITS, expected_document
from factor_scope import digest


def query(body):
    return f"SELECT * WHERE {{ {body} }}".encode()


def case(body):
    return SimpleNamespace(key="opaque", query=query(body))


class Syntax(unittest.TestCase):
    def test_independent_variables_in_every_position(self):
        for body in ("?s <urn:p> ?o . ?t <urn:p> ?r", "?s ?p ?o . ?t ?q ?r",
                     "<urn:a> <urn:p> <urn:b> . <urn:a> <urn:p> <urn:b>"):
            atoms = body
            for i, name in enumerate(("?s", "?p", "?o", "?t", "?q", "?r")):
                atoms = atoms.replace(name, f"?x{i}")
            self.assertEqual(products.disjoint(query(atoms)), 2)
        for body in ("?x1 ?x2 ?x3 . ?x3 ?x4 ?x5", "?x1 ?x2 ?x3 . ?x4 ?x2 ?x5",
                     "?x1 ?x2 ?x1 . ?x3 ?x4 ?x5", "?x1 ?x2 ?x3",
                     "?x1 ?x2 ?x3 OPTIONAL { ?x4 ?x5 ?x6 }"):
            self.assertIsNone(products.disjoint(query(body)))
        for count in (42, 43):
            source = " . ".join(f"?x{3*i} ?x{3*i+1} ?x{3*i+2}" for i in range(count))
            self.assertEqual(products.disjoint(query(source)), count if count == 42 else None)

    def test_exact_vectors_and_rejections(self):
        item = case("?x1 ?x2 ?x3 . ?x4 ?x5 ?x6")
        good = dict(factors=[0, 2], exact=True)
        for forced in (False, True):
            proof = dict(proofs={item.key: dict(bounded=good)} if forced else {},
                         controls={} if forced else {item.key: good})
            product, = products.resolve([item], proof)
            self.assertEqual(product.count, 0)
            self.assertEqual(product.tier, "joint_refusal" if forced else "control")
            with self.assertRaises(ValueError):
                list(products.resolve([item], dict(proofs={item.key: dict(bounded=good)}, controls={item.key: good})))
        for error in (None, dict(good, exact=False), dict(good, factors=[False, 1]),
                      dict(good, factors=[0]), dict(good, factors=[-1, 0])):
            with self.assertRaises(ValueError):
                list(products.resolve([item], dict(proofs={}, controls={item.key: error} if error else {})))

    def test_widths_and_pairing(self):
        items = []
        for i, width in zip((63, 64, 65, 128, 129), ("i64", "u64_only", "u128_only", "u128_only", "overflow"),
                            strict=True):
            p = products.Product(str(i), str(i).encode(), (2,) * (i - 1), "control")
            self.assertEqual(p.width, width)
            items.append(p)
        order = list(capture.assignment(items))
        self.assertEqual(len(set(order)), len(items) * 2)
        for i, p in enumerate(items):
            controls = [m for q, m in order if q == p.query]
            self.assertEqual(controls, ["wide", "off"] if i % 2 else ["off", "wide"])


class Answers(unittest.TestCase):
    def test_result_spelling_and_bounds(self):
        for value in (0, 1, (1 << 63) - 1, 1 << 64, (1 << 128) - 1):
            self.assertEqual(score.scalar(encoded(expected_document(value))), value)
        for value in (-1, "+1", " 1", "-0", "01", "1.0", "0e0", 1 << 128):
            self.assertIsNone(score.scalar(encoded(expected_document(value))))
        doc = expected_document(2)
        for field, value in (("value", 2), ("type", "uri"), ("datatype", "urn:bad"), ("lang", "en")):
            changed = deepcopy(doc)
            changed["results"]["bindings"][0]["n"][field] = value
            self.assertIsNone(score.scalar(encoded(changed)))
        self.assertIsNone(score.scalar(encoded(doc).replace(b'"value":', b'"value":"2","value":')))

    def test_trace_identity_and_missing_activations(self):
        item = products.Product("k", b"x", (2, 3), "control")
        raw = (b"plan_trace strategy=count-product-wide patterns=2 in=1 out=1 us=2 "
               b"counts=2 bits=3 materialized_rows=0\n")
        row = dict(status="ok", number=6)
        self.assertEqual(score.route(raw, "wide", row, item), "wide")
        self.assertEqual(row["probes"], 2)
        self.assertEqual(score.route(raw, "off", row, item), "unexpected_activation")
        self.assertEqual(score.route(b"", "wide", row, item), "fallback")
        for data in (raw * 2, raw.replace(b"counts=2", b"counts=3"), raw.replace(b"bits=3", b"bits=64"),
                     raw.replace(b"counts=2", b"counts=1"),
                     raw.replace(b"patterns=2", b"patterns=4"), raw.replace(b"rows=0", b"rows=1")):
            self.assertEqual(score.route(data, "wide", row, item), "invalid_trace")

    def test_failures_and_witnesses_do_not_pool(self):
        item = products.Product("k", b"x", (1 << 40, 1 << 40), "joint_refusal")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            packet = dict(query=digest(item.query), reply=dict(status="window"), mode="wide")
            row = score.score(root / "absent", packet, item, "wide")
            self.assertEqual(row["status"], "window")
            packet.update(body=encoded(expected_document(1 << 80)).hex(), shutdown="complete",
                          reply=dict(status="ok", id_rows=1), samples=[None])
            budget = dict.fromkeys(FIELDS, 0)
            budget.update(request=1, v=1, limit_bytes=LIMITS["memory_mb"] << 20, saturated=False, force_rows=None)
            (root / "budget-1").write_bytes(encoded(budget).replace(b"\n", b" "))
            (root / "trace").touch()
            row = score.score(root, packet, item, "wide")
            self.assertEqual(score.compare(row, item.count), "match")
            self.assertEqual(score.compare(row, None), "unavailable")
            self.assertEqual(score.compare(row, item.count - 1), "mismatch")
            self.assertEqual(row["route"], "fallback")
            packet["shutdown"] = "failed"
            damaged = score.score(root, packet, item, "wide")
            self.assertEqual(score.compare(damaged, item.count), "failed_shutdown")
            packet["reply"]["id_rows"] = 2
            self.assertEqual(score.score(root, packet, item, "wide")["status"], "invalid_scalar")
            with self.assertRaises(ValueError):
                score.score(root, packet, item, "off")

    def test_shutdown_traces_and_independent_votes_are_separate(self):
        one = products.Product("ok", b"1", (1, 2), "control")
        two = products.Product("no", b"2", (1, 2), "control")
        err = dict(status="storage_error", route="unconfirmed")
        ok = dict(status="ok", route="wide", probes=2, number=2)
        attempts = {(p.query, mode): err if mode == "off" else ok for p in (one, two) for mode in capture.CONTROLS}
        result = score.group([one, two], attempts, {one.key: 3})
        self.assertEqual(result["transitions"], {"storage_error to match": 2})
        self.assertEqual(result["independent_transitions"], {"storage_error to mismatch": 1})
        self.assertEqual(result["modes"]["wide"]["independent"], dict(mismatch=1, unavailable=1))
        self.assertEqual(result["modes"]["wide"]["probes"], 4)
        self.assertEqual(result["modes"]["off"]["activations"], 0)


class Generated(unittest.TestCase):
    def test_range_classification_and_zero_variants(self):
        items = list(fixture.items())
        self.assertEqual(len(set(items)), 13)
        self.assertEqual(len(fixture.graph().splitlines()), 511)
        self.assertEqual(sum(p.count == 0 for p in items), 4)
        self.assertEqual(sorted(p.count.bit_length() for p in items if p.count), [17, 57, 64, 65, 81, 121, 128, 129, 137])
        for mode, width in (("off", 64), ("wide", 128)):
            for p in items:
                answer = fixture.classify(p, mode, dict(status="storage_error"))
                if p.count.bit_length() > width:
                    self.assertEqual(answer, "outside_storage_error")
                    self.assertEqual(fixture.classify(p, mode, dict(number=0)), "outside_mismatch")
                else:
                    self.assertEqual(answer, "storage_error")
                    self.assertEqual(fixture.classify(p, mode, dict(number=p.count)), "match")


class Registration(unittest.TestCase):
    def test_scope_is_the_exact_union_of_atom_and_width_groups(self):
        root = Path(__file__).resolve().parents[2] / "bench/results/wd-terminal-products"
        plan = score.read(root / "schedule.json")
        self.assertEqual(digest(encoded(plan)), "6381b482f2c4267e5e441d5538af812c4ea8723a70b5969e120f24e2e7efaf1d")
        self.assertEqual(plan["controls"], list(capture.CONTROLS))
        self.assertEqual(plan["worker"], capture.REVISION)
        data = score.read(root / "scope.json")
        self.assertEqual(digest(encoded(data)), plan["scope"])
        self.assertEqual(data["store"], plan["store"])
        self.assertEqual(data["manifest"], products.MANIFEST)
        self.assertEqual(data["proofs"], products.PROOFS)
        self.assertEqual(data["memory"], products.archived.MEMORY)
        for field, values in data["aggregate"].items():
            for name, n in values.items():
                self.assertEqual(n, sum(group[field].get(name, 0) for group in data["atoms"].values()))
        totals = data["aggregate"]["totals"]
        self.assertEqual(totals, dict(eligible=227, empty=9, factors=476, over_cap=213))
        self.assertEqual(sum(count for _, count in data["bits"]), totals["eligible"])
        self.assertEqual([bits for bits, _ in data["bits"] if bits > 63], [64, 81])
        self.assertEqual(plan["attempts"], len(capture.CONTROLS) * totals["eligible"])
