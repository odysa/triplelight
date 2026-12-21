"""Check bounded Rust forecasts against independent Python models and emitted file workers."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from check_output import RESULTS, original
from check_vector import Scatter
from dyadic_model import Aligned
from output_schedule import ENTRY, SLOTS, Trace, capacity
from output_trial import EXTENTS
from pool_bound import SCALE, dual
from pool_model import baseline, pooled
from pos_oracle import charge, greedy
from pos_stream import CONTROLS, WD_ROWS
from writer_replay import SCENARIOS, VECTORS, parse, run, synthetic

FOLDER = RESULTS / "vldb-pos-forecast-v1"
PHYSICAL = dict(zip(("inline", "unpriced", "light", "heavy"),
                    ("local-ordered", "ordered", "light-ordered", "heavy-ordered"), strict=True))


def independent(graph, journal):
    source = json.loads((journal / "receipt.json").read_bytes())
    frames = original(graph, source["snapshot"])[0]
    for name, (price, call) in {"inline": (0, 0), **SCENARIOS}.items():
        chosen = set() if name == "inline" else greedy(frames, price, call)
        trace = Trace(tuple(f.physical for f in frames),
                      tuple(ENTRY+(22 if i in chosen else f.local) for i, f in enumerate(frames)))
        accept = (not price or charge(frames, chosen, True, price, call)["score"]
                  < charge(frames, set(), True, price, call)["score"])
        before = trace.original()
        runs, k = min([(before, 0)] + [(trace.place(n, capacity(n), "deadline")[0], n) for n in SLOTS])
        scalar = baseline(trace, k or "off")
        yield name, trace, dict(accepted=int(accept), original=before, slots=k, runs=runs,
                                inserted=scalar["inserted"], moved=scalar["moved"])


class Forecast(unittest.TestCase):
    def check_bound(self, trace, cert):
        m = len(trace.sizes)
        self.assertEqual(cert["chains"], m-len(trace.edges()))
        self.assertEqual(cert["capacity"], cert["chains"] + len(trace.chunks(256 << 10)))
        p, unit = cert["price"], SCALE//cert["scale"]

        def value(price):
            x = [price*unit]*(m-1) + [0]
            return dual(trace, x)[0]

        self.assertEqual(cert["value"]*unit, value(p))
        self.assertLessEqual(value(max(0,p-1)), cert["value"]*unit)
        self.assertLessEqual(value(p+1), cert["value"]*unit)

    def test_standalone_from_all_six_journals(self):
        with TemporaryDirectory() as temp:
            exe = Path(temp)/"replay"
            src = Path(__file__).with_name("buffer_replay.rs")
            subprocess.run(["rustc", "--edition", "2024", "-O", "-D", "warnings",
                            src, "-o", exe], check=True)
            for graph in CONTROLS:
                journal = RESULTS / "vldb-pos-journal-v1" / graph
                observed = run(exe, journal)
                prior = json.loads((FOLDER / (graph+".json")).read_bytes())
                for k in ("input_bytes", "input_sha256", "raw", "rows", "graph", "verified_lines"):
                    self.assertEqual(observed[k], prior[k])
                self.assertEqual(observed["verified_lines"], 73)
            # This chain exceeds the envelope's explicit age limit.
            n = 20_000
            result = subprocess.run([exe, str(256*n), "--writers"],
                                    input=b"".join(synthetic(256*n, chains=1)),
                                    capture_output=True, check=True)
            bound = parse(result.stdout.decode("ascii"), 256*n)["inline"]["bound"]
            self.check_bound(Trace(tuple(range(n)), (512+ENTRY,)*n), bound)

    def test_all_prices_on_independent_geometry(self):
        for graph in CONTROLS:
            saved = json.loads((FOLDER / (graph+".json")).read_bytes())
            forecasts = parse(saved["raw"], saved["rows"])
            directory = RESULTS / "vldb-pos-journal-v1" / graph
            for name, trace, scalar in independent(graph, directory):
                row = forecasts[name]
                self.assertEqual(row["scalar"], scalar)
                self.check_bound(trace, row["bound"])
                pool, copies = pooled(trace)
                self.assertEqual(row["pool"], pool)
                self.assertEqual(row["gather"], {k: copies[k] for k in ("swaps", "stationary", "moved")})
                for mode in VECTORS:
                    writer = Aligned(mode) if mode in EXTENTS else Scatter(mode)
                    self.assertEqual(pooled(trace, store=writer)[0], pool)
                    self.assertEqual(row["vectors"][mode], dict(views=writer.segments,
                                     longest=writer.longest, batches=writer.requests))

    def test_every_physical_counter(self):
        check = RESULTS / "vldb-pos-dyadic-v1" / "certificate.json.gz"
        physical = json.loads(gzip.decompress(check.read_bytes()))["controls"]
        outputs = vetoes = 0
        for graph in CONTROLS:
            record = json.loads((FOLDER / (graph+".json")).read_bytes())
            forecast = parse(record["raw"], record["rows"])
            for name, label in PHYSICAL.items():
                key = graph + "/" + label
                result = forecast[name]
                auto, pool = result["scalar"], result["pool"]
                if not auto["accepted"]:
                    self.assertNotIn(key, physical)
                    vetoes += 8
                    continue
                for mode, observations in physical[key].items():
                    if mode == "auto":
                        writes, copies = 2*auto["runs"]+2, auto["inserted"]+auto["moved"]
                    elif mode == "pool":
                        writes, copies = 2*pool["runs"]+2, pool["inserted"]+result["gather"]["moved"]
                    else:
                        vector = result["vectors"][mode]
                        for k in ("views", "longest"):
                            self.assertEqual(observations[k], vector[k])
                        writes, copies = 2*pool["direct"]+2+vector["batches"], pool["inserted"]
                    self.assertEqual((writes, copies), (observations["writes"], observations["copies"]))
                    outputs += 1
        self.assertEqual((outputs, vetoes), (168, 24))

    def test_sealed_stress_and_controls(self):
        seal = sha256()
        for path in sorted(FOLDER.glob("*.json")):
            seal.update(path.read_bytes())
        self.assertEqual(seal.hexdigest(),
                         "0bad29cbeb839bdd5937dc849d1aa5086e1c179db0ab46bef8b8fe844461306a")
        probe = json.loads((FOLDER / "synthetic-96x512.json").read_bytes())
        self.assertEqual(probe["graph"], "synthetic-96x512")
        self.assertEqual(probe["rows"], WD_ROWS)
        self.assertEqual(probe["input_bytes"], 39_174_000)
        forecasts = parse(probe["raw"], WD_ROWS)
        self.assertEqual(forecasts["inline"]["bound"]["lower"], 446_674)
        self.assertEqual(forecasts["inline"]["pool"]["runs"], 526_558)
        self.assertEqual(forecasts["inline"]["scalar"]["runs"], 3_305_326)
