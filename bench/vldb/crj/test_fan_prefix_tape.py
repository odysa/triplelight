"""Real byte round trips for the retained tape and two rejected alternatives."""
from unittest import TestCase

from bench.vldb.crj.fan_prefix import MAX64, profile, varint_size


def encode(records, bits):
    data = bytearray()

    def write(x):
        while x >= 128:
            data.append(128 | (x & 127))
            x >>= 7
        data.append(x)

    pos = last = 0
    while pos < len(records):
        c, terminal = records[pos]
        delta = (c-last) & MAX64
        end = pos+1
        if bits == 2:
            while end < len(records) and records[end] == ((c+end-pos) & MAX64, terminal):
                end += 1
        count = end-pos
        if not bits:
            write(delta)
            write(terminal)
        else:
            write((terminal << bits) | (delta != 1) | ((count > 1) << 1))
            if delta != 1:
                write(delta)
            if count > 1:
                write(count-1)
        last = records[end-1][0]
        pos = end
    return data


def decode(data, bits):
    pos = last = 0

    def read():
        nonlocal pos
        x = shift = 0
        while True:
            b = data[pos]
            pos += 1
            x |= (b & 127) << shift
            if b < 128:
                return x
            shift += 7

    while pos < len(data):
        if bits:
            tag = read()
            terminal = tag >> bits
            delta = read() if tag & 1 else 1
            count = read()+1 if bits == 2 and tag & 2 else 1
        else:
            delta, terminal, count = read(), read(), 1
        for _ in range(count):
            last = (last+delta) & MAX64
            yield last, terminal
            delta = 1


class Tape(TestCase):
    def test_wrap_run_lengths_and_large_ordinals(self):
        # Every new distinct singleton gets its zero-based ordinal.
        records = [(127, 0), (255, 0), (255, 0), (MAX64, 0), (1, 0)]
        records += [(i+1, i) for i in range(1, 16387)]
        records += [(i, 2) for i in range(3, 16390)]
        order = [(i+1, i+1) for i in range(16387)]
        answers = {(x, y): x % 3 == 0 for x, y in order}
        t = profile(((c, (k+1,)) for c, k in records), order, answers)["totals"]
        for bits, name in enumerate(("tape", "packed", "run_packed")):
            data = encode(records, bits)
            self.assertEqual(len(data), t[name])
            self.assertEqual(list(decode(data, bits)), records)
        live = [(c, k) for c, k in records if (k+1) % 3 == 0]
        self.assertEqual(len(encode(live, 0)), t["live_tape"])
        self.assertEqual(varint_size(MAX64), 10)
        self.assertEqual(varint_size((1 << 32)-2), 5)
        for x in (True, -1, MAX64+1):
            with self.assertRaises(ValueError):
                varint_size(x)

    def test_growth_and_reservation_overlap(self):
        t = profile([(1, (1,)), (2, (1,))], [(1, 1)], {(1, 1): True})["totals"]
        self.assertEqual((t["record_capacity"], t["slot_capacity"]), (4, 8))
        # Even a two-byte entry reserves headroom for fifteen bytes.
        self.assertEqual((t["tape"], t["tape_capacity"]), (4, 32))
        self.assertEqual(t["retained"], 4*24+8*4+32)
        self.assertEqual(t["peak"], t["retained"]+16)
