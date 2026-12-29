use super::*;
use crate::expr::order::order;
use crate::model::TermId;
use std::cell::Cell;
use std::panic::{AssertUnwindSafe, catch_unwind};
use triplelight_rdf::{Literal, NamedNode, Term};

mod ordered;

const BASE: u64 = id_tag::IRI << 60;

pub(super) fn id(i: usize) -> TermId {
    TermId(BASE + i as u64)
}

pub(super) fn node(text: &str) -> Term {
    NamedNode::new_unchecked(text).into()
}

pub(super) struct Dict(Vec<Term>, Cell<usize>);

impl Dict {
    pub(super) fn new(terms: Vec<Term>) -> Self {
        Self(terms, Cell::new(0))
    }
    pub(super) fn term(&self, id: TermId) -> &Term {
        &self.0[(id.0 - BASE) as usize]
    }
}

impl Dictionary for Dict {
    fn lookup(&self, _: &Term) -> std::io::Result<Option<TermId>> {
        unreachable!()
    }

    fn resolve(&self, id: TermId) -> std::io::Result<Term> {
        Ok(self.term(id).clone())
    }

    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> std::io::Result<()> {
        self.1.set(self.1.get() + 1);
        let term = self
            .0
            .get((id.0 - BASE) as usize)
            .ok_or_else(|| std::io::Error::other("missing test ID"))?;
        f(term.as_ref());
        Ok(())
    }

