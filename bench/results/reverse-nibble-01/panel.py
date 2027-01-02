"""Paired POS and OPS operations and their independent expectations."""

import hashlib
import struct


def requests(oracle):
    for p, o, answers in oracle:
        n = answers[0][0]
        for order, key in [(3, [p, o]), (5, [o, p])]:
            yield {"range": [order, key, 0, None]}, answers[0], None
            yield {"range": [order, key, 5000000, 5100000]}, answers[1], None
            yield {"seek": [order, key, 5000000]}, answers[2], None
            yield (
                {"count": [order, key]},
                [1, hashlib.sha256(struct.pack("<QQ", n, 0)).hexdigest()],
                str(n),
            )
