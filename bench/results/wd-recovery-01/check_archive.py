"""Optional aggregate replay from the custodian's sealed enlarged-budget archive."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import POLICIES, enlarged, load, require


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def bounded(file):
    require(file.is_file() and not file.is_symlink() and file.stat().st_size <= 131072, "invalid metadata")
    return file.read_bytes()


def authenticated(directory, pin):
    raw = bounded(directory / "INDEX")
    require(sha256(raw).hexdigest() == pin, "index")
    evidence = {}
    for line in raw.decode("ascii").splitlines():
        digest, name = line.split("  ")
        p = PurePosixPath(name)
        require(not p.is_absolute() and ".." not in p.parts and p.as_posix() == name
                and name not in evidence, "inventory")
        content = bounded(directory / p)
        require(sha256(content).hexdigest() == digest, "record")
        evidence[name] = json.loads(content)
    return evidence


def replay(directory, document):
    published = document["enlarged"]
    expected_counts = enlarged(published)
    data = authenticated(directory, published["archive_sha256"])
    plan = data["plan.json"]
    controls = plan["controls"]
    args = controls["args"]
    require(args["timeout"] == published["deadline_seconds"] and args["grace"] == 0 and
            args["max_rows"] == published["row_cap"] and args["max_bytes"] == published["byte_cap"]
            and controls["parser"]["scratch_bytes"] == published["merge_scratch_mib"] << 20, "limits")
    require(plan["primary_credit"] is False and len(plan["slots"]) == 8, "scope")
    require(data["opening.json"] == data["closing.json"] == plan["inputs"], "input change")
    observations, counts, joint = Counter(), Counter(), {}
    hashes = [sha256(b"wd-recovery-01/verified\x00") for _ in range(2)]
    units = set()
    for i, slot in enumerate(plan["slots"]):
        def get(name):
            return data[f"{i:02d}/" + name]
        require(i == slot["ordinal"] and slot == get("slot.json"), "slot")
        service, watch = get("service.json"), get("supervisor.json")
        require(watch["unit"] == service["unit"] and watch["unit"] not in units and
                service["slot"] == slot and watch["cleanup"] is True, "isolation")
        units.add(watch["unit"])
        require(service["driver"] == controls["driver"] and service["service"] == controls["service"],
                "memory controls")
        policy = slot["policy"]
        require(policy in POLICIES and slot["mode"] in ("http", "ids"), "policy")
        interface = "http" if slot["mode"] == "http" else "embedded"
        history = joint.setdefault(slot["case"], {}).setdefault(policy, {})
        require(interface not in history, "duplicate attempt")
        ready, answer = get("ready.json"), get("response.json")
        start, stop = ready["start_ns"], answer["stop_ns"]
        seen = watch["response_seen_ns"]
        require(watch["begin_ns"] <= start <= stop <= seen <= watch["end_ns"], "clock")
        result = answer["result"]
        status = result["status"]
        history[interface] = status
        observations[policy, interface, status] += 1
        counts[status] += 1
        counts["cleaned"] += 1
        counts["observed_cold"] += int(get("before.json")["observed_cold"])
        limit = args["timeout"] * 1_000_000_000
        if status == "deadline":
            require(stop - start > limit and watch["status"] == "deadline" and watch["rc"] != 0
                    and "typed" not in result, "uncertified deadline")
            counts["deadline_with_http_success_header"] += int(result.get("http_status") == 200)
            counts["deadline_without_final_worker_ledger"] += int(f"{i:02d}/cgroups.jsonl" not in data)
            continue
        require(status == "verified" and watch["status"] == "completed" and watch["rc"] == 0
                and seen - start <= limit, "ineligible response")
        group, final = get("cgroups.jsonl"), get("exit.json")
        require(final["status"] == "completed" and final["starts"] == 1 and final["leaf_removed"]
                and final["service_oom"] == final["driver_oom"] == 0 and
                group["controls"] == controls["worker"] and group["reason"] == "complete"
                and group["final"]["oom"] == group["final"]["oom_kill"] == 0, "termination")
        require(group["worker_exit"] == (-15 if interface == "http" else 0), "worker exit")
        typed = [*result["typed"], result["blank_nodes"]]
        require(encode(typed) == encode(slot["expected"]), "typed disagreement")
        require(document["coupled"]["row_cap"] < typed[0] <= args["max_rows"] and
                document["coupled"]["byte_cap"] < result["bytes"] <= args["max_bytes"], "response size")
        counts["rows_across_verified_responses"] += typed[0]
        counts["bytes_across_verified_responses"] += result["bytes"]
        counts["verified_with_one_blank"] += typed[2]
        hashes[0].update(encode(slot["expected"]))
        hashes[1].update(encode(typed))
    patterns = Counter(encode(outcomes) for outcomes in joint.values())
    require(patterns == Counter({encode(g["outcomes"]): g["cases"] for g in published["joint_histogram"]}),
            "pairing changed")
    require(dict(counts) == published["counts"] and observations == expected_counts, "totals changed")
    require(hashes[0].hexdigest() == hashes[1].hexdigest() == published["expected_group_sha256"],
            "aggregate commitment")


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2, "one private archive directory required")
        replay(Path(sys.argv[1]), load())
        print("Eight receipt outcomes and both aggregate commitments agree.")
    except (ValueError, KeyError, IndexError, OSError, TypeError, RecursionError):
        print("Private archive replay failed.", file=sys.stderr)
        sys.exit(1)
