"""Replay checked POS ranks separately from compressed reads and clipped endpoints."""
import re

from check_comparison import require

POOL = re.compile(r"packed_certificate_pool bytes=(\d+) ranks=(\d+)")
RANK = re.compile(r"packed_certificate published=(\d+) reused=(\d+)")
PATCH_POOL = re.compile(r"packed_patch_pool bytes=(\d+)")
PATCH = re.compile(r"packed_patches published=(\d+) reused=(\d+)")


def parse(line, stats, enabled):
    require(enabled, "unexpected rank activity")
    pool = POOL.fullmatch(line)
    if pool:
        charge, ranks = map(int, pool.groups())
        require(ranks > 0 and charge == 112 + 8*((ranks+63)//64) and charge <= (1 << 20),
                "wrong 64-bit rank bitmap budget")
        stats["certificate.allocations"] += 1
        stats["certificate.bytes"] += charge
        stats["certificate.ranks"] += ranks
        return
    event = RANK.fullmatch(line)
    require(event, "invalid rank event")
    published, reused = map(int, event.groups())
    require(published or reused, "empty rank event")
    stats["certificate.published"] += published
    stats["certificate.reused"] += reused


def parse_patch(line, stats, enabled):
    require(enabled, "unexpected patch activity")
    if pool := PATCH_POOL.fullmatch(line):
        charge = int(pool[1])
        # Darwin OnceLock<Patch> has a 12-byte state and alignment cost.
        # Other 64-bit targets can use a four-byte state.
        require(charge in (88+256*32, 88+256*40), "wrong patch budget")
        stats["patch.allocations"] += 1
        stats["patch.bytes"] += charge
        return
    event = PATCH.fullmatch(line)
    require(event, "invalid patch event")
    published, reused = map(int, event.groups())
    require(published or reused, "empty patch event")
    stats["patch.published"] += published
    stats["patch.reused"] += reused


def compare(before, after):
    """Rebuild the work of an otherwise identical execution without rank replay.

    This experiment has only 22-byte two-donor references, both donors
    full. A complete borrowed rank either projects directly or retries
    with the normal decoder. Restoring those ranks also restores all POS
    payload and OSP row charges, but the surviving coalescing plan can
    change. Reconcile its measured deltas instead of assuming a saving.
    """
    def difference(k):
        return before[k] - after[k]

    hits = -difference("certificate.reused") - difference("patch.reused")
    decoded = difference("access.donor_retries")
    donor = difference("access.donor_bytes")
    calls = hits + decoded - difference("run.calls")
    exempt = ("certificate.", "patch.", "run.", "reuse.", "osp.", "read.", "materialized.", "access.")
    changed = sorted(k for k in before.keys() | after.keys()
                     if not k.startswith(exempt) and difference(k))
    restored = dict(frames=hits, references=hits, payload_bytes=22*hits, frame_rows=256*hits,
                    matched_rows=256*hits, lane_rows=256*(hits-decoded), mask_rows=0,
                    decoded_rows=256*decoded, shared_frames=hits-decoded, gap_frames=0,
                    donor_decoded_rows=512*decoded, donor_rows=512*(hits+decoded)-difference("reuse.rows"))
    changed.extend("access."+k for k, expected in restored.items()
                   if difference("access."+k) != expected)
    if not changed:
        require(0 <= decoded <= hits and donor == difference("osp.bytes")
                and calls == difference("osp.calls"), "wrong certified donor cost")
        require(difference("read.requested_bytes") == donor + 22*hits
                and difference("materialized.triple_bytes") == 24*768*decoded
                and difference("materialized.lane_bytes") == 8*256*(hits-decoded),
                "wrong certified materialization cost")
        ungrouped = donor + difference("reuse.bytes") + difference("run.extra_bytes")
        require(54*(hits+decoded) <= ungrouped <= 12342*(hits+decoded),
                "unaccounted raw donor cost")
    return dict(changed=changed, hits=hits, decoded=decoded, donor_delta=donor,
                osp_call_delta=difference("osp.calls"), avoided_bytes=donor + 22*hits)


def budget(stats, triples):
    require(stats["certificate.allocations"] == 1 and
            stats["certificate.ranks"] == (triples+255)//256, "missing or repeated bitmap")
