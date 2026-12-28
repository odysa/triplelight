"""Verify the sealed Sat8 release without private inputs."""
from collections import Counter
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import sat_diagnostic as diagnostic
import sat_schema as s
from sat_schema import canonical, digest, equal, exact, hexdigest, natural, require

ORDER = "aa6b8f42f09ea2507d72840e26af44620508102b25d3426e0153e1724695abdd"
PLAN = "577cfc269a4350ebdddaccf0aa378bbb0fc61816b90c298574e4616092b431ea"
PANEL = "2c8085b0604c0a6ba47d00ceac0c0c2a0b8236d5c5c2bbaf8df82a2cce440811"
V3 = "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
REGISTRY = dict(order_sha256=ORDER, plan_sha256=PLAN, panel_sha256=PANEL, reference_sha256=V3)
FORMAT = "satpublic154-v1"
OBS, SESSIONS = "observations.jsonl", "sessions.jsonl"
RECEIPTS, CHECK = "receipts.json", "timed-check.json"
DETAILS, GATE = "diagnostic.jsonl", "diag136accept.json"
MAIN, SEALS, SUMS = "versus-main.jsonl", "seals.json", "SHA256SUMS"
TIMED = {OBS: s.MAX_SIZE, RECEIPTS: 65536, CHECK: 4096, MAIN: 1 << 20}
DIAG = {DETAILS: 4 << 20, GATE: 65536}
PUBLIC = {SESSIONS: s.MAX_SIZE, DETAILS: DIAG[DETAILS], MAIN: TIMED[MAIN],
          CHECK: TIMED[CHECK], SEALS: 65536}


def inventory(files):
    return {name: digest(data) for name, data in files.items()}


def manifest(hashes):
    return "".join(f"{hexdigest(v)}  {k}\n" for k, v in sorted(hashes.items())).encode("ascii")


def read_set(folder, sizes):
    folder = Path(folder)
    require(folder.is_dir() and not folder.is_symlink(), "expected directory")
    require({p.name for p in folder.iterdir()} == set(sizes), "unexpected files")
    return {k: s.read_bytes(folder / k, bound) for k, bound in sizes.items()}


def gate_fields(gate, details_hash):
    """Rebuild exactly the allowed public fields of an accepted diagnostic gate."""
    pins = {k: hexdigest(gate[k]) for k in ("launch_sha256", "rollback_sha256",
                                           "bundle_sha256", "outer_sha256", "inner_sha256")}
    return dict(schema="satgrade136-v1", accepted=True, diagnostic_ok=True,
                order_sha256=ORDER, plan_sha256=PLAN, sessions=32, attempted=320, assigned=320,
                bag={"match": 320}, dispatch=diagnostic.DISPATCH, fixed_declines=32, issues=[],
                ordered_demand_digest=False, private_tape=False, exact_sequences_established=False,
                details_sha256=details_hash, **pins)


def check_equalities(sessions, comparisons, query):
    """Typed bags are hidden. Check that visible pair grades are jointly consistent."""
    reference = len(sessions)
    samples = [session["samples"][query] for session in sessions]
    lengths = [r.get("typed_rows") for r in samples] + [s.LENGTHS[query]]
    parent = list(range(reference + 1))
    different = []

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    def edge(i, j, grade):
        if lengths[i] is None or lengths[j] is None:
            require(grade == "incomplete", "pair missing answer")
        elif grade == "agree":
            require(lengths[i] == lengths[j], "agreement length")
            parent[root(i)] = root(j)
        else:
            require(grade == "mismatch", "invalid pair")
            different.append((i, j))

    locate = {(row["policy"], row["mode"], row["cache"]): i for i, row in enumerate(sessions)}
    for i, (record, control) in enumerate(zip(sessions, comparisons, strict=True)):
        p, m, c = (record[k] for k in ("policy", "mode", "cache"))
        grade = samples[i]["reference"]
        edge(i, reference, "agree" if grade == "match" else grade)
        edge(i, locate["main-meeting", m, c], control["main"][query])
        if m == "http":
            edge(i, locate[p, "ids", c], record["peer"]["ids"][query])
        if c == "repeat":
            edge(i, locate[p, m, "cold"], record["peer"]["cold"][query])
    require(all(root(i) != root(j) for i, j in different), "contradictory grades")


