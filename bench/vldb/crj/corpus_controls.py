"""Frozen producer trial configuration and allowlisted dispatch streams for the v2 subgroup."""
from corpus_pack import LINKS_HASH, RESULTS, digest, encoded, pinned, require, same, sha, uint, wd

SOURCES = {"crj6": "198e542090339656f5ed3cd02a8e35851b1cff90",
           "crj9": "ec899a322e06527b0c5eb5e3514325ed9dff76f0"}
CAMPAIGN = "a1a0b0d47f44fb20caba68dcb90be79eb8ad6b467e60d63b229c0ade09871301"
DRIVER = "66e527d5bf66f38d4b196faf6236fef2248acb08713fb2358d1d68cf63f14bf5"
TRIAL_SCRIPT = "6b2a8d61a5dc475152d039a2ad09b1f712ba4334946f7349c93db56442211443"
SWEEP_SCRIPT = "5bb52af73be8a675bddf11af6ec5f70f41707b630fbcec3c19757cc9247864f3"
REFERENCES = {
    "crj-reference/independent-v1.json": LINKS_HASH,
    "crj-support/independent.json": "88c1476dbe1df6f7b3786a37d8540070608d1e87a915397a373e4238b93c2784",
    "crj-closed/independent.json": "88c657f9d046f9b74c48a0ea44fef2884f739571d0af2effab9ec7fb03870c47",
    "crj-bridge/independent.json": "3ffe493deaa798b1f04fea6451683a033fa8c2c8884cf2d9c4ab643bbfe21999",
}
INPUTS = {
    "all-v2.json": "6c06118a727e3bbf3315df7f97400326e5e07b1377c955e38bc8c8b5d6769e8b",
    "extra-v2.json": "8f8b5d937133e7ed14ad1c57122b8d4f82117ecb5d40234a0d5ab61b129a897d",
    "checked-v2.json": "d80e64115e41feda576c18adbc5e8c98ba378f119ab218d251648daa1ea27e4b",
}
SUPPORT = ("support-scalar", "support-bits")
CLOSED = ("closed-domain", "closed-vertices", "closed-components")
ARMS = {
    "additional": ("main", "disabled", *SUPPORT, *CLOSED, "integrated"),
    "answers": ("main", "auto", "integrated"),
    "timing": ("main", "disabled", "auto", "integrated"),
    "filtered": (*SUPPORT, *CLOSED),
}
TAGS = {f"{phase}-crj6-crj9-{mode}": (phase, mode) for phase, mode in (
    ("additional", "ids"), ("additional", "http"),
    *((phase, mode) for mode in ("ids", "http") for phase in ("answers", "timing", "filtered"))
)}


def inputs(observer):
    """Rebuild all three files byte-for-byte from independent bags and the earlier census."""
    checked = dict(answers={}, query_sha256={})
    for name, fingerprint in REFERENCES.items():
        hdt = pinned(RESULTS / name, fingerprint)
        require(hdt["expected_triples"] == wd.SUPPORT["expected_triples"] and hdt["graph_variant"] == wd.DERIVED
                and hdt["hdt_sha256"] == wd.SUPPORT["hdt_sha256"] and hdt["mapping_sha256"] == wd.SUPPORT["mapping_sha256"]
                and hdt["answers"].keys() == hdt["query_sha256"].keys(), "different independent graph or selection")
        for k in checked:
            require(not checked[k].keys() & hdt[k].keys(), "duplicate reference")
            checked[k].update(hdt[k])
    active = [k for k, batches in observer["observations"].items() if any(b["eligible"] for b in batches)]
    extra = sorted(checked["answers"].keys() - set(active))
    result = {"all-v2.json": active + extra, "extra-v2.json": extra, "checked-v2.json": checked}
    require({k: digest(encoded(v)) for k, v in result.items()} == INPUTS, "v2 subgroup input drift")
    return result


def workers():
    return pinned(RESULTS / "crj-producers/campaign.json", CAMPAIGN)["binaries"]


