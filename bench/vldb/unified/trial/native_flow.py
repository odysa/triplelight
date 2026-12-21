"""Run immutable, bounded, full-relation migration and independent ordered probes."""

from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path
import resource
import shutil
import sys
import time

import field
import flow_checks as check
import flow_meter
from matrix import save
from resources import cache, identity, run
from scale_feed import STORE, store_info
import scale_policy as p
from scale_policy import read, require

TOOLS = ("production-feed", "native-probes", "tile", "grammar")
RESERVE = 4 << 30
SWEEP = 6 << 30
PROBE_LIMIT = 600
STREAM_LIMIT = 2700
SOURCES = (
    "native_flow.py",
    "flow_checks.py",
    "flow_meter.py",
    "flow_replay.py",
    "field.py",
    "resources.py",
    "matrix.py",
    "scale_feed.py",
    "scale_policy.py",
    "questions.py",
)


@dataclass(frozen=True)
class Stage:
    name: str
    arm: str
    action: str
    orders: tuple[str, ...] = ()
    state: str = "cold"

    def files(self):
        if self.action == "probe":
            return list(STORE) if self.arm == "A" else ["image"]
        return [*self.orders] + (["image"] if self.action in ("spo", "pos") else [])

    def spec(self):
        return dict(
            name=self.name,
            arm=self.arm,
            action=self.action,
            orders=list(self.orders),
            state=self.state,
            cache_files=self.files(),
            deadline=STREAM_LIMIT if self.orders else PROBE_LIMIT,
        )


def schedule():
    yield Stage("truth", "reference", "truth", ("spo",))
    yield Stage("E-build", "E", "build", ("spo",))
    yield Stage("E-spo", "E", "spo", ("spo",))
    for i, state in enumerate(("cold", "warm", "warm", "cold")):
        for arm in "AE" if i % 2 == 0 else "EA":
            yield Stage(f"{i}-{arm}-{state}", arm, "probe", state=state)
    yield Stage("F-build", "F", "build", ("spo", "pos"))
    yield Stage("F-spo", "F", "spo", ("spo",))
    yield Stage("E-pos", "E", "pos", ("pos",))


def design():
    return dict(
        schema="native-migration-v1",
        rows=p.SOURCE_ROWS,
        store=STORE,
        tools=list(TOOLS),
        sample=p.SAMPLE,
        seed=p.SEED,
        anchors=4,
        launches=[s.spec() for s in schedule()],
        address=p.ADDRESS_BYTES,
        sampled_rss=p.ADDRESS_BYTES,
        reserve=RESERVE,
        sweep=SWEEP,
        driver={k: identity(Path(__file__).with_name(k)) for k in SOURCES},
    )


def consistency(s, folder, rows, sizes, feeds, gold, images, sig=None):
    """This path is also used offline, with image digests from the archive."""
    check.cache_start(read(folder / "cache.json"), s.files(), s.state, sizes, 4096)
    seen = check.completed(folder, s.orders, rows, feeds)
    if s.action == "truth":
        gold = check.answers(folder / "stdout", "truth")
    elif s.action == "probe":
        require(gold is not None, "missing reference")
        if s.arm == "A":
            require(check.integer(read(folder / "stderr")["open_ns"]), "disk open time")
        require(check.answers(folder / "stdout", s.arm) == gold, "wrong probe answer")
    elif s.action == "build":
        require(sig and sig == read(folder / "image.json"), "wrong image")
        check.build(folder, s.arm, rows, sig)
        images[s.arm] = sig
    else:
        check.reconstruction(folder, s.arm, s.action, rows, images[s.arm])
    feeds.update(seen)
    return gold


def tool_info(root):
    return {k: identity(root / k) for k in TOOLS}


def inventory(store):
    require({f.name for f in store.iterdir()} == set(STORE), "wrong store inventory")
    return store_info({k: identity(store / k) for k in STORE})


def prerequisites(stage, images, trace, gold):
    if stage.action not in ("build", "truth") and stage.arm != "A":
        require(stage.arm in images, "no usable image")
    if stage.action == "truth":
        require(trace is not None, "no registered projection")
    if stage.action == "probe":
        require(gold is not None, "no successful oracle")