def check_blocks(blocks, panel, main):
    require(type(blocks) is list and len(blocks) == 8, "receipt count")
    for row, comparison in zip(panel, main, strict=True):
        grades = comparison["main"]
        require(type(grades) is list and len(grades) == 10, "control denominator")
        identity = {k: row[k] for k in ("block", "policy", "mode", "cache")}
        equal(comparison, dict(identity, main=grades), "control assignment")
    for b, receipt in enumerate(blocks):
        start = 32*b
        sessions = panel[start:start+32]
        comparisons = main[start:start+32]
        for query in range(len(s.CASES)):
            check_equalities(sessions, comparisons, query)
        span = sum(r["before_ns"] + r["bracket_ns"] + r["after_ns"] + (r["gap_ns"] or 0)
                   for r in sessions)
        natural(span, 1)
        expected = dict(block=b, outer_sha256=hexdigest(receipt["outer_sha256"]),
                        inner_sha256=hexdigest(receipt["inner_sha256"]), span_ns=span,
                        mismatch_sessions=sum(r["rc"] for r in sessions))
        equal(receipt, expected, "block extent or session mismatch count")


def check_grade(panel, timed, gate, hashes):
    totals = Counter(r["reference"] for session in panel for r in session["samples"])
    equal(timed, dict(diagnostic_sha256=hashes[GATE], blocks=8, attempted=2560,
                      matched=totals["match"], mismatched=totals["mismatch"],
                      incomplete=totals["incomplete"], complete_panel=True,
                      order_sha256=ORDER, launch_sha256=gate["launch_sha256"]), "timed totals")


def coverage(panel):
    """All assignments including missing and erroneous answers, separately per treatment."""
    for mode in s.MODES:
        for cache in s.CACHES:
            group = [r for r in panel if r["mode"] == mode and r["cache"] == cache]
            workers = [w for r in group for w in r["workers"]]
            samples = [v for r in group for v in r["samples"]]
            yield dict(mode=mode, cache=cache, sessions=len(group), attempted=len(samples),
                       workers=len(workers), restarts=len(workers) - len(group),
                       worker_reasons=Counter(w["reason"] for w in workers),
                       grades=Counter(v["reference"] for v in samples),
                       outcomes=Counter(v["status"] for v in samples))


def reconcile(files, hashes, gate, blocks, approved):
    exact(hashes, TIMED.keys() | DIAG.keys())
    require(digest(manifest(hashes)) == hexdigest(approved), "input authorization")
    for k in (SESSIONS, MAIN, DETAILS, CHECK):
        require(digest(files[k]) == hashes[OBS if k == SESSIONS else k], "changed projection")
    panel = s.sanitized(files[SESSIONS], hashes[OBS])
    diagnostic.validate(files[DETAILS])
    equal(gate, gate_fields(gate, hashes[DETAILS]), "diagnostic gate projection")
    check_blocks(blocks, panel, s.json_lines(files[MAIN], 256))
    check_grade(panel, canonical(files[CHECK]), gate, hashes)
    return dict(format=FORMAT, registry=REGISTRY, accepted_gate=gate, blocks=blocks,
                input_sha256=approved, input_files=hashes, coverage=list(coverage(panel)))


def validate(files, public_sha, approved=None):
    exact(files, PUBLIC.keys() | {SUMS})
    require(digest(files[SUMS]) == hexdigest(public_sha), "public authorization")
    require(files[SUMS] == manifest(inventory({k: files[k] for k in PUBLIC})), "public seals")
    seals = canonical(files[SEALS])
    if approved is None:
        approved = seals["input_sha256"]
    rebuilt = reconcile(files, seals["input_files"], seals["accepted_gate"], seals["blocks"], approved)
    equal(seals, rebuilt, "release summary")
    return rebuilt


