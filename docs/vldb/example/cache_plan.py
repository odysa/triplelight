"""Fix the complete owned-result cache comparison after the two CLI tests."""

from .cache_build import WORKER
from .integrated import HERE, POLICIES, REGISTRATION, SOURCE, as_json, checksum
from .threshold import CASES, PIN


PLAN = HERE / "cache-plan.json"
PRIMARY = "original-512"
FULL = POLICIES["packed"]
METHODS = POLICIES | {"floor32": CASES["floor32"],
                      "auto": FULL | {"TL_REPR_INTERSECT": "auto"}} | {
                          mode: FULL | {"TL_PACKED_TAIL": mode}
                          for mode in ("decoded", "stream", "reuse")}
SETTINGS = dict(RAYON_NUM_THREADS="1", TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TL_PACKED_TRACE="1")


def registration():
    return dict(engine=SOURCE, pins={p.name: checksum(p.read_bytes())
                                    for p in (REGISTRATION, PIN, WORKER)}, query="weighted",
                methods=METHODS, settings=SETTINGS, orders=4, layouts=["ordinary", "shared"],
                primary=PRIMARY, secondary="aliases-512", report_all_snapshots=24,
                passes=["fresh-snapshot", "same-query-repeat"], fresh_process_per_method=True,
                outcomes=["typed-count", "intersection-route", "CRJ events", "application index reads",
                          "application dictionary reads", "peak query reservations", "packed tail reuse"],
                blocks_mib=32, query_mib=128, spills=False, timeout_s=60,
                comparison="Within input only. Minimize four-order image, first and repeat index "
                           "read bytes. Report reservation peaks and dictionary separately.",
                timing=False)


if __name__ == "__main__":
    print(as_json(registration()))
