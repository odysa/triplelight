"""Authenticate without extracting the archive or trusting its path names."""

import io
import json
import tarfile
from hashlib import sha256

PINS = {
    "flow.tgz": "320ce4073675e40828193d4c5d6a65a52164758035b95d28ec5d647e9bd5e36a",
    "flow.inventory": "62c66ce096d827d52479f83ca72167408151e1d758a943ac1f28d3275d0688b7",
    "protocol.json": "b1d49f9e734cc5edf35bdc6d87ec2c41ff05415b5f9f2b9ab1b1818a993764a3",
    "report.json": "cb14f147880fcd7e4c1c4d824733549420598419e7f2e93f74f0d2c018a4e935",
}


def require(condition, what):
    if not condition:
        raise ValueError(what)


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "repeated key")
    return result


def invalid(number):
    raise ValueError(number)


def data(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def digest(body):
    return {"bytes": len(body), "sha256": sha256(body).hexdigest()}


def authenticated(folder):
    files = {}
    for name, pin in PINS.items():
        body = (folder / name).read_bytes()
        require(digest(body)["sha256"] == pin, name)
        files[name] = body
    return files


def unpack(files):
    inventory = data(files["flow.inventory"])
    expected = {k for k, item in inventory.items() if item["included"]}
    omitted = set(inventory) - expected
    require(omitted == {"result/E/image", "result/F/image"}, "image scope")
    rows = {}
    with tarfile.open(fileobj=io.BytesIO(files["flow.tgz"]), mode="r:gz") as arc:
        for member in arc:
            name = member.name
            require(member.isfile() and name not in rows, "duplicate or non-file")
            if name == "flow.inventory":
                require(
                    arc.extractfile(member).read() == files[name], "internal inventory"
                )
                rows[name] = files[name]
                continue
            require(name in expected, "unlisted " + name)
            body = arc.extractfile(member).read()
            require(inventory[name] == {**digest(body), "included": True}, name)
            rows[name] = body
    require(set(rows) == expected | {"flow.inventory"}, "incomplete package")
    require(rows["protocol.json"] == files["protocol.json"], "external protocol")
    return rows


def validate(files, raw):
    protocol = data(files["protocol.json"])
    plan = protocol["design"]
    binding = data(raw["result/binding.json"])
    report = data(files["report.json"])
    base = binding["store"]
    require(digest(files["protocol.json"]) == binding["protocol"], "protocol binding")
    require(protocol["tools"] == binding["tools"], "release")
    boot = raw["boot"].decode().strip()
    require(boot == protocol["boot"] == binding["boot"], "boot")
    finished = data(raw["result/finished.json"])
    require(
        finished == {"boot": boot, "status": 1} and raw["flow.status"].strip() == b"1",
        "end",
    )
    require(plan["rows"] == base["rows"], "cardinality")
    require(
        {k: v["sha256"] for k, v in base["files"].items()} == plan["store"], "store"
    )
    sizes = {k: v["bytes"] for k, v in base["files"].items()}
    require(sum(sizes.values()) == base["total"], "native total")
    require(
        sum(sizes[k] for k in ("spo", "pos", "pso", "osp")) == base["index"], "A index"
    )
    require(sizes["dictionary.unified"] == base["dictionary"], "dictionary")
    require(sizes["MANIFEST"] == base["metadata"], "manifest")
    require(report["source_bpt"] == base["total"] / base["rows"], "native accounting")
    require(
        report["feeds"] == binding["initial"] == data(raw["result/digests.json"]),
        "feeds",
    )
    inventory = data(files["flow.inventory"])
    for arm in "EF":
        sig = data(raw[f"result/{arm}-build/image.json"])
        require(report["images"][arm] == sig, "signature")
        require({**sig, "included": False} == inventory[f"result/{arm}/image"], "image")
    return protocol, report, base
