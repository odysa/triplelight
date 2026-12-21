"""Register exact retained-index decisions and byte limits before measurement."""

CASES = ("plain", "flip", "one", "equal", "over", "full")
LAYOUTS = ("raw", "raw_gate", "wire", "wire_gate")
LIMITS = (24576, 25600, 30720, 33167, 33168, 36864)
HEADER = ("case", "layout", "ids", "limit", "status", "rows", "peak", "spill", "aborted",
          "refusals", "refused", "unwound", "materialized", "selected", "fallback", "retained")


def files(case, packed):
    # 513+ rows. Each of the first 32 low-ID records costs four bytes,
    # every other such record eight. A full ID forces 32 bytes, a
    # three-character string 16 bytes, both substituted after row 32.
    left, right = 513, 513 + int(case == "flip")
    if not packed:
        return 32*left, 32*right
    a = 4*32+8*(left-32)
    b = 4*32+8*(right-32)
    if case == "one":
        b += 24
    if case in ("equal", "over"):
        b += 8+24*(347+int(case == "over"))
    if case == "full":
        b = 32*right
    return a, b


def predict(case, layout, limit):
    # The first VALUES input must pass a standalone 513-row fit check.
    if limit < 513*48:
        return "limit", 0, 0, 0, 0, 1, 513*48, 0, 513, 0, 0, 0
    packed = layout.startswith("wire")
    gate = layout.endswith("_gate")
    tagged = case == "flip"
    a, b = files(case, packed)
    spill = a+b
    build = a if tagged else b
    maximum = 513*3*8
    selected = int(gate and packed and build <= maximum)
    fallback = int(gate)-selected
    retained = 0
    input_rows = 2*513 + int(tagged)
    metadata = 40
    writer = metadata + 2*(max(4096, limit//8)+48) + 32
    peak = writer

    def refusal(requested, live):
        return ("limit", 0, peak, spill, spill, 1, requested, live,
                input_rows, selected, fallback, retained)

    table = 8*1024 + 16*513 + (build if selected else maximum)
    if table + metadata > limit:
        return refusal(table, metadata)
    live = metadata+table
    peak = max(peak, live)
    reader = max((limit-live)//8, 4096) + 32 + 2*48
    if live+reader > limit:
        return refusal(reader, live)
    live += reader
    peak = max(peak, live)
    retained = build*selected
    each, headers = (72, 48) if tagged else (48, 24)
    # Three successful pairs. At every growth reserve old and new
    # header arrays simultaneously. The Cartesian cap cannot fit here.
    for used in (0, 1, 2):
        overlap = headers*used
        if live+overlap > limit:
            return refusal(overlap, live)
        peak = max(peak, live+overlap)
        room = (limit-live-overlap)//each
        if room == 0:
            return refusal(each, live+overlap)
        live += each*min(max(used, 1), room)
        peak = max(peak, live+overlap)
    return ("ok", 3, peak, spill, 0, 0, 0, 0, input_rows+9,
            selected, fallback, retained)


def forecast():
    for case in CASES:
        for layout in LAYOUTS:
            for ids in (0, 1):
                for limit in LIMITS:
                    yield case, layout, ids, limit, *predict(case, layout, limit)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