def preparation(root):
    names = ("trial_script", "sweep_script", "driver", "all-v2.json", "checked-v2.json", "extra-v2.json")
    values = (root / "extended.ready").read_text().split()
    require(len(values) == len(names), "missing transfer checksum")
    for name, expected in INPUTS.items():
        require(digest((root / name).read_bytes()) == expected, "changed subgroup inputs")
    return dict(zip(names, values))


def check_preparation(receipt):
    require(receipt.keys() == {"trial_script", "sweep_script", "driver", *INPUTS}
            and all(sha(h) for h in receipt.values()) and receipt["driver"] == DRIVER
            and receipt["trial_script"] == TRIAL_SCRIPT and receipt["sweep_script"] == SWEEP_SCRIPT
            and all(receipt[k] == v for k, v in INPUTS.items()), "unbound v2 inputs")


def policy(arm):
    """Spell out the driver generation, including inactive switches."""
    integrated = arm == "integrated"
    if arm in ("main", "disabled"):
        strategy = None
    elif arm in SUPPORT + CLOSED:
        strategy = "meeting"
    else:
        require(arm in ("auto", "integrated"), "unknown v2 arm")
        strategy = "auto"
    support = arm.removeprefix("support-") if arm in SUPPORT else None
    closed = arm.removeprefix("closed-") if arm in CLOSED else None
    return dict(crj=strategy, factor=None, diagonal=None, strip=None, strip_retire=False,
                support="bits" if integrated else support, closed="components" if integrated else closed)


def streams(meta, arm):
    if not meta["diagnostics"]:
        return []
    settings = meta.get("policy_controls", {}).get(arm, {})
    names = [k for k in ("support", "closed", "bridge", "domain") if settings.get(k)]
    if arm in meta["factor_policy"] or settings.get("crj") == "auto":
        names.append("factor")
    return names


def stats(name, rows, settings):
    require(isinstance(rows, list), "diagnostic stream")
    for r in rows:
        if name == "factor":
            require(r.keys() == {"v", "count", "bulk", "scanned", "sources", "targets"}
                    and all(uint(v) for v in r.values()) and r["v"] == 1 and r["bulk"] <= r["count"],
                    "factor counters")
        elif name == "support":
            require(r.keys() == {"v", "width", "seeds", "edges", "lists", "probes", "output", "complete"}
                    and type(r["complete"]) is bool and all(uint(r[k]) for k in r.keys() - {"complete"})
                    and r["v"] == 1 and r["width"] == {"scalar": 1, "bits": 64}[settings["support"]],
                    "support counters")
        else:
            # A resource fallback may happen before completing the domain,
            # component or support stage. Each stage logs its fields together.
            required = {"v", "strategy", "rows", "elapsed_ns", "links", "prefixes", "fallback"}
            stage = [{"candidates", "domain_seeks"}, {"vertices", "scc_seeks"},
                     {"edges", "support_bytes", "support_seeks"}]
            lengths = range(4) if r.get("fallback") is True else [3]
            require(name == "closed" and any(r.keys() == required.union(*stage[:n]) for n in lengths)
                    and type(r["fallback"]) is bool and r["strategy"] == "closed-" + settings["closed"]
                    and all(uint(r[k]) for k in r.keys() - {"strategy", "fallback"}) and r["v"] == 1,
                    "closed counters")


def validate_references(groups, refs):
    # A partial answer cannot discharge correctness at expanded limits.
    # The independent 709,993-row answer is intentionally outside the
    # ordinary row budget. Do not pass it through the standard-cap helper.
    for rows in groups.values():
        for r in rows:
            expected = refs[r["id"]]
            require(r["status"] not in ("invalid_answer", "mismatch"), "failed answer validation")
            if r["status"] == "ok":
                require(same(r["typed"], expected), "independent typed answer mismatch")
            for name in ("id_rows", "observed_rows"):
                if name in r:
                    require(r[name] == expected[0], "independent row count mismatch")
