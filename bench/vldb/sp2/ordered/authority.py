"""Additional release gate for the pinned ordered Q4 ledgers. Only standard-library imports."""
from hashlib import sha256
import json


def require(test, detail):
    if not test:
        raise ValueError(detail)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def pinned(path, fingerprint):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == fingerprint, f"changed {path.name}")
    parsed = json.loads(raw)
    require(canonical(parsed) + b"\n" == raw, "noncanonical public metadata")
    return parsed


def execution(job, policy):
    """Expected process binding. This function is independent of the private command parser."""
    arm, mode = job["treatment"], job["mode"]
    if arm == "oxigraph":
        require(mode == "http", "peer outside HTTP")
        peer = policy["peer"]
        return [peer["binary"], None, peer["store"]]
    release = {"main": "Pure93", "fixed": "Main94"}.get(arm, "Count94")
    name = "triplelight" if mode == "http" else "examples/embedded_bench"
    flag = arm if arm in ("direct", "dense", "sparse", "replay", "mirror") else None
    return [policy["registry"][release]["tools"][name], flag, policy["snapshot"]]


def commitment(jobs, launches, policy):
    rows = [[i, job, binding, [policy["requests"][q] for q in job["queries"]]]
            for i, (job, binding) in enumerate(zip(jobs, launches, strict=True))]
    return sha256(canonical(rows)).hexdigest()


def authorize(index, policy, release, jobs):
    require(policy["format"] == "ordered-controls-1", "wrong policy")
    require(set(release) == {"format", "host", "scope", "runs"}
            and release["format"] == "ordered-release-1", "release shape")
    require(index["host"] == release["host"], "different host")
    require(release["scope"] in ("paired", "full"), "unsupported release cohort")
    studies = {"paired": ("paired",), "full": ("paired", "cost", "scalar", "peer")}[release["scope"]]
    required = {(study, scale) for study in studies for scale in (100000, 1000000)}
    receipts = {(a["study"], a["scale"]): a for a in release["runs"]}
    require(set(receipts) == required and len(receipts) == len(release["runs"]), "authority roster")
    registry = policy["registry"]
    for p in index["panels"]:
        key = p["study"], p["scale"]
        require(key in required, "duplicate or extra panel")
        required.remove(key)
        receipt = receipts[key]
        study, scale = key
        driver = policy["drivers"]["peer" if study == "peer" else "local"]
        require(p["driver"] == driver, "driver mismatch")
        require(p["base"] == registry["Main94"] and p["candidate"] == registry["Count94"], "registry")
        if study == "scalar":
            require(p["earlier"] == registry["Pure93"], "earlier release")
        if study == "peer":
            require(canonical(p["peer"]) == canonical(policy["peer"]), "peer identity")
        require(canonical(p["reference"]) == canonical(policy["reference"][str(scale)]), "reference")
        expected = {k: p[k] for k in ("study", "scale", "plan", "audit", "seal")}
        roster = list(jobs(study, scale))
        require(len(roster) == {"cost": 150, "peer": 16}.get(study, 48), "process denominator")
        expected["launches"] = commitment(roster, (execution(j, policy) for j in roster), policy)
        require(canonical(receipt) == canonical(expected), "launch, plan, audit or raw seal mismatch")
    require(not required, "missing release panels")
