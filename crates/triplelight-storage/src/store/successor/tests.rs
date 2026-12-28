//! Exact probes through edited RDF terms and the read-error boundary.
use super::bounded_seek;
use crate::model::Change;
use crate::model::{Perm, TermId, TripleBatch};
use crate::storage::{Dictionary, MemorySnapshot, Snapshot, StorageError};
use crate::store::{Overlay, key};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
use triplelight_rdf::{NamedNode, Triple};
use triplelight_rdf::{Term, TermRef};

type Row = [TermId; 3];
const POS: Perm = Perm::Pos;
const P: TermId = TermId(7);

#[derive(Default)]
struct Base {
    rows: Vec<Row>,
    order: Option<Perm>,
    seeks: AtomicUsize,
    counts: AtomicUsize,
    fail_seek: Option<TermId>,
    fail_count: Option<TermId>,
}

impl Base {
    fn new(rows: &[Row]) -> Self {
        Self {
            rows: rows.to_vec(),
            ..Self::default()
        }
    }

    fn calls(&self) -> (usize, usize) {
        (self.seeks.load(Relaxed), self.counts.load(Relaxed))
    }
}

impl Dictionary for Base {
    fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> {
        unreachable!()
    }
    fn resolve(&self, _: TermId) -> Result<Term, StorageError> {
        unreachable!()
    }
    fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        unreachable!()
    }
}

impl Snapshot for Base {
    fn scan<'a>(
        &'a self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        panic!("a component seek must not need a scan")
    }

    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        assert_eq!(perm, self.order.unwrap_or(POS));
        self.seeks.fetch_add(1, Relaxed);
        if self.fail_seek == Some(target) {
            return Err(StorageError::other("seek"));
        }
        let k = prefix.len();
        Ok(self
            .rows
            .iter()
            .find(|r| r.starts_with(prefix) && r[k] >= target)
            .map(|r| r[k]))
    }

    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        assert_eq!(perm, self.order.unwrap_or(POS));
        self.counts.fetch_add(1, Relaxed);
        if self.fail_count.is_some() && self.fail_count.as_ref() == prefix.last() {
            return Err(StorageError::other("count"));
        }
        Ok(self.rows.iter().filter(|r| r.starts_with(prefix)).count() as u64)
    }
}

fn row(y: u64, x: u64) -> Row {
    [P, TermId(y), TermId(x)]
}

#[test]
fn only_ambiguous_group_visibility_requires_a_count() {
    let deleted = row(5, 1);
    let mut b = Base::new(&[row(3, 1), deleted, row(5, 3)]);
    b.fail_count = Some(TermId(3));
    assert_eq!(
        bounded_seek(&b, &[], &[deleted], POS, &[P], TermId(1)).unwrap(),
        Some(TermId(3))
    );
    assert_eq!(b.calls(), (1, 0)); // no deletion under component 3
    b.fail_count = Some(TermId(5));
    let err = bounded_seek(&b, &[], &[deleted], POS, &[P], TermId(5)).unwrap_err();
    assert_eq!(err.to_string(), "count");
    b.fail_count = None;
    assert_eq!(
        bounded_seek(&b, &[], &[deleted], POS, &[P], TermId(5)).unwrap(),
        Some(TermId(5))
    );
    assert_eq!(b.calls(), (3, 2)); // sibling 3 still witnesses component 5

    let key = [P, TermId(5)];
    b.fail_count = Some(TermId(1));
    assert_eq!(
        bounded_seek(&b, &[], &[deleted], POS, &key, TermId(1)).unwrap(),
        Some(TermId(3))
    );
    assert_eq!(b.calls(), (5, 2)); // at depth two, the deleted full row is unique
    b.fail_seek = Some(TermId(2));
    assert_eq!(
        bounded_seek(&b, &[], &[deleted], POS, &key, TermId(1))
            .unwrap_err()
            .to_string(),
        "seek"
    );
    assert_eq!(b.calls(), (7, 2));
    // The very first seek remains observable, even at an exact insertion.
    let early = [row(2, 5)];
    assert_eq!(
        bounded_seek(&b, &early, &[deleted], POS, &[P], TermId(2))
            .unwrap_err()
            .to_string(),
        "seek"
    );
    b.fail_seek = None;
    b.fail_count = Some(TermId(3));
    assert_eq!(
        bounded_seek(&b, &early, &[deleted], POS, &[P], TermId(2)).unwrap(),
        Some(TermId(2))
    );
    assert_eq!(b.calls(), (9, 2));
}

