"""Decode vertical functions, verify each sample and compare every row with its A53 preimage."""

from array import array
from collections import Counter
from hashlib import sha256
import struct

from band_score import ceiling, words
from evidence import require
from forest_score import symbols
from joint_check import width
from lanes_check import support


def dimensions(d, sigma):
    b = width(sigma)
    tile_count = ceiling(d, 64)
    n = ceiling(5*sigma, 2*b)
    tiles_per_page = 1 << (n-1).bit_length()
    pages = ceiling(tile_count, tiles_per_page)
    return b, tile_count, tiles_per_page, pages


def vertical(blob, pos, d, sigma):
    bits, tiles, stride, pages = dimensions(d, sigma)
    require(1 <= bits <= 12 and d <= 65535*sigma, (bits, d, sigma))
    end = pos + 8*tiles*bits
    counts = [0]*sigma
    for t in range(tiles):
        words_at_t = struct.unpack_from(f"<{bits}Q", blob, pos+8*t*bits)
        valid = min(d-64*t, 64)
        require(all(x >> valid == 0 for x in words_at_t), "tail padding")
        for j in range(valid):
            x = sum(((v >> j) & 1) << b for b, v in enumerate(words_at_t))
            require(x < sigma, x)
            counts[x] += 1
            yield x
        if (t+1) % stride == 0 or t+1 == tiles:
            for x, actual in enumerate(counts):
                off = end + 2*(x*pages + t//stride)
                stored, = struct.unpack_from("<H", blob, off)
                require(actual == stored, (t, x, actual, stored))
    require(min(counts) > 0, "empty label")
    require(not any(blob[end+2*sigma*pages:end+8*ceiling(sigma*pages, 4)]), "sample padding")


def compare(before, after):
    if before[:8] != b"TLSUCC16":
        require(before == after, "changed unsupported parent")
        return dict(reason="no-lanes", saved=0)
    _, _, _, off, k, _, _, _, start, d = support(before, functional=True)
    tag, = struct.unpack_from("<Q", before, off)
    g = tag >> 37
    start += 8*ceiling(k, 2)
    old = new = start
    payload = directory = 0
    recovered = 0
    h = sha256()
    for b in range(g):
        sigma = len(range(b, k, g))
        original = symbols(before, old, d, sigma, lsd=False)
        if not 2 <= sigma <= 4096 or max(Counter(original).values()) > 65535:
            require(before == after, "unsupported alphabet or frequency")
            return dict(reason="bounds", saved=0)
        bits, tiles, _, pages = dimensions(d, sigma)
        old += 8*words(d)*bits
        if after[:8] == b"TLSUCC17":
            observed = array("H", vertical(after, new, d, sigma))
            require(observed == original, ("wrong digit", b))
            for block in range(0, d, 4096):
                chunk = observed[block:block+4096]
                h.update(struct.pack(f"<{len(chunk)}H", *chunk))
            recovered += d
        payload += 8*tiles*bits
        directory += 8*ceiling(sigma*pages, 4)
        new = start+payload+directory
    if new >= old:
        require(before == after, "ineligible cost")
        return dict(reason="price", saved=0)
    require(after[:8] == b"TLSUCC17" and before[8:start] == after[8:start], "prefix changed")
    require(before[old:-8] == after[new:-8], "suffix changed")
    require(recovered == g*d and old-new == len(before)-len(after), "unexpected count or cost")
    return dict(reason="accepted", saved=old-new, recovered=recovered, k=k, g=g, d=d,
                payload=payload, directory=directory, digest=h.hexdigest())