    fn with_terms(
        &self,
        ids: &[TermId],
        f: &mut dyn FnMut(usize, TermRef<'_>),
    ) -> std::io::Result<()> {
        assert!(ids.windows(2).all(|w| w[0] < w[1]));
        for (i, &id) in ids.iter().enumerate().rev() {
            self.with_term(id, &mut |t| f(i, t))?;
        }
        Ok(())
    }
}

#[test]
fn prefix_order_and_equal_iris_keep_the_input_ordinal() {
    // N-Triples would place <urn:a0> before <urn:a>.
    let dict = Dict::new(vec![node("urn:a0"), node("urn:a"), node("urn:a")]);
    let input = [0, 2, 1, 0, 2].map(|i| vec![id(i)]);
    for (descending, expected) in [(false, [2, 1, 2, 0, 0]), (true, [0, 0, 2, 1, 2])] {
        let mut rows = input.clone();
        assert_eq!(sort(&dict, &mut rows, &[descending], Some, || {}), Some(3));
        assert_eq!(rows, expected.map(|i| vec![id(i)]));
    }
}

#[test]
fn mixed_directions_match_full_term_order_including_ties() {
    let words = [
        "urn:a0", "urn:z", "urn:a", "urn:%41", "urn:A", "urn:α", "urn:a",
    ];
    let dict = Dict::new(words.into_iter().map(node).collect());
    // Each repeated key has a unique payload, never part of the comparison.
    let input: Vec<Row> = (0..513)
        .map(|i| {
            vec![
                id(i % 7),
                id(i / 7 % 7),
                id((i * 3) % 7),
                id(i / 49 % 7),
                TermId(i as u64),
            ]
        })
        .collect();
    let columns = [2, 3, 0, 1, 0, 1, 2, 3];
    for width in [1, 2, 3, 4, MAX_KEYS] {
        for mask in 0usize..(1 << width.min(4)) {
            let desc: Vec<bool> = (0..width).map(|k| mask & (1 << k) != 0).collect();
            let expected = order(input.len(), &desc, None, |i, k| {
                Some(dict.term(input[i][columns[k]]).clone())
            });
            let mut rows = input.clone();
            dict.1.set(0);
            assert_eq!(
                sort(&dict, &mut rows, &desc, |k| Some(columns[k]), || {}),
                Some(words.len())
            );
            assert_eq!(dict.1.get(), words.len());
            for (actual, i) in rows.iter().zip(expected) {
                assert_eq!(actual, &input[i]);
            }
        }
    }
}

#[test]
fn malformed_or_mixed_payload_declines_before_permutation() {
    for bad in [
        node(""),
        node("relative"),
        node("urn:bad value"),
        node("urn:%"),
        node(&format!("urn:{}", "x".repeat(MAX_IRI_BYTES))),
        Term::Literal(Literal::new_simple_literal("urn:a")),
    ] {
        let dict = Dict::new(vec![node("urn:b"), node("urn:a"), bad]);
        let input = [vec![id(0), id(1)], vec![id(1), id(2)]];
        let mut rows = input.clone();
        assert_eq!(sort(&dict, &mut rows, &[false, true], Some, || {}), None);
        assert_eq!(rows, input);
    }
    let mut remaining = 9;
    assert_eq!(
        iri(node("urn:x").as_ref(), &mut remaining).as_deref(),
        Some("urn:x")
    );
    assert!(iri(node("urn:y").as_ref(), &mut remaining).is_none());
}

#[test]
fn unsuitable_keys_never_touch_the_dictionary() {
    let dict = Dict::new(vec![]);
    for tag in [
        0,
        id_tag::BLANK_NODE,
        id_tag::LITERAL,
        id_tag::DELTA,
        id_tag::SCRATCH,
        id_tag::INLINE_INT,
    ] {
        let input = [vec![id(0)], vec![TermId(tag << 60)]];
        let mut rows = input.clone();
        assert_eq!(sort(&dict, &mut rows, &[false], Some, || {}), None);
        assert_eq!(rows, input);
    }
    let mut rows = [vec![id(0)], vec![id(1)]];
    assert_eq!(sort(&dict, &mut rows, &[], Some, || {}), None);
    assert_eq!(
        sort(&dict, &mut rows, &[false; MAX_KEYS + 1], |_| Some(0), || {}),
        None
    );
    assert_eq!(sort(&dict, &mut rows, &[false], |_| None, || {}), None);
    assert_eq!(sort(&dict, &mut rows, &[false], |_| Some(1), || {}), None);
    assert_eq!(dict.1.get(), 0);
}

#[test]
fn too_many_distinct_ids_declines_without_code_wraparound() {
    let dict = Dict::new(vec![]);
    let mut rows: Vec<Row> = (0..=usize::from(u16::MAX) + 1)
        .map(|i| vec![id(i)])
        .collect();
    assert_eq!(sort(&dict, &mut rows, &[false], Some, || {}), None);
    assert_eq!(dict.1.get(), 0);
}

#[test]
fn cancellation_while_building_keys_propagates() {
    let dict = Dict::new(vec![node("urn:z"), node("urn:a")]);
    let input: Vec<Row> = (0..4096).map(|i| vec![id(i % 2)]).collect();
    let mut rows = input.clone();
    let polls = Cell::new(0);
    let result = catch_unwind(AssertUnwindSafe(|| {
        sort(&dict, &mut rows, &[false], Some, || {
            polls.set(polls.get() + 1);
            assert!(polls.get() < 4, "cancel");
        })
    }));
    assert!(result.is_err());
    assert_eq!(polls.get(), 4);
    assert_eq!(dict.1.get(), 0);
    assert_eq!(rows, input);
}

#[test]
#[should_panic(expected = "cancel comparison")]
fn cancellation_inside_the_comparison_loop_propagates() {
    let mut order: Vec<_> = (0..8192).rev().collect();
    let polled = Cell::new(false);
    checked_sort(&mut order, &|| {
        assert!(!polled.replace(true), "cancel comparison")
    });
}

#[test]
fn one_long_cycle_moves_every_row_and_polls_during_swaps() {
    let n = 4096;
    let mut rows: Vec<Row> = (0..n).map(|i| vec![id(i)]).collect();
    let mut order: Vec<Entry> = (0..n).map(|i| ([0; MAX_KEYS], (i + 1) % n)).collect();
    let polls = Cell::new(0);
    permute(&mut rows, &mut order, &|| polls.set(polls.get() + 1));
    assert!(polls.get() > n.div_ceil(1024) + 1);
    for (i, row) in rows.iter().enumerate() {
        assert_eq!(row[0], id((i + 1) % n));
    }
}

#[test]
fn batched_reads_use_positions_and_validate_the_last_block() {
    let n = 2 * BLOCK + 1;
    let mut dict = Dict::new((0..n).map(|i| node(&format!("urn:{i:05}"))).collect());
    let input: Vec<Row> = (0..n).rev().map(|i| vec![id(i)]).collect();
    let mut rows = input.clone();
    assert_eq!(sort(&dict, &mut rows, &[false], Some, || {}), Some(n));
    assert!(rows.iter().eq(input.iter().rev()));
    assert_eq!(dict.1.get(), n);
    dict.0[n - 1] = node("bad");
    let mut rows = input.clone();
    assert_eq!(sort(&dict, &mut rows, &[false], Some, || {}), None);
    assert_eq!(rows, input);
}

#[test]
fn a_storage_failure_after_partial_delivery_aborts_the_query() {
    let dict = Dict::new((0..BLOCK).map(|i| node(&format!("urn:{i}"))).collect());
    let input: Vec<Row> = (0..=BLOCK).rev().map(|i| vec![id(i)]).collect();
    let mut rows = input.clone();
    let result = catch_unwind(AssertUnwindSafe(|| {
        sort(&dict, &mut rows, &[false], Some, || {})
    }));
    assert!(result.unwrap_err().is::<crate::StorageFailure>());
    assert_eq!(dict.1.get(), BLOCK + 1);
    assert_eq!(rows, input);
}
