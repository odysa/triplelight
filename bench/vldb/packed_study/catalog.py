"""Arithmetic packed suites and independent evaluation against regenerated triples."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import packed_multi
import packed_seed
import packed_tail
from fixture import NS, ground_truth, node


def catalog(n, needles, extra=None):
    texts = packed_tail.queries(needles)
    arithmetic = packed_tail.answers(n, needles)
    suites = [packed_seed.suite(n, NS, node)]
    if needles:
        suites.append(packed_multi.suite(n, NS, node, packed_tail.NEEDLE_STRIDE))
    for queries, answers in suites:
        texts.update(queries)
        arithmetic.update(answers)
    if extra is not None:
        queries, answers = extra(n, NS, node)
        texts.update(queries)
        arithmetic.update(answers)
    digest, triples, expected = ground_truth(n, needles, tuple(texts.items()))
    if {key: value[1] for key, value in expected.items()} != arithmetic:
        raise ValueError("enumeration and arithmetic disagree")
    return digest, triples, texts, arithmetic
