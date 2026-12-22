//! Pass S ordinals through the two stable partitions. No inverse
//! permutation, expanded SP table or resolved result survives a call.
use super::bits::{width, Span};
use super::{Alphabet, Bits, Matrix, Relation};
use crate::contract::{Order, Triple, Work};
use std::sync::OnceLock;

mod continuation;
mod monotone;
mod pos;
mod projected;
mod scale;
mod selection;
mod source;
use selection::Selection;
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

/// Traversals that consume a read-once stream of PS-ordered object
/// codes. Rows can originate from a matrix or a projected packet merge.
struct Source<'a> {
    index: &'a Relation,
    cuts: &'a Bits,
    values: Values<'a>,
    budget: usize,
}

enum Values<'a> {
    Matrix(&'a Matrix),
    Expanded(Vec<u32>),
}

impl Source<'_> {
    fn restore(&mut self, w: &mut Work) -> Vec<u32> {
        match &mut self.values {
            Values::Matrix(ys) => ys.restore(self.cuts.len(), self.budget, w),
            Values::Expanded(items) => {
                debug_assert_eq!(items.len(), self.cuts.len());
                std::mem::take(items)
            }
        }
    }

    fn read(&mut self, order: Order, w: &mut Work, emit: &mut Sink) -> bool {
        if (order[0] == 0 || order == [1, 0, 2])
            && source::limited()
            && self.bounded(order, w, emit)
        {
            return true;
        }
        if order[0] == 0 {
            return self.subjects_first(order[1] == 2, w, emit);
        }
        if order == [1, 0, 2] {
            if self.cuts.len() + footprint(self.cuts.ones()) > self.budget {
                return false;
            }
            self.predicates_first(w, emit);
            return true;
        }
        order == [1, 2, 0] && self.try_pos(w, emit)
    }
}

impl Relation {
    /// One S owner per SP group. X is LSD, so forwarding the S payload
    /// to its terminal address gives PS order, preserving the S ties.
    fn owner_tags(&self, tags: &mut [u32], tmp: &mut [u32], w: &mut Work) {
        if let Some(forest) = &self.forest {
            forest.expand(self, tags, tmp, w);
            return;
        }
        let mut s = 0;
        self.subjects.runs(0..tags.len(), w, |r, _| {
            tags[r].fill(s);
            s += 1;
            true
        });
        w.buffered += tags.len() as u64;
        self.predicates.reorder(tags, tmp, w);
    }

    fn object_runs<'a>(
        &self,
        groups: &mut [u32],
        osp: bool,
        w: &mut Work,
        emit: &'a mut dyn FnMut([u32; 3], &mut Work) -> bool,
    ) -> impl FnMut(u32, &mut [u32], &mut Work) -> bool + 'a {
        let shift = width(self.domain[if osp { 1 } else { 0 }].len());
        let low = (1u32 << shift) - 1;
        for p in 0..self.domain[1].len() {
            for s in &mut groups[self.p_rows(p, w)] {
                *s = if osp {
                    (*s << shift) | p as u32
                } else {
                    ((p as u32) << shift) | *s
                };
            }
        }
        w.buffered += groups.len() as u64;
        move |o, run: &mut [u32], w: &mut Work| {
            if osp && !run.is_sorted() {
                w.sorted += run.len() as u64;
                run.sort_unstable();
            }
            run.iter().all(|key| {
                let (a, b) = (key >> shift, key & low);
                let (s, p) = if osp { (a, b) } else { (b, a) };
                emit([s, p, o], w)
            })
        }
    }

    fn sweep(&self, budget: usize) -> Option<Sweep<'_>> {
        Some(Sweep {
            index: self,
            cuts: self.bands.starts(),
            objects: self.bands.flat()?,
            budget,
        })
    }

    fn translator<'a>(
        &'a self,
        bitmap: Option<(u64, &'a Bits)>,
        out: &'a mut dyn FnMut(Triple) -> bool,
    ) -> impl FnMut([u32; 3], &mut Work) -> bool + 'a {
        let mut offsets = Vec::new();
        Self::translate(out, move |j, i, w| {
            if let (2, Some((base, bits))) = (j, bitmap) {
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
            }
        })
    }

    fn translate<'a>(
        out: &'a mut dyn FnMut(Triple) -> bool,
        mut lookup: impl FnMut(usize, usize, &mut Work) -> u64 + 'a,
    ) -> impl FnMut([u32; 3], &mut Work) -> bool + 'a {
        let mut previous = [u32::MAX; 3];
        let mut ids = [0; 3];
        move |codes: [u32; 3], w: &mut Work| {
            for j in 0..3 {
                if previous[j] != codes[j] {
                    let i = codes[j] as usize;
                    ids[j] = lookup(j, i, w);
                    previous[j] = codes[j];
                }
            }
            w.decoded += 1;
            out(ids)
        }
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
        if threshold != usize::MAX && self.try_monotone(order, prefix, threshold, w, out) {
            return true;
        }
        if self.bands.is_clipped() {
            return false;
        }
        if (self.bands.is_forked() || self.bands.is_detached()) && threshold != usize::MAX {
            return self.try_fork_sweep(order, prefix, threshold, w, out);
        }
        if self.bands.starts().ones() == 0 || threshold == usize::MAX {
            return false;
        }
        let grant = scale::grant();
        let Some(mut sweep) = self.sweep(grant) else {
            return false;
        };
        let mut bitmap = None;
        if expand && prefix.is_empty() && order[0] != 2 {
            if let Alphabet::Bitmap { base, bits } = &self.domain[2] {
                let n = sweep.cuts.len();
                let limit = if order[0] == 0 || order[1] == 0 {
                    footprint(n).max(n.saturating_add(footprint(sweep.cuts.ones())))
                } else {
                    footprint(n)
                };
                if bits.ones() <= n / 4 && bits.ones() <= grant.saturating_sub(limit) {
                    sweep.budget -= bits.ones();
                    bitmap = Some((*base, bits));
                }
            }
        }
        let mut send = self.translator(bitmap, out);
        if self.forest.is_some() {
            return sweep.scan(order, prefix, threshold, w, &mut send);
        }
        sweep.try_tile(order, prefix, threshold, false, w, &mut send)
            || sweep.scan(order, prefix, threshold, w, &mut send)
            || sweep.try_tile(order, prefix, threshold, true, w, &mut send)
    }
}

