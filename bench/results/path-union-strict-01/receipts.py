"""Byte-preserving checks of Jena resource, graph, query, execution and response records."""

from hashlib import file_digest
import re

from fixtures import MODEL, checked
from reference import HERE, archive, digest, parse, require, sequence, terms, verdict, wire

CONTEXTS = {
    "fan01": "7fc32fb930115e164be43e8c8ba7320d59fe72907fe9687c40ea7fe03143238b",
    "fan02": "c31021b41195abb0c98bec92ed070c43c22a159d4d89ecd36ce6483cb6130afd",
    "nested01": "7f6a6e2b53ef9184a4cc6dd161b270ab1903b1f7a2b8b98201df6bf2586145e8",
    "nested02": "0058c187a875412ff9193bc327c6d01697dc36642018bca97e35fbbf708bf18f",
    "ordinary01": "00530e3f24d9721502dd6ff8393aaca7cd657955b19b150fb526c4500e58588e",
    "stress01": "0fd135bcb3ead695a208564423b273d665429ef0a6d22dcfc10b0ea7523370d7",
}
RAW = "7ed28bd949216826d350f4671ff577bfd49eb668c7a164bf37e80077c43ee675"
REJECTIONS = {"fan01": "<urn:u:0032:v0000>", "nested01": "<urn:a:a>"}
TIMEOUTS = {"cap65535", "cap65536", "wide40960"}
CANCELLED = "org.apache.jena.query.QueryCancelledException"


def extract(root):
    """Project only the fixed public receipts. Verify all native inputs before projection."""
    records = {}
    for run, pin in CONTEXTS.items():
        folder = root / run
        ctx = checked(folder / "receipts/context.json", pin)
        input_dir = folder / "input"
        plan = parse(ctx)["inputs"]
        with (input_dir / "graph.nt").open("rb") as stream:
            require(file_digest(stream, "sha256").hexdigest() == plan["graph"], "graph capture")
        queries = {x.name: digest(x.read_bytes()) for x in (input_dir / "queries").iterdir()}
        require(queries == {k + ".rq": h for k, h in plan["queries"].items()}, "query capture")
        checked(folder / "UnionJena.java", MODEL["UnionJena.java"])
        names = parse(ctx)["receipts"]
        found = {str(f.relative_to(folder / "receipts")) for f in (folder / "receipts").rglob("*") if f.is_file()}
        require(found == {*names, "context.json"}, "receipt inventory")
        payload = {name: checked(folder / "receipts" / name, h).decode() for name, h in names.items()}
        records[run] = dict(context=ctx.decode(), payload=payload, rc=(root / (run + ".rc")).read_bytes().decode(),
                            before=(folder / "before.json").read_bytes().decode(),
                            exit=(folder / "exit.json").read_bytes().decode())
    return records


def unpack(records, out):
    out.mkdir(mode=0o700)
    for run, obj in records.items():
        folder = out / run
        (folder / "receipts/bodies").mkdir(parents=True)
        (out / (run + ".rc")).write_bytes(obj["rc"].encode())
        (folder / "before.json").write_bytes(obj["before"].encode())
        (folder / "exit.json").write_bytes(obj["exit"].encode())
        (folder / "receipts/context.json").write_bytes(obj["context"].encode())
        for key, text in obj["payload"].items():
            require(re.fullmatch(r"(ledger[.]tsv|java[.]stderr|bodies/[a-z0-9_]+[.]srj)", key),
                    "unexpected filename")
            (folder / "receipts" / key).write_bytes(text.encode())


def verify(strict, run, plan, obj, entries):
    runtime = dict(flags=strict.FLAGS, jdk={k: h for h, k in strict.runtime()[:2]}, jars=39, same_jdk=True)
    before = dict(inputs=plan, sources=MODEL, runtime=runtime)
    require(wire(before) == obj["before"].encode(), "preflight drift")
    code = int(run in REJECTIONS or run == "stress01")
    require(obj["rc"] == str(code) + "\n" and obj["exit"].encode() == wire(dict(exit=code)), "exit")
    payload = obj["payload"]
    receipts = {key: digest(text.encode()) for key, text in payload.items()}
    ctx = wire(dict(**before, receipts=receipts, exit=code, verified_after=True))
    require(ctx == obj["context"].encode() and digest(ctx) == CONTEXTS[run], "receipt drift")
    return ledger(run, plan, payload, entries)


def ledger(run, plan, payload, entries):
    """A rejected graph blocks all of its queries. Never treat partial SRJ as an empty result."""
    raw = payload["ledger.tsv"]
    require(raw.endswith("\n") and "\r" not in raw, "ledger lines")
    lines = [line.split("\t") for line in raw.splitlines()]
    require(lines[0] == ["engine", "5.4.0", "21", "1", "true"], "Jena or JVM settings")
    error = payload["java.stderr"]
    fixed = {"ledger.tsv", "java.stderr"}
    profile = plan["profile"]
    mapped = plan["mode"] == "mapped"
    require(entries.keys() == plan["queries"].keys(), "case labels")
    if run in REJECTIONS:
        reason = "Bad IRI: " + REJECTIONS[run] + " Code: 61/SCHEME_PATTERN_MATCH_FAILED"
        require(lines[1:] == [["abort", "org.apache.jena.riot.RiotException"]] and payload.keys() == fixed
                and "[line: 1, col: 1 ] " + reason in error, "graph rejection")
        return {key: dict(status="blocked") for key in entries}
    require(lines[1] == ["graph", plan["graph"], str(plan["triples"]), "0"], "strict graph load")
    require(payload.keys() == fixed | {"bodies/" + name + ".srj" for name in entries}, "unexpected bodies")
    require(len(lines) == len(entries) + 3, "ledger size")
    results = {}
    failed = 0
    for key, fields in zip(sorted(entries), lines[2:-1], strict=True):
        request = plan["queries"][key]
        require(len(fields) == 7 and fields[:3] == ["query", key, request], "query digest or order")
        status, body_pin, size, exception = fields[3:]
        body = payload["bodies/" + key + ".srj"].encode()
        require(body_pin == digest(body) and size == str(len(body)), "response bytes")
        entry = entries[key]
        entry.update(jena_status=status, jena_query=request, jena=None)
        if profile == "stress" and key in TIMEOUTS:
            require(status == "timeout" and exception == CANCELLED, "missing timeout")
            failed += 1
            results[key] = dict(status=status)
        else:
            require(status == "ok" and exception == "-", "unexpected query failure")
            actual = terms(profile, body, mapped=mapped)
            score = verdict(entry, actual)
            require(score["semantic"], "Jena answer mismatch for " + key)
            entry["jena"] = sequence(actual)
            results[key] = dict(status=status, rows=score["rows"], blank=score["blank"],
                                semantic=True, registered=score["registered"])
    require(lines[-1] == ["end", str(failed)] and error.splitlines().count(CANCELLED) == failed,
            "exception count")
    return results


def records():
    saved = archive(HERE / "receipts.json.xz", RAW)
    require(saved.keys() == CONTEXTS.keys(), "capture set")
    return saved
