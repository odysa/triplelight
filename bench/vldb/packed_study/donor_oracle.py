"""Independent, exact replay of complete paired donor descriptors on two private stores."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import sha256
from struct import Struct

from check_comparison import require
from storage import sha256 as digest

from verify_frames import Index, REFERENCE, ROW

ID = Struct("<Q")
LIMIT = 2 * (27 + 256 * 24)


def inventory(path):
    return {file.name: dict(size=file.stat().st_size, sha256=digest(file))
            for file in sorted(path.iterdir()) if file.is_file()}


def compare(left, right):
    fixed = {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"}
    require(set(left) == set(right) == fixed, "expected two four-order stores")
    for name in fixed - {"MANIFEST", "pos"}:
        require(left[name] == right[name], "stores differ beyond the POS layout")


def plan(frames):
    """Charge one request per referenced key, including mixed partial blocks.

    Inputs are consecutive in the caller's selected order. Rank and raw
    offset tests distinguish lane permission from a contiguous POS read.
    """
    out, previous = Counter(), None
    in_group = group_bytes = 0
    for rank, position, descriptor, complete, uniform in frames:
        offset, skip, last, a, ca, b, cb = descriptor
        require(skip and last == 255 and b, "oracle requires two full OSP donors")
        retries = int(complete and not uniform)
        out["references"] += 1
        out["shared_frames"] += int(uniform)
        out["donor_retries"] += retries
        out["donor_bytes"] += (a + b) * (1 + retries)
        out["donor_rows"] += 512 * (1 + retries)
        out["donor_decoded_rows"] += 512 * int(not uniform)
        follows = complete and previous and previous[:5] == (rank, offset, skip, a, ca)
        carry = bool(follows and previous[5])
        if carry:
            out["lane"] += 1
            out["saved"] += a
        if (follows and previous[6] == position and in_group < 16
                and group_bytes + b <= LIMIT):
            out["grouped"] += 1
            out["raw"] += 0 if carry else a
            in_group += 1
            group_bytes += b
        else:
            in_group = 1
            group_bytes = b if carry else a + b
        previous = (rank + 1, offset + a, skip, b, cb, uniform,
                    position + REFERENCE.size) if complete else None
    return out


def ordered(osp, at, key):
    o, _, p = ROW.unpack_from(osp.data, at)
    raw = osp.data[at + 24:at + 27]
    return (p, o) == key and raw[0] == raw[2] == 0 and raw[1] != 193


def replays(references, eligible, selected):
    """Independently consume only available ranks at both window ends.

    Count a rank only if the full ordinary POS data passed the integer
    sequence test. A gap, a local frame or an unpeeled clipped endpoint
    blocks the contiguous walk from that side.
    """
    keys = {frame[0] for frame in references if frame[0] in eligible}
    result = dict(published=len(keys))
    for mode in ("plain", "edge"):
        ranks = [i for i, clipped in selected if mode == "plain" or not clipped]
        hits = set()
        for order in (ranks, reversed(ranks)):
            for i in order:
                if i not in keys:
                    break
                hits.add(i)
        result[mode] = dict(reused=len(hits), predicted=plan([row for row in references
                                                             if row[0] not in hits]))
    return result


def describe(plain, shared, *, boundaries=False, certificates=False):
    """Check all POS rows and independently derive answers from nonshared SPO."""
    files = {name: inventory(root) for name, root in (("A", plain), ("AS", shared))}
    compare(files["A"], files["AS"])
    with ExitStack() as stack:
        a, pos, spo = (Index(file, stack) for file in (plain / "pos", shared / "pos", plain / "spo"))
        require(a.count == pos.count == spo.count and not a.projected and pos.projected and
                a.adaptive == pos.adaptive, "invalid store pair")
        groups, geometry, lengths = defaultdict(list), Counter(), []
        identities, eligible, selected = sha256(), set(), defaultdict(list)
        for i in range(pos.blocks):
            records = pos.read(i)
            require(a.read(i) == records, "POS content differs")
            for row in records:
                identities.update(ROW.pack(*row))
            size = pos.entry(i)[4] & 0xffffffff
            lengths.append(size)
            if size != REFERENCE.size:
                continue
            require(len(records) == 256, "oracle requires complete POS references")
            desc = REFERENCE.unpack_from(pos.data, pos.offsets[i])
            at, _, _, first, _, second, _ = desc
            keys = Counter(r[:2] for r in records)
            if certificates and len(keys) == 1 and i:
                previous = a.entry(i-1)
                if (previous[:2] == records[0][:2] and
                        all(row[2] == previous[2]+j for j, row in enumerate(records, 1))):
                    eligible.add(i)
            geometry["borrowed"] += 1
            geometry["mixed_keys"] += int(len(keys) != 1)
            geometry["donor_bytes"] += first + second
            for key in keys:
                whole = len(keys) == 1
                direct = whole and ordered(pos.osp, at, key) and ordered(pos.osp, at + first, key)
                groups[key].append((i, pos.offsets[i], desc, whole, direct))
        require(groups, "no referenced prefixes")
        answers = {key: bytearray() for key in sorted(groups)}
        for i in range(spo.blocks):
            for s, p, o in spo.read(i):
                if (p, o) in answers:
                    answers[p, o].extend(ID.pack(s))
        # Verify the full prefix, including any inline first or last POS
        # frame. Reject cases that would require an additional logical
        # read boundary in the run planner's independent model.
        seen, sizes, edges = Counter(), Counter(), defaultdict(Counter)
        for rank in range(a.blocks):
            keys = Counter()
            frame = a.read(rank)
            for p, o, s in frame:
                key = p, o
                if key in answers:
                    require(ID.unpack_from(answers[key], seen[key])[0] == s, "SPO/POS mismatch")
                    seen[key] += ID.size
                    keys[key] += 1
            for key, matches in keys.items():
                sizes[key] += lengths[rank]
                if certificates:
                    selected[key].append((rank, matches < len(frame)))
                if boundaries and matches < len(frame):
                    edge = edges[key]
                    edge.update(frames=1, matched_rows=matches, frame_rows=len(frame),
                                A=a.entry(rank)[4], AS=lengths[rank])
                    if lengths[rank] == REFERENCE.size:
                        descriptor = REFERENCE.unpack_from(pos.data, pos.offsets[rank])
                        edge.update(references=1, donor_bytes=descriptor[3]+descriptor[5])
        require(max(sizes.values()) <= (256 << 10) - LIMIT, "prefix too large for oracle")
        cases = []
        for key, body in answers.items():
            require(seen[key] == len(body) > 0, "incomplete SPO answer")
            cases.append(dict(rows=len(body)//8, sha256=sha256(body).hexdigest(),
                              predicted=plan(groups[key])))
            if boundaries:
                cases[-1]["boundary"] = edges[key]
            if certificates:
                cases[-1]["certificate"] = replays(groups[key], eligible, selected[key])
        return answers, dict(triples=spo.count, files=files, pos_rows_sha256=identities.hexdigest(),
                             geometry=geometry, cases=cases)