@dataclass
class Trial:
    suite: Path
    store: Path
    output: Path
    rows: int
    machine: str

    def cmd(self, s, image):
        trace = self.output / "trace"
        probes = self.suite / "native-probes"
        if s.action == "truth":
            return [probes, "truth", trace, str(self.rows)]
        if s.arm == "A":
            return [probes, "disk", trace, self.store]
        if s.arm == "E":
            if s.action == "probe":
                return [self.suite / "tile", image, "peek", "256", trace]
            return [self.suite / "tile", image, "native", s.action, str(self.rows)]
        grammar = self.suite / "grammar"
        if s.action == "build":
            return [grammar, "native", "file", "-", "65536", "@second", image]
        return [grammar, "walk-smaller-spo", "-", image, str(SWEEP)]

    def stage(self, s, folder, image):
        paths = [image if name == "image" else self.store / name for name in s.files()]
        sizes = {f.name: f.stat().st_size for f in paths}
        begin = time.perf_counter_ns()
        state = cache(paths, s.state)
        state["preparation_ns"] = time.perf_counter_ns() - begin
        save(folder / "cache.json", state)
        check.cache_start(state, s.files(), s.state, sizes, 4096)
        cmd = self.cmd(s, image)
        if s.orders:
            prods = {
                k: [self.suite / "production-feed", k, self.store] for k in s.orders
            }
            data = flow_meter.run(
                folder,
                prods,
                cmd,
                STREAM_LIMIT,
                reserve=RESERVE,
                rss_limit=p.ADDRESS_BYTES,
            )
        else:
            data = run(folder, cmd, {}, PROBE_LIMIT, sample=True)
        save(folder / "resources.json", data)
        sig = None
        if s.action == "build" and data["status"] == "ok":
            sig = identity(image)
            save(folder / "image.json", sig)
        return sizes, sig

    def execute(self, trace, feeds):
        images = {}
        statuses = {}
        gold = None
        for s in schedule():
            require(p.boot() == self.machine, "restarted")
            folder = self.output / s.name
            folder.mkdir()
            image = self.output / s.arm / "image"
            print("starting", s.name, flush=True)
            try:
                prerequisites(s, images, trace, gold)
                if s.action == "build":
                    image.parent.mkdir()
                require(shutil.disk_usage(folder).free >= RESERVE, "disk reservation")
                sizes, sig = self.stage(s, folder, image)
                gold = consistency(
                    s, folder, self.rows, sizes, feeds, gold, images, sig
                )
                statuses[s.name] = "ok"
            except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                statuses[s.name] = f"failed {type(exc).__name__} {exc}"
            save(folder / "verdict.json", dict(status=statuses[s.name]))
            print(s.name, statuses[s.name], flush=True)
        save(self.output / "status.json", statuses)
        save(self.output / "digests.json", feeds)
        require(
            all(identity(self.output / k / "image") == v for k, v in images.items()),
            "image changed",
        )
        if trace:
            require(identity(self.output / "trace") == trace, "trace changed")
        return int(any(v != "ok" for v in statuses.values()))


def source_binding(primary, output):
    """Bind completed census streams even when later projection phases failed."""
    digests = {}
    for k in ("spo", "pos"):
        receipt = primary / "feed" / k / "stderr"
        if not receipt.is_file():
            continue
        try:
            data = read(receipt)
            if k == "spo":
                require(data["sample"] == p.SAMPLE, "wrong projection size")
                data = dict(data, sample=0, sample_sha256=None)
            digests[k] = check.reader(data, k, p.SOURCE_ROWS)
        except (ValueError, TypeError, KeyError) as exc:
            save(output / (k + "-unavailable.json"), dict(reason=str(exc)))
    trace = None
    if "spo" in digests:
        projection = primary / "source" / "rows.bin"
        receipt = read(primary / "feed/spo/stderr")
        sig = dict(sha256=receipt["sample_sha256"], bytes=p.SAMPLE * 24)
        require(identity(projection) == sig, "wrong projection digest")
        anchors = list(field.sample(projection, p.SAMPLE))
        path = output / "trace"
        with path.open("xb") as stream:
            stream.write(b"".join(field.PROBE.pack(*row) for row in anchors))
        trace = identity(path)
        save(output / "projection.json", dict(source=sig, anchors=anchors, trace=trace))
    return digests, trace


def main():
    args = ArgumentParser(description=__doc__)
    for name in ("protocol", "tools", "store", "primary", "output"):
        args.add_argument(name, type=Path)
    opts = args.parse_args()
    protocol = read(opts.protocol)
    require(
        sys.platform == "linux" and resource.getpagesize() == 4096, "measurement host"
    )
    require(resource.getrlimit(resource.RLIMIT_AS)[0] == p.ADDRESS_BYTES, "address cap")
    beginning = p.boot()
    require(
        beginning == protocol["boot"] and protocol["design"] == design(), "registration"
    )
    trial = Trial(
        opts.tools.resolve(),
        opts.store.resolve(),
        opts.output.resolve(),
        p.SOURCE_ROWS,
        beginning,
    )
    trial.output.mkdir()
    source = inventory(trial.store)
    require(tool_info(trial.suite) == protocol["tools"], "wrong executable")
    digests, trace = source_binding(opts.primary, trial.output)
    save(
        trial.output / "binding.json",
        dict(
            boot=beginning,
            store=source,
            trace=trace,
            initial=digests,
            tools=protocol["tools"],
            protocol=identity(opts.protocol),
        ),
    )
    status = trial.execute(trace, digests)
    require(inventory(trial.store) == source, "snapshot drift")
    require(tool_info(trial.suite) == protocol["tools"], "executable drift")
    require(p.boot() == beginning, "changed boot")
    save(trial.output / "finished.json", dict(boot=beginning, status=status))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
