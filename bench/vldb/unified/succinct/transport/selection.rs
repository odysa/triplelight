//! Choose a subject support traversal before admitting a fixed-P sweep.
//! A complete support needs no traversal. Other choices differ only in
//! how they map an increasing interval of PS groups back to SP positions.
use super::{Span, Sweep, Work};
use std::sync::OnceLock;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Method {
    Identity,
    Program,
    Mask,
    Cached,
    Walk,
    Pull,
    Table,
}

pub(super) struct Selection {
    p: usize,
    rows: Span,
    method: Method,
}

impl Selection {
    pub(super) fn new(index: &Sweep<'_>, p: usize, rows: Span) -> Self {
        static METHOD: OnceLock<Method> = OnceLock::new();
        let method = if rows.len() == index.index.domain[0].len() {
            Method::Identity
        } else if index.index.forest.is_some() {
            Method::Program
        } else {
            *METHOD.get_or_init(|| match std::env::var("TL_SUCCINCT_SELECT").as_deref() {
                Ok("cached") => Method::Cached,
                Ok("walk") => Method::Walk,
                Ok("pull") => Method::Pull,
                Ok("table") => Method::Table,
                _ => Method::Mask,
            })
        };
        Self { p, rows, method }
    }

    pub(super) fn count(&self) -> usize {
        self.rows.len()
    }
    pub(super) fn predicate(&self) -> usize {
        self.p
    }

    pub(super) fn masks(&self, total: usize) -> usize {
        if matches!(self.method, Method::Mask | Method::Cached) {
            total.div_ceil(64) * 4
        } else {
            0
        }
    }

    pub(super) fn fill(self, index: &Sweep<'_>, tags: &mut [u32], w: &mut Work) {
        debug_assert_eq!(tags.len(), self.rows.len());
        w.buffered += tags.len() as u64;
        if self.method == Method::Identity {
            for (i, tag) in tags.iter_mut().enumerate() {
                *tag = i as u32;
            }
            return;
        }
        if self.method == Method::Program {
            index
                .index
                .forest
                .as_ref()
                .unwrap()
                .support(index.index, self.p, tags, w);
            return;
        }
        let subjects = &index.index.subjects;
        let labels = &index.index.predicates;
        let m = subjects.len();
        let mut cursor = (self.method != Method::Mask).then(|| subjects.owner_cursor(w));
        let mut next = 0;
        let mut take = |g, w: &mut Work| {
            tags[next] = if let Some(advance) = &mut cursor {
                advance(g, w) as u32
            } else {
                subjects.owner(g, w) as u32
            };
            next += 1;
        };
        match self.method {
            Method::Mask | Method::Cached => labels.selected_positions(m, self.p, w, take),
            Method::Walk => {
                let mut back = labels.back_cursor(0, true, w);
                for r in self.rows {
                    let (p, g) = back(r, w);
                    debug_assert_eq!(p, self.p);
                    take(g, w);
                }
            }
            Method::Pull | Method::Table => {
                labels.project_prefix(
                    0..m,
                    (0, self.p as u32),
                    self.method == Method::Table,
                    w,
                    take,
                );
            }
            Method::Identity | Method::Program => unreachable!(),
        }
        debug_assert_eq!(next, tags.len());
    }
}

#[cfg(test)]
mod tests {
    use super::super::{Relation, SLOTS};
    use super::*;

    #[test]
    fn full_lsd_label_pull_matches_stable_inverse_without_allocating_masks() {
        let mut source = vec![];
        let mut expected = vec![vec![]; 37];
        for s in 0..8163 {
            for (p, values) in expected.iter_mut().enumerate() {
                if s % (p * 3 + 2) == 1 {
                    source.push([s as u64, p as u64, 0]);
                    values.push(s as u32);
                }
            }
        }
        source.sort_unstable();
        let index = Relation::construct(&source, 0);
        let sweep = index.sweep(SLOTS).unwrap();
        // The builder excludes isolated S, so compare owner ordinals.
        for (p, ids) in expected.into_iter().enumerate() {
            for method in [
                Method::Mask,
                Method::Cached,
                Method::Walk,
                Method::Pull,
                Method::Table,
            ] {
                let mut w = Work::default();
                let rows = index.p_rows(p, &mut w);
                let selected = Selection { p, rows, method };
                let mut tags = vec![0; ids.len()];
                selected.fill(&sweep, &mut tags, &mut w);
                for (code, &id) in tags.iter().zip(&ids) {
                    assert_eq!(index.domain[0].get(*code as usize, &mut w), id as u64);
                }
            }
        }
    }
}
