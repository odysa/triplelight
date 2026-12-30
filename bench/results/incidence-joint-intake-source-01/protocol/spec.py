"""Public commitments and one two-program pipe per assignment."""
import identity as i
from strict import GiB, MiB, check, pin

VERSION = "coarse-joint-pipe-01"
GUARD = "51c86d0f1809128b11daa2221fe1b3d113c16e17b3a569a03b3695de84c4a99f"
BIN = "5c10a3d9a930e660c65bd00deac1ba30a0a1bdfc14e12d196e6ca2d720a1b5fa"
DRIVER = "d0c1591d2080e7a1b15167e04b359ea1341447e8119646d20d680936395c2a6c"
JOINT = "33fb5829cad14774e8cefd8d1914bda4343c57bf60820efd55902b74a7efc9b3"
JOINT_B = 52_559_916
STAT_B = MiB
STATS = "image.coarse.stats"
CELLS = "image.coarse.joint"
ORDER = ("0-A", "1-B", "2-B", "3-A")
DEADLINE = 21600 * 10**9
MAX_GAP = 6 * 10**9
FLOOR = 512 * MiB
OUTER = GiB
MINIMUM = 12 * GiB
MEMORY = 17 * GiB
LIMITS = dict(file=i.BYTES, memory=MEMORY, deadline_ns=DEADLINE, max_gap_ns=MAX_GAP,
              free=MINIMUM, floor=FLOOR, supervisor_floor=OUTER, stats=STAT_B,
              slack=12*MiB, outer_deadline_ns=DEADLINE+60*10**9)
AUTH = dict(verified=i.VERIFIED, archive=i.IMAGE, ledger=i.LEDGER, orders=i.ORDERS, streams=i.STREAMS)
KNOWN = dict(encoded=i.ENCODING, ledger=i.LEDGER, archive=i.IMAGE, layout=i.PLAN)


def capacity(arm):
    check(arm in ("A", "B"), "arm")
    return i.DICT_B+i.BYTES+692+(JOINT_B+STAT_B if arm == "B" else 0)+LIMITS["slack"]


def expected(arm):
    check(arm in ("A", "B"), "arm")
    items = {"map/dictionary.unified": [i.DICT_B, i.DICT],
             "map/stream.json": [692, i.RECEIPT], "image.coarse": [i.BYTES, i.IMAGE]}
    if arm == "B":
        items[CELLS] = [JOINT_B, JOINT]
    return items


def protocol(tools, fused):
    check(tools == i.FEED | {"coarse": pin(tools["coarse"])} and pin(fused) not in tools.values(),
          "independent writer")
    return dict(version=VERSION, control_kit=GUARD, binary_manifest=BIN, driver=DRIVER,
                order=list(ORDER), inputs=dict(hdt=i.HDT, source_B=i.HDT_B,
                layout=i.PLAN, pso=i.PSO, dictionary=i.DICT, map=i.CODES),
                trusted=KNOWN, prior=AUTH, limits=LIMITS,
                arms={arm: dict(transport="pipe", writer=tools["coarse"] if arm=="A" else fused,
                                payload=expected(arm), cap=capacity(arm)) for arm in ("A", "B")})
