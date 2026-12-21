"""First-principles allocation differences for the one-key scratch controls."""
COLUMNS = ("case", "codec", "ids", "decode", "merge", "width", "rows",
           "decoder_calls_saved", "merge_calls_saved", "requested_bytes_saved")


def shapes():
    # name, width, file pair, answer size, has a conflict after the last answer.
    yield "left", 2, (4097, 3), 3, False
    yield "right", 2, (3, 4097), 3, False
    yield "first", 2, (4097, 3), 3, True
    yield "mixed", 2, (4096, 3), 48, True
    yield "miss", 3, (4097, 3), 0, True
    yield "dense", 2, (48, 48), 48*48, False


def forecast():
    for name, width, (left, right), rows, tail in shapes():
        for codec in ("raw", "typed"):
            for ids in (0, 1):
                for decode, merge in ((0, 0), (1, 0), (0, 1), (1, 1)):
                    reader = decode*(left+right-2)
                    candidate = merge*(left*right-rows-int(tail))
                    yield (name, codec, ids, decode, merge, width, rows, reader,
                           candidate, (reader+candidate)*width*8)


if __name__ == "__main__":
    print(*COLUMNS, sep="\t")
    for key in forecast():
        print(*key, sep="\t")
