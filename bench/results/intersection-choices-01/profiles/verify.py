"""Private isolated smoke check of the pre/post gate against a deterministic reader."""
from pathlib import Path
import json
import os
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
RUSTC = os.environ["RUSTC"]
ENV = {k:v for k,v in os.environ.items() if not k.startswith(("TL_","TRIPLELIGHT_"))}
ENV["TMPDIR"] = str(ROOT/"tmp")
ENV["RUST_TEST_THREADS"] = "1"


def section(text, first, last):
    return text[text.index(first):text.index(last,text.index(first))]


def rust(folder,work):
    source=ROOT/folder/"crates"
    out=work/folder
    out.mkdir()
    mod=out/"representation"
    mod.mkdir()
    for path,name in [("representation.rs","mod.rs"),("representation/tests.rs","tests.rs")]:
        (mod/name).write_bytes((source/"triplelight-plan/src"/path).read_bytes())
    core=(source/"triplelight-core/src/storage.rs").read_text()
    prefix=section(core,"/// Physical encoding family", "/// A consistent read view")
    trace=(source/"triplelight-exec/src/plan_trace.rs").read_text()
    cap=section(trace,'thread_local! { static CAPTURE', 'struct Step {')
    cap_arg="true," if folder=="next" else ""
    if folder=="next":
        cap+=section(trace,"    #[test]\n    fn physical_details_are_bounded_lazy_and_nested()", "    fn node(").replace("super::","")
    engine=(source/"triplelight-exec/src/bgp/mod.rs").read_text()
    const=re.search(r"const CHECK_ROWS: usize = [0-9]+;", engine)[0]
    entry=section(engine,"type UnaryKey = ","fn member_key(")
    list_counts=section(engine, "        let list_counts = if !lead_is_probe", "        Some(StarPlan::General(StarJoin")
    entry_count=section(engine,"    fn intersect_count(&self,", "    /// Level-0 candidates")
    par="\n".join(re.findall(r"const PAR_LIST(?:_CHUNK)?: usize = [0-9_]+;",engine))
    detail="true" if folder=="next" else "false"
    (out/"main.rs").write_text(f'''#![allow(dead_code)]
mod representation;
const DETAILED:bool={detail};
mod storage {{
    use super::{{TermId, Perm, Entry}};
    pub type StorageError=std::io::Error;
    {prefix}
    pub trait Snapshot {{
        fn prefix_profile(&self,p:Perm,k:&[TermId])->Option<PrefixProfile>;
        fn intersect_tails(&self,inputs:&[Entry],check:&dyn Fn(),emit:Option<&mut dyn FnMut(TermId)>)->Result<Option<u64>,StorageError>;
    }}
}}
mod plan_trace {{
    use std::cell::RefCell;
    use std::collections::HashMap;
    {cap}
    pub fn observed<T>(f:impl FnOnce()->T)->(T,Vec<String>){{
        let (v,lines,cut,..)=capture_bounded(256*1024,{cap_arg} f);
        assert!(!cut);
        (v,lines)
    }}
}}
mod bgp {{
    use super::{{TermId,Perm,Snapshot}};
    use crate::representation::{{Access,Intersection,Kernel,Outcome}};
    {const}
    {entry}
    pub fn retained(counts:Vec<u64>,lists:&[usize],lead_is_probe:bool)->Vec<u64> {{
        {list_counts}
        list_counts
    }}
    {par}
    use super::{{ParallelForbidden,Reader,storage_failure}};
    struct Bgp<'a> {{snap:&'a Reader}}
    impl Bgp<'_> {{
        fn check(&self){{}}
        {entry_count}
    }}
    pub fn count(r:&Reader, keys:&[UnaryKey],counts:&[u64])->u64 {{
        Bgp{{snap:r}}.intersect_count(keys,counts)
    }}
}}
'''+(ROOT/"reader.rs").read_text()+(ROOT/"count.rs").read_text())
    exe=out/"smoke"
    subprocess.run([RUSTC,"--edition=2024","--test","-Dwarnings","-Ccodegen-units=1","main.rs","-o",exe], check=True, cwd=out,env=ENV)
    tested=subprocess.check_output([exe,"--skip","exercise","--quiet"],env=ENV,text=True)
    cases=int(re.search(r"(\d+) passed;",tested)[1])
    print(folder,"pre-panel tests",cases)
    return exe


