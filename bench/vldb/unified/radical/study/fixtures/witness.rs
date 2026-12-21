//! Check one ordered positive query against independent physical-row
//! shortest paths, with both literal and boundary-jumping head searches.
#[path = "../../../contract.rs"]
pub mod contract;
#[path = "../../mod.rs"]
pub mod radical;
#[path = "../../selection.rs"]
mod selection;
#[path = "../triples.rs"]
mod triples;
use contract::{Index, Triple, Work};
use radical::{
    reach::{
        ordered::{Advance, Endpoint, Proof},
        Failure, DEFAULT_BUDGET,
    },
    Relation,
};
use std::{collections::VecDeque, io};

struct Demand {
    p: u64,
    left: Vec<Endpoint>,
    right: Vec<Endpoint>,
    distance: Vec<Vec<usize>>,
}

impl Demand {
    fn sample(rows: &[Triple], p: u64) -> Self {
        let n = rows.iter().filter(|e| e[1] == p).count();
        assert!(n > 0);
        let mut left = Vec::new();
        let mut right = Vec::new();
        for (at, &[s, _, o]) in rows.iter().filter(|e| e[1] == p).enumerate() {
            while left.len() < 16 && left.len() * n / 16 == at {
                let i = left.len() as u64;
                left.push((s, 1 + i % 3));
                right.push((o, 1 + i % 5));
            }
        }
        left.push(left[0]);
        right.push(right[0]);
        left.sort_unstable();
        right.sort_unstable();
        println!("predicate={p} predicate_edges={n}");
        let mut request = Self {
            p,
            left,
            right,
            distance: vec![vec![0; 17]; 17],
        };
        request.physical(rows);
        request
    }

    /// A fresh directed breadth-first search on raw SPO for each source.
    /// Record target hits before suppressing a revisit to the seed.
    fn physical(&mut self, rows: &[Triple]) {
        let mut seen = vec![0u8; rows.len()];
        let mut queue = VecDeque::new();
        let mut scanned = 0u64;
        let mut count = 0u128;
        let mut pairs = 0;
        let offset = |x| rows.partition_point(|r| [r[0], r[1]] < [x, self.p]);
        for (i, &(source, a)) in self.left.iter().enumerate() {
            let first = offset(source);
            let epoch = 1 + i as u8;
            seen[first] = epoch;
            queue.push_back((first, 1));
            while let Some((start, depth)) = queue.pop_front() {
                for &[s, p, o] in &rows[start..] {
                    if [s, p] != [rows[start][0], self.p] {
                        break;
                    }
                    scanned += 1;
                    let k = self.right.partition_point(|x| x.0 < o);
                    for (j, &(t, b)) in self.right.iter().enumerate().skip(k) {
                        if t != o {
                            break;
                        }
                        if self.distance[i][j] == 0 {
                            self.distance[i][j] = depth;
                            count += u128::from(a) * u128::from(b);
                            pairs += 1;
                        }
                    }
                    let v = offset(o);
                    if v < rows.len() && seen[v] != epoch && [rows[v][0], rows[v][1]] == [o, self.p]
                    {
                        seen[v] = epoch;
                        queue.push_back((v, depth + 1));
                    }
                }
            }
        }
        println!("positive={count} pairs={pairs} oracle_scanned={scanned}");
    }

    fn verify(&self, proof: &Proof, rows: &[Triple]) {
        assert_eq!(proof.sources(), self.left);
        assert_eq!(proof.targets(), self.right);
        let mut answer = 0;
        let mut order = None;
        let mut path = vec![];
        let mut pairs = 0;
        assert!(proof.visit_pairs(|i, j, witness| {
            assert!(order.is_none_or(|prev| prev < (i, j)));
            order = Some((i, j));
            assert!(self.distance[i][j] > 0);
            let (s, a) = self.left[i];
            let (o, b) = self.right[j];
            path.clear();
            assert!(witness.path(i, j, &mut path));
            assert_eq!(path.len(), self.distance[i][j] + 1);
            assert_eq!(path.first(), Some(&s));
            assert_eq!(path.last(), Some(&o));
            for xy in path.windows(2) {
                assert!(rows.binary_search(&[xy[0], self.p, xy[1]]).is_ok());
            }
            answer += u128::from(a) * u128::from(b);
            pairs += 1;
            true
        }));
        assert_eq!(answer, proof.count());
        assert_eq!(
            pairs,
            self.distance.iter().flatten().filter(|&&x| x != 0).count()
        );
    }

