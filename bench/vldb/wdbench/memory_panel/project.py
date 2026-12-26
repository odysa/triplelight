"""One-way projection of the retained private campaign into a path-free public record."""
from audit_pack import LIMITS, STORE, parse, require, same
from paired_runs import load
from prepare import digest
import run
from .. import gap_cache
from . import protocol as spec


def slot_data(directory, position, plan, roster, sizes, panels):
    cfg = parse((directory / "subset/receipt.json").read_bytes())
    stream, = load(directory / "subset")
    arm = position["arm"]
    require(stream.mode == "ids" and stream.inputs["strategy"] == roster["requested"][arm]
            and cfg["binaries"] == {"ids": plan["binaries"][arm]}
            and cfg["manifest_sha256"] == STORE and cfg["reference_sha256"] == spec.REFERENCE
            and not cfg["cross_variant"] and cfg["blank_node_check"] == run.ISOLATED_BNODES
            and cfg["query_sha256"] == panels[position["panel"]] and cfg["boot"] == plan["boot"]
            and cfg["kernel"] == plan["kernel"] and cfg["cache_mib"] == position["cache_mib"]
            and cfg["memory_mib"] == 1024 and cfg["rayon_num_threads"] == "4"
            and all(cfg[k] == v for k, v in LIMITS.items())
            and same(cfg["cgroup_v2"], spec.controls(position)), "wrong captured controls")
    before, after, service = [parse((directory / (k + ".json")).read_bytes()) for k in ("before", "after", "exit")]
    for observation, cold in ((before, True), (after, False)):
        measured, _, _ = gap_cache.inventory(observation, STORE)
        require(measured == sizes and observation["advise_requested"] is cold
                and observation["boot"] == digest((plan["boot"] + "\n").encode()), "different residency binding")
    require(before["page_size"] == after["page_size"], "page size changed")
    offsets = [o[k] - plan["start_ns"] for o in (before, service, after) for k in ("start_ns", "end_ns")]
    counts = {k: {name: f["resident"] for name, f in obs["files"].items()}
              for k, obs in (("before", before), ("after", after))}
    # The original order of fields is significant for W2's compact stream commitments.
    samples = [{k: v for k, v in row.items() if k not in ("mode", "reference")} for row in stream.samples.values()]
    workers = [{k: v for k, v in leaf.items() if k != "mode"} for leaf in stream.segments]
    return before["page_size"], dict(position, windows_ns=offsets, exit_code=service["rc"],
                                    bytes_after_advice=before["bytes_after_advice"], resident_pages=counts,
                                    samples=samples, workers=workers)


def project(root):
    roster, sizes, panels = spec.inputs()
    registration = spec.registration(roster)
    index = (root / "SHA256SUMS").read_bytes()
    require(digest(index) == spec.INVENTORY, "different private campaign")
    hashes = {}
    for line in index.decode().splitlines():
        expected, name = line.split(" ", 1)
        path = root / name
        require(path.resolve().is_relative_to(root.resolve()) and digest(path.read_bytes()) == expected,
                "source checksum mismatch")
        hashes[name] = expected
    plan = parse((root / "plan.json").read_bytes())
    final = parse((root / "summary.json").read_bytes())
    require(plan["revision"] == spec.COLLECTOR and plan["script_sha256"] == spec.DRIVER
            and plan["binaries"] == registration["binaries"] and plan["manifest"] == STORE
            and plan["panels"] == registration["panel_sha256"] and plan["selected"] == panels
            and plan["reference"] == spec.REFERENCE and final["boot"] == plan["boot"]
            and digest(plan["boot"].encode()) == roster["boot_sha256"] and not final["partial"]
            and plan["startup_s"] == 300 and plan["admission_s"] == spec.CUTOFF, "wrong private plan")
    slots, page_sizes = [], set()
    for index, (slot, private, result) in enumerate(zip(spec.positions(), plan["slots"], final["slots"], strict=True), 1):
        tag = spec.label(index, slot)
        require(private == dict(label=tag, phase=slot["phase"], panel=slot["panel"], arm=slot["arm"],
                                cap=slot["cap_mib"], cache=slot["cache_mib"], assigned=len(panels[slot["panel"]])),
                "unexpected schedule")
        if "skipped" in result:
            require(result == dict(private, skipped=spec.SKIP), "unexpected skip")
            slots.append(dict(slot, skipped=spec.SKIP))
        else:
            require(same(result, parse((root / tag / "audit.json").read_bytes())), "inconsistent slot summary")
            size, item = slot_data(root / tag, slot, plan, roster, sizes, panels)
            slots.append(item)
            page_sizes.add(size)
    require(len(page_sizes) == 1 and list(hashes) == spec.source_names(slots), "inventory order or page size")
    return dict(registration=registration, elapsed_ns=final["end_ns"] - plan["start_ns"],
                page_size=page_sizes.pop(), source_hashes=list(hashes.values()), slots=slots)
