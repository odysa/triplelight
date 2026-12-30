"""Source-only fixture tests. No native process, graph, benchmark logs or network."""
import argparse
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import delta
import packet
import release
import report


def sample(trial):
    """Two illustrative rows with deterministic test clocks, never acquisition receipts."""
    head,raw=trial.check.HEAD,trial.base.check.FIELDS
    old1=dict.fromkeys(raw,0)
    old1.update(n=1,rows=1,cols=1,r_single=1,c_single=1,r_sq=1,c_sq=1,answer=1,
                forced_base=1,row_bytes=16,col_bytes=13)
    old2=dict.fromkeys(raw,0)
    old2.update(frame=1,n=8,rows=4,cols=4,r_single=1,c_single=1,r_sq=18,c_sq=18,answer=40,
                uniform=4,local=4,r_read=4,residual=4,r_data=1,r_desc=2,r_fetched=24,
                row_bytes=16,col_bytes=16)
    def wire(keys,first,last):
        return delta.line(keys)+b"".join(delta.line(d[k] for k in keys) for d in (first,last))
    companion={key+".tsv":wire(raw,old1,old2) for key,arm in trial.base.schedule("trace")}
    data={}
    for phase in packet.PHASES:
        data[phase]={}
        for i,(key,arm) in enumerate(trial.schedule(phase)):
            a,b=old1.copy(),old2.copy()
            if arm!="raw":
                for d in (a,b):
                    d.update({k:0 for k in head if k not in d})
                    d["bank_bytes"]=4096
                b.update(pages=1,bytes=4096,selected=1,selected_bytes=4096,shared=1)
                if arm!="direct":
                    b.update(predicted_entries=4,predicted_bytes=4096,classes=6,active=1,stop=4,
                             metadata=1,metadata_bytes=4096)
                    b.update(dict.fromkeys(trial.check.PRICE,4096))
                    a["choice"]=b["choice"]={"uniform":1,"local":2,"mixed":3}.get(arm,1)
                    if arm in ("page","rank"):
                        b.update(choice=4,row=2)
            if phase=="time":
                for j,k in enumerate(delta.CLOCKS):
                    a[k]=10*i+j
                    b[k]=10*i+j+1
            data[phase][key+".tsv"]=wire(raw if arm=="raw" else head,a,b)
    return companion,data


class Replay(unittest.TestCase):
    def test_projection_and_recovery(self):
        base,data=sample(trial)
        panels,timers=delta.compact(trial,data["trace"],data["time"],2)
        self.assertEqual(delta.unpack(delta.pack(panels)),panels)
        self.assertEqual(delta.recover(trial,base,panels,timers,2),data)
        groups,counts=report.cohorts(trial,data["trace"],2)
        self.assertEqual(groups["all"]["page"],4096)
        self.assertEqual(counts[4],1)
        for bad in (timers[:-1],timers+b"\n",timers.replace(b"\n0\t",b"\n00\t")):
            with self.assertRaises(ValueError):
                delta.recover(trial,base,panels,bad,2)

    def test_reconstructed_sweeps(self):
        base,data=sample(trial)
        blobs=delta.compact(trial,data["trace"],data["time"],2)
        recovered=delta.recover(trial,base,*blobs,2)
        fields=trial.base.check
        refs=[dict(zip(fields.CONTROLS,v,strict=True)) for v in
              [(0,1,1,1,1,1,1,1,1,1,1),(1,8,4,4,1,1,3,3,18,18,40)]]
        costs=[dict(zip(fields.COSTS,v,strict=True)) for v in
               [(0,1,0,0,0,0,0,0,0,1,0,0),(1,8,4,4,4,4,4,4,4,0,1,0)]]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            work={}
            summaries={}
            for stage in packet.PHASES:
                folder=root/stage
                folder.mkdir()
                reg=dict(frames=2,stage=stage,seg=[8192],budget=20)
                memory={}
                runs,panels=[],[]
                for i,(key,arm) in enumerate(trial.schedule(stage)):
                    (folder/(key+".tsv")).write_bytes(recovered[stage][key+".tsv"])
                    (folder/(key+".err")).write_bytes(b"")
                    trial.io.save(folder/(key+".rc"),dict(budget_s=20,killed=False,exit=0,
                        started_ns=i*10**6,ended_ns=i*10**6+900000,user_us=1,system_us=2,
                        peak_bytes=2048,minor=2,major=1))
                    run=trial.check.sweep(folder,reg,key,arm,refs,costs,{},memory)
                    runs.append(run)
                    self.assertEqual(work.setdefault(arm,run["work"]),run["work"])
                    if len(memory)==(7 if stage=="trace" else 4):
                        signs=trial.check.compare(memory,stage=="time")
                        panels.append(signs)
                        self.assertEqual(signs["raw"]["fetched"]["delta"],4072)
                        memory.clear()
                self.assertFalse(memory)
                summaries[stage]=dict(page_minus=panels,runs=runs)
            products=report.render(trial,dict(failed=[]),recovered["trace"],summaries,2)
            self.assertEqual(len(products["runs.tsv"].splitlines()),16)
            self.assertEqual(len(products["pairs.tsv"].splitlines()),31)

    def test_incomplete_whitelist(self):
        for name,ok in [("00-raw.rc",True),("unknown.file",False),("../bad",False)]:
            body=release.manifest({"failure.json":b"x",name:b""})
            record=dict(stage="trace",seal=release.sha(body),error="ValueError",manifest=body.decode())
            if ok:
                packet.check_failure(trial,record)
            else:
                with self.assertRaises(ValueError):
                    packet.check_failure(trial,record)

    def test_failure_path_stays_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            trial.io.save(root/"failure.json",dict(error="ValueError",reason="sensitive location"))
            (root/"00-raw.rc").write_bytes(b"diagnostic bytes")
            mark=trial.io.close(root,"INCOMPLETE.sha256")
            result=packet.failure(trial,"trace",root,mark)
            self.assertNotIn(b"sensitive",packet.encode(result))
            self.assertNotIn(b"diagnostic",packet.encode(result))
            (root/"00-raw.rc").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                packet.failure(trial,"trace",root,mark)

    def test_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            (root/"one").write_bytes(b"x")
            body=release.manifest({"one":b"x"})
            (root/release.SEAL).write_bytes(body)
            mark=release.sha(body)
            self.assertEqual(release.verified(root,mark),{"one":b"x"})
            (root/"extra").write_bytes(b"")
            with self.assertRaises(ValueError):
                release.verified(root,mark)
            (root/"one").unlink()
            (root/"extra").rename(root/"two")
            (root/"one").symlink_to("two")
            with self.assertRaises(ValueError):
                release.read(root/"one")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_pin")
    parser.add_argument("--margin-source",type=Path,default=release.MARGIN)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp).resolve()/"sources"
        release.restore(args.source_pin,args.margin_source,folder)
        sys.path.insert(0,str(folder/"pageexec1281/src"))
        import trial
        trial.source(release.KIT)
        unittest.main(argv=[sys.argv[0]])