    fn probe(&self, mode: Advance, tag: &str, db: &Relation, rows: &[Triple]) -> Option<Proof> {
        let mut w = Work::default();
        let result = mode.solve(db, self.p, &self.left, &self.right, DEFAULT_BUDGET, &mut w);
        assert_eq!(w.decoded, 0);
        println!(
            "{tag}_read={} {tag}_sort={} {tag}_buffer={}",
            w.read_bytes, w.sorted, w.buffered
        );
        match result {
            Ok(proof) => {
                self.verify(&proof, rows);
                let m = proof.metrics();
                let s = &m.search;
                let f = &s.exploration;
                println!("{tag}_accepted=1 {tag}_bound={} {tag}_sources={} {tag}_targets={} {tag}_matches={} {tag}_links={} {tag}_scheduled={} {tag}_expanded={} {tag}_probes={} {tag}_transitions={} {tag}_jumps={} {tag}_count={}",
                    m.allocation_bound,m.subject_classes,m.object_classes,proof.witnesses().len(),m.links,s.scheduled,s.expanded,f.probes,f.transitions,f.jumps,proof.count());
                if let Some(c) = &m.reuse {
                    println!("memo_heads={} memo_slots={} memo_ranges={} memo_objects={} memo_successors={} memo_skipped={} memo_hops={}",c.heads,c.slots,c.ranges,c.objects,c.successors,c.skipped,c.hops);
                }
                Some(proof)
            }
            Err(Failure::Budget { bound, .. }) => {
                println!("{tag}_accepted=0 {tag}_bound={bound}");
                None
            }
            Err(Failure::Overflow) => panic!("unexpected overflow"),
        }
    }
}

fn compare(a: &Proof, b: &Proof) {
    assert_eq!(a.witnesses().len(), b.witnesses().len());
    let (mut x, mut y) = (vec![], vec![]);
    for (u, v) in a.witnesses().zip(b.witnesses()) {
        let (s, t) = u.rectangle();
        assert_eq!((s.clone(), t.clone()), v.rectangle());
        assert_eq!(u.terminal_head(), v.terminal_head());
        x.clear();
        y.clear();
        assert!(u.path(s.start, t.start, &mut x));
        assert!(v.path(s.start, t.start, &mut y));
        assert_eq!(x, y);
    }
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let [layout, shape, input, extra @ ..] = args.as_slice() else {
        return Err(io::Error::other(
            "LAYOUT SHAPE N | LAYOUT file SPO.bin [IMAGE [P]]",
        ));
    };
    let shared = layout.strip_prefix("shared-");
    let layout = shared.unwrap_or(layout);
    let mut rows = triples::load(shape, input)?;
    rows.dedup();
    let image = if let Some(path) = extra.first() {
        std::fs::read(path)?
    } else {
        let db = selection::parse(layout).ok_or_else(|| io::Error::other("layout"))?(&rows);
        let mut bytes = vec![];
        db.write(&mut bytes)?;
        bytes
    };
    let db = Relation::open(&image)?;
    let size = db.size();
    assert_eq!(
        size.payload + size.navigation + size.replicas + size.framing,
        image.len() as u64
    );
    assert_eq!(
        db.count([0, 1, 2], &[], &mut Work::default()),
        rows.len() as u64
    );
    println!(
        "bytes={} n={} period={} limit={DEFAULT_BUDGET}",
        image.len(),
        rows.len(),
        db.stride().unwrap_or(1)
    );
    drop(image);
    let p = match extra.get(1) {
        Some(value) => value.parse().map_err(io::Error::other)?,
        None => rows[0][1],
    };
    let request = Demand::sample(&rows, p);
    let a = request.probe(Advance::Every, "each", &db, &rows);
    let b = if shared.is_some() {
        request.probe(Advance::Shared, "memo", &db, &rows)
    } else {
        request.probe(Advance::Certified, "jump", &db, &rows)
    };
    if let (Some(literal), Some(alternative)) = (a, b) {
        compare(&literal, &alternative);
    }
    println!("verified=1");
    Ok(())
}