#[test]
fn pos_seeks_keep_distinct_integer_spellings_across_an_edit() {
    use std::collections::{BTreeMap, BTreeSet};
    use triplelight_rdf::Literal;
    let iri = |s: &str| NamedNode::new(format!("urn:wal:{s}")).unwrap();
    let integer = NamedNode::new("http://www.w3.org/2001/XMLSchema#integer").unwrap();
    let literal = |v: &str| Literal::new_typed_literal(v.to_owned(), integer.clone());
    let row = |s: &str, p: &str, v: &str| Triple::new(iri(s), iri(p), literal(v));
    let before = [("s0", "01"), ("s1", "01"), ("s2", "1"), ("s3", "001")];
    let after = [("s1", "01"), ("s2", "1"), ("s4", "+1")];
    let witnesses = [("w0", "01"), ("w1", "1"), ("w2", "001"), ("w3", "+1")];
    let base = MemorySnapshot::from_triples(
        before
            .iter()
            .map(|&(s, v)| row(s, "p", v))
            .chain(witnesses.iter().map(|&(s, v)| row(s, "q", v))),
    );
    let old = Overlay::from_base(Arc::new(base));
    let (new, n) = old
        .with_changes(&[
            (Change::Delete, row("s0", "p", "01")),
            (Change::Delete, row("s3", "p", "001")),
            (Change::Insert, row("s4", "p", "+1")),
        ])
        .unwrap();
    assert_eq!(n, 3);
    let check = |view: &Overlay, wanted: &[(&str, &str)]| {
        let named = |s: &str| view.lookup(&iri(s).into()).unwrap().unwrap();
        let number = |v: &str| view.lookup(&literal(v).into()).unwrap().unwrap();
        let all: BTreeSet<_> = witnesses.iter().map(|&(_, v)| number(v)).collect();
        assert_eq!(all.len(), 4);
        for &(_, v) in &witnesses {
            assert_eq!(view.resolve(number(v)).unwrap(), Term::Literal(literal(v)));
        }
        let p = named("p");
        let mut expected = BTreeMap::<TermId, Vec<TermId>>::new();
        for &(s, v) in wanted {
            expected.entry(number(v)).or_default().push(named(s));
        }
        let mut seek = view.probe(Perm::Pos);
        let mut outer = TermId(0);
        for (value, mut subjects) in expected {
            assert_eq!(seek.seek(&[p], outer).unwrap(), Some(value));
            subjects.sort_unstable();
            let mut inner = TermId(0);
            for subject in subjects {
                assert_eq!(seek.seek(&[p, value], inner).unwrap(), Some(subject));
                inner = TermId(subject.0.checked_add(1).unwrap());
            }
            assert_eq!(seek.seek(&[p, value], inner).unwrap(), None);
            outer = TermId(value.0.checked_add(1).unwrap());
        }
        assert_eq!(seek.seek(&[p], outer).unwrap(), None);
    };
    check(&new, &after);
    check(&old, &before);
}

#[test]
fn stopping_at_an_insertion_does_not_probe_a_hidden_suffix() {
    let base = [row(7, 1), row(8, 2)];
    let mut b = Base::new(&base);
    b.fail_seek = Some(TermId(8));
    let insert = [row(7, 3)];
    assert_eq!(
        bounded_seek(&b, &insert, &base, POS, &[P], TermId(5)).unwrap(),
        Some(TermId(7))
    );
    assert_eq!(b.calls(), (1, 0));
    assert_eq!(
        bounded_seek(&b, &[], &base, POS, &[P], TermId(5))
            .unwrap_err()
            .to_string(),
        "seek"
    );
}

