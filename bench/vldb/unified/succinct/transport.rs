//! Pass S ordinals through the two stable partitions. No inverse
//! permutation, expanded SP table or resolved result survives a call.
use super::bits::{width, Span};
use super::{Alphabet, Bits, Matrix, Relation};
use crate::contract::{Order, Triple, Work};
use std::sync::OnceLock;

mod pos;
mod source;
#[cfg(test)]
mod tests;
mod tile;

// Units are u32 ordinal slots. Leave space for a mask guard word, the
// short navigation path and the depth-bounded call stack.
const SLOTS: usize = ((64 << 20) - (64 << 10)) / 4;
type Sink<'a> = dyn FnMut([u32; 3], &mut Work) -> bool + 'a;

struct Sweep<'a> {
    index: &'a Relation,
    cuts: &'a Bits,
    objects: &'a Matrix,
    budget: usize,
}

impl Relation {
    fn sweep(&self, budget: usize) -> Option<Sweep<'_>> {
        Some(Sweep {
            index: self,
            cuts: self.bands.starts(),
            objects: self.bands.flat()?,
            budget,
        })
    }

    pub(super) fn try_transport(
        &self,
        order: Order,
        prefix: &[u64],
        w: &mut Work,
        out: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        if self.terminals.is_some() || !(prefix.is_empty() || (order[0] == 1 && prefix.len() == 1))
        {
            return false;
        }
        static MODE: OnceLock<(usize, bool)> = OnceLock::new();
        let (threshold, expand) =
            *MODE.get_or_init(|| match std::env::var("TL_SUCCINCT_SWEEP").as_deref() {
                Ok("all") => (1, true),
                Ok("large") => (1 << 15, true),
                Ok("carry") => (1 << 15, false),
                _ => (usize::MAX, false),
            });
        if self.subjects.len() == 0 || threshold == usize::MAX {
            return false;
        }
        let Some(mut sweep) = self.sweep(SLOTS) else {
            return false;
        };
        let mut offsets = Vec::new();
        let mut bitmap = None;
        if expand && prefix.is_empty() && order[0] != 2 {
            if let Alphabet::Bitmap { base, bits } = &self.domain[2] {
                let n = sweep.cuts.len();
                let limit = if order[0] == 0 || order[1] == 0 {
                    footprint(n).max(n.saturating_add(footprint(self.subjects.len())))
                } else {
                    footprint(n)
                };
                if bits.ones() <= n / 4 && bits.ones() <= SLOTS.saturating_sub(limit) {
                    sweep.budget -= bits.ones();
                    bitmap = Some((*base, bits));
                }
            }
        }
        let mut previous = [u32::MAX; 3];
        let mut ids = [0; 3];
        let mut send = |codes: [u32; 3], w: &mut Work| {
            for j in 0..3 {
                if previous[j] != codes[j] {
                    let i = codes[j] as usize;
                    ids[j] = if let (2, Some((base, bits))) = (j, bitmap) {
                        if offsets.is_empty() {
                            offsets.reserve_exact(bits.ones());
                            bits.runs(0..bits.len(), w, |span, _| {
                                offsets.push(span.start as u32);
                                true
                            });
                            w.buffered += offsets.len() as u64;
                        }
                        base + offsets[i] as u64
                    } else {
                        self.domain[j].get(i, w)
                    };
                    previous[j] = codes[j];
                }
            }
            w.decoded += 1;
            out(ids)
        };
        sweep.try_tile(order, prefix, threshold, w, &mut send)
            || sweep.scan(order, prefix, threshold, w, &mut send)
    }
}

fn footprint(n: usize) -> usize {
    n.saturating_add(n / 2)
}

