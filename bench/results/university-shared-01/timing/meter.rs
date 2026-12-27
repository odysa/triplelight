//! Harness-only module beside immutable B133 reader modules.
use crate::{Store,store::{CountStats,ORDERS}};
use std::{fs,hint::black_box,io::{self,Read,Write},time::Instant};

type Triple = [u64;3];
type Slot = [Triple;17];

enum Op {
    Seek, Prefix, Scan, At, Lower, Join
}
struct Request {
    op: Op,
    order: usize,
    t: Triple,
    arg: usize,
    filters: Vec<(usize,u64)>,
}
struct Work {
    questions: Vec<Request>,
    answers: Vec<Vec<Triple>>,
}
fn read_tasks(path:&str)->Work {
    let mut work=Work{questions:Vec::new(),answers:Vec::new()};
    for (id,line) in fs::read_to_string(path).unwrap().lines().enumerate() {
        let (request,answer)=line.split_once(" | ").unwrap();
        let mut fields=request.split_ascii_whitespace();
        assert_eq!(fields.next().unwrap().parse::<usize>().unwrap(),id);
        let _family=fields.next().unwrap();
        let op=fields.next().unwrap();
        let mut numbers=fields.map(|s|s.parse::<u64>().unwrap());
        let order=usize::try_from(numbers.next().unwrap()).unwrap();
        let t=std::array::from_fn(|_|numbers.next().unwrap());
        let arg=usize::try_from(numbers.next().unwrap()).unwrap();
        let mut filters=Vec::new();
        let op=match op {
            "seek"=>{assert!(order<6 && arg==1);Op::Seek},
            "pre0"|"pre1"|"pre2"|"pre3"=>{
                assert!(order<6 && arg==usize::from(op.as_bytes()[3]-b'0'));Op::Prefix
            },
            "scan"=>{assert!(order<6 && arg==17);Op::Scan},
            "at"=>{assert!(order<2 && t[0]<8);Op::At},
            "lower"=>{assert!(order<2 && t[0]<8);Op::Lower},
            "join"=>{
                assert!(order==6 && (2..=7).contains(&arg) && t[0]<t[1]);
                for _ in 0..arg {
                    let i=usize::try_from(numbers.next().unwrap()).unwrap();
                    assert!(i<8);
                    filters.push((i,numbers.next().unwrap()));
                }
                Op::Join
            },
            _=>panic!("unknown request"),
        };
        assert_eq!(numbers.next(),None);
        let mut values=answer.split_ascii_whitespace().map(|s|s.parse::<u64>().unwrap());
        let n=values.next().unwrap();
        assert!(n<=17);
        let rows: Vec<Triple>=(0..n).map(|_|std::array::from_fn(|_|values.next().unwrap())).collect();
        assert!(values.next().is_none());
        work.questions.push(Request{op,order,t,arg,filters});
        work.answers.push(rows);
    }
    assert_eq!(work.questions.len(),4542);
    work
}

