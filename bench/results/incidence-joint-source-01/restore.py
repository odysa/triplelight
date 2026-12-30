"""Exact program restoration from the inactive joint-degree source archive."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
MANIFEST = "SHA256SUMS"
FORWARD = "jointbuild1291"
REVERSE = "jointoracle1292"
WIRE = "jointwire1293/public"
DRIVER = "jointdriver1308/public"
PINS = {
    FORWARD: "dfa7e8395c4afb4f69218148f17a118833463b27dda6a48adb4e7cc8cfdc6270",
    REVERSE: "8242b2e9c9dbc21770623880365e3cf02f30788235780b466521250021ef04d4",
    WIRE: "083ac165cfa5132b46f01f318f9a5fbeb90c61242f49dceb1c5ddda6b1c69f82",
    DRIVER: "552214550140d2846a4e5f4a1bb33f28fddb3f38f54d913beb819da064baad3f",
}
TRIM = {FORWARD+"/build.sh", FORWARD+"/mini.py"}
OUTER = {"README.md", "restore.py", "verify.py", "exercise.py", "verify.sh", "SOURCE.sha256"}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(body):
    return sha256(body).hexdigest()


def valid_key(key):
    need(re.fullmatch(r"[A-Za-z0-9._/-]+", key) and
         all(p not in ("", ".", "..") for p in key.split("/")), "archive path")
    return key


def entries(body):
    found = {}
    for line in body.decode("ascii").splitlines(keepends=True):
        m = re.fullmatch(r"([0-9a-f]{64})  ([^\n]+)\n", line)
        need(m and m[2] not in found, "invalid or duplicate member")
        found[valid_key(m[2])] = m[1]
    need(found, "empty manifest")
    return found


def portable(body):
    body.decode("utf-8")
    need(body.endswith(b"\n") and not body.endswith(b"\n\n"), "blank end or missing LF")
    need(b"\0" not in body and b"\r" not in body, "non-text file")
    for line in body.split(b"\n"):
        need(line == line.rstrip(b" \t") and not re.match(rb"^[ \t]* \t", line), "whitespace")
        need(not re.match(rb"^(?:<{7}|={7}|>{7}|\|{7})(?: |$)", line), "conflict marker")


def stored(key):
    if key.endswith(".rs") or key in TRIM or (key.endswith("/"+MANIFEST) and
                                             key != DRIVER+"/"+MANIFEST):
        return key+".in"
    return key


def programs(contents):
    pins = entries(contents["SOURCE.sha256"])
    need(pins == {p+"/"+MANIFEST: h for p,h in PINS.items()}, "source identities")
    raw = {}
    for path, stamp in pins.items():
        root = path.rsplit("/", 1)[0]
        signed = contents[stored(path)]
        need(digest(signed) == stamp, "historical inventory")
        raw[path] = signed
        for item, expected in entries(signed).items():
            key = root+"/"+item
            need(key not in raw, "conflicting nested member")
            body = contents[stored(key)]
            if key in TRIM:
                body += b"\n"
            need(digest(body) == expected, "unrestored "+key)
            raw[key] = body
    for root in (FORWARD, WIRE):
        manifest = entries(raw[root+"/SOURCE.sha256"])
        actual = {k[len(root)+1:]:digest(v) for k,v in raw.items()
                  if k.startswith(root+"/") and k.endswith(".rs")}
        need(manifest == actual, "Rust module inventory")
    need(set(contents) == OUTER | {stored(k) for k in raw}, "unlisted program")
    return raw


def small(path):
    need(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 1024**2,
         "expected small regular file")
    return path.read_bytes()


def read(pin):
    seal = small(ROOT/MANIFEST)
    need(digest(seal) == pin, "outer manifest pin")
    portable(seal)
    members = entries(seal)
    contents = {}
    for p in ROOT.rglob("*"):
        key = valid_key(p.relative_to(ROOT).as_posix())
        need(not p.is_symlink(), "symlink")
        if p.is_dir():
            need(any(k.startswith(key+"/") for k in members), "unregistered directory")
        elif key != MANIFEST:
            body = small(p)
            need(digest(body) == members[key], "changed archive member "+key)
            portable(body)
            contents[key] = body
    need(contents.keys() == members.keys(), "missing member")
    return contents


def outside(value):
    dest = value.parent.resolve(strict=True)/valid_key(value.name)
    need(not dest.is_relative_to(ROOT), "use an external directory")
    return dest


def export(raw, dest):
    place = outside(dest)
    place.mkdir(mode=0o700)
    for name, body in raw.items():
        f = place/valid_key(name)
        f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with f.open("xb") as stream:
            stream.write(body)
        need(small(f) == body, "export drift")
    return place


def main():
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--pin", required=True)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    raw = programs(read(args.pin))
    if args.out is not None:
        export(raw, args.out)
    print(json.dumps(dict(members=len(raw), pins=PINS, exported=args.out is not None),
                     sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
