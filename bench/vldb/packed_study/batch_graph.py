"""Fixed graph and independent role charges for the optional one-batch study."""
from bisect import bisect_left, bisect_right
from hashlib import sha256
from itertools import product
import json

from role_checks import require
from role_layout import MAX, Prefix, verify
from role_payload_plan import DIRECTORY, capacity
from role_release import digest


SIZES = (31, 32, 257, 512, 768, 769, 1024, 1025)
CASES = ("first", "all", "three", "empty")
PHASES = ("warm", "count", "stream", "collect")
FLAGS = dict(TL_PACKED_TAIL="stream", TL_PACKED_LAYOUT="adaptive", TL_PACKED_SOURCE="all",
             TL_PACKED_FILTER="fence", TL_PACKED_MULTI="window", TL_PACKED_GUARD="owners",
             TL_PACKED_TARGET_LIMIT="span", TL_PACKED_BOUNDARY="off", TL_PACKED_TRACE="1",
             RAYON_NUM_THREADS="1")


def domains():
    base = dict(all=range(65537), first=range(16777), odd=range(1, 65537, 2))
    base.update({f"source{n}": range(0, n * 64, 64) for n in SIZES})
    return base


def triples():
    for key, values in domains().items():
        for i in values:
            yield f"<urn:k{i:05}>", f"<urn:{key}>", "<urn:tag>"


def nt():
    return "".join(" ".join(parts) + " .\n" for parts in triples()).encode()


def registration():
    text = nt()
    order = list(product((11, 64), SIZES, CASES, ("roles", "single")))
    return dict(graph=sha256(text).hexdigest(), triples=text.count(b"\n"), schedule=digest(order),
                assignment=order, phases=PHASES, options=FLAGS, directory=DIRECTORY)


def extents(snapshot):
    """Verify every V5 byte in POS and derive prefix costs from ranks."""
    words = sorted({v for row in triples() for v in row})
    code = {word: (1 << 60) + i for i, word in enumerate(words)}
    rows = sorted((code[p], code[o], code[s]) for s, p, o in triples())
    sizes = verify(rows, snapshot["files"]["pos"])
    answer, prefixes = {}, {}
    for key, values in domains().items():
        pid = code[f"<urn:{key}>"]
        start = bisect_left(rows, (pid, 0, 0))
        end = bisect_right(rows, (pid, MAX, MAX))
        charge = sum(sizes[start // 256:(end + 255) // 256])
        require(end - start == len(values) and 0 < charge < 256 << 10, "unanticipated prefix geometry")
        answer[key] = charge
        prefixes[key] = Prefix("pos", start, end, tuple(r[2] for r in rows[start:end]), len(rows))
    return answer, prefixes, sizes


def forecast(cache, n, shape, policy, lengths):
    limits = domains()
    key = f"source{n}"
    sides = dict(first=["first"], all=["all"], three=["all", "first"], empty=["all", "odd"])[shape]
    output = len(set(limits[key]).intersection(*(set(limits[k]) for k in sides)))
    activated = n >= 32
    single = policy == "single" and n <= 1024 and activated
    fixed = 4096 + 56 * (n if single else 1024)
    a, b = 12288 + lengths[key], 12288 + max(lengths[k] for k in sides)
    expected = (fixed + (max(a, b) if single else a + b)) if activated else 0
    admitted = activated and expected <= capacity(cache, "pos")
    return dict(eligible=activated, single=single, fixed=fixed, source=a, target=b, debit=expected,
                accepted=admitted, expected=output, returned=output if admitted else 0)


if __name__ == "__main__":
    print(json.dumps(registration(), sort_keys=True, indent=2))