impl Sweep<'_> {
    fn scan(
        &self,
        order: Order,
        prefix: &[u64],
        threshold: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let n = self.cuts.len();
        let m = self.index.subjects.len();
        if n < threshold || n > u32::MAX as usize {
            return false;
        }
        if let [value] = prefix {
            let Some(p) = self.index.domain[1].lookup(*value, w) else {
                return true;
            };
            let rows = self.index.p_rows(p, w);
            let edges = self.cuts.expand(rows.clone(), w);
            if edges.len() < threshold {
                return false;
            }
            // Two packed masks plus path guards. The masks die before
            // expansion or object traversal begins.
            let masks = if rows.len() == self.index.domain[0].len() {
                0
            } else {
                m.div_ceil(64) * 4
            };
            let needed = if order[1] == 2 {
                footprint(edges.len()).max(edges.len() + masks)
            } else {
                rows.len() + masks.max(2 * edges.len())
            };
            if needed > self.budget {
                return false;
            }
            self.single(p, rows.len(), edges, order[1] == 2, w, emit);
            return true;
        }
        // P groups are enumerated once, so avoid a rank walk for every
        // SP row on a near-unique predicate dimension.
        if self.index.domain[1].len() > 65536 || footprint(n) > self.budget {
            return false;
        }
        if order[0] == 0 {
            return self.subjects_first(order[1] == 2, w, emit);
        }
        if order[0] == 1 && order[1] == 0 {
            if n + footprint(m) > self.budget {
                return false;
            }
            self.predicates_first(w, emit);
            return true;
        }
        if order[0] == 2
            && width(self.index.domain[0].len()) + width(self.index.domain[1].len()) > 32
        {
            return false;
        }
        if order == [1, 2, 0] && self.try_pos(w, emit) {
            return true;
        }
        self.by_object(order, w, emit);
        true
    }

    fn single(&self, p: usize, m: usize, edges: Span, pos: bool, w: &mut Work, emit: &mut Sink) {
        let mut tags = vec![0; if pos { edges.len() } else { m }];
        let tail = tags.len() - m;
        if m == self.index.domain[0].len() {
            // Every S has this P at most once, hence exactly once.
            for (i, tag) in tags.iter_mut().skip(tail).enumerate() {
                *tag = i as u32;
            }
        } else {
            let mut next = tail;
            self.index
                .predicates
                .selected_positions(self.index.subjects.len(), p, w, |g, w| {
                    tags[next] = self.index.subjects.owner(g, w) as u32;
                    next += 1;
                });
            debug_assert_eq!(next, tags.len());
        }
        w.buffered += m as u64;
        if pos {
            self.expand(edges.clone(), &mut tags, m, w);
            let mut tmp = vec![0; tags.len().min(self.budget - tags.len())];
            self.objects
                .carry(edges, &mut tags, &mut tmp, w, &mut |o, group, w| {
                    group.iter().all(|&s| emit([s, p as u32, o], w))
                });
        } else {
            let objects = self
                .objects
                .symbols(edges.clone(), self.objects.remaining(), 0, w);
            let mut owners = tags.into_iter();
            self.cuts.runs(edges, w, |r, w| {
                let s = owners.next().unwrap();
                objects[r].iter().all(|&o| emit([s, p as u32, o], w))
            });
        }
    }

    /// One S owner per SP group. X is LSD, so forwarding the S payload
    /// to its terminal address gives PS order, preserving the S ties.
    fn owners(&self, tags: &mut [u32], tmp: &mut [u32], w: &mut Work) {
        let mut s = 0;
        self.index.subjects.runs(0..tags.len(), w, |r, _| {
            tags[r].fill(s);
            s += 1;
            true
        });
        w.buffered += tags.len() as u64;
        self.index.predicates.reorder(tags, tmp, w);
    }

    /// Stage owners in the tail. After i runs at least m-i output
    /// positions remain, so expanding a run never touches an unread tag.
    fn expand(&self, edges: Span, tags: &mut [u32], groups: usize, w: &mut Work) {
        if groups == tags.len() {
            return;
        }
        let mut next = tags.len() - groups;
        self.cuts.runs(edges, w, |r, _| {
            let value = tags[next];
            next += 1;
            tags[r].fill(value);
            true
        });
        w.buffered += tags.len() as u64;
    }

    fn by_object(&self, order: Order, w: &mut Work, emit: &mut Sink) {
        let n = self.cuts.len();
        let m = self.index.subjects.len();
        let mut tags = vec![0; n];
        let mut tmp = vec![0; n.min(self.budget - n)];
        let groups = &mut tags[n - m..];
        self.owners(groups, &mut tmp, w);
        let predicates = self.index.domain[1].len();
        if order[0] == 1 {
            self.expand(0..n, &mut tags, m, w);
            for p in 0..predicates {
                let range = self.cuts.expand(self.index.p_rows(p, w), w);
                let selected = &mut tags[range.clone()];
                if !self
                    .objects
                    .carry(range, selected, &mut tmp, w, &mut |o, run, w| {
                        run.iter().all(|&s| emit([s, p as u32, o], w))
                    })
                {
                    return;
                }
            }
            return;
        }
        let osp = order[1] == 0;
        let shift = width(self.index.domain[if osp { 1 } else { 0 }].len());
        let low = (1u32 << shift) - 1;
        for p in 0..predicates {
            for s in &mut groups[self.index.p_rows(p, w)] {
                *s = if osp {
                    (*s << shift) | p as u32
                } else {
                    ((p as u32) << shift) | *s
                };
            }
        }
        w.buffered += m as u64;
        self.expand(0..n, &mut tags, m, w);
        self.objects
            .carry(0..n, &mut tags, &mut tmp, w, &mut |o, run, w| {
                if osp && !run.is_sorted() {
                    w.sorted += run.len() as u64;
                    run.sort_unstable();
                }
                run.iter().all(|key| {
                    let (a, b) = (key >> shift, key & low);
                    let (s, p) = if osp { (a, b) } else { (b, a) };
                    emit([s, p, o], w)
                })
            });
    }
}