fn footprint(n: usize) -> usize {
    n.saturating_add(n / 2)
}

impl<'a> Sweep<'a> {
    fn source(&self) -> Source<'a> {
        Source {
            index: self.index,
            cuts: self.cuts,
            budget: self.budget,
            values: Values::Matrix(self.objects),
        }
    }

    fn scan(
        &self,
        order: Order,
        prefix: &[u64],
        threshold: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let n = self.cuts.len();
        let m = self.cuts.ones();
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
            let selected = Selection::new(self.index, p, rows);
            let masks = selected.masks(m);
            let needed = if order[1] == 2 {
                footprint(edges.len()).max(edges.len() + masks)
            } else {
                selected.count() + masks.max(2 * edges.len())
            };
            if needed > self.budget {
                return false;
            }
            self.single(selected, edges, order[1] == 2, w, emit);
            return true;
        }
        // P groups are enumerated once, so avoid a rank walk for every
        // SP row on a near-unique predicate dimension.
        if self.index.domain[1].len() > 65536 || footprint(n) > self.budget {
            return false;
        }
        if order[0] == 0 || order == [1, 0, 2] {
            return self.source().read(order, w, emit);
        }
        if order[0] == 2
            && width(self.index.domain[0].len()) + width(self.index.domain[1].len()) > 32
        {
            return scale::allow()
                && self.index.ordinal_objects(
                    Some((self.cuts, self.objects)),
                    order[1] == 0,
                    self.budget,
                    w,
                    emit,
                );
        }
        if order == [1, 2, 0] && self.source().try_pos(w, emit) {
            return true;
        }
        self.by_object(order, w, emit);
        true
    }

    fn single(&self, selected: Selection, edges: Span, pos: bool, w: &mut Work, emit: &mut Sink) {
        let p = selected.predicate();
        let m = selected.count();
        let mut tags = vec![0; if pos { edges.len() } else { m }];
        let tail = tags.len() - m;
        selected.fill(self.index, &mut tags[tail..], w);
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
        let m = self.cuts.ones();
        let mut tags = vec![0; n];
        let mut tmp = vec![0; n.min(self.budget - n)];
        let groups = &mut tags[n - m..];
        self.index.owner_tags(groups, &mut tmp, w);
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
        let mut send = self.index.object_runs(groups, order[1] == 0, w, emit);
        self.expand(0..n, &mut tags, m, w);
        self.objects.carry(0..n, &mut tags, &mut tmp, w, &mut send);
    }
}
