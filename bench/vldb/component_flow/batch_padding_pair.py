"""Post-registration reciprocal test on the saturation policy's adverse inputs."""

import gzip
import hashlib
import json
from collections import Counter

from .batch_cap_verify import run
from .batch_edge_cases import shifted
from .batch_padding import deliberate, policy
from .batch_padding_receipts import ROOT, TRACE, encode
from .batch_receipts import total
from .validate import prove


def paired():
    digest = hashlib.sha256()
    results = Counter()
    counts = Counter()
    examples = []
    with gzip.open(ROOT / TRACE, "rb") as stream:
        for line in stream:
            family, key, row = json.loads(line)
            if family != "shift":
                continue
            h, k, d, q, shortened = key
            a, _, price = deliberate(h, k, d)
            profile, data, _, _, ordinary = shifted(h, k, d, q, 2, shortened)
            online = profile.augment(d)
            ref, check = run(profile, online, data, online.greedy())
            other, actual = run(profile, online, data, policy(profile, d, a))
            prove(ordinary == check and ref == other, "reciprocal price")
            prove(actual.total <= price * ref.total, "reciprocal bound")
            digest.update(encode((key, ref, ordinary, actual)))
            delta = actual.total - ordinary.total
            source = total(row[-1]) - total(row[-2])
            results["lower" if delta < 0 else "tied" if delta == 0 else "higher"] += 1
            counts.update(original=source, reciprocal=delta, observations=1)
            if (h, k, d, shortened) == (8, 2, 4, False):
                examples.append((q, total(row[-2]), total(row[-1]), ordinary.total, actual.total))
    return dict(ordered_sha256=digest.hexdigest(), comparisons=results, delta=counts, examples=examples)


if __name__ == "__main__":
    print(json.dumps(paired(), indent=2, sort_keys=True))
