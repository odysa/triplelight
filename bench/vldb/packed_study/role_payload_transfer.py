"""Fixed generated transfer panel and the unmeasured domain of the cost census."""
from hashlib import sha256
from itertools import permutations
import json

from role_checks import require
from role_payload_plan import Arm, DOMAINS, cases, register


TIGHT = ("last", "edge", "all")
CONTROLS = (Arm(11, "cursor"), Arm(11, "hybrid", True, True, "edges"),
            Arm(11, "fence", True, True, "edges"))


def remaining():
    old = set(cases())
    result = [keys for width in (2, 3) for keys in permutations(sorted(DOMAINS), width) if keys not in old]
    require(len(set(result)) == len(result) == 1087 and TIGHT in result, "changed transfer domain")
    return result


def priority(keys):
    return sha256(("v1/" + "/".join(keys)).encode("ascii")).digest()


def select():
    candidates = remaining()
    candidates.remove(TIGHT)
    pairs = sorted((keys for keys in candidates if len(keys) == 2), key=priority)
    triples = sorted((keys for keys in candidates if len(keys) == 3), key=priority)
    return [TIGHT, *pairs[:8], *triples[:15]]


def transfer():
    return register("transfer", select(), CONTROLS)


if __name__ == "__main__":
    print(json.dumps(transfer(), sort_keys=True, indent=2))