def check(folder, public_sha, approved=None):
    return validate(read_set(folder, {**PUBLIC, SUMS: 2048}), public_sha, approved)



# External commitments to the approved grade and public data package.
INPUT_PIN = "2413b7b632949cec8af38e16185f4f06a66c29c991bae37b5dc02de42da30dbe"
DATA_PIN = "df1ccfae21b8baf3fcf94c36f70effd8d3b359a22d6a3befcb51c36442f0b5e5"
PACKET_PIN = "5468fcd766431874e196f86cf4dd805f79dba7912a6c0c13fa12c351ba62a7e3"
SESSION_PIN = "6d21172287d3ad2b6545954b70b94da4626c172ae5eff2f9cd6e0164021a86b5"
CHECK_PIN = "08ae16d4331612792d7921f4b7b43d82bacddced45724a99c7e0ecb9fa5de08f"
CODE = ("README.md", "check.sh", "sat_schema.py", "sat_diagnostic.py", "verify.py", "order.json")


def verify_order(path):
    raw = s.read_bytes(path, 65536, ORDER)
    registration = s.decode(raw)
    # Derive both full assignment rosters from the fixed protocol.
    blocks = [[f"{p}-{m}" for p, m in s.order(b)] for b in s.BLOCKS]
    diag = [f"{p}-{m}" for p, m in diagnostic.order()]
    limits = dict(cache_mb=6144, cgroup_memory_mb=12288, grace=2, max_bytes=536870912,
                  max_rows=1000000, memory_mb=1024, startup_timeout=300, timeout=60)
    comparisons = [[0, 1], [1, 2], [2, 3], [3, 4], [3, 5], [5, 6], [5, 7], [6, 7],
                   [0, 3], [0, 4], [0, 5], [0, 6], [0, 7]]
    equal(registration, dict(format="sateight136-order-v1", arms=s.ARMS, block=blocks,
                             cases=s.CASES, diag=diag, diagnostic_slots=320, limits=limits,
                             other=comparisons, primary=[4, 5], timing_slots=2560, plan=PLAN,
                             phases=s.CACHES, panel_sha256=PANEL, reference_sha256=V3),
          "registered schedule")


def verify_release(root):
    require(not root.is_symlink() and {p.name for p in root.iterdir()} == {*CODE, SUMS, "data"},
            "unexpected release files")
    verify_order(root / "order.json")
    files = read_set(root / "data", {**PUBLIC, SUMS: 2048})
    info = validate(files, DATA_PIN, INPUT_PIN)
    equal([digest(files[SESSIONS]), digest(files[CHECK])], [SESSION_PIN, CHECK_PIN], "grade seals")
    packets = [[r["outer_sha256"], r["inner_sha256"]] for r in info["blocks"]]
    require(digest((json.dumps(packets, indent=2) + "\n").encode()) == PACKET_PIN, "packet list")
    for stratum in info["coverage"]:
        equal([stratum[k] for k in ("sessions", "workers", "restarts", "attempted",
                                    "worker_reasons", "grades", "outcomes")],
              [64, 64, 0, 640, {"complete": 64}, {"match": 640}, {"ok": 640}], "coverage")
    hashes = {k: digest(s.read_bytes(root / k, 131072)) for k in CODE}
    hashes.update({"data/" + k: digest(v) for k, v in files.items()})
    require(manifest(hashes) == s.read_bytes(root / SUMS, 4096), "release checksums")
    return info


if __name__ == "__main__":
    try:
        verify_release(Path(__file__).resolve().parent)
    except Exception:
        sys.exit("Sat8 release verification failed")
    print("Verified 8 blocks, 256 sessions, 2,560 matched attempts and 320 diagnostic slots.")
