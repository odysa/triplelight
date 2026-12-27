"""Generate the symbolic university workload directly in dense rank order.
The model emits integer relationships and never constructs or reads RDF strings.
"""
from array import array
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys


WIDTH = 22
MASK = (1 << WIDTH) - 1
PAGE = 256
HERE = Path(__file__).resolve().parent


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def terminal_order(i):
    """The closing symbol sorts after all decimal descendants."""
    return str(i) + "~"


def bracket_labels(size, start):
    """Visit a decimal trie once, before and after the child subtrees."""
    first = array("I", [0]) * size
    second = array("I", [0]) * size
    rank = start

    def visit(i):
        nonlocal rank
        first[i] = rank
        rank += 1
        if i:
            for j in range(10 * i, min(size, 10 * i + 10)):
                visit(j)
        second[i] = rank
        rank += 1

    for i in range(min(size, 10)):
        visit(i)
    require(rank == start + 2 * size, "incomplete decimal traversal")
    return first, second


def columns(full):
    groups = 100
    faculty = groups * (240 if full else 10)
    courses = 2 * faculty
    students = faculty * (50 if full else 10)
    score_count = 1000
    type_count = 3
    relation_count = 8
    contexts = groups
    named = type_count + relation_count + contexts + 4 * faculty + students
    literal = score_count + 2 * students
    predicates = [type_count + 1 + i for i in range(relation_count - 1)] + [named]
    scores = [0] * score_count
    for j, key in enumerate(sorted(range(score_count), key=str)):
        scores[key] = named + 1 + j
    front, back = bracket_labels(students, named + score_count + 1)
    tables = [array("Q") for _ in predicates]
    # Track both canonical projections as the generator emits SPO.
    dense_hash, native_hash = hashlib.sha256(), hashlib.sha256()
    dense = array("I")
    native = array("Q")
    code_a = (1 << 60) + literal - 1
    code_b = (3 << 60) - named - 1
    previous = -1

    def flush():
        dense_hash.update(dense)
        native_hash.update(native)
        del dense[:]
        del native[:]

    def emit(s, slot, o):
        nonlocal previous
        p = predicates[slot]
        token = (s << (2 * WIDTH)) + (p << WIDTH) + o
        if token <= previous:
            raise ValueError("non-increasing generated SPO")
        previous = token
        tables[slot].append((s << WIDTH) + o)
        dense.extend((s, p, o))
        native.extend((code_a + s, code_a + p, (code_a if o <= named else code_b) + o))
        if len(dense) >= 3 * 32768:
            flush()

    first_id = type_count + relation_count
    for u in sorted(range(groups), key=lambda k: (str(k % 20), str(k))):
        teachers = sorted(range(u, faculty, groups), key=terminal_order)
        local = sorted((t for f in teachers for t in (2*f, 2*f+1, (2*f+3) % courses)),
                       key=terminal_order)
        course = {v: first_id + j for j, v in enumerate(local)}
        require(len(course) == len(local), "local identifier overlap")
        first_id += len(local)
        teacher = {v: first_id + j for j, v in enumerate(teachers)}
        first_id += len(teachers)
        people = sorted(range(u, students, groups), key=terminal_order)
        department = first_id + len(people)
        for v in local:
            if (v // 2) % groups == u:
                emit(course[v], 7, 1)
        for f in teachers:
            a, b = sorted((course[2*f], course[2*f+1]))
            emit(teacher[f], 6, a)
            emit(teacher[f], 6, b)
            emit(teacher[f], 7, 2)
        for j, i in enumerate(people):
            x = first_id + j
            f = i % faculty
            emit(x, 0, teacher[f])
            emit(x, 1, back[i])
            emit(x, 2, department)
            emit(x, 3, front[i])
            emit(x, 4, scores[(37*i) % score_count])
            a, b = sorted((course[2*f+i%2], course[(2*f+3) % courses]))
            emit(x, 5, a)
            emit(x, 5, b)
            emit(x, 7, 3)
        first_id = department + 1
    flush()
    require(first_id == named, "unexpected named support")
    require(max(named, literal + named) <= MASK, "key exceeds word budget")
    lift = struct.pack("<8sIIIIQIIQ", b"Q124MAP1", named + literal, 2,
                       1, named, code_a + 1, named + 1, literal, code_b + named + 1)
    proof = dict(rows=sum(map(len, tables)), terms=named + literal,
                 dense_spo_sha256=dense_hash.hexdigest(),
                 native_spo_sha256=native_hash.hexdigest(),
                 lift_bytes=len(lift), lift_sha256=digest(lift))
    return predicates, tables, proof, lift


def frames(values):
    from compression import zstd
    n = len(values)
    stream = bytearray(struct.pack("<4sIII", b"Q124", n, PAGE, 0)
                       + bytes(16 * ((n + PAGE - 1) // PAGE)))
    for at in range(0, n, PAGE):
        block = values[at:at+PAGE]
        earlier = block[0]
        gaps = array("Q")
        for entry in block:
            gaps.append(entry - earlier)
            earlier = entry
        require(all(gaps[1:]), "non-distinct key")
        raw = gaps.tobytes()
        shuffled = b"".join(raw[lane::8] for lane in range(8))
        compressed = zstd.compress(shuffled, 3)
        struct.pack_into("<QII", stream, 16 + 16*(at // PAGE),
                         block[0], len(stream), len(compressed))
        stream.extend(compressed)
    return stream


def generate(out, full):
    from compression import zstd
    require(zstd.zstd_version_info == (1, 5, 7), "requires zstd 1.5.7")
    require(sys.byteorder == "little" and array("I").itemsize == 4
            and array("Q").itemsize == 8, "requires 32/64-bit little-endian arrays")
    expected = json.loads((HERE / "lineage.json").read_bytes())
    predicates, tables, result, lift = columns(full)
    if full:
        require(result == expected["ranks"], "dense or native projection changed")
    with (out / "rank.lift").open("xb") as f:
        f.write(lift)
    signature = hashlib.sha256()
    projections = []
    with (out / "pages.bin").open("xb") as target:
        def write(data):
            signature.update(data)
            target.write(data)
        write(struct.pack("<8sII", b"FEED133A", len(predicates), WIDTH))
        for i, col in enumerate(tables):
            rev = array("Q", sorted(((x & MASK) << WIDTH) + (x >> WIDTH) for x in col))
            first, second = frames(col), frames(rev)
            def descriptor(src, packed):
                return dict(bytes=len(packed), file_sha256=digest(packed),
                            order_sha256=digest(src))
            account = dict(rows=len(col), pso=descriptor(col, first), pos=descriptor(rev, second))
            if full:
                require(account == expected["ordered"][i], "projection drift at ordinal " + str(i))
            projections.append(account)
            write(struct.pack("<IIII", predicates[i], len(col), len(first), len(second)))
            write(first)
            write(second)
            del rev, first, second
    result["feed_sha256"] = signature.hexdigest()
    if full:
        require(result["feed_sha256"] == expected["feed_sha256"], "transport mismatch")
    result["ordered"] = projections
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    print(json.dumps(generate(args.out, args.full), sort_keys=True, indent=2))
