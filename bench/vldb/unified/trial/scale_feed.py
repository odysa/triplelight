"""Bind a systematic SPO sample and paired, streaming whole-store censuses."""

from argparse import ArgumentParser
import os
from pathlib import Path
import platform
import re
import resource
import shutil

from matrix import save
from resources import identity, run
import scale_policy as p
from scale_policy import read, require

STORE = {
    "dictionary.unified": "6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b",
    "MANIFEST": "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202",
    "spo": "1036247d079fa818b128cc45df0f753b096a3927790d35acd4428f385b41ffe1",
    "pos": "9273b825aad517ac5a0a81d9a6d2d7c41f305d1ec2f0d27ad802a14117fce476",
    "pso": "b6c0e858f4df29fcf4a2f0e84b11cc853936e1ad10a2f449a261de5fcbd4de95",
    "osp": "fce6e216f16ec708d72de68d4411ee4aef69851e62a4b54a51d245cd0a9fd721",
}
TOOLS = ("production-feed", "census", "reference-scans", "relation-trial")
FEED_LIMIT = 1800
BATCH = 65_536

# The native POS stream already has physical (P,O,S) columns. Only SPO can
# retain a systematic sample, and only its census accepts the star-size cap.
PIPE = """
set -euo pipefail
if [[ $1 == spo ]]; then
    "$2/production-feed" spo "$3" "$5" "$4" | "$2/census" spo - "$6"
else
    "$2/production-feed" pos "$3" | "$2/census" pos -
fi
"""


def store_info(files):
    require(
        {k: v["sha256"] for k, v in files.items()} == STORE,
        "not the frozen derived WDBench snapshot",
    )
    n = sum(v["bytes"] for v in files.values())
    return dict(
        files=files,
        rows=p.SOURCE_ROWS,
        total=n,
        index=sum(files[k]["bytes"] for k in ("spo", "pos", "pso", "osp")),
        dictionary=files["dictionary.unified"]["bytes"],
        metadata=files["MANIFEST"]["bytes"],
        bytes_per_triple=n / p.SOURCE_ROWS,
    )


def inspect(root):
    host = read(root / "host.json")
    require(
        store_info(host["store"]["files"]) == host["store"], "source accounting drift"
    )
    require(
        host["reference"] == host["tools"]["reference-scans"]
        and host["binary"] == host["tools"]["relation-trial"],
        "tools",
    )
    require(
        host["kernel"]
        and host["arch"] == "x86_64"
        and host["page"] == 4096
        and host["boot"],
        "platform",
    )
    summary = {}
    for order in ("spo", "pos"):
        loc = root / "feed" / order
        meta = read(loc / "resources.json")
        require(
            meta["status"] == "ok" and meta["exit_code"] == 0, "feed or census error"
        )
        receipt = read(loc / "stderr")
        require(
            receipt["schema"] == "native-feed-v1"
            and receipt["order"] == order
            and receipt["encoding"] == "u64le[3]"
            and receipt["rows"] == p.SOURCE_ROWS
            and re.fullmatch("[a-f0-9]{64}", receipt["sha256"]),
            "feed metadata",
        )
        sample = p.SAMPLE if order == "spo" else 0
        require(receipt["sample"] == sample, "wrong sample size")
        if sample:
            require(
                host["dump"]
                == dict(sha256=receipt["sample_sha256"], bytes=24 * p.SAMPLE)
                and re.fullmatch("[a-f0-9]{64}", host["dump"]["sha256"]),
                "sample digest",
            )
        else:
            require(receipt["sample_sha256"] is None, "unexpected POS sample")
        fields = (loc / "stdout").read_text().split()
        counts = {k: int(v) for k, v in (f.split("=") for f in fields)}
        require(
            len(counts) == len(fields)
            and counts["source"] == counts["rows"] == p.SOURCE_ROWS,
            "census count",
        )
        if sample:
            require(counts["cap"] == BATCH, "wrong block size")
        summary[order] = dict(census=counts, feed=receipt, process=meta)
    return summary


def capture(root, suite, store):
    require(p.design() == read(root / "design.json"), "unregistered feed")
    require(
        platform.system() == "Linux" and platform.machine() == "x86_64",
        "Linux x86_64 only",
    )
    require(shutil.disk_usage(root).free >= 16 << 30, "insufficient workspace")
    beginning = p.boot()
    source = root / "source"
    source.mkdir()
    require({f.name for f in store.iterdir()} == set(STORE), "wrong base inventory")
    files = {name: identity(store / name) for name in STORE}
    tools = {name: identity(suite / name) for name in TOOLS}
    save(
        root / "preflight.json",
        dict(store=store_info(files), tools=tools, boot=beginning),
    )
    rows = source / "rows.bin"
    for order in ("spo", "pos"):
        require(p.boot() == beginning, "host change")
        print("feed", order, flush=True)
        loc = root / "feed" / order
        command = [
            "/bin/bash",
            "-c",
            PIPE,
            "scale-feed",
            order,
            suite,
            store,
            rows,
            str(p.SAMPLE),
            str(BATCH),
        ]
        meta = run(loc, command, {}, FEED_LIMIT)
        save(loc / "resources.json", meta)
        require(meta["status"] == "ok", "source or census failed")
    host = dict(
        boot=beginning,
        tools=tools,
        binary=tools["relation-trial"],
        reference=tools["reference-scans"],
        store=store_info(files),
        dump=identity(rows),
        kernel=platform.release(),
        arch=platform.machine(),
        page=resource.getpagesize(),
        online_cpus=os.cpu_count(),
    )
    require(
        p.boot() == beginning
        and tools == {name: identity(suite / name) for name in TOOLS},
        "boot or tool drift",
    )
    save(root / "host.json", host)
    save(root / "feeds.json", inspect(root))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--suite", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--replay", action="store_true")
    opts = parser.parse_args()
    if opts.replay:
        require(inspect(opts.root) == read(opts.root / "feeds.json"), "changed census")
        require(
            read(opts.root / "binding.json")["dump"]
            == read(opts.root / "host.json")["dump"],
            "changed dump",
        )
        print(read(opts.root / "host.json")["store"]["bytes_per_triple"])
    else:
        require(opts.suite and opts.store, "supply the binary directory and store")
        capture(opts.root.resolve(), opts.suite.resolve(), opts.store.resolve())
