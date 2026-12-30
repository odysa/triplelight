"""Additional adversarial cases for zero-width runs and sampled jumps."""

STRIDES = {32: 128, 33: 256, 34: 128, 39: 512}


def extra():
    high = (1 << 64)-1
    for p, g, shift, spikes in [
        (31, 701, 6, {0: 3, 193: 4, 320: 5, 700: 2}),
        (32, 1569, 6, {128: 3, 383: 8, 768: 10, 1535: 2}),
        (33, 1461, 8, {0: 7, 1023: 3, 1132: 4}),
        (34, 769, 10, {128: 5, 256: 4}),
        (35, 255, 6, {0: 2, 63: 5}),
        (36, 65, 6, {64: 451}),
        (37, 128, 7, {2: 398}),
        (38, 129, 6, {128: 401}),
        (39, 2571, 7, {30: 101, 1024: 8, 1050: 2, 1536: 17}),
    ]:
        data = []
        for y in range(g):
            # The first degree on an otherwise unit E page can be large.
            for j in range(spikes.get(y, 1)):
                s = ((23*y+1)%g)//4 if j == 0 else (j+1)*g+y
                data.append((s, high-3*(g-y)))
        yield p, data, 9, shift, "I"
    # Repeated subjects straddle pages.
    yield 40, [(i-i//64, i % 914) for i in range(1030)], 9, 6, "I"
    yield 41, [(i-i//128, i % 1512) for i in range(1615)], 10, 7, "I"
    yield 42, [(0 if i == 0 else high-600+i, (21*i)%499)
               for i in range(590)], 9, 0, "I"
    yield 43, [(0 if i == 0 else high-1111+i, (17*i)%1103)
               for i in range(1090)], 9, 6, "I"
    # Equal S/E axes and block counts conceal different bag answers.
    for i, switches in enumerate((0, 1, 2)):
        pairs = []
        for j in range(256):
            bit = (j % 2) if switches == 2 else switches
            part = ([(0, 1), (0, 2), (1, 0), (2, 0)] if not bit
                    else [(0, 0), (0, 2), (1, 1), (2, 0)])
            pairs.extend((3*j+x, 3*j+y) for x, y in part)
        yield 44+i, pairs, 9, 6, "I"
    p = (1 << 60)+47
    data = [(p+(i//77), p+i) for i in range(2999)]
    data.extend((p+200+i, p+(i % 7)*512) for i in range(281))
    yield 47, data, 11, 9, "I"
    # A boundary jump drops two H words but costs three auxiliary words.
    pairs = [(x,y) for y in range(160) for x in (0,1)]
    pairs.extend((0,y) for y in range(160,256))
    pairs.extend((x,256) for x in range(97))
    yield 48, pairs, 9, 6, "I"
    # Stage tails on either side of both widths. The first S run has
    # length five to keep these frames off the regular-frame shortcut.
    for p, n in enumerate((255, 256, 257, 4095, 4096, 4097, 4113), 50):
        edges = [(0 if i < 5 else 1+(i-5)//3, (17*i) % 127) for i in range(n)]
        yield p, edges, (9 if n < 512 else 11 if n < 4113 else 12), 6, "I"
    # Two complete 2048-field windows per full lane, then a short lane.
    yield 57, [(i//7, (19*i) % 1031) for i in range(8205)], 12, 7, "I"