#[test]
fn edited_prefixes_match_a_set_in_every_order() {
    // Four states per triple cover absent, added, kept, and deleted.
    let rows = [
        [1, 2, 3],
        [1, 2, 4],
        [1, 2, u64::MAX],
        [1, 5, 4],
        [u64::MAX, 2, 4],
    ];
    for perm in Perm::ALL {
        let mut rows = rows.map(|r| key(perm, r.map(TermId)));
        rows.sort();
        for states in 0..4_usize.pow(rows.len() as u32) {
            let mut base = Base {
                order: Some(perm),
                ..Base::default()
            };
            let mut added = Vec::new();
            let mut removed = Vec::new();
            let mut visible = Vec::new();
            for (i, &r) in rows.iter().enumerate() {
                match (states >> (2 * i)) & 3 {
                    1 => {
                        added.push(r);
                        visible.push(r);
                    }
                    2 => {
                        base.rows.push(r);
                        visible.push(r);
                    }
                    3 => {
                        base.rows.push(r);
                        removed.push(r);
                    }
                    _ => {}
                }
            }
            for r in &rows {
                for k in 0..3 {
                    let prefix = &r[..k];
                    for target in [
                        TermId(0),
                        r[k],
                        TermId(r[k].0.saturating_add(1)),
                        TermId(u64::MAX),
                    ] {
                        let expect = visible
                            .iter()
                            .find(|x| x.starts_with(prefix) && x[k] >= target)
                            .map(|x| x[k]);
                        let actual =
                            bounded_seek(&base, &added, &removed, perm, prefix, target).unwrap();
                        assert_eq!(actual, expect, "{states} {perm:?} {prefix:?} {target:?}");
                    }
                }
            }
        }
    }
}

#[test]
fn stored_named_graph_and_default_keep_their_own_witnesses() {
    use crate::model::{DatasetChange, GraphTarget};
    let iri = |name: &str| NamedNode::new(format!("urn:seek:{name}")).unwrap();
    let edge = |s: &str, v: &str| Triple::new(iri(s), iri("p"), iri(v));
    let base = Arc::new(MemorySnapshot::from_triples([
        edge("g", "a"),
        edge("u", "b"),
        edge("v", "b"),
    ]));
    let graph = base.lookup(&iri("g").into()).unwrap().unwrap();
    let old = Overlay::from_dataset_base(base.clone(), vec![(graph, base)]);
    let op = |a, s: &str, v: &str| DatasetChange::Quad(GraphTarget::Named(iri("g")), a, edge(s, v));
    let (new, _) = old
        .with_dataset_changes(&[
            op(Change::Delete, "g", "a"),
            op(Change::Delete, "u", "b"),
            op(Change::Insert, "w", "a"),
            op(Change::Delete, "w", "a"),
            op(Change::Insert, "w", "a"),
        ])
        .unwrap();
    let id = |v: &str| new.lookup(&iri(v).into()).unwrap().unwrap();
    let before = [
        [graph, id("p"), id("a")],
        [id("u"), id("p"), id("b")],
        [id("v"), id("p"), id("b")],
    ];
    let after = [[id("v"), id("p"), id("b")], [id("w"), id("p"), id("a")]];
    use triplelight_core::storage::DatasetView;
    let check = |view: &dyn Snapshot, expected: &[Row]| {
        for perm in Perm::ALL {
            let mut rows: Vec<_> = expected.iter().map(|&r| key(perm, r)).collect();
            rows.sort();
            assert_eq!(view.count(perm, &[]).unwrap(), rows.len() as u64);
            for &r in before.iter().chain(&after) {
                let r = key(perm, r);
                for k in 0..3 {
                    for t in [TermId(0), r[k], TermId(u64::MAX)] {
                        let want = rows
                            .iter()
                            .find(|x| x.starts_with(&r[..k]) && x[k] >= t)
                            .map(|x| x[k]);
                        assert_eq!(view.seek(perm, &r[..k], t).unwrap(), want);
                    }
                }
            }
        }
    };
    check(old.graph(graph).unwrap().unwrap(), &before);
    check(new.graph(graph).unwrap().unwrap(), &after);
    check(&new, &before);
}
