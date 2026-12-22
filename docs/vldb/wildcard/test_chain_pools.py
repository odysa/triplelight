"""Check source and target sizing without assuming a fixed pool count or directory size."""

import unittest

from . import chain_pools as pools

POOL = b"packed_pool bytes=560000 directory=1000 posting_header=168 slots=4\n"
ROLE = b"packed_roles source=250000 targets=330000\n"
PARTS = b"packed_split requested=580000 charged=580000 parts=2 owner=500000 borrowed=80000 rollback=0\n"
SPLIT = b"packed_scratch source=split requested=580000\n"


class Debits(unittest.TestCase):
    def test_split_without_a_lender_identity_claim(self):
        valid = POOL * 2 + ROLE + PARTS + SPLIT
        checked = pools.inspect(valid)
        self.assertEqual((checked["admitted"], checked["net"], checked["directory"]), (580000, 1118000, 2000))
        self.assertEqual((checked["route"], checked["owner"], checked["borrowed"]), ("split", 500000, 80000))
        for wrong in [POOL + ROLE + PARTS + SPLIT, valid + ROLE, valid + PARTS,
                      valid.replace(b"rollback=0", b"rollback=1"),
                      valid.replace(b"250000", b"251000"), valid.replace(b"500000", b"500100"),
                      valid.replace(b"split requested", b"borrowed requested"), valid.replace(b"parts=2", b"parts=1"),
                      valid.replace(b"borrowed=80000", b"borrowed=80000 borrowed=80000")]:
            with self.assertRaises(ValueError):
                pools.inspect(wrong)

    def test_whole_pool_and_independent_source(self):
        charged = POOL * 2 + b"packed_roles source=32550 targets=0\n"
        for route in (b"local", b"borrowed"):
            log = charged + b"packed_scratch source=" + route + b" requested=32550\n"
            result = pools.inspect(log)
            self.assertEqual(result["requested"], result["source"])
            self.assertEqual(result["owner"] + result["borrowed"], result["admitted"])
            self.assertEqual(result["parts"], 1)
        prior = POOL + b"packed_source state=admitted scratch=123456\n"
        result = pools.inspect(prior)
        self.assertEqual(result["route"], "no_filter_debit")
        self.assertEqual(result["resident_source_admitted"], 123456)
        self.assertNotIn("admitted", result)

    def test_partial_refusal_and_refund(self):
        ask = SPLIT.replace(b"source=split", b"source=declined")
        for paid, parts in [(0, 0), (4, 1), (559000, 1)]:
            log = (POOL + ROLE + f"packed_split requested=580000 charged={paid} parts={parts} owner={paid} "
                   f"borrowed=0 rollback={paid}\n".encode() + ask)
            result = pools.inspect(log)
            self.assertEqual((result["partial"], result["rollback"], result["admitted"]), (paid, paid, 0))
            with self.assertRaises(ValueError):
                pools.inspect(log.replace(b"rollback=", b"rollback=1"))
        with self.assertRaises(ValueError):
            pools.inspect(POOL * 2 + ROLE + PARTS + ask)

    def test_owner_and_other_debits_need_distinct_feasible_pools(self):
        record = dict(requested=100, charged=100, parts=2, owner=60, borrowed=40, rollback=0)
        with self.assertRaises(ValueError):
            pools.split_debit(record, "split", 100, [75, 30])
        pools.split_debit(record, "split", 100, [41, 72])
        with self.assertRaises(ValueError):
            pools.split_debit(dict(record, owner=0, borrowed=100), "split", 100, [75, 50])
        pools.split_debit(dict(record, owner=0, borrowed=100), "split", 100, [10, 75, 55])
