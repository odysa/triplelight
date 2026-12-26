"""Optional private cross-check of the two recorder builds, one streamed range at a time."""

from collections import Counter

from .. import subset
from ..capture import LARGE, POLICIES
from ..report import check


def _capture(folder, arm, wide):
    meta, samples = subset.load(folder)
    check(meta["crj"] == arm and meta["max_rows"] == 1_000_000 and meta["max_bytes"] == 536_870_912
          and meta["memory_mib"] == 1024 and meta["cache_mib"] == 6144 and meta["timeout_s"] == 60
          and meta["grace_s"] == 2 and meta["rayon_num_threads"] == "4", "different collection controls")
    path = folder.with_name(folder.name + ".private") / "events.trace"
    with path.open("rb") as stream:
        audit = subset.audit(folder, stream)
    expected = {"identical_transcript": 10} if wide else {"identical_transcript": 9, "omitted": 1}
    check(audit["evidence"] == expected and audit["stages"]["typed_answers"] == 10,
          "wrong matching coverage")
    for row in samples:
        batch, tape = row["trace"]["batches"], row["crj_tape"]
        expected = ["eligible", "fixed"] if row["case"] == "c2rpqs/125" else ["eligible"]
        check([b["reason"] for b in batch] == expected and tape["records"] == int(wide or row["case"] != LARGE),
              "unexpected operator or coverage")
        for b, status in zip(batch, tape["batches"], strict=True):
            if wide:
                check(status["trace_profile"] == "expanded-v1"
                      and status["trace_status"] == ("complete" if b["eligible"] else "declined"),
                      "incomplete expanded observer")
            else:
                check("trace_profile" not in status and "trace_status" not in status, "expected standard observer")
    return meta, samples, audit


def compare(folders):
    workers = {False: set(), True: set()}
    policies = {}
    for arm, standard, expanded in zip(POLICIES, folders[:2], folders[2:], strict=True):
        first, old, _ = _capture(standard, arm, False)
        second, new, audit = _capture(expanded, arm, True)
        workers[False].add(first["binaries"]["ids"])
        workers[True].add(second["binaries"]["ids"])
        check(all(first[k] == second[k] for k in ("cgroup_v2", "reference_sha256", "blank_node_check",
                                                  "reference_variant", "cross_variant", "stats")),
              "different run controls")
        common = 0
        for a, b in zip(old, new, strict=True):
            check(a["case"] == b["case"] and a["typed"] == b["typed"], "changed result")
            for x, y in zip(a["trace"]["batches"], b["trace"]["batches"], strict=True):
                check(all(x[k] == y[k] for k in (*subset.COUNTS, "seeks", "counts")), "changed postings")
            if b["case"] != LARGE:
                check(all(a["crj_tape"][k] == b["crj_tape"][k] for k in ("sha256", "bytes", "records")),
                      "different common frame")
                common += 1
        large, = (r for r in audit["requests"] if r["id"] == LARGE)
        states = Counter(t["trace_status"] for r in new for t in r["crj_tape"]["batches"])
        policies[arm] = dict(complete=states["complete"], fixed_declines=states["declined"],
                             verified_answers=audit["stages"]["typed_answers"],
                             historical_digests_equal=audit["evidence"]["identical_transcript"],
                             pi_digests_equal=common, private_ranges_checked=audit["private_bytes_checked"],
                             panel=audit["identical_with_verified_answer"],
                             expanded_143={k: large[k] for k in ("edges", "events", "pairs", "ratio", "opt")})
    check(all(len(x) == 1 for x in workers.values()) and workers[True] != workers[False], "worker mismatch")
    return dict(verified=True, objective="role_root_prefix_events", historical_cut_143=True, policies=policies)
