//! A pair of predicate supports may have identical subject order over
//! their entire overlap. Keep a PS row coordinate on each side, even
//! when those rows have different degrees or different absolute offsets.
//! COUNT then needs B and Y only, after the entry certificate.
use super::super::{bands::Pull, forest::Certificate};
use super::{Matches, Relation, Reverse, Span, Work};

#[derive(Clone, Copy, Default, PartialEq, Eq)]
pub(in super::super) enum Alignment {
    #[default]
    Off,
    Predicate,
    Shared,
    Arithmetic,
    Direct,
    Fork(Pull),
}

impl From<&str> for Alignment {
    fn from(value: &str) -> Self {
        match value {
            "predicate" => Self::Predicate,
            "shared" => Self::Shared,
            "arithmetic" => Self::Arithmetic,
            "direct" => Self::Direct,
            "fork-full" => Self::Fork(Pull::Full),
            "fork-local" => Self::Fork(Pull::Local),
            "fork-merge" => Self::Fork(Pull::Merge),
            "fork-plan" => Self::Fork(Pull::Plan),
            _ => Self::Off,
        }
    }
}

struct Side {
    object: usize,
    first: usize,
    occurrences: Span,
}

impl Side {
    fn all(q: &Reverse, first: usize) -> Self {
        Self {
            object: q.o,
            first,
            occurrences: q.span.clone(),
        }
    }

    fn within(q: &Reverse, rows: Span, index: &Relation, w: &mut Work) -> Self {
        let edges = index.bands.axis().expand(rows.clone(), w);
        let occurrences = index.bands.map(edges, q.o, w);
        debug_assert!(occurrences.start >= q.span.start && occurrences.end <= q.span.end);
        Self {
            object: q.o,
            first: rows.start,
            occurrences,
        }
    }

    fn split(self, index: &Relation, edge: usize, n: usize, w: &mut Work) -> [Self; 2] {
        let object = self.object;
        let cut = index.bands.boundary(edge, object, w);
        debug_assert!(self.occurrences.start <= cut && cut <= self.occurrences.end);
        [
            Self {
                object,
                first: self.first,
                occurrences: self.occurrences.start..cut,
            },
            Self {
                object,
                first: self.first + n,
                occurrences: cut..self.occurrences.end,
            },
        ]
    }
}

impl Relation {
    pub(super) fn try_aligned(
        &self,
        a: &Reverse,
        b: &Reverse,
        w: &mut Work,
        out: &mut Matches,
    ) -> bool {
        let certificate = if a.p == b.p {
            Certificate::Equal
        } else {
            if self.alignment == Alignment::Predicate {
                return false;
            }
            let Some(proof) = self.forest.as_ref().and_then(|f| {
                f.certificate(
                    a.p,
                    b.p,
                    matches!(
                        self.alignment,
                        Alignment::Arithmetic | Alignment::Direct | Alignment::Fork(_)
                    ),
                    w,
                )
            }) else {
                return false;
            };
            proof
        };
        let (left, right, size) = match certificate {
            Certificate::Disjoint => return true,
            Certificate::Equal => {
                let l = self.p_rows(a.p, w);
                let r = if a.p == b.p {
                    l.start
                } else {
                    self.p_rows(b.p, w).start
                };
                (Side::all(a, l.start), Side::all(b, r), l.len())
            }
            Certificate::Slices([l, r]) => {
                let len = l.len();
                debug_assert_eq!(r.len(), len);
                (
                    Side::within(a, l, self, w),
                    Side::within(b, r, self, w),
                    len,
                )
            }
        };
        self.ordinal_join(left, right, size, w, out);
        true
    }

