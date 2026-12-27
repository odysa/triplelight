"""Reproduce the fixed 53,375-triple sparse COUNT panel with Python 3.12."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

GROUPS = ("holes", "sparse-native", "mix", "early", "late", "rare", "defeat",
          "hidden", "sealed", "gap", "residue", "irregular", "pure")
# Digest of the original recipe, retained for byte-identical plan serialization.
SOURCE = "651efeb8c373726e919ddc80b1ea42df305c3671a257628597b48dfaa52f2e38"
PLAN = "d5c3feb7a1592543d0febf71ccdde5225e32eba8420ee5e04c093d533304c36a"
ARQ = (504, 512, 469, 240, 512, 505, 505, 504, 320, 0, 0, 182, 512, 22, 504)
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def frame(group, side, f):
    """Return the 256 increasing objects in frame f of a subject."""
    step = (6, 8)[side]
    if group in ("gap", "residue"):
        origin = 1 + f * 524288
        if side == 0:
            return [origin + 1024 * (i + (i >= 120)) for i in range(256)]
        start = origin + (120 * 1024 if group == "gap" else 32 * 1024 + 10)
        return range(start, start + 256)

    origin = 1 + 8192 * f
    if group == "sealed":
        origin = 1 + 258 * f * step
        group = ("holes", "point", "offset", "alternating")[f % 4]
    elif group == "mix":
        group = ("holes", "point", "offset", "pure", "early", "late", "tail")[f % 7]
    elif group == "sparse-native":
        group = ("holes", "pure")[side]
    elif group in ("rare", "defeat", "hidden"):
        # On the eight-frame panel only frame zero is exceptional.
        group = "holes" if f else ("hidden" if group == "hidden" else "late")

    # Displacements relative to the regular progression, accumulated through i.
    if group == "irregular":
        period = [(73 * j * j + 37 * f + side) % 7 for j in range(1, 8)]
        prefix = [sum(period[:j]) for j in range(8)]

    def displacement(i):
        if group == "holes":
            return step * ((i >= 120) + (i >= 205))
        if group == "irregular":
            return (i // 7) * prefix[7] + prefix[i % 7]
        if group == "hidden":
            return min(3, max(0, i - 249))
        if group == "late":
            return max(0, i - 252)
        if group == "early":
            return i // 2
        if group == "point":
            return int(i == 77)
        if group == "alternating":
            return i % 2
        if group == "offset":
            return int(i >= 80)
        if group == "tail":
            return int(i == 255)
        require(group == "pure", "unknown progression")
        return 0

    return [origin + step * i + displacement(i) for i in range(256)]


def answer(count):
    term = dict(type="literal", datatype=INTEGER, value=str(count))
    return dict(head={"vars": ["n"]}, results={"bindings": [{"n": term}]})


def generate():
    graph = BytesIO()
    domains = []
    sizes = []

    def subject(values):
        key = f"<urn:sp{len(domains):03d}>"
        require(all(a < b for a, b in zip(values, values[1:])), "non-increasing series")
        for value in values:
            graph.write(f'{key} <urn:p> "{value}"^^<{INTEGER}> .\n'.encode())
        domains.append(set(values))
        sizes.append(len(values))

    queries = {}
    for family in GROUPS:
        left = len(domains)
        for side in (0, 1):
            subject([x for f in range(8) for x in frame(family, side, f)])
        queries["q-" + family] = (left, left + 1)
    subject(range(1, 128))
    queries["q-small"] = (0, 26)
    queries["q-three"] = (0, 1, 25)
    require(sizes == [2048] * 26 + [127] and sum(sizes) == 53375, "cardinality")

    files = {"graph.nt": graph.getvalue()}
    results = {}
    for (name, ids), reference in zip(queries.items(), ARQ, strict=True):
        common = set.intersection(*(domains[idx] for idx in ids))
        require(len(common) == reference, f"ARQ count mismatch for {name}")
        patterns = " ".join(f"<urn:sp{idx:03d}> <urn:p> ?v ." for idx in ids)
        files[name + ".rq"] = ("SELECT (COUNT(*) AS ?n) WHERE { " + patterns + " }\n").encode()
        results[name] = answer(len(common))
    files["expected.json"] = canonical(results)
    hashes = {name: sha256(raw).hexdigest() for name, raw in files.items()}
    plan = dict(source=SOURCE, scale="smoke", order=list(queries), count=sum(sizes),
                sizes=sizes, files=hashes)
    files["plan.json"] = canonical(plan)
    require(sha256(files["plan.json"]).hexdigest() == PLAN, "fixture identity changed")
    return files


def unique(entries):
    obj = dict(entries)
    require(len(obj) == len(entries), "duplicate result field")
    return obj


def check_answers(directory, files):
    expected = json.loads(files["expected.json"])
    for label in json.loads(files["plan.json"])["order"]:
        path = directory / (label + ".json")
        require(path.is_file() and path.stat().st_size <= 16384, f"missing or oversized {label}")
        received = json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=unique)
        require(received == expected[label], f"typed COUNT mismatch for {label}")


def write(directory, files):
    directory.mkdir()
    for name, data in files.items():
        with (directory / name).open("xb") as stream:
            stream.write(data)


def check(directory, files):
    for name, data in files.items():
        path = directory / name
        require(path.is_file() and path.stat().st_size == len(data), f"missing or wrong size {name}")
        with path.open("rb") as stream:
            for offset in range(0, len(data), 65536):
                require(stream.read(65536) == data[offset:offset + 65536], f"changed {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, help="create a new directory containing all 18 files")
    mode.add_argument("--check", type=Path, help="compare all registered files byte for byte")
    parser.add_argument("--answers", type=Path, help="check a directory of 15 SELECT JSON files")
    args = parser.parse_args()
    files = generate()
    if args.answers:
        check_answers(args.answers, files)
        print("15 exact typed integer responses")
    if args.out:
        write(args.out, files)
    if args.out or args.check:
        check(args.out or args.check, files)
        print("18 files verified byte for byte")
    print("53,375 triples and 15 COUNT queries")
    print("graph.nt", sha256(files["graph.nt"]).hexdigest())
    print("plan.json", PLAN)


if __name__ == "__main__":
    main()
