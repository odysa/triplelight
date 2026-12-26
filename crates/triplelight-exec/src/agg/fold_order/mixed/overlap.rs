//! A prebound term can also arrive inside every free prefix. Remember
//! the seed positions in one word and prove all expansion boundaries
//! before restoring the order of the free blocks.
use super::{Row, Subject, TermId, UNBOUND};

use super::super::rectangle;

#[derive(Clone, Copy)]
pub(super) struct Pattern {
    value: TermId,
    bound: u64,
    count: usize,
}

impl Pattern {
    pub(super) fn recognize(seeds: &[Row], object: usize) -> Option<Self> {
        if seeds.len() > u64::BITS as usize {
            return None;
        }
        let mut bound = 0u64;
        let mut value = None;
        for (i, seed) in seeds.iter().enumerate() {
            if !rectangle::same_witness(seed, &seeds[0], object) {
                return None;
            }
            let id = seed[object];
            if id != UNBOUND {
                if *value.get_or_insert(id) != id {
                    return None;
                }
                bound |= 1u64 << i;
            }
        }
        ((bound.count_ones() as usize) < seeds.len()).then_some(Self {
            value: value?,
            bound,
            count: seeds.len(),
        })
    }

    /// For one subject and a mandatory star, every free seed emits all
    /// objects. A matching bound seed emits one. Witness multiplicity is
    /// constant. Require every run to agree with the computed boundaries.
    pub(super) fn resolve<T>(
        self,
        rows: &mut [T],
        stride: usize,
        object: usize,
        subject: Subject,
        read: &impl Fn(&mut [T]) -> &mut [TermId],
        poll: &mut impl FnMut(),
        degree: impl FnOnce(Option<TermId>) -> Option<u64>,
    ) -> Option<Layout> {
        let mut key = None;
        let mut hit = false;
        for chunk in rows.chunks_exact_mut(stride) {
            poll();
            let row = read(chunk);
            let id = subject.id(row);
            if *key.get_or_insert(id) != id {
                return None;
            }
            hit |= row[object] == self.value;
        }
        if !hit {
            // An absent value takes the ordinary disjoint path.
            return None;
        }
        let degree = usize::try_from(degree(key?)?).ok()?;
        if degree < 2 {
            return None;
        }
        let fixed = self.bound.count_ones() as usize;
        let blocks = degree.checked_mul(self.count - fixed)?.checked_add(fixed)?;
        let n = rows.len() / stride;
        if !n.is_multiple_of(blocks) {
            return None;
        }
        let layout = Layout {
            seeds: self,
            width: n / blocks,
            degree,
        };
        for (bound, range) in layout.runs(stride) {
            let run = &mut rows[range];
            if bound {
                for chunk in run.chunks_exact_mut(stride) {
                    poll();
                    if read(chunk)[object] != self.value {
                        return None;
                    }
                }
            } else {
                let (seen, width) = subject.inspect(run, stride, object, true, read, poll);
                if seen != run.len() / stride || width != Some(layout.width) {
                    return None;
                }
            }
        }
        Some(layout)
    }
}

#[derive(Clone, Copy)]
pub(super) struct Layout {
    seeds: Pattern,
    width: usize,
    degree: usize,
}

impl Layout {
    fn runs(self, stride: usize) -> impl Iterator<Item = (bool, std::ops::Range<usize>)> {
        let mut start = 0;
        (0..self.seeds.count).map(move |i| {
            let bound = self.seeds.bound & (1u64 << i) != 0;
            let end = start + self.width * stride * if bound { 1 } else { self.degree };
            (bound, std::mem::replace(&mut start, end)..end)
        })
    }

    /// Every free run is strictly ordered and exhausts the same subject
    /// and predicate. Rank one run only. Leave bound slots untouched.
    pub(super) fn restore<T, P: FnMut()>(
        self,
        rows: &mut [T],
        stride: usize,
        object: usize,
        read: &impl Fn(&mut [T]) -> &mut [TermId],
        poll: &mut P,
        rank: impl FnOnce(&mut [T], usize, &mut P) -> Option<()>,
    ) {
        let mut runs = self
            .runs(stride)
            .filter_map(|(fixed, r)| (!fixed).then_some(r));
        let Some(first) = runs.next() else { return };
        let offset = first.end;
        let (head, tail) = rows.split_at_mut(offset);
        let source = &mut head[first];
        if rank(source, self.width, poll).is_none() {
            return;
        }
        for range in runs {
            let target = &mut tail[range.start - offset..range.end - offset];
            for (from, to) in source
                .chunks_exact_mut(stride)
                .zip(target.chunks_exact_mut(stride))
            {
                poll();
                read(to)[object] = read(from)[object];
            }
        }
    }
}