    fn ordinal_join(
        &self,
        left: Side,
        right: Side,
        size: usize,
        w: &mut Work,
        out: &mut Matches,
    ) -> bool {
        let (a, b) = if left.occurrences.len() > right.occurrences.len() {
            (right, left)
        } else {
            (left, right)
        };
        let n = a.occurrences.len();
        if n == 0 {
            return true;
        }
        debug_assert!(b.occurrences.len() <= size);
        if b.occurrences.len() == size {
            // Distinct triples give at most one occurrence per PS group.
            // The dense side covers every *support* position in this range.
            if out.sink.is_none() {
                out.count += n as u64;
                return true;
            }
            for y in a.occurrences {
                let (s, _) = self.endpoints(y, w);
                if !out.accept(self, s, w) {
                    return false;
                }
            }
            return true;
        }
        if n <= 8 {
            for y in a.occurrences {
                let row = self.bands.owner(y, w);
                let target = b.first + (row - a.first);
                let span = self.bands.axis().group(target, w);
                if !self.bands.map(span, b.object, w).is_empty() {
                    if out.sink.is_some() {
                        let s = self.label(row, w).0;
                        if !out.accept(self, s, w) {
                            return false;
                        }
                    } else {
                        out.count += 1;
                    }
                }
            }
            return true;
        }
        let mid = size / 2;
        let edge = self.bands.axis().cut(a.first + mid, w);
        let other = if a.first == b.first {
            edge
        } else {
            self.bands.axis().cut(b.first + mid, w)
        };
        let [al, ar] = a.split(self, edge, mid, w);
        let [bl, br] = b.split(self, other, mid, w);
        self.ordinal_join(al, bl, mid, w, out) && self.ordinal_join(ar, br, size - mid, w, out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contract::{Index, Triple};
    use std::collections::{BTreeMap, BTreeSet};

    fn fixture() -> Vec<Triple> {
        let mut rows = Vec::new();
        for s in 0..503u64 {
            let id = if s == 502 { u64::MAX } else { s * 41 };
            for p in 0..10 {
                let active = match p {
                    0 => s % 3 == 1 && s < 352,
                    1 => s % 3 == 1 && s >= 46,
                    2 => s % 3 == 2,
                    3 => s.is_multiple_of(4),
                    4 | 5 => s % 23 != 12,
                    6 => s % 3 == 2 || s == 1,
                    7 => s.is_multiple_of(3) || s % 5 == 3,
                    _ => true,
                };
                if !active {
                    continue;
                }
                rows.push([id, p, 0]);
                if !(s + p).is_multiple_of(5) {
                    rows.push([id, p, 1]);
                }
                if s % 37 == p {
                    rows.extend([[id, p, 2], [id, p, 2]]);
                }
                for j in 0..(s * p) % 13 {
                    rows.push([id, p, 10 + j]);
                }
            }
        }
        rows
    }

    #[test]
    fn translated_cores_disjoint_envelopes_and_partial_overlap() {
        let rows = fixture();
        let index =
            Relation::residual::<u32>(&rows, None, vec![], None, "off", None, Some("strip").into());
        let proof = |p, q, geometry| {
            index
                .forest
                .as_ref()
                .unwrap()
                .certificate(p, q, geometry, &mut Work::default())
        };
        assert!(matches!(proof(4, 5, false), Some(Certificate::Equal)));
        assert!(proof(0, 1, false).is_none());
        let Some(Certificate::Slices([l, r])) = proof(0, 1, true) else {
            panic!("expected overlap");
        };
        assert_eq!(l.len(), 102);
        for (i, j) in l.zip(r) {
            assert_eq!(
                index.label(i, &mut Work::default()).0,
                index.label(j, &mut Work::default()).0
            );
        }
        assert!(matches!(proof(0, 2, true), Some(Certificate::Disjoint)));
        assert!(proof(0, 3, true).is_none());
        assert!(
            proof(0, 6, true).is_none(),
            "a positive residual may intersect the other lattice"
        );
    }

    #[test]
    fn local_ranks_preserve_enumeration_multiplicity_and_early_stop() {
        let rows = fixture();
        let mut oracle = BTreeMap::<[u64; 2], BTreeSet<u64>>::new();
        for &[s, p, o] in &rows {
            if o < 3 {
                oracle.entry([p, o]).or_default().insert(s);
            }
        }
        for (mode, policy) in [
            ("off", "predicate"),
            ("off", "arithmetic"),
            ("bands", "predicate"),
            ("direct", "shared"),
            ("positive", "arithmetic"),
            ("strip", "arithmetic"),
            ("cover", "arithmetic"),
        ] {
            let chain = if mode == "bands" { "optimal" } else { "off" };
            let index = Relation::residual::<u32>(
                &rows,
                None,
                vec![],
                None,
                chain,
                None,
                Some(mode).into(),
            )
            .with_alignment(policy);
            let mut w = Work::default();
            for (&a, left) in &oracle {
                for (&b, right) in &oracle {
                    let expected = left.intersection(right).copied().collect::<Vec<_>>();
                    let l = ([1, 2, 0], a);
                    let r = ([2, 1, 0], [b[1], b[0]]);
                    assert_eq!(
                        index.intersect_count(l, r, &mut w),
                        expected.len() as u64,
                        "{a:?} {b:?} {mode}"
                    );
                    for k in [1, usize::MAX] {
                        let mut actual = Vec::new();
                        index.intersect(l, r, &mut w, &mut |id| {
                            actual.push(id);
                            actual.len() < k
                        });
                        assert_eq!(actual, expected[..k.min(expected.len())]);
                    }
                }
            }
            assert_eq!((w.sorted, w.buffered, w.decoded), (0, 0, 0));
        }
    }

    #[test]
    fn count_needs_no_subject_translation_for_distinct_but_identical_supports() {
        let rows = fixture();
        let index =
            Relation::residual::<u32>(&rows, None, vec![], None, "off", None, Some("strip").into());
        let a = ([1, 2, 0], [4, 0]);
        let b = ([1, 2, 0], [5, 1]);
        let mut before = Work::default();
        let n = index.intersect_count(a, b, &mut before);
        let mut after = Work::default();
        assert_eq!(
            index
                .with_alignment("shared")
                .intersect_count(a, b, &mut after),
            n
        );
        assert!(n > 300 && after.read_bytes * 10 < before.read_bytes);
    }
}
