"""Check inference without an HDT, including order sensitivity and execution censoring."""
from copy import deepcopy
from itertools import product
import unittest

from . import fixtures as f, separator, separator_observed as observe
from . import separator_scope as scope, separator_tiny_scope as tiny, separator_trial
from audit_pack import parse


class Scope(unittest.TestCase):
    def test_frozen(self):
        record = separator_trial.registration()
        labels = observe.signatures(record)
        summary = scope.summarize(list(labels.values()))
        self.assertEqual(summary, dict(labels=dict(entry=59, later=115, none=41, depends=3, unsupported=2),
                                       complete=59, positive=172, enumerated=5))
        sensitive = [(i, v["productive_orders"], v["orders"]) for i, v in enumerate(labels.values()) if v["orders"]]
        self.assertEqual(sensitive, [(41, 2, 3), (130, 0, 1), (156, 0, 1), (161, 9, 13), (205, 4, 13)])
        record["assignment"].reverse()
        with self.assertRaises(ValueError):
            observe.signatures(record)

    def test_chain_middle_first(self):
        chain = tuple(scope.Atom((i, i + 1), i) for i in range(3))
        facts = scope.classify(chain, (), 3)
        self.assertEqual(facts["label"], "depends")
        self.assertEqual(facts["orders"], 13)
        for order in product(range(3), repeat=3):
            pick = order.index(min(order))
            outcome = scope.activation(chain, (), order)
            self.assertEqual(outcome.compiled, pick == 1)
            self.assertEqual(outcome.positive, pick == 1)
            self.assertFalse(outcome.complete)
        with self.assertRaises(ValueError):
            list(scope.ranks(4))

    def test_equal_probe_order(self):
        chain = tuple(scope.Atom((i, i + 1), 0) for i in range(3))
        self.assertTrue(scope.activation(chain, ()).possible)
        self.assertEqual(scope.classify(chain, (), 1)["label"], "none")
        middle = chain[1], chain[0], chain[2]
        self.assertEqual(scope.classify(middle, (), 1)["label"], "later")
        self.assertEqual(scope.Atom(("x", "x"), 0).priority(set()), -2)
        self.assertEqual(scope.Atom(("x", "x"), 0).priority({"x"}), 4)

    def test_indivisible_optional(self):
        root = scope.Atom(("s",), 0)
        independent = scope.Atom(("s", "a"), 1), scope.Atom(("s", "b"), 2)
        self.assertEqual(scope.components((root,), (independent,), {"s"}), 2)
        self.assertEqual(scope.components((), (independent,), {"s"}), 1)
        self.assertEqual(scope.activation((root,), (independent,)), scope.Activation(True, True, True, False))
        # When the first edge is missing, the result can stay positive by fallback.
        arm = scope.Atom(("s", "x"), 1), scope.Atom(("x", "a"), 2), scope.Atom(("x", "b"), 3)
        self.assertEqual(scope.activation((root,), (arm,)), scope.Activation(True, True, False, False))
        self.assertEqual(scope.activation((root, scope.Atom((), 1)), (arm,)), scope.Activation(True, True, True, True))

    def test_scope_exclusions(self):
        q = b"SELECT * WHERE { ?x1 <urn:a> ?x2 OPTIONAL { ?x1 <urn:b> ?x2 OPTIONAL { ?x1 <urn:c> ?x3 } } }"
        self.assertEqual(scope.signature(q, ["algebra"]), scope.unsupported())
        with self.assertRaises(ValueError):
            scope.signature(q, ["parsed", 1, 1, 2])


def measurement(status="count", value=0, **work):
    return dict(status=status, size=value,
                activity=dict(dict.fromkeys(separator.MEASURES, 0), plans=4, calls=3, **work))


