"""Reconstruct the later run's exact sealed capture without publishing any duplicate answers."""

from hashlib import file_digest
import sys

from controls import HERE, checked, digest, require, validate

BASE_DRIVER = "c93e917fc8b4a71d502c65668492931e1eb551ec3f3079f1cf0c8057e09e650f"
ADVERSARY = "abdf94d66c360127298288fac989c40589b7dc34a7828f3749fd1b3610fefd2e"
SUITE = "b4d8a60f5cba6d58018964477555b62782ff12d0d81c6a4f9c5c75fc818411e5"


def code(c, policy):
    old = c.ref.parse(c.old["stress01"]["before"].encode())
    root = c.results / "path-union-series-01" / "jena"
    kit = {"jena/" + n: checked(root / n, h) for n, h in old["sources"].items()}
    java = kit["jena/UnionJena.java"]
    driver = checked(c.results / "path-union-strict-01/strict.py", BASE_DRIVER)
    java, driver = policy.change(java, driver)
    require(digest(driver) == policy.DRIVER and digest(java) == policy.JAVA, "long-budget harness")
    kit["jena/UnionJena.java"] = java
    kit["strict.py"] = driver
    order = ["strict.py", *sorted(name for name in kit if name.startswith("jena/"))]
    manifest = "".join(f"{digest(kit[k])}  {k}\n" for k in order).encode()
    require(digest(manifest) == policy.KIT, "long-budget driver inventory")
    kit["SHA256SUMS"] = manifest
    old["sources"]["UnionJena.java"] = policy.JAVA
    return kit, old


def payloads(c, ledger, stderr_pin):
    index = {}
    for prior in c.old.values():
        for label, value in prior["payload"].items():
            if label != "ledger.tsv":
                index[digest(value.encode())] = value
    require(stderr_pin in index, "unrecognized standard error stream")
    content = {"ledger.tsv": ledger, "java.stderr": index[stderr_pin]}
    for line in ledger.splitlines()[2:-1]:
        _, name, _, _, pin, _, _ = line.split("\t")
        require(pin in index, "unrecognized response digest")
        content["bodies/" + name + ".srj"] = index[pin]
    return content


def rebuild(c, policy, ledger):
    kit, before = code(c, policy)
    payload = payloads(c, ledger, policy.STDERR)
    refs = {name: digest(data.encode()) for name, data in payload.items()}
    context = dict(**before, receipts=refs, verified_after=True, exit=policy.EXIT)
    wire = c.ref.wire
    require(digest(wire(context)) == policy.CONTEXT, "later context")
    packet = dict(before=wire(before).decode(), exit=wire(dict(exit=policy.EXIT)).decode(),
                  rc=f"{policy.EXIT}\n", context=wire(context).decode(), payload=payload)
    status = validate(c.ref, packet, c.profiles["stress"]["direct"], c.book["stress"])
    by_case = {}
    for k, outcome in status.items():
        raw = payload["bodies/" + k + ".srj"].encode()
        by_case[k] = c.ref.terms("stress", raw) if outcome == "ok" else None
    return kit, packet, by_case


def originals(c, folder, packet, kit):
    """Custodial mode. Compare each original file to the publicly reconstructed version."""
    graph = folder / "input/graph.nt"
    plan = c.profiles["stress"]["direct"]
    with graph.open("rb") as stream:
        require(file_digest(stream, "sha256").hexdigest() == plan["graph"], "original graph")
    queries = {q.name: digest(q.read_bytes()) for q in (folder / "input/queries").iterdir()}
    require(queries == {k + ".rq": h for k, h in plan["queries"].items()}, "original queries")
    expected = {"context.json": packet["context"], **packet["payload"]}
    receipts = folder / "receipts"
    require({p.relative_to(receipts).as_posix() for p in receipts.rglob("*") if p.is_file()}
            == expected.keys(), "original receipt inventory")
    for k, text in expected.items():
        require((receipts / k).read_bytes() == text.encode(), "original receipt " + k)
    for name in ("before", "exit"):
        require((folder / (name + ".json")).read_bytes() == packet[name].encode(), "original " + name)
    require((folder / "UnionJena.java").read_bytes() == kit["jena/UnionJena.java"], "original source")
    require(folder.with_suffix(".rc").read_bytes() == packet["rc"].encode(), "original status")


def restore(c, kit, out):
    """Create the fixed producer and input files. Never start a JVM during replay."""
    root = c.results / "path-union-gabow-01/kit"
    checked(root / "adversary.py", ADVERSARY)
    checked(root / "suite.py", SUITE)
    sys.path.insert(0, str(root))
    import adversary
    graph, cases = adversary.prepare()
    plan = c.profiles["stress"]["direct"]
    require(digest(graph) == plan["graph"] and graph.count(b"\n") == plan["triples"]
            and digest(c.ref.wire(cases)) == plan["cases"], "restored stress inputs")
    out.mkdir(mode=0o700)
    for name, raw in (kit | {"plan/graph.nt": graph, "plan/cases.json": c.ref.wire(cases)}).items():
        dest = out / name
        dest.parent.mkdir(mode=0o700, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(raw)
