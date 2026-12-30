"""Trusted digests and deterministic encoding of the aggregate-only release."""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
PINS = {
    "mini":"2d4ceb66b03826b8ef2bc23dde5953bf8416cdcdec238ea511dc04424892783c",
    "real":"71da3c0ab521da0d318665a8badd223bdf7320e14e1f691bb82e28565e414707",
}
REF = "e4ff3cd4a5830a6684f4e61906874a1d610bdcd4b172cfb34d2e6dc954aa3625"
KIT = "2a2fd989361eb16aa788f00e83010299694143e72c4fd4a6145932f6a954d4bb"
MODES = ("s", "o", "dual")
READERS = ("seg", "coarse")
STEP = 96 * 2**20
COLUMNS = ("keys","pairs","pages","dir_bytes","key_bytes","micro_bytes","payload_bits",
           "padding_bits","table_bytes","total_bytes")
ROLES = ("predicates","triples","keys","pairs","shared_triples","max_fanout")
VARIANTS = ("fixed","gap","adaptive","book","degree","locator","tile","drop8")
REJECTS = ("bad-axis","bad-extent","bad-footer","bad-frame")


def need(valid, reason):
    if not valid:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def packed(record):
    return (json.dumps(record,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")


def sha(value):
    return bool(re.fullmatch(r"[0-9a-f]{64}",value))


def match(raw, expected, name):
    need(digest(raw) == expected, "receipt mismatch "+name)
    return raw


def checked(path, expected):
    need(path.is_file() and not path.is_symlink() and path.stat().st_size <= 256*1024, path.name)
    return match(path.read_bytes(),expected,path.name)


def manifest(raw,stage):
    inventory = {}
    for line in match(raw,PINS[stage],stage).decode("ascii").splitlines():
        expected, name = line.split("  ")
        need(sha(expected) and re.fullmatch(r"[A-Za-z0-9_.-]+",name)
             and name not in inventory, "manifest format")
        inventory[name] = expected
    return inventory


def roles(mode):
    return ("s","o") if mode == "dual" else (mode,)


def labels(mode):
    return 24 if mode == "dual" else 16


def line(*items):
    return "\t".join(map(str,items))+"\n"


def marginal(summary, mode):
    text = ""
    for role in roles(mode):
        profile = summary["roles"][role]
        text += line("role",role,*(profile[k] for k in ROLES))
    pairs = summary["union"] if mode=="dual" else summary["roles"][mode]["pairs"]
    return text + line("wire", mode, pairs, pairs*labels(mode))


def original_summary(public, full_profiles):
    roles_data = public["roles"]
    s, o = roles_data["s"], roles_data["o"]
    equal = full_profiles["joint"]["cross"]["both_pairs"]
    return dict(
        stage=public["registration"]["stage"], binaries=public["registration"]["binaries"],
        profiles=full_profiles, roles=roles_data,
        facts=dict(predicates=s["predicates"], triples=s["triples"], s=s["pairs"], o=o["pairs"]),
        union=s["pairs"]+o["pairs"]-equal, intersection=equal,
        s_only=s["pairs"]-equal, o_only=o["pairs"]-equal, verified=6,
        rejected=len(public["workers"])-6, worker_transactions=public["workers"],
        verified_sha256={k:v["sha256"] for k,v in public["streams"].items()},
    )