#[inline(never)]
fn invoke(store:&Store,q:&Request,out:&mut Slot,stats:&mut CountStats)->usize {
    let i=q.order;
    let v=q.t;
    let scalar=match q.op {
        Op::Seek=>{
            if let Some(t)=store.seek(ORDERS[i],v) { out[0]=t;return 1; }
            return 0
        },
        Op::Scan=>{
            let mut n=0;
            store.scan(ORDERS[i],v,q.arg,|_,t| {out[n]=t;n+=1;});
            return n
        },
        Op::Prefix=>store.prefix(ORDERS[i],&v[..q.arg]),
        Op::At=>{
            let [x,y]=store.at(v[0] as usize,i==1,v[1] as usize);
            out[0]=[x,y,0];
            return 1;
        },
        Op::Lower=>store.lower(v[0] as usize,i==1,[v[1],v[2]]),
        Op::Join=>store.common(&q.filters,v[0]..v[1],stats),
    };
    out[0]=[scalar as u64,0,0];
    1
}
fn answer(store:&Store,q:&Request,out:&mut Slot,stats:&mut CountStats)->usize {
    black_box(invoke(black_box(store),black_box(q),black_box(out),black_box(stats)))
}
fn check(store:&Store,work:&Work) {
    for (j,(q,gold)) in work.questions.iter().zip(&work.answers).enumerate() {
        let mut stats=CountStats::default();
        let mut buf=[[0;3];17];
        let n=answer(store,q,&mut buf,&mut stats);
        assert_eq!(&buf[..n],gold.as_slice(),"request {j}");
        if matches!(q.op,Op::Join) {
            println!("JOIN {j} {} {} {} {} {} {}",stats.grouped,stats.fallback,
                     stats.ordinals,stats.ranks,stats.conflicts,stats.leaps);
        }
    }
    println!("OK {}",work.questions.len());
}
fn query(store:&Store,work:&Work,block:usize) {
    assert!(block<8);
    let n=work.questions.len();
    let mut buffer=vec![[[0;3];17];n];
    let mut count=vec![0usize;n];
    let mut durations=vec![[0u128;4];n];
    let mut batch=[0u128;4];
    let mut stats=CountStats::default();
    for pass in 0..8 {
        // One shift and direction per sweep. Identical schedules across arms.
        let start=(block*829+pass*577)%n;
        let order: Vec<usize>=(0..n).map(|j|if (block+pass)%2==0 {(j+start)%n} else {(start+n-j)%n}).collect();
        count.fill(usize::MAX);
        buffer.fill([[u64::MAX;3];17]);
        if pass<4 {
            for &i in &order {
                let q=&work.questions[i];
                let dst=&mut buffer[i];
                let clock=Instant::now();
                let found=answer(store,q,dst,&mut stats);
                durations[i][pass]=clock.elapsed().as_nanos();
                count[i]=found;
            }
        } else {
            let clock=Instant::now();
            for &i in &order {
                count[i]=answer(store,&work.questions[i],&mut buffer[i],&mut stats);
            }
            batch[pass-4]=clock.elapsed().as_nanos();
        }
        let _=black_box(&stats);
        for i in 0..n {
            assert_eq!(&buffer[i][..count[i]],work.answers[i].as_slice(),"request {i} pass {pass}");
        }
    }
    let out=io::stdout();
    let mut log=io::BufWriter::new(out.lock());
    for (i,[a,b,c,d]) in durations.into_iter().enumerate(){
        writeln!(log,"Q {i} {a} {b} {c} {d}").unwrap();
    }
    for (i,x) in batch.into_iter().enumerate(){writeln!(log,"SWEEP {i} {x}").unwrap();}
    writeln!(log,"OK {n}").unwrap();
    log.flush().unwrap();
}
fn stage(label:&str) {
    println!("{label}");
    io::stdout().flush().unwrap();
    let mut ack=[0u8;1];
    io::stdin().read_exact(&mut ack).unwrap();
    assert_eq!(ack[0],b'+');
}
pub fn run() {
    let args:Vec<String>=std::env::args().collect();
    let mode=args[1].as_str();
    let memory=mode=="memory";
    let timed=mode=="query";
    assert!(memory || timed || mode=="check");
    assert_eq!(args.len(),if memory{3}else{5});
    assert_eq!(codec133::version(),10507);
    if memory{stage("BASE");}
    let read=timed.then(Instant::now);
    let data=fs::read(&args[2]).unwrap();
    let read_ns=read.map(|t|t.elapsed().as_nanos());
    let bytes=data.len();
    if memory{stage("RAW");}
    let open=timed.then(Instant::now);
    let store=Store::read(black_box(&data)).unwrap();
    let open_ns=open.map(|t|t.elapsed().as_nanos());
    if memory{stage("BOTH");}
    let release=timed.then(Instant::now);
    drop(data);
    let release_ns=release.map(|t|t.elapsed().as_nanos());
    if memory{stage("LIVE");}
    let rows=store.counts().into_iter().sum::<usize>();
    assert_eq!(rows,9_720_000);
    println!("IMAGE {bytes} {} {rows}",store.retained());
    if memory {
        let _=black_box(&store);
        return;
    }
    let work=read_tasks(&args[3]);
    if timed {
        println!("OPEN {} {} {}",read_ns.unwrap(),open_ns.unwrap(),release_ns.unwrap());
        query(&store,&work,args[4].parse().unwrap());
    } else {
        check(&store,&work);
    }
}