class Audit(unittest.TestCase):
    @staticmethod
    def label(name):
        return dict(label=name, required_if_complete=name == "entry", required_if_positive=name in ("entry", "later"))

    def test_activation_mutations(self):
        single = measurement()
        split = measurement(product_nodes=1)
        entry = self.label("entry")
        later = self.label("later")
        none = self.label("none")
        self.assertEqual(list(observe.check(later, single, split)), [])
        self.assertEqual(list(observe.check(later, single, single)), ["missed_plan"])
        self.assertEqual(list(observe.check(entry, single, split)), ["missed_entry", "missed_completion"])
        single["size"] = split["size"] = 1
        self.assertEqual(list(observe.check(later, single, split)), ["missed_positive"])
        split["activity"]["products"] = 1
        self.assertEqual(list(observe.check(entry, single, split)), [])
        self.assertEqual(list(observe.check(none, single, split)), ["unexpected_product"])
        split["activity"]["product_nodes"] = 0
        self.assertEqual(list(observe.check(entry, single, split)), ["ran_without_product_plan"])
        other = deepcopy(single)
        other["activity"]["calls"] += 1
        self.assertEqual(list(observe.check(none, single, other)), ["changed_work_without_product"])

    def test_partial_compilation_and_censoring(self):
        limited = measurement("plans", None, product_nodes=1)
        single = measurement()
        limited["activity"]["calls"] = 0
        self.assertEqual(observe.observed(limited), "incomplete")
        self.assertEqual(list(observe.check(self.label("entry"), single, limited)), [])
        self.assertEqual(observe.movement(single, limited), "unpaired")
        timeout = measurement("timeout", None, product_nodes=1)
        self.assertEqual(list(observe.check(self.label("entry"), single, timeout)), ["missed_entry"])
        timeout["activity"]["products"] = 1
        self.assertEqual(list(observe.check(self.label("later"), single, timeout)), [])
        rows = {0: dict(single=single, split=timeout), 1: dict(single=single, split=single)}
        with self.assertRaises(ValueError):
            dict(observe.classify({1: self.label("none"), 0: self.label("entry")}, rows))
        facts = dict(observe.classify({0: self.label("entry"), 1: self.label("none")}, rows))
        summary = observe.summarize(rows.keys(), facts, rows)
        self.assertEqual(summary["assigned_counters"]["split"]["products"], 1)
        self.assertEqual(summary["common_counters"]["split"]["products"], 0)
        self.assertEqual(summary["movement"], {"unpaired": 1, "equal": 1})

    def test_movement(self):
        a = measurement(visits=2, searches=2)
        b = measurement(visits=1, searches=2)
        c = measurement(visits=3, searches=1)
        self.assertEqual(observe.movement(a, b), "less")
        self.assertEqual(observe.movement(b, a), "more")
        self.assertEqual(observe.movement(b, c), "mixed")
        c["size"] = 1
        self.assertEqual(observe.movement(b, c), "disputed")
        self.assertEqual(list(observe.check(self.label("none"), b, c)),
                         ["size_disagreement", "changed_work_without_product"])

    def test_cache_reversal(self):
        report = parse((separator.EVIDENCE / "activation-tiny.json").read_bytes())
        self.assertEqual(report["memo_transitions"]["movement"]["more/less"], 36)
        self.assertEqual(report["assignment"]["labels"]["unsupported"], 12)
        for arm in report["reports"].values():
            self.assertEqual(arm["full"]["jointly_exact"], 3420)
            self.assertFalse(arm["discrepancies"])
        degrees = tiny.reversal_graph(f.GRAPH, f.P, f.Q, f.C)
        self.assertEqual(degrees, [(1, 1), (4, 2)])
        self.assertEqual(report["witness"]["observations"], tiny.work_model(degrees))
        with self.assertRaises(ValueError):
            tiny.reversal_graph(f.GRAPH + [f.GRAPH[0]], f.P, f.Q, f.C)
        for a, b in product(range(1, 7), repeat=2):
            work = tiny.work_model([(a, 1), (b, 2)])
            normal = work["fixture"]
            self.assertEqual(observe.movement(normal["single"], normal["split"]), "more")
            collide = work["collide"]
            less = observe.movement(collide["single"], collide["split"]) == "less"
            self.assertEqual(less, a + b >= 4)
