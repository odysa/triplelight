"""Tiny captured map receipts plus synthetic controls. No engine or graph required."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from time import monotonic_ns
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import contract as c
import meter as m
import launch
import replay
import run


CODES = c.pinned(c.HERE/"reference.json",c.CODES_RECEIPT)
DIAG = c.pinned(c.HERE/"reference.stderr",c.MAP_LOG)
PASS = b"825288511 predicate groups, 1253567798 triples\n"


def feed_receipt(data):
    return json.dumps(data,separators=(",",":")).encode()+b"\n"


def feeder(map_bytes):
    # Synthetic clocks. Exact JSON member order from hdt-pso/main.rs.
    receipt=c.dictionary(map_bytes)
    pre=json.dumps(dict(receipt_sha256=c.digest(map_bytes),
                        dictionary_sha256=c.source["dictionary_sha256"],
                        preflight_ns=10),sort_keys=True).encode()+b"\n"
    obj=dict(format="hdt-pso-v1",variant="derived-55-v1",order="PSO",scope="full",
             hdt_sha256=c.source["hdt_sha256"],codes_sha256=receipt["codes_sha256"],
             triples_offset=receipt["triples_offset"],pso_sha256=c.whole["pso_sha256"],
             rows=c.N,bytes=c.N*24,predicates=8604,source_rows=c.N,source_groups=825288511,
             canonical_predicates=8604,terms=receipt["unique"],prefix_bits=9,memory_mib=6144,
             census_passes=1,scatter_passes=3,slab_rows=434418308,charged_bytes=5038014180,
             scratch_disk_bytes=0,hdt_check_ns=1,codes_ns=1,census_ns=1,scatter_ns=1,
             sort_ns=1,emit_ns=1,wall_ns=7)
    return pre+4*PASS,obj


class Boundaries(unittest.TestCase):
    def test_real_dictionary_diagnostics(self):
        self.assertEqual(c.dictionary_log(b"",DIAG),
                         dict(compressed_run_bytes=2393006085,name_runs=11,literal_runs=20))
        self.assertEqual(launch.validate(CODES),
                         ("6894095612","1ab438b4dad0f5e61374244d0406600e02cf546354e4002412197c66afdd5c04"))
        with self.assertRaises(ValueError):
            c.dictionary_log(b"\n",DIAG)
        first,last=DIAG.splitlines(keepends=True)
        for raw in (b"",first,last,last+first,first+DIAG,DIAG+b"warning\n",DIAG[:-1],
                    DIAG.replace(b"\n",b"\r\n"),DIAG.replace(b"54 IRI",b"55 IRI"),
                    DIAG.replace(b"11 name",b"10 name"),DIAG.replace(b"20 literal",b"21 literal"),
                    DIAG.replace(b"2393006085",b"2393006086"),DIAG.replace(b"2393006085",b"6442450945")):
            with self.assertRaises(ValueError):
                c.dictionary_log(b"",raw)

    def test_map_stage(self):
        # Exercise exactly the live gate, mocking only two large-file lengths.
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            m=root/"work/map"
            m.mkdir(parents=True)
            (m/"codes.u64le").touch()
            (m/"dictionary.unified").touch()
            (m/"codes.json").write_bytes(CODES)
            (root/"dictionary.stdout").touch()
            with patch.object(run,"size",side_effect=lambda p:
                              {"dictionary.unified":c.DICT,"codes.u64le":c.CODES}[p.name]):
                for raw in (b"",DIAG[:-1],DIAG+b"x"):
                    (root/"dictionary.stderr").write_bytes(raw)
                    with self.assertRaises(ValueError):
                        run.check_outputs(root,"map")
                    self.assertFalse((root/"codes.json").exists())
                (root/"dictionary.stderr").write_bytes(DIAG)
                run.check_outputs(root,"map")
                self.assertEqual((root/"codes.json").read_bytes(),CODES)

    def test_identity_and_roles(self):
        data=c.parse(CODES)
        self.assertEqual(c.dictionary(CODES),data)
        for k,v in (("sections",[1]),("triples_offset",True),("triples_offset",1),
                    ("duplicate_codes",2),("codes_sha256","f"*64),
                    ("unique_iri_blank_literal",[True,1,1]),("hdt_sha256","d"*64),
                    ("duplicate_codes_by_role_spo",[0,1,0]),("extra",1)):
            with self.assertRaises(ValueError):
                c.dictionary(c.encode(dict(data,**{k:v})))
        with self.assertRaises(ValueError):
            c.dictionary(CODES.replace(b'"version":',b'"bytes":0,"version":'))
        with self.assertRaises(ValueError):
            c.dictionary(CODES.replace(b'6894095612',b'6894095611'))

    def test_feeder_claims(self):
        pre,obj=feeder(CODES)
        good=pre+feed_receipt(obj)
        self.assertEqual(c.numeric(good,CODES),obj)
        for k,v in (("scope","smoke"),("pso_sha256","0"*64),("scatter_passes",2),
                    ("slab_rows",434418307),("charged_bytes",5038014179),
                    ("source_rows",c.N+1),("census_passes",True),("bytes",24),
                    ("hdt_check_ns",False),("wall_ns",5),("terms",1),("extra",0)):
            with self.assertRaises(ValueError):
                c.numeric(pre+feed_receipt(dict(obj,**{k:v})),CODES)
        for bad in (pre,pre+good,b"\n"+good,good[:-1],good+b"warning\n",
                    good.replace(PASS,b""),good.replace(PASS,b"",1),good.replace(PASS,2*PASS,1),
                    good.replace(b"825288511 predicate",b"825288512 predicate",1),
                    good.replace(b"1253567798 triples",b"1253567799 triples",1),
                    good.replace(b"\n",b"\r\n"),good.replace(b"preflight_ns",b"unexpected")):
            with self.assertRaises(ValueError):
                c.numeric(bad,CODES)
        with self.assertRaises(ValueError):
            c.numeric(good,CODES+b" ")

    def test_binary_streams(self):
        good=c.encode(dict(bytes=c.N*24,sha256=c.whole["pso_sha256"]))
        c.stream(good,"PSO")
        with self.assertRaises(ValueError):
            c.stream(good,"POS")
        with self.assertRaises(ValueError):
            c.stream(c.encode(dict(bytes=24,sha256=c.whole["pso_sha256"])),"PSO")
        actual=c.encode(dict(ok=True,command="build",order="-",rows=c.N,
                             predicates=8604,bytes=c.SEG,elapsed_ns=10))
        c.image(actual,"build")
        with self.assertRaises(ValueError):
            c.image(actual,"check")
        with self.assertRaises(ValueError):
            c.parts(b"",[])

    def test_free_and_alias(self):
        self.assertEqual(c.PAYLOAD,14009058076)
        self.assertEqual(c.START_FREE,14545928988)
        self.assertFalse(m.sufficient(c.FLOOR+c.SEG-1,c.DICT+c.CODES))
        self.assertTrue(m.sufficient(c.FLOOR+c.SEG,c.DICT+c.CODES))
        self.assertFalse(m.sufficient(c.FLOOR-1,c.PAYLOAD))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,b=root/".rect-99-0.tmp",root/"image.seg"
            with a.open("wb") as fh:
                fh.write(b"a"*4096)
                fh.flush()
                os.link(a,b)
                rows=[(p.name,p.stat()) for p in (a,b)]
                dev=a.stat().st_dev
                for items in (rows,rows[::-1]):
                    v,_=m.account(items,dev)
                    self.assertEqual(v["total"][0],4096)
                    self.assertEqual(v["published"][0],4096)
                    self.assertEqual(v["staged"][0],0)
                a.unlink()
                b.unlink()
                stale=os.fstat(fh.fileno())
                v,credit=m.account([(None,stale),(None,stale)],dev)
                self.assertEqual(v["unlinked"][0],4096)
                self.assertEqual(v["scratch"][0],4096)
                self.assertEqual(credit,0)


class Supervisor(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)
        (self.root/"work/tmp").mkdir(parents=True)
        group=self.root/"cgroup"
        group.mkdir()
        for name,contents in {"memory.current":"1024","memory.peak":"1536","memory.max":str(c.MEMORY),
                              "memory.swap.max":"0","memory.events":"oom 0\noom_kill 0\n",
                              "cpu.stat":"usage_usec 0\n"}.items():
            (group/name).write_text(contents)
        self.group=group
        self.dead=monotonic_ns()+10**10
        scope=patch.object(m,"free",return_value=c.START_FREE)
        self.available=scope.start()
        self.addCleanup(scope.stop)

    def test_sink(self):
        cmds=[["feed",[sys.executable,"-IBS","-c","print('abc')"]],
              ["hash",[sys.executable,"-IBS","-Werror",str(c.HERE/"run.py"),"sink"]]]
        obj=m.phase(self.root,"ok",cmds,self.group,self.dead)
        self.assertIsNone(obj["after"]["io"])
        self.assertEqual(c.parse((self.root/"hash.stdout").read_bytes()),
                         dict(bytes=4,sha256=hashlib.sha256(b"abc\n").hexdigest()))
        self.assertEqual(replay.check_stage(self.root,"ok",cmds),obj)
        obj["children"]["feed"]["rc"]=1
        (self.root/"ok.json").write_bytes(c.encode(obj))
        with self.assertRaises(ValueError):
            replay.check_stage(self.root,"ok",cmds)

    def test_pipeline_failure(self):
        cmds=[["feed",[sys.executable,"-IBS","-c","import sys;sys.exit(6)"]],
              ["writer",[sys.executable,"-IBS","-c","import time;time.sleep(6)"]]]
        with self.assertRaises(RuntimeError):
            m.phase(self.root,"broken",cmds,self.group,self.dead)
        record=c.parse((self.root/"broken.json").read_bytes())
        self.assertEqual(record["children"]["feed"]["rc"],6)
        self.assertLess(record["children"]["writer"]["rc"],0)

    def test_disk_trip(self):
        self.available.side_effect=[c.START_FREE,0,0,0]
        cmds=[["feed",[sys.executable,"-IBS","-c","import time;time.sleep(6)"]]]
        with self.assertRaises(OSError):
            m.phase(self.root,"low",cmds,self.group,self.dead)
        record=c.parse((self.root/"low.json").read_bytes())
        self.assertLess(record["children"]["feed"]["rc"],0)
        self.assertEqual(record["space"]["min_free"],0)

    def test_limits(self):
        m.clean(m.cgroup(self.group))
        for key,value in (("max","max"),("swap_max","1"),("events",{"oom":1,"oom_kill":1})):
            with self.assertRaises(ValueError):
                m.clean(dict(m.cgroup(self.group),**{key:value}))
        with self.assertRaises(ValueError):
            run.parent(self.root/"work")


if __name__=="__main__":
    unittest.main()