def run(exe,mode,logged):
    env=ENV.copy()
    if mode!="unset":env["TL_REPR_INTERSECT"]=mode
    log=exe.with_name("trace-"+mode)
    if logged:env["TL_REPR_LOG"]=str(log)
    batch=subprocess.run([exe,"--exact","exercise","--nocapture","--quiet"],text=True,env=env,capture_output=True)
    assert batch.returncode==0 and not batch.stderr,(batch.stdout,batch.stderr)
    rows={}
    for line in batch.stdout.splitlines():
        if "ROW " not in line:continue
        key,n,status,ticks,calls,profiles,ids,retained,summary=line.split("ROW ",1)[1].split("|")
        assert key not in rows
        rows[key]=(int(n),status,int(ticks),int(calls),int(profiles),ids,int(retained),summary)
    assert len(rows)==10
    if not logged:assert not log.exists()
    if mode in ("cursor","packed","auto"):
        subprocess.run([exe,"--exact","check_stops_before_reader","--quiet"],text=True,check=True,stdout=subprocess.PIPE,env=env)
    env.pop("TL_REPR_LOG",None)
    subprocess.run([exe,"--exact","completed_fallback","--quiet"],text=True,check=True,stdout=subprocess.PIPE,env=env)
    return rows,log.read_bytes() if log.exists() else b""


def main():
    if not __debug__:raise RuntimeError("tests require assertions")
    print("compiler",subprocess.check_output([RUSTC,"--version"],env=ENV,text=True).strip())
    snapshots={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        programs=[rust(v,Path(d)) for v in ("orig","next")]
        for mode in ["unset","unrecognized-private-control","calibrated","adaptive","cardinality","cursor","packed","auto"]:
            for requested in (False,True):
                ((before,log1),(after,log2))=[run(p,mode,requested) for p in programs]
                assert log1==log2 and before.keys()==after.keys()
                priced=mode in ("cursor","packed","auto")
                assert len(log2.splitlines()) == (10 if requested and priced else 0)
                for record in log2.splitlines():
                    assert json.loads(record)["schema"]=="repr-1"
                for k,(n,status,ticks,calls,profiles,ids,retained,summary) in after.items():
                    n0,status0,ticks0,calls0,old,ids0,retained_old,previous=before[k]
                    assert retained_old == (old if k!="estimated" else 0)
                    assert retained == (profiles if k!="estimated" else 0)
                    assert not previous and (n,status,ticks,calls,ids)==(n0,status0,ticks0,calls0,ids0)
                    assert old==(n if priced else 0)
                    assert profiles == (n if priced and (requested or (mode=="auto" and 2<=n<=8)) else 0)
                    assert ticks==((n+63)//64 if priced else 0)
                    assert summary.startswith("physical intersection ") and "~" not in summary
                    assert not any(w in summary for w in ("92384765","PRIVATE_FAILURE","private-control", "calibrated", "adaptive", "cardinality"))
                    policy=mode if priced or mode=="unset" else "unrecognized"
                    assert f"request={policy} " in summary
                    expected=("none" if not calls else status)
                    state={"ok2":"accepted matches=2 next=return", "ok0":"accepted matches=0 next=return",
                           "error":"error next=abort","none":("declined" if calls else "skipped")+" next=caller"}[expected]
                    assert f"reader={state}" in summary
                    assert f"arms={n} " in summary
                    supported=2<=n<=8 and k!="missing" and profiles>0
                    assert ("cursor_units=" in summary) == supported
                    assert ("packed_units=" in summary) == supported
                    assert ("prices=none" in summary) != supported
                    if priced:
                        assert ("selected=Cursor" in summary) == (calls==0)
                    else:
                        assert "selected=inherited" in summary and calls==1
                    if not requested:snapshots[mode,k]=summary
                s1=sum(v[4]for v in before.values())
                s2=sum(v[4]for v in after.values())
                print(mode,"logger" if requested else "silent","profiles",s1,s2,"retained counts",sum(v[6] for v in before.values()),sum(v[6] for v in after.values()),"legacy records",len(log1.splitlines()))
    for mode,k in [("unset","count"),("calibrated","decline"),("cursor","count"),("packed","decline"),("packed","error"),("auto","empty"),("auto","missing"),("auto","estimated"),("auto","wide"),("auto","tiny")]:
        print(mode,k,snapshots[mode,k])
    print("PASS 160 before/after cases, 30 byte-equivalent repr-1 records, 6 configured interruption comparisons, serial fallback checked")

if __name__=="__main__":main()
