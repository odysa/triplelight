//! A prebound term can also arrive inside every free prefix. Remember
//! the seed positions in one word and prove all expansion boundaries
//! before restoring the order of the free blocks.
use super::super::rectangle;
use super::{Row, Subject, TermId, UNBOUND};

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
        let mut layout = Layout {
            seeds: self,
            witnesses: n / blocks,
            degree,
            width: 0,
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
                // A witness can be the outer loop of the join. Each
                // strictly increasing cycle must span the entire object
                // domain, with the same stride across all repetitions.
                let mut rest = run;
                while !rest.is_empty() {
                    let (seen, width) = subject.inspect(rest, stride, object, true, read, poll);
                    let width = width?;
                    if layout.width == 0 {
                        layout.width = width;
                    }
                    if width != layout.width || seen != degree.checked_mul(width)? {
                        return None;
                    }
                    rest = &mut rest[seen * stride..];
                }
            }
        }
        Some(layout)
    }
}

#[derive(Clone, Copy)]
pub(super) struct Layout {
    seeds: Pattern,
    witnesses: usize,
    width: usize,
    degree: usize,
}

impl Layout {
    fn runs(self, stride: usize) -> impl Iterator<Item = (bool, std::ops::Range<usize>)> {
        let mut start = 0;
        (0..self.seeds.count).map(move |i| {
            let bound = self.seeds.bound & (1u64 << i) != 0;
            let end = start + self.witnesses * stride * if bound { 1 } else { self.degree };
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
        let cycle = self.width * self.degree * stride;
        let mut runs = self
            .runs(stride)
            .filter_map(|(fixed, r)| (!fixed).then_some(r))
            .flat_map(|r| r.step_by(cycle).map(move |start| start..start + cycle));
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

#[cfg(test)]
mod tests {
    use super::*;

    fn seed(value: TermId) -> Row {
        vec![TermId(3), value]
    }

    fn verify(seeds: &[Row], rows: &mut [[TermId; 3]], degree: u64) -> Option<Layout> {
        Pattern::recognize(seeds, 1)?.resolve(
            rows,
            1,
            1,
            Subject::Column(0),
            &|r| &mut r[0],
            &mut || {},
            |_| Some(degree),
        )
    }

    #[test]
    fn fixed_mask_and_complete_cycles_preserve_bound_slots() {
        for count in [2, 3, 63, 64] {
            let mut seeds = vec![seed(UNBOUND); count];
            seeds[0][1] = TermId(5);
            if count > 2 {
                seeds[count - 1][1] = TermId(5);
            }
            for width in [1, 2, 4] {
                let mut rows = Vec::new();
                let mut expected = Vec::new();
                for s in &seeds {
                    if s[1] == UNBOUND {
                        for group in 0..(4 / width) {
                            for value in [5, 6] {
                                for w in 0..width {
                                    let witness = group * width + w;
                                    rows.push([3, value, witness].map(TermId));
                                    expected.push([3, 11 - value, witness].map(TermId));
                                }
                            }
                        }
                    } else {
                        for w in 0..4 {
                            let row = [3, 5, w].map(TermId);
                            rows.push(row);
                            expected.push(row);
                        }
                    }
                }
                let layout = verify(&seeds, &mut rows, 2).unwrap();
                let mut ranks = 0;
                layout.restore(
                    &mut rows,
                    1,
                    1,
                    &|r| &mut r[0],
                    &mut || {},
                    |run, size, _| {
                        ranks += 1;
                        assert_eq!(size, width as usize);
                        for r in run {
                            r[1] = TermId(11 - r[1].0);
                        }
                        Some(())
                    },
                );
                assert_eq!(ranks, 1);
                assert_eq!(rows, expected);
            }
        }
    }

    #[test]
    fn ambiguous_or_incomplete_layouts_decline_before_restoring() {
        let free = seed(UNBOUND);
        let bound = seed(TermId(5));
        let mut seeds = vec![free.clone(); 65];
        seeds[0] = bound.clone();
        assert!(Pattern::recognize(&seeds, 1).is_none());
        assert!(Pattern::recognize(&[bound.clone(), bound.clone()], 1).is_none());
        assert!(Pattern::recognize(&[free.clone(), bound.clone(), seed(TermId(7))], 1).is_none());
        let seeds = [free.clone(), bound, free];
        let mut rows = [5, 6, 5, 5, 6].map(|v| [3, v, 1].map(TermId));
        assert!(verify(&seeds, &mut rows, u64::MAX).is_none());
        assert!(verify(&seeds, &mut rows, 3).is_none());
        let original = rows;
        for (i, j, id) in [(4, 2, 2), (4, 1, 5), (4, 0, 6), (2, 1, 6)] {
            let mut invalid = original;
            invalid[i][j] = TermId(id);
            let before = invalid;
            assert!(verify(&seeds, &mut invalid, 2).is_none());
            assert_eq!(invalid, before);
        }
    }
}
