"""Fixed 2 × 2 intake protocol. No local paths or graph data."""
import hashlib
import json
from pathlib import Path
import re
import stat

HOME = Path(__file__).resolve().parent
N = 1_253_567_798
P = 8_604
DICT = 3_086_177_252
CODES = 2_918_431_112
IMAGE = {"seg": 8_004_449_712, "held": 5_710_156_120}
ORDER = (("seg", "file"), ("held", "pipe"), ("seg", "pipe"), ("held", "file"))
SCHEDULE = ORDER + ORDER[::-1]
PLAN = "47563ba280156ba850a4f25ea75f2abe97f3cbb205799365717f6bcdb9b1606f"
SEEN = {
    0:"d4e20dcf54d0b547cf5fad9c82ad3c54426a3c1de0ce61415fefb254b75adaf4",
    1:"d98b11fdea8992410ead74a677bdc71d34f39ae5092187747c1e664269022b07",
}
PROGRAMS = {
    "seg":"5f70ab1dfa022aa0ef521ba62b643fc1a73d716a01d7b5b562974be99ddcd89b",
    "held":"e95d78ad5297deeb3b3c73440550998f3187fe0fe96c589f19eeb75582ab1dc3",
}
KIT = {
    "seg":"880bcac88b7066cd579b5d3bf518e1197293dba2e73f72913fc931b685f551eb",
    "held":"094a2f6783e97b58de27663e451b717d671f37e499905b8a0146c4e282296e01",
}
VERSION = {"seg":"handoff-953-1", "held":"held-direct-1005-1"}
HDT = "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f"
MAP = "70f030befe24c035fb6484da4aae32021577a38595cb0b0eac2c35e510cfb180"
MAP_LOG = "df004d65a314d4ac61fbabc45f8b60cfbe3c957a2fa4970155fd98cd627f0c07"
SHAS = {
    "dictionary.unified":"6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b",
    "codes.u64le":"1ab438b4dad0f5e61374244d0406600e02cf546354e4002412197c66afdd5c04",
    "image.seg":"4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8",
    "image.held":"0f14be5e3e7e94631001e8e9541b30a5f78f50f0ad4ca1bac47c50e98ecc3d0e",
}
ORDERS = {
    "PSO":"fec93e51161b4925197b1fc9fb0fdc962d551c2173d9a5f443f31b0303f6d74c",
    "POS":"53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e",
}
REFERENCE = "ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b"
HISTORY = "92eb640e2e514de2a068396d1aced2ceba08b0470e14d130b0f5d5a2c291e8be"
FORECAST = "22ad9818393dc33cfceab7799062a3320cba5943b608f78b090ff5f856be4076"
LEDGER = "445e33240d23380e5c03268d89a8be338dedb1476fd990995031c70ae0c0866e"
STREAMS = "bfc41992b575ef401823a4e7c6b7734659752faa58f2cdf8f84a3cce1a121405"
READBACK = "865ded2d754ade298c1beb7d65c695840d81ec819aee77230f3490dae06cc3c9"
ORDER_RECEIPT = "185a915a4728143a355f4b7b4b4a2e791fb67dfe3e4c3b26c74b7a1d229ba6df"
ROLES = ("dictionary", "producer", "writer", "importer")
KINDS = ("dictionary", "codes", "staged", "image", "metadata", "other")
UNITS = ("logical_B", "allocated_B")
SAMPLE = ["elapsed_ns", "rss_sum_B", *UNITS, "free_B"] + [r+"_rss_B" for r in ROLES] + [
    k+"_"+unit for k in KINDS for unit in UNITS]
FEED_CLOCKS = ("hdt_check_ns", "codes_ns", "census_ns", "scatter_ns", "sort_ns", "emit_ns")
DRIVERS = ("build", "audit12", "audit14", "readback")
RECORD = "native/record/"
KNOWN = {"before.txt", "ATTEMPT", "duplicates.json"}
KNOWN.update(d+"."+ext for d in DRIVERS for ext in ("log", "err", "rc"))
KNOWN.update(RECORD+s for s in (
    "SEAL programs.txt codes.json plan.json construction.json build.json build.tsv "
    "map.json map.tsv dictionary.stdout dictionary.stderr producer.stderr writer.stdout "
    "writer.stderr summary.json failure.json prior-seal").split())
KNOWN.update("check/"+s for s in "emit.err emit.json input.json orders.json streams.tsv verified.json".split())
HEX = re.compile("[0-9a-f]{64}")


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, separators=(",", ":"), allow_nan=False, sort_keys=True)+"\n").encode("ascii")


def parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs), "duplicate JSON field")
        return obj
    obj = json.loads(raw, object_pairs_hook=unique)
    encode(obj)
    return obj


def same(actual, expected, why):
    need(encode(actual) == encode(expected), why)


def nat(v, positive=False):
    need(type(v) is int and int(positive) <= v < 2**64, "unsigned integer")
    return v


def manifest(data):
    entries = {}
    lines = data.decode("ascii").splitlines(keepends=True)
    for line in lines:
        hit = re.fullmatch(r"([0-9a-f]{64})  ([-a-zA-Z0-9_./]+)\n", line)
        need(hit, "manifest grammar")
        mark, name = hit.groups()
        need(not set(name.split("/")) & {"", ".", ".."} and name not in entries, "manifest member")
        entries[name] = mark
    return entries


def small(path, cap=2 << 20):
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "metadata size or type")
    data = path.read_bytes()
    end = path.lstat()
    need((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns) ==
         (end.st_dev, end.st_ino, len(data), end.st_mtime_ns, end.st_ctime_ns), "unstable input")
    return data


def sibling(root, pin):
    raw = small(root/"SHA256SUMS")
    need(sha(raw) == pin, "sibling seal")
    files = manifest(raw)

    def checked(name):
        data = small(root/name)
        need(sha(data) == files[name], "sibling file")
        return data

    protocol = checked("protocol/PLAN")
    need(sha(protocol) == PLAN, "registration")
    for key, value in manifest(protocol).items():
        need(sha(checked("protocol/"+key)) == value, "protocol member")
    rows = "".join(f"{i} {w} {t}\n" for i, (w, t) in enumerate(SCHEDULE)).encode()
    need(rows == checked("protocol/schedule.txt"), "schedule")
    for writer, mark in PROGRAMS.items():
        need(sha(checked("manifests/"+writer+".txt")) == mark, "program inventory")
    need(sha(checked("seg/SHA256SUMS")) == KIT["seg"], "SEG driver")
    need(sha(checked("held/driver/SHA256SUMS")) == KIT["held"], "HELD driver")
    identity = parse(checked("manifests/identity.json"))
    keys = dict(binary_manifest=PROGRAMS, drivers=KIT, orders=ORDERS, plan=PLAN, rows=N,
                bytes_per_order=N*24, schedule=SCHEDULE, variant="derived-55-v1")
    for name, value in keys.items():
        same(identity[name], value, "sibling identity")
    for w, size in IMAGE.items():
        same(identity[w], dict(bytes=size, sha256=SHAS["image."+w]), "sibling image")
    for k, name, size in (("codes", "codes.u64le", CODES), ("dictionary", "dictionary.unified", DICT)):
        same(identity[k], dict(bytes=size, sha256=SHAS[name]), "sibling map")
    need(identity["hdt"]["sha256"] == HDT and identity["readback"]["streams.tsv"] == STREAMS
         and identity["readback"]["orders.json"] == ORDER_RECEIPT, "sibling readback")
