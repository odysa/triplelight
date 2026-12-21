//! Every right-shift prefix occupies an interval of the sorted row. Its
//! last incidence disappears exactly when neither surviving neighbor shares
//! that prefix. Compute both neighbors with a single monotone rank stack.
#[derive(Clone, Copy)]
struct Entry {
    code: usize,
    rank: usize,
}

pub(super) struct Counts {
    levels: usize,
    prior: Option<usize>,
    anchor: Option<usize>,
    stack: Vec<Entry>,
    starts: Vec<usize>,
    losses: Vec<Vec<usize>>,
}

fn separation(a: usize, b: usize) -> usize {
    (usize::BITS - (a ^ b).leading_zeros()) as usize
}

impl Counts {
    pub(super) fn new(width: usize, candidates: usize) -> Self {
        Self {
            levels: width + 1,
            prior: None,
            anchor: None,
            stack: Vec::new(),
            starts: vec![0; width + 2],
            losses: vec![vec![0; width + 2]; candidates],
        }
    }

    fn remove(&mut self, right: Option<usize>) {
        let Entry { code, rank } = self.stack.pop().unwrap();
        let left = self.stack.last().map(|x| x.code).or(self.anchor);
        let boundary =
            |neighbor: Option<usize>| neighbor.map_or(self.levels, |x| separation(x, code));
        let lost = boundary(left).min(boundary(right));
        // This deletion removes exactly one prefix for each shift < lost.
        self.losses[rank][lost] += 1;
    }

    /// A rank equal to the number of candidates survives every plan.
    pub(super) fn push(&mut self, code: usize, rank: usize) {
        debug_assert!(self.prior.is_none_or(|last| last < code));
        let start = self.prior.map_or(self.levels, |x| separation(x, code));
        self.starts[start] += 1;
        self.prior = Some(code);
        while self.stack.last().is_some_and(|x| x.rank < rank) {
            self.remove(Some(code));
        }
        if rank == self.losses.len() {
            self.anchor = Some(code);
        } else {
            self.stack.push(Entry { code, rank });
        }
    }

    pub(super) fn end_row(&mut self) {
        while !self.stack.is_empty() {
            self.remove(None);
        }
        self.anchor = None;
        self.prior = None;
    }

    pub(super) fn sweep(mut self, mut emit: impl FnMut(usize, &[usize])) {
        debug_assert!(self.stack.is_empty());
        let mut counts = vec![0usize; self.levels];
        for j in 0..=self.losses.len() {
            let mut m = 0;
            for q in (1..=self.levels).rev() {
                if j > 0 {
                    self.starts[q] -= self.losses[j - 1][q];
                }
                m += self.starts[q];
                counts[q - 1] = m;
            }
            emit(j, &counts);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    fn check(ranks: &[usize], persist: usize) {
        let codes = [0, 1, 2, 6, 7, 16, 31];
        let k = ranks.len();
        let entries: Vec<_> = codes
            .iter()
            .zip(ranks)
            .enumerate()
            .map(|(i, (&code, &rank))| (code, if persist >> i & 1 == 1 { k } else { rank }))
            .collect();
        let mut counts = Counts::new(5, k);
        for &(code, rank) in &entries {
            counts.push(code, rank);
        }
        counts.end_row();
        counts.sweep(|j, histogram| {
            for (b, &actual) in histogram.iter().enumerate() {
                let expected = entries
                    .iter()
                    .filter(|(_, rank)| *rank >= j)
                    .map(|(o, _)| o >> b)
                    .collect::<BTreeSet<_>>()
                    .len();
                assert_eq!(actual, expected, "{ranks:?} {persist} {j} {b}");
            }
        });
    }

    fn permute(first: usize, ranks: &mut [usize]) {
        if first == ranks.len() {
            for persist in [0, 1, 18, 65, 127] {
                check(ranks, persist);
            }
            return;
        }
        for i in first..ranks.len() {
            ranks.swap(i, first);
            permute(first + 1, ranks);
            ranks.swap(i, first);
        }
    }

    #[test]
    fn all_deletion_orders_with_and_without_permanent_neighbors() {
        permute(0, &mut [0, 1, 2, 3, 4, 5, 6]);
    }
}
