
// Serial COUNT caller check. The untested Rayon branch panics if reached.
struct Batch { cols: [Vec<TermId>;3] }
struct Probe;
impl Probe {
    fn seek(&mut self,_:&[TermId],target:TermId)->std::io::Result<Option<TermId>> {
        Ok([21,45].into_iter().find(|x| *x>=target))
    }
}
impl Reader {
    fn probe(&self,_:Perm)->Probe { Probe }
    fn scan(&self,_:Perm,_:&[TermId])->[std::io::Result<Batch>;1] {
        assert!(self.calls.get() == 0 || matches!(self.response,Response::Decline));
        [Ok(Batch { cols: [vec![],vec![],vec![2,21,45,51]] })]
    }
}
trait ParallelForbidden {
    fn par_chunks(&self,_:usize)->std::slice::Chunks<'_,TermId> {panic!("uncovered Rayon path")}
}
impl ParallelForbidden for Vec<TermId>{}
fn storage_failure(e:std::io::Error)->!{panic!("storage failure {e}")}
#[test]
fn completed_fallback() {
    let lists=[(1,[99,512]),(1,[88,32000]),(1,[77,32000])];
    for response in [Response::Completed,Response::Decline] {
        let b=Reader{profiles:Cell::new(0),calls:Cell::new(0),response,known:true};
        let (result,notes)=plan_trace::observed(||bgp::count(&b,&lists,&[512,32000,32000]));
        assert_eq!(result,2);
        let via_fallback=b.calls.get()==0 || matches!(response,Response::Decline);
        let n=notes.iter().filter(|s|s.as_str()=="physical fallback operator=tail-count kernel=scan-seek matches=2").count();
        assert_eq!(n,usize::from(DETAILED && via_fallback));
        assert_eq!(notes.len(),if DETAILED {1+n} else {0});
    }
}
