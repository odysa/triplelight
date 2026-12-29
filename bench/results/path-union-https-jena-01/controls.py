"""Recheck both the original strict ledger and the longer-budget run by exact byte commitments."""

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import runpy

HERE = Path(__file__).resolve().parent
REFERENCE = "8a5306c9d203b9a77cacedbed741dce207c57626da5df176ee9fcc88c88abdd2"
SUMMARY = "b0da98f79882477d70086e25fd50199e094744578ecb43cf65a4c129558ca143"
RAW = "7ed28bd949216826d350f4671ff577bfd49eb668c7a164bf37e80077c43ee675"
STRESS = "0fd135bcb3ead695a208564423b273d665429ef0a6d22dcfc10b0ea7523370d7"
TIMEOUTS = {"cap65535", "cap65536", "wide40960"}
CANCEL = "org.apache.jena.query.QueryCancelledException"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def checked(path, commitment):
    require(path.is_file() and not path.is_symlink(), "not a regular file " + path.name)
    raw = path.read_bytes()
    require(digest(raw) == commitment, "digest of " + path.name)
    return raw


def controls(results):
    root = results / "path-union-strict-01"
    checked(root / "reference.py", REFERENCE)
    ref = SimpleNamespace(**runpy.run_path(str(root / "reference.py")))
    book = ref.archive(root / "references.json.xz", ref.REFERENCE)
    profiles = ref.parse(checked(root / "summary.json", SUMMARY))["profiles"]
    old = ref.archive(root / "receipts.json.xz", RAW)
    require(book.keys() == profiles.keys() == {"fan", "nested", "ordinary", "stress"}, "profiles")
    for profile, entries in book.items():
        mapped = profile in ("fan", "nested")
        receipt = old[profile + ("02" if mapped else "01")]
        plan = profiles[profile]["mapped" if mapped else "direct"]
        outcomes = validate(ref, receipt, plan, entries)
        require({k for k, v in outcomes.items() if v != "ok"} ==
                (TIMEOUTS if profile == "stress" else set()), "original coverage")
        for k, entry in entries.items():
            require(outcomes[k] == entry["jena_status"], "recorded outcome")
            raw = receipt["payload"]["bodies/" + k + ".srj"].encode()
            terms = ref.terms(profile, raw, mapped=mapped) if outcomes[k] == "ok" else None
            require((ref.sequence(terms) if terms is not None else None) == entry["jena"],
                    "stored Jena terms")
    require(digest(old["stress01"]["context"].encode()) == STRESS, "original stress context")
    return SimpleNamespace(ref=ref, old=old, profiles=profiles, book=book, results=results)


def validate(ref, packet, plan, entries):
    """A failed execution never supplies a result, even when there are response bytes."""
    before = ref.parse(packet["before"].encode())
    payload = packet["payload"]
    require(before["inputs"] == {k: plan[k] for k in ("profile", "mode", "graph", "queries", "triples")},
            "graph or queries changed")
    cohort = sorted(plan["queries"])
    require(cohort == sorted(entries), "missing template")
    require(payload.keys() == {"ledger.tsv", "java.stderr", *("bodies/" + k + ".srj" for k in cohort)},
            "capture inventory")
    lines = payload["ledger.tsv"].splitlines()
    require(payload["ledger.tsv"] == "\n".join(lines) + "\n" and len(lines) == len(cohort) + 3,
            "ledger shape")
    require(lines[0] == "engine\t5.4.0\t21\t1\ttrue" and
            lines[1].split("\t") == ["graph", plan["graph"], str(plan["triples"]), "0"],
            "strict engine and graph")
    outcomes = {}
    for k, line in zip(cohort, lines[2:-1], strict=True):
        _, name, query, outcome, pin, size, reason = line.split("\t")
        require(line.startswith("query\t") and name == k and query == plan["queries"][k]
                == entries[k]["jena_query"], "query attribution")
        raw = payload["bodies/" + k + ".srj"].encode()
        require(digest(raw) == pin and str(len(raw)) == size, "SRJ commitment")
        if outcome == "ok":
            require(reason == "-", "exception on success")
            actual = ref.terms(plan["profile"], raw, mapped=True)
            require(ref.verdict(entries[k], actual)["semantic"], "strict answer versus graph model")
        else:
            require(outcome == "timeout" and reason == CANCEL, "unrecognized query failure")
        outcomes[k] = outcome
    failures = sum(status != "ok" for status in outcomes.values())
    code = int(failures != 0)
    require(lines[-1] == "end\t" + str(failures) and
            payload["java.stderr"].splitlines().count(CANCEL) == failures, "failure census")
    require(packet["exit"].encode() == ref.wire(dict(exit=code)) and packet["rc"] == f"{code}\n", "exit")
    receipts = {key: digest(value.encode()) for key, value in payload.items()}
    require(packet["context"].encode() == ref.wire(dict(**before, receipts=receipts, exit=code,
                                                      verified_after=True)), "context commitment")
    return outcomes
