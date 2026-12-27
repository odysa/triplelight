// Dependency-free storage contract used only by the private review.
use std::cell::Cell;
use storage::{Encoding, PrefixProfile, Snapshot};
type Perm = u8;
type TermId = u64;
type Entry = (Perm,[TermId;2]);

#[derive(Clone,Copy)]
enum Response { Completed, Empty, Decline, PartialError }

struct Reader {
    profiles: Cell<usize>,
    calls: Cell<usize>,
    response: Response,
    known: bool,
}
impl Snapshot for Reader {
    fn prefix_profile(&self, _:Perm, prefix:&[TermId]) -> Option<PrefixProfile> {
        self.profiles.set(self.profiles.get()+1);
        let n = prefix[1];
        self.known.then(|| PrefixProfile::new(Encoding::Packed, (n.saturating_sub(255),n),
                           n.div_ceil(256), n, n*2, 0, false, false))
    }
    fn intersect_tails(&self,_:&[Entry],_:&dyn Fn(),emit:Option<&mut dyn FnMut(TermId)>)
            -> Result<Option<u64>,std::io::Error>{
        self.calls.set(self.calls.get()+1);
        match self.response {
            Response::Decline => Ok(None),
            Response::Empty => Ok(Some(0)),
            Response::Completed => {
                if let Some(f)=emit {f(21); f(45);}
                Ok(Some(2))
            }
            Response::PartialError => {
                if let Some(f)=emit {f(21);}
                Err(std::io::Error::other("PRIVATE_FAILURE"))
            }
        }
    }
}

#[test]
fn exercise() {
    use Response::*;
    for (label, arms, known, response, project) in [
        ("ids",2,true,Completed,true),
        ("count",2,true,Completed,false),
        ("empty",2,true,Empty,false),
        ("decline",2,true,Decline,false),
        ("error",2,true,PartialError,true),
        ("missing",3,false,Decline,false),
        ("wide",65,true,Decline,false),
        ("tiny",2,true,Completed,false),
        ("single",1,true,Completed,true),
        ("estimated",2,true,Completed,true),
    ] {
        let backend=Reader{profiles:Cell::new(0),calls:Cell::new(0),response,known};
        let lists:Vec<Entry>=(0..arms).map(|i|(1,[92384765, if i>0 {32000} else if label=="tiny" {2} else {512}])).collect();
        let counts:Vec<_> = if label=="estimated" { vec![] } else { lists.iter().map(|(_,x)|x[1]).collect() };
        let slots:Vec<usize>=(0..counts.len()).collect();
        assert!(bgp::retained(counts.clone(),&slots,true).is_empty());
        let selected=bgp::retained(counts,&slots,false);
        let retained=selected.len();
        let poll=Cell::new(0);
        let mut out=vec![];
        let mut emit=|x|out.push(x);
        let (answer, notes)=plan_trace::observed(|| bgp::planned_intersection(
            &backend, &lists, &selected, &|| poll.set(poll.get()+1), if project { Some(&mut emit) } else { None }));
        let code = match answer {
            Ok(Some(n))=>format!("ok{n}"), Ok(None)=>"none".into(), Err(_)=>"error".into(),
        };
        assert!(backend.calls.get()<=1);
        assert_eq!(out,match code.as_str() {
            "ok2" if project=>vec![21,45], "error"=>vec![21],_=>vec![]});
        println!("ROW {label}|{arms}|{code}|{}|{}|{}|{out:?}|{retained}|{}",poll.get(),backend.calls.get(),backend.profiles.get(),notes.join("~"));
    }
}
#[test]
fn check_stops_before_reader() {
    if representation::Access::configured().is_none() { return }
    let b=Reader{profiles:Cell::new(0),calls:Cell::new(0),response:Response::Completed,known:true};
    let lists=vec![(1,[918273,512]);65];
    let ticks=Cell::new(0);
    let failed=std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        let _=bgp::planned_intersection(&b,&lists,&[],&||{
            ticks.set(ticks.get()+1);
            assert!(ticks.get()<2);
        },None);
    }));
    assert!(failed.is_err());
    assert_eq!(ticks.get(),2);
    assert_eq!(b.calls.get(),0);
}
