//! Launch only with rustc --test. Tiny in-memory stand-ins isolate the binary
//! boundary from dependency builds and prevent opening any real snapshot.
use super::{Case, GRAPH, Hit, IRI, Links, ORIENT, Relation, bad};
use std::io::Result;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct TermId(pub u64);
pub mod id_tag {
    pub const IRI: u64 = 1;
    pub fn of(id: super::TermId) -> u64 {
        id.0 >> 60
    }
}
#[derive(Clone, Copy, Debug)]
pub enum Perm {
    Pos,
    Pso,
    Spo,
}
pub mod disk_index {
    pub fn set_cache_budget_mb(_: usize) -> std::io::Result<()> {
        Ok(())
    }
}
#[derive(Debug, Eq, PartialEq)]
pub struct NamedNode(String);
impl NamedNode {
    pub fn new(k: &str) -> Result<Self> {
        Ok(Self(k.to_owned()))
    }
    pub fn as_str(&self) -> &str {
        &self.0
    }
}
#[derive(Debug, Eq, PartialEq)]
pub enum Term {
    NamedNode(NamedNode),
    Unknown,
}
impl std::fmt::Display for Term {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::NamedNode(n) => write!(f, "<{}>", n.0),
            Self::Unknown => write!(f, "_x"),
        }
    }
}

pub struct Sha256;
impl Sha256 {
    pub fn new() -> Self {
        Self
    }
    pub fn update(&mut self, _: [u8; 8]) {}
    pub fn finalize(self) -> [u8; 32] {
        [0u8; 32]
    }
}
pub struct Batch {
    pub cols: [Vec<TermId>; 3],
}
impl Batch {
    pub fn len(&self) -> usize {
        self.cols[0].len()
    }
}
pub struct DiskSnapshot;
const TAG: u64 = 1 << 60;
impl DiskSnapshot {
    pub fn open(_: std::path::PathBuf) -> Result<Self> {
        Err(bad("disabled"))
    }
    pub fn lookup(&self, t: &Term) -> Result<Option<TermId>> {
        Ok((1..=6)
            .map(|n| TermId(n + TAG))
            .find(|&x| self.resolve(x).unwrap() == *t))
    }
    pub fn resolve(&self, id: TermId) -> Result<Term> {
        let name = match id.0 - TAG {
            1 => IRI[0],
            2 => IRI[1],
            3 => "urn:c",
            4 => "urn:x",
            5 => "urn:y",
            6 => "urn:z",
            _ => return Ok(Term::Unknown),
        };
        Ok(Term::NamedNode(NamedNode::new(name)?))
    }
    pub fn iri_ids_in_text_order(&self) -> bool {
        true
    }
    pub fn count(&self, _: Perm, prefix: &[TermId]) -> Result<u64> {
        Ok(match prefix.len() {
            0 => GRAPH,
            1 | 2 => 3,
            3 => 1,
            _ => 0,
        })
    }
    pub fn scan(&self, order: Perm, prefix: &[TermId]) -> Vec<Result<Batch>> {
        let mut batches = Vec::new();
        for k in 4..=6 {
            let mut row = [prefix[0], TermId(TAG + 3), TermId(TAG + k)];
            if matches!(order, Perm::Pso) {
                row.swap(1, 2)
            }
            batches.push(Ok(Batch {
                cols: row.map(|v| vec![v]),
            }));
        }
        batches
    }
}

fn built(edges: &[(u64, u64)]) -> Relation {
    let mut v = edges.to_vec();
    let mut r = Relation::new(v.len()).unwrap();
    v.sort_unstable_by_key(|&(s, c)| (c, s));
    for &(s, c) in &v {
        r.pos(c, s).unwrap()
    }
    v.sort_unstable();
    for &(s, c) in &v {
        r.pso(s, c).unwrap()
    }
    r.complete().unwrap();
    r
}

fn tiny(mask: u32) -> Vec<(u64, u64)> {
    (0..6)
        .filter(|i| mask & (1 << i) != 0)
        .map(|i| ((i / 2) + 1, (i % 2) + 10))
        .collect()
}

