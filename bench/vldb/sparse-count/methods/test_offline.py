"""Synthetic protocol and negative controls. No engine, child or listener starts."""
from contextlib import contextmanager, redirect_stdout
import io
import itertools
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import tomllib
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]


def offline(event, args):
    if event.startswith(("socket.", "os.exec", "os.system", "os.spawn", "os.fork", "subprocess.")):
        raise RuntimeError("offline test")
    if event == "import" and args[0].split(".")[0] in ("pyoxigraph", "triplelight"):
        raise RuntimeError("engine import forbidden")


sys.addaudithook(offline)
import generate
import protocol as c
import run
import worker


def put(file, data):
    file.write_bytes(c.canonical(data))


def array(job, counts):
    return [c.canonical(generate.answer(counts[label])) for label in ["gate"]+job["labels"]*2]


def rust_stream(job, counts):
    body = bytearray(b"ready 5\n")
    for i, data in enumerate(array(job, counts)):
        body += f"reply {i} {10+i*30} {20+i*30} {len(data)}\n".encode()+data+b"\n"
    return bytes(body)+b"closed 1000\n"


def simulated_json(api, folder, job, counts, base):
    expected = iter(array(job, counts))
    ticks = itertools.count(base).__next__

    @contextmanager
    def access(arm, db, out, life):
        if api == "http":
            life.update(listener_verified=True, pid=1, port=1234, exit=0,
                        route="/sparql" if arm=="TL" else "/query")
        yield lambda query: (ticks(), ticks(), next(expected))

    with patch.object(worker,"now",ticks), patch.object(worker,"embedded" if api=="embedded" else "serve",access):
        worker.measure(api,job,None,folder,counts)


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name)
        cls.data = cls.base / "inputs"
        generate.write(cls.data,generate.generate())
        for key in ("triplelight/__init__.py","triplelight/_triplelight.abi3.so",
                    "pyoxigraph/__init__.py","pyoxigraph/pyoxigraph.abi3.so","TL","OX"):
            file = cls.base / key
            file.parent.mkdir(exist_ok=True)
            file.write_text("not executable, unit control " + key)

    def setUp(self):
        # These transcripts simulate the original acquisition host, even when
        # the offline replay runs on a newer interpreter. No engines run here.
        host = SimpleNamespace(version_info=(3, 12), executable=sys.executable, platform=sys.platform)
        self.enterContext(patch.object(run, "sys", host))

    def test_wrong_acquisition_interpreter(self):
        for version in ((3, 11), (3, 13)):
            with self.subTest(version=version), patch.object(run.sys, "version_info", version):
                with self.assertRaisesRegex(ValueError, "CPython 3[.]12 required"):
                    self.plan("embedded")

    def plan(self, api):
        paths = dict(input=str(self.data), python=sys.executable)
        if api != "http":
            paths["packages"] = str(self.base)
        if api != "embedded":
            paths.update({arm:str(self.base/arm) for arm in run.ARMS})
        if api == "http" and (sys.platform != "darwin" or not Path("/usr/sbin/lsof").is_file()):
            # The synthetic HTTP fixture needs only the recorded assignment and grades.
            plan = self.plan("embedded")
            plan.update(api="http", paths=paths)
            return plan
        with patch.object(run.os,"access",return_value=True):
            return run.registration(api,paths)

    def packet(self, folder, api):
        plan = self.plan(api)
        put(folder/"plan.json",plan)
        put(folder/"session.json",dict(api=api,initial=c.START_FREE))
        states = []
        for i,job in enumerate(plan["schedule"]):
            where = folder/f"{i:02d}"
            where.mkdir()
            for name in ("create.log","measure.log"):
                (where/name).touch()
            base = 10000*i
            stages = [dict(mode="create",rc=0,start=base,end=base+10,low_free=c.START_FREE),
                      dict(mode="measure",rc=0,start=base+20,end=base+3000,low_free=c.START_FREE)]
            if api=="rust-json":
                (where/"replies.bin").write_bytes(rust_stream(job,plan["counts"]))
            else:
                if api=="http":
                    (where/"server.log").touch()
                simulated_json(api,where,job,plan["counts"],base+50)
            states.append(dict(slot=i,status="ok",stages=stages))
        put(folder/"states.json",states)
        return self.seal(folder)

    def seal(self, folder):
        put(folder/"receipt.json",run.receipt(folder))
        return c.sha(folder/"plan.json"), c.sha(folder/"receipt.json")

    def test_sources_and_locks(self):
        info = run.sources()
        with tempfile.TemporaryDirectory(dir=self.base) as tmp:
            root = Path(tmp)
            (root/"triplelight").mkdir()
            (root/"triplelight/Cargo.toml").touch()
            run.stage_rust(root/"rust")
            for key in ("calls.rs","tl/src/main.rs","ox/src/main.rs"):
                self.assertEqual(c.sha(root/"rust"/key),info["original_sources"][key])
            for arm in ("tl","ox"):
                folder = root/"rust"/arm
                crate = tomllib.loads((folder/"Cargo.toml").read_text())
                lock = tomllib.loads((folder/"Cargo.lock").read_text())
                self.assertEqual(sum(p["name"]==crate["package"]["name"] for p in lock["package"]),1)
                if arm=="tl":
                    path = folder/crate["dependencies"]["triplelight"]["path"]
                    self.assertTrue(path.samefile(root/"triplelight"))

    def test_full(self):
        for api in run.APIS:
            with self.subTest(api=api), tempfile.TemporaryDirectory(dir=self.base) as tmp:
                root = Path(tmp)
                pins = self.packet(root,api)
                result = run.replay(root,*pins)
                self.assertEqual(sum(r["matched"] for r in result["starts"]),240)
                self.assertEqual([p["median_geo"] for p in result["paired"]],[1,1])
                with self.assertRaises(ValueError):
                    run.replay(root,pins[0],"incorrect")
                status = c.decode((root/"states.json").read_bytes())
                status[-1]["stages"][1]["rc"] = 1
                put(root/"states.json",status)
                with self.assertRaises(ValueError):
                    run.replay(root,*self.seal(root))
                status[-1]["status"] = "failed"
                put(root/"states.json",status)
                self.assertIsNone(run.replay(root,*self.seal(root))["paired"])

    def test_reject_drift(self):
        for api in run.APIS:
            with self.subTest(api=api), tempfile.TemporaryDirectory(dir=self.base) as tmp:
                root = Path(tmp)
                pins = self.packet(root,api)
                file = root/"00"/("replies.bin" if api=="rust-json" else "calls.jsonl")
                file.write_bytes(file.read_bytes()[:-1])
                for pair in (pins,self.seal(root)):
                    with self.assertRaises(ValueError):
                        run.replay(root,*pair)
                plan = run.read(root/"plan.json")
                plan["schedule"].reverse()
                put(root/"plan.json",plan)
                with self.assertRaisesRegex(ValueError,"different answers"):
                    run.replay(root,*self.seal(root))

    def test_controller_failure(self):
        """Only a synthetic create and measure callback run, with a fixed clock."""
        plan = self.plan("embedded")

        def stage(mode,api,slot,folder,work,initial,deadline,pin):
            (folder/(mode+".log")).touch()
            start = slot*4000 + (1000 if mode=="measure" else 0)
            if mode=="measure" and slot==0:
                simulated_json(api,folder,plan["schedule"][slot],plan["counts"],start+10)
            return dict(mode=mode,start=start,end=start+900,rc=int(slot==1),low_free=initial)

        with tempfile.TemporaryDirectory(dir=self.base) as tmp:
            file = Path(tmp)/"unit.json"
            put(file,plan)
            out = Path(tmp)/"unit"
            with patch.object(run,"time",SimpleNamespace(monotonic=lambda:1)), \
                    patch.object(run.transport,"stage",side_effect=stage), \
                    patch.object(run.shutil,"disk_usage",return_value=SimpleNamespace(free=c.START_FREE)), \
                    patch.object(run.os,"umask"), redirect_stdout(io.StringIO()):
                # Use a local clock object so no standard-library deadline is changed.
                result = run.acquire(file,c.sha(file),out)
            self.assertIsNone(result["paired"])
            self.assertEqual([r["status"] for r in result["starts"]],["ok","failed"]+6*["blocked"])
            self.assertEqual(sum(r["matched"] for r in result["starts"]),30)
            self.assertEqual(sum(r["ungraded"] for r in result["starts"]),210)

    def test_listener(self):
        worker.check_listener(b"p123\nf4\nn127.0.0.1:1234\n",123,1234)
        for bad in (b"p123\n", b"p123\nf4\n", b"p123\nf4\nn127.0.0.1:5432\n"):
            with self.assertRaises(ValueError):
                worker.check_listener(bad,123,1234)

    def test_wire(self):
        for data in (b"{}", b'{"head":{},"head":{}}', c.canonical(generate.answer("00")),
                     c.canonical(generate.answer(0)).replace(b"#integer",b"#int")):
            with self.assertRaises(ValueError):
                c.exact(data,0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
