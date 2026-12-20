"""Deterministic two-edge fanout and endpoint miss-rate controls."""

INPUTS, MIDDLES, LABELS, ROOTS = 512, 2048, 64, 16
FRONT = (1, 8, 32)
BACK = (1, 16, 64)
HITS = (64, 32, 4, 0)


def middle(i, j):
    # Odd strides distribute each label evenly across the incoming bindings.
    return (i * 51 + j * 17) % MIDDLES


def triples():
    for i in range(ROOTS):
        yield f"<urn:d{i}> <urn:start> <urn:e{i % 4}> ."
    for i in range(INPUTS):
        yield f"<urn:a{i}> <urn:entry> <urn:d{i % ROOTS}> ."
        for f in FRONT:
            for j in range(f):
                yield f"<urn:b{middle(i, j)}> <urn:front{f}> <urn:a{i}> ."
    for g, witnesses in [(g, 1) for g in BACK] + [(16, 3)]:
        for k in range(MIDDLES):
            for index in range(g):
                value = f"c{k % LABELS}_{index}" if index < witnesses else f"noise{index}"
                yield f"<urn:b{k}> <urn:tail{g}_{witnesses}> <urn:{value}> ."
    for h, witnesses in [(h, 1) for h in HITS] + [(32, 3)]:
        for i in range(LABELS):
            # Unused labels keep the final unary list length independent of selectivity.
            key = f"c{i}" if i < h else f"pad{i}"
            for j in range(witnesses):
                yield f"<urn:{key}_{j}> <urn:allow{h}_{witnesses}> <urn:key> ."
    for i in range(INPUTS * 24):
        yield f"<urn:b{i}> <urn:wide> <urn:c{i % LABELS}_0> ."


def workload(expected, budget_mib):
    """Return the positive scenarios and expected baseline refusals."""
    scenarios = []
    refusals = set()

    def case(f, g, h, witnesses=1, wide=False):
        tail = "wide" if wide else f"tail{g}_{witnesses}"
        tag = f"f{f}-g{g}-h{h}-m{witnesses}" + ("-wide" if wide else "")
        query = (f"SELECT ?b ?a ?e WHERE {{ ?b <urn:front{f}> ?a . "
                 f"?b (<urn:{tail}>/<urn:allow{h}_{witnesses}>) <urn:key> . "
                 f"?a (<urn:entry>/<urn:start>) ?e }}")
        values = ((f"b{k}", f"a{i}", f"e{i % ROOTS % 4}") for i in range(INPUTS) for j in range(f)
                  if (k := middle(i, j)) % LABELS < h for _ in range(witnesses))
        answer = expected("bae", values)
        if answer[0] != INPUTS * f * h * witnesses // LABELS:
            raise ValueError("inconsistent generated multiplicity")
        # The ordinary plan holds the first edge's rows and all second-edge
        # extensions at once. The two hidden path slots are part of each row.
        if INPUTS * f * (g + 1) * 5 * 8 > budget_mib << 20:
            refusals.add(tag)
        scenarios.append((tag, query.encode(), set("bae"), answer))

    for f in FRONT:
        for g in BACK:
            for h in HITS:
                case(f, g, h)
    case(8, 16, 32, witnesses=3)
    case(1, 1, 64, wide=True)
    return scenarios, refusals