#[test]
fn every_nonempty_three_by_two_pair() {
    for left in 1..64 {
        for right in 1..64 {
            let graph = [tiny(left), tiny(right)];
            let tables = [built(&graph[0]), built(&graph[1])];
            let zip = Links::build(&tables).unwrap();
            for (q, first) in ORIENT {
                // Direct loops materialize at most 18 rows for this test.
                let mut flat = Vec::new();
                for &(s, c) in &graph[q * first] {
                    for &(t, d) in &graph[q * (1 - first)] {
                        if c == d {
                            flat.push(if first == 0 { [s, c, t] } else { [t, c, s] })
                        }
                    }
                }
                assert_eq!(zip.totals[q], flat.len() as u128);
                let path = zip.path(&tables, q, first);
                assert_eq!(path.wrap().unwrap(), None);
                let cases = (0..=flat.len() + 1)
                    .rev()
                    .map(|offset| Case {
                        q,
                        offset: offset as u128,
                        limit: 3,
                    })
                    .collect::<Vec<_>>();
                let mut hits = Vec::new();
                path.sample(&cases, &mut hits).unwrap();
                hits.sort_unstable_by_key(|h| (h.case, h.row));
                let mut take = hits.into_iter();
                for (i, c) in cases.iter().enumerate() {
                    for (row, &triple) in flat
                        .iter()
                        .skip(c.offset as usize)
                        .take(c.limit)
                        .enumerate()
                    {
                        let h = take.next().unwrap();
                        assert_eq!(
                            (h.case, h.first, h.row, h.projected),
                            (i, first, row, triple)
                        );
                    }
                }
                assert!(take.next().is_none());
            }
        }
    }
}

#[test]
fn reject_cross_order_damage() {
    let mut r = Relation::new(2).unwrap();
    r.pos(3, 4).unwrap();
    assert!(r.pos(3, 4).is_err());
    r.pos(4, 7).unwrap();
    assert!(r.pso(4, 8).is_err());
    assert!(r.pso(5, 3).is_err());
    let mut r = Relation::new(2).unwrap();
    r.pos(2, 2).unwrap();
    r.pos(3, 1).unwrap();
    r.pso(2, 2).unwrap();
    assert!(r.pso(1, 3).is_err());
    assert!(r.complete().is_err());
}

#[test]
fn exact_wrap_and_duplicate_requests() {
    let p = (1..=32).map(|s| (s, 100)).collect::<Vec<_>>();
    let tables = [built(&p), built(&p)];
    let zip = Links::build(&tables).unwrap();
    for (q, first) in ORIENT {
        let path = zip.path(&tables, q, first);
        let case = path.wrap().unwrap().unwrap();
        assert_eq!(case.offset, 509);
        let mut hits = Vec::new();
        path.sample(&[case, case], &mut hits).unwrap();
        assert_eq!(hits.len(), 254);
        for (k, pair) in hits.chunks_exact(2).enumerate() {
            assert_eq!(pair[0].projected, pair[1].projected);
            assert_eq!(pair[0].outer_ordinal, (509 + k) / 32);
            assert_eq!(pair[0].local, (509 + k) as u32 % 32);
        }
    }
}

#[test]
fn request_bounds() {
    assert!(Case::parse("155 9223372036854775807 128").is_ok());
    for text in [
        "",
        "156 0 1",
        "155 -1 2",
        "155 0 0",
        "155 1 129",
        "158 2 1 2",
        "158 9223372036854775808 3",
    ] {
        assert!(Case::parse(text).is_err());
    }
}

#[test]
fn storage_shape_and_term_checks() {
    let db = DiskSnapshot;
    let p = [
        super::predicate(&db, IRI[0]).unwrap(),
        super::predicate(&db, IRI[1]).unwrap(),
    ];
    let mut out = Vec::new();
    let mut r = super::load(&db, p[0], 3, &mut out).unwrap();
    assert_eq!(r.rows(), 3);
    assert!(super::read(&db, p[0], Perm::Spo, &mut r).is_err());
    let cases = [Case {
        q: 0,
        offset: 1,
        limit: 1,
    }];
    let hits = [Hit {
        projected: [TAG + 4, TAG + 3, TAG + 5],
        row: 0,
        case: 0,
        first: 0,
        outer_ordinal: 0,
        inner_begin: 0,
        degree: 3,
        local: 1,
    }];
    super::verify(&db, p, &cases, &hits, &mut out).unwrap();
    assert!(String::from_utf8(out).unwrap().ends_with("V\t5\t2\t1\n"));
}
