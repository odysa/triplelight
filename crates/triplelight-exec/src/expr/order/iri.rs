//! Ascending IRI top-k for dictionaries sorted by N-Triples spelling.
//!
//! Let w be the lexically last of the k smallest (ID, position) pairs.
//! An excluded IRI lexically before w can only be a proper prefix of w:
//! otherwise the first differing byte would have put it before w in the
//! dictionary as well. At that prefix the next byte of w must sort before
//! the closing '>'. Probe just those prefixes and repair the provisional k.
use crate::id_hash::IdMap;
use crate::model::{TermId, id_tag};
use crate::storage::Dictionary;
use crate::storage_failure;
use std::collections::BinaryHeap;
use triplelight_rdf::{NamedNode, Term};

fn retain<T: Ord>(heap: &mut BinaryHeap<T>, top: usize, item: T) {
    if heap.len() < top {
        heap.push(item);
    } else if &item < heap.peek().unwrap() {
        *heap.peek_mut().unwrap() = item;
    }
}

/// The selector skips rows outside the cutoff tie. Both scans visit rows
/// in input order, and carry the original position to preserve all ties.
pub(super) fn ascending(
    dict: &(impl Dictionary + ?Sized),
    rows: usize,
    top: usize,
    id: impl Fn(usize) -> Option<TermId>,
    check: &mut impl FnMut(),
) -> Option<Vec<usize>> {
    if !dict.iri_ids_in_text_order() {
        return None;
    }
    let mut heap = BinaryHeap::with_capacity(top);
    for i in 0..rows {
        if i.is_multiple_of(4096) {
            check();
        }
        let Some(key) = id(i) else { continue };
        if id_tag::of(key) != id_tag::IRI {
            return None;
        }
        retain(&mut heap, top, (key, i));
    }
    let last = *heap.peek()?;
    let mut winners = Vec::with_capacity(2 * top);
    for (key, i) in heap {
        let Term::NamedNode(iri) = dict.resolve(key).unwrap_or_else(|e| storage_failure(e)) else {
            return None;
        };
        winners.push((iri, i));
    }
    let worst = winners.iter().map(|(iri, _)| iri.as_str()).max()?;
    if worst.len() > 1024 {
        return None;
    }
    let mut suspect = IdMap::default();
    let mut probes = 0;
    for (len, byte) in worst.bytes().enumerate() {
        // A byte below '>' always starts a UTF-8 code point.
        if byte >= b'>' {
            continue;
        }
        probes += 1;
        if probes > 64 {
            return None;
        }
        let prefix = NamedNode::new_unchecked(&worst[..len]).into();
        if let Some(key) = dict.lookup(&prefix).unwrap_or_else(|e| storage_failure(e))
            && key >= last.0
        {
            suspect.insert(key, len);
        }
    }
    if !suspect.is_empty() {
        // Prefixes of one string sort by length. Only omitted positions
        // qualify, including later copies of the largest retained ID.
        let mut repair = BinaryHeap::with_capacity(top);
        for i in 0..rows {
            if i.is_multiple_of(4096) {
                check();
            }
            if let Some(key) = id(i)
                && (key, i) > last
                && let Some(&len) = suspect.get(&key)
            {
                retain(&mut repair, top, (len, i));
            }
        }
        let text = worst.to_owned();
        for (len, i) in repair {
            winners.push((NamedNode::new_unchecked(&text[..len]), i));
        }
    }
    winners.sort_unstable_by(|(a, i), (b, j)| a.as_str().cmp(b.as_str()).then(i.cmp(j)));
    Some(winners.into_iter().take(top).map(|(_, i)| i).collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::expr::order::ranked_top;
    use std::cell::Cell;
    use triplelight_rdf::{Literal, TermRef};

    const BASE: u64 = id_tag::IRI << 60;
    struct Dict {
        keys: Vec<String>,
        reads: Cell<usize>,
    }
    impl Dict {
        fn new(keys: impl Iterator<Item = String>) -> Self {
            let mut keys: Vec<_> = keys.map(|s| format!("<{s}>")).collect();
            keys.sort();
            keys.dedup();
            Dict {
                keys,
                reads: Cell::new(0),
            }
        }
        fn text(&self, id: TermId) -> &str {
            let key = &self.keys[(id.0 - BASE) as usize];
            &key[1..key.len() - 1]
        }
    }
    impl Dictionary for Dict {
        fn iri_ids_in_text_order(&self) -> bool {
            true
        }
        fn lookup(&self, term: &Term) -> std::io::Result<Option<TermId>> {
            Ok(self
                .keys
                .binary_search(&term.to_string())
                .ok()
                .map(|i| TermId(BASE + i as u64)))
        }
        fn resolve(&self, id: TermId) -> std::io::Result<Term> {
            self.reads.set(self.reads.get() + 1);
            Ok(NamedNode::new_unchecked(self.text(id)).into())
        }
        fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> std::io::Result<()> {
            unreachable!()
        }
    }

    #[test]
    fn later_copies_of_the_boundary_id_can_replace_the_longer_name() {
        let dict = Dict::new(["urn:a", "urn:a0"].into_iter().map(str::to_owned));
        let keys = [
            TermId(BASE),
            TermId(BASE + 1),
            TermId(BASE + 1),
            TermId(BASE + 1),
        ];
        assert_eq!(dict.text(keys[0]), "urn:a0");
        let result = ascending(&dict, 4, 2, |i| Some(keys[i]), &mut || {});
        assert_eq!(result, Some(vec![1, 2]));
        assert_eq!(dict.reads.get(), 2);
    }

    #[test]
    fn lexical_top_matches_stable_sort_for_prefixes_and_cutoff_ties() {
        let dict = Dict::new(
            (0..2500)
                .flat_map(|i| {
                    [
                        format!("urn:λ{i}"),
                        format!("urn:λ{i}/"),
                        format!("urn:λ{i}a"),
                        format!("urn:λ{i}#"),
                    ]
                })
                .chain(
                    ["urn:λ", "urn:λ-", "urn:λ9/簿", "urn:λ0/1", "urn:λ00"]
                        .into_iter()
                        .map(str::to_owned),
                ),
        );
        let n = 13799;
        let id = |i: usize| TermId(BASE + ((i * 4021 + 31) % dict.keys.len()) as u64);
        for better in [0, 1, 7] {
            let primary = |i: usize| if i < better { 0 } else { 1 };
            let mut expected: Vec<_> = (0..n).collect();
            expected.sort_by_key(|&i| (primary(i), dict.text(id(i))));
            for top in [1, 2, 5, 10, 70, 512] {
                dict.reads.set(0);
                let desc = &[false, false];
                let ranked = ranked_top(
                    n,
                    desc,
                    top,
                    &dict,
                    |i, k| if k == 0 { TermId(primary(i)) } else { id(i) },
                    |key| {
                        if key.0 < BASE {
                            Some(Literal::from(key.0 as i64).into())
                        } else {
                            Some(dict.resolve(key).unwrap())
                        }
                    },
                    || {},
                );
                assert_eq!(ranked.unwrap(), expected[..top]);
                assert!(dict.reads.get() <= top.max(better));
                if better == 0 {
                    dict.reads.set(0);
                    let one = ranked_top(
                        n,
                        &[false],
                        top,
                        &dict,
                        |i, _| id(i),
                        |_| panic!("ordinary decode"),
                        || {},
                    );
                    assert_eq!(one.unwrap(), expected[..top]);
                    assert_eq!(dict.reads.get(), top);
                }
            }
        }
    }

    #[test]
    fn decline_mixed_rows_and_excessive_prefix_work() {
        let dict = Dict::new(["urn:x".to_owned(), "urn:y".to_owned()].into_iter());
        for tag in [
            id_tag::LITERAL,
            id_tag::BLANK_NODE,
            id_tag::DELTA,
            id_tag::SCRATCH,
            0,
        ] {
            let keys = [TermId(BASE), TermId(BASE + 1), TermId(tag << 60)];
            assert!(ascending(&dict, keys.len(), 1, |i| Some(keys[i]), &mut || {}).is_none());
        }
        for suffix in ["x".repeat(1025), "9".repeat(65)] {
            let dict = Dict::new(std::iter::once(format!("urn:a{suffix}")));
            assert!(ascending(&dict, 2, 1, |_| Some(TermId(BASE)), &mut || {}).is_none());
        }
    }
}
