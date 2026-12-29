"""Synthetic mutations for the score join. The evidence files remain read-only."""


def rejected(score, raw):
    try:
        score.observations(raw)
    except ValueError:
        return
    raise AssertionError("accepted malformed evidence")


def disturb(score, actual, panel, metric, difference):
    changed = actual.copy()
    for role in ("target", "prior_target", "all"):
        key = ("before", "163", panel, role, metric)
        oo, fo, _ = changed[key]
        changed[key] = score.pair(oo + difference, fo)
    raw = score.table(score.KEYS + score.VALUES, ((*k, *v) for k, v in changed.items()))
    return score.observations(raw)


def check(score, figure, raw, predicted, actual):
    lines = raw.splitlines(keepends=True)
    rejected(score, b"".join(lines[:-1]))
    rejected(score, raw + lines[1])
    rejected(score, raw.replace(b"pso_hits", b"unknown", 1))
    rejected(score, raw.replace(b"\t2877\t", b"\t02877\t", 1))
    rejected(score, raw.replace(b"\t-22\n", b"\t22\n", 1))
    rejected(score, raw.replace(b"\t2917\t4016\t1099\n", b"\t2918\t4017\t1099\n", 1))

    reference = score.score(predicted, actual)
    # A one-count error in one prior-policy arm breaks a predicted zero contrast.
    sham = disturb(score, actual, "bypass", "pso_misses", 1)
    assert score.agreement(predicted, sham) == {
        "raw": (431, 432),
        "request differences": (215, 216),
        "sums": (286, 288),
        "sum differences": (142, 144),
    }
    result = score.score(predicted, sham)
    assert b"before\tbypass\t36\t72\t71\t35\t35\t35\t1\n" in result["totals.tsv"]
    assert result["predictions.tsv"] == reference["predictions.tsv"]

    # The figure must use the two independently observed sweeps, even on sign reversal.
    reversal = disturb(score, actual, "heldout", "pso_misses", 194)
    counts, svg = figure.comparison(predicted, reversal)
    assert b"163\theldout\ttarget\t2590\t2783\t193\t2784\t2783\t-1\t2590\t2783\t193\n" in counts
    assert svg != figure.comparison(predicted, actual)[1]
    assert (
        b"before\theldout\t36\t72\t71\t35\t35\t35\t194\n"
        in score.score(predicted, reversal)["totals.tsv"]
    )

    # Unpredicted bytes stay visible without changing either score denominator.
    byte_only = disturb(score, actual, "active", "pso_bytes", 7)
    adjusted = score.score(predicted, byte_only)
    assert adjusted["scores.tsv"] != reference["scores.tsv"]
    assert adjusted["totals.tsv"] == reference["totals.tsv"]
    assert score.agreement(predicted, byte_only) == score.agreement(predicted, actual)
