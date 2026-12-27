"""Optional independent replay from nine private, length-prefixed response bodies."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bags import Bag, Limit, equal, integer
from verify import READERS, load, require

MAX = 32 << 20


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate member")
    return obj


def cell(value, labels):
    require(type(value) is dict and type(value.get("value")) is str, "term")
    extra = value.keys() - {"type", "value"}
    kind = value.get("type")
    if kind == "bnode":
        label = value["value"]
        require(not extra and label.encode(), "invalid blank")
        return labels.setdefault(label, len(labels))
    require((kind == "uri" and not extra) or
            (kind == "literal" and extra in (set(), {"datatype"}, {"xml:lang"})), "unknown term")
    require(all(type(value[k]) is str and value[k] for k in extra), "annotation")
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def parse(payload):
    require(0 < len(payload) <= MAX, "size")
    doc = json.loads(payload.decode("utf-8"), object_pairs_hook=unique)
    require(type(doc) is dict and doc.keys() == {"head", "results"}, "envelope")
    head, result = doc["head"], doc["results"]
    require(type(head) is dict and head.keys() == {"vars"} and type(head["vars"]) is list,
            "projection")
    require(type(result) is dict and result.keys() == {"bindings"} and type(result["bindings"]) is list,
            "bindings")
    require(len(result["bindings"]) <= 100000 and all(type(x) is str for x in head["vars"]), "limits")
    columns = sorted(head["vars"])
    names = set(columns)
    answer = Bag(x.encode() for x in columns)
    labels = {}
    for obj in result["bindings"]:
        require(type(obj) is dict and obj.keys() <= names, "unknown binding")
        answer.add(cell(obj[x], labels) if x in obj else None for x in columns)
    return answer


def frame(stream, maximum):
    raw = stream.read(8)
    require(len(raw) == 8, "frame missing")
    size = int.from_bytes(raw, "big")
    require(0 < size <= maximum, "size")
    payload = stream.read(size)
    require(len(payload) == size, "truncation")
    return payload


def read_answer(stream):
    return parse(frame(stream, MAX))


def authenticate(stream, expected):
    """Commit all eight original receipt files in a single unambiguous inventory."""
    def digest():
        return sha256(frame(stream, 256 << 10)).hexdigest()
    inventory = {"registration": digest(), "source": digest()}
    for mode in ("ids", "http"):
        inventory[mode] = [digest() for _ in range(3)]
    require(stream.read(1) == b"", "trailing records")
    encoded = (json.dumps(inventory, sort_keys=True, separators=(",", ":")) + "\n").encode()
    require(sha256(encoded).hexdigest() == expected, "private receipt inventory")


def replay(stream, expected):
    counts = {role: Counter() for role in READERS}
    roots = {role: sha256(b"wd-recovery-01/bags\x00" + integer(3)) for role in READERS}
    for _ in range(3):
        for role in READERS:
            answer = read_answer(stream)
            require(answer.coupled > 0, "wrong cohort")
            if role == "independent":
                reference = answer
            else:
                require(equal(reference, answer), "no bijection")
            counts[role].update(answer.stats())
            answer.commit(roots[role])
        del answer, reference
    require(stream.read(1) == b"", "trailing data")
    for role in READERS:
        target = expected[role]
        require(roots[role].hexdigest() == target["bags_sha256"], "wrong cohort")
        require(all(n == target[k] for k, n in counts[role].items()), "wrong totals")


if __name__ == "__main__":
    try:
        data = load()["coupled"]
        if sys.argv[1:] == ["--custody"]:
            authenticate(sys.stdin.buffer, data["archive_sha256"])
            print("The aggregate receipt commitment agrees.")
        else:
            require(len(sys.argv) == 1, "unexpected arguments")
            replay(sys.stdin.buffer, data["readers"])
            print("All six whole-bag comparisons and the three cohort commitments agree.")
    except Limit:
        print("Inconclusive. Structural comparison limit reached.", file=sys.stderr)
        sys.exit(2)
    except (ValueError, KeyError, TypeError, OSError, MemoryError, OverflowError, RecursionError):
        print("Private body verification failed.", file=sys.stderr)
        sys.exit(1)
