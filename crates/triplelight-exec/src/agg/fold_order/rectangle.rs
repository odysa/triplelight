//! When a leaf is bound before another mandatory join, each object may
//! produce a whole block of witnesses. Sorting just the object column is
//! legal only if the rest of the rows repeat exactly, in the same order.
use crate::model::TermId;

#[derive(Clone, Copy)]
pub(super) enum Subject {
    Fixed(TermId),
    Column(usize),
}

pub(super) fn same_witness(a: &[TermId], b: &[TermId], object: usize) -> bool {
    a[..object] == b[..object] && a[object + 1..] == b[object + 1..]
}

/// Repeated seeds alone do not establish the physical order of a join.
/// Require equally sized complete copies, including the object itself,
/// before restoring one copy and replaying its object sequence.
pub(super) fn verified_copies<'a, T>(
    rows: &'a mut [T],
    stride: usize,
    count: usize,
    read: &impl Fn(&mut [T]) -> &mut [TermId],
    poll: &mut impl FnMut(),
) -> Option<(&'a mut [T], &'a mut [T])> {
    if rows.is_empty() || !rows.len().is_multiple_of(stride.checked_mul(count)?) {
        return None;
    }
    let (first, rest) = rows.split_at_mut(rows.len() / count);
    for copy in rest.chunks_exact_mut(first.len()) {
        for (a, b) in first
            .chunks_exact_mut(stride)
            .zip(copy.chunks_exact_mut(stride))
        {
            poll();
            if read(a) != read(b) {
                return None;
            }
        }
    }
    Some((first, rest))
}

impl Subject {
    pub(super) fn id(self, row: &[TermId]) -> TermId {
        match self {
            Self::Fixed(id) => id,
            Self::Column(i) => row[i],
        }
    }

    /// Return the number of rows for this subject and, only when proved,
    /// the number of witnesses per object. Mixed inputs may restart the
    /// same subject. Split on an ID decrease and require every object in
    /// the exact PSO prefix. No suffix retries after a failed proof.
    pub(super) fn inspect<T>(
        self,
        rows: &mut [T],
        stride: usize,
        object: usize,
        degree: Option<u64>,
        read: &impl Fn(&mut [T]) -> &mut [TermId],
        poll: &mut impl FnMut(),
    ) -> (usize, Option<usize>) {
        let first = read(&mut rows[..stride]);
        let subject = self.id(first);
        let mut previous = first[object];
        let mut last = previous;
        let mut count = 0usize;
        let mut width = 0;
        for chunk in rows.chunks_exact_mut(stride) {
            poll();
            let row = read(chunk);
            if self.id(row) != subject || (degree.is_some() && row[object] < last) {
                break;
            }
            last = row[object];
            if width == count && row[object] == previous {
                width += 1;
            }
            count += 1;
        }
        if width == count
            || !count.is_multiple_of(width)
            || match degree {
                Some(n) => (count / width) as u64 != n,
                None => width < 2,
            }
        {
            return (count, None);
        }
        // Each block fits in this materialized slice. No new row or
        // witness buffers are needed, including for very wide fanout.
        let mut blocks = rows[..count * stride].chunks_exact_mut(width * stride);
        let template = blocks.next().unwrap();
        for block in blocks {
            let id = read(&mut block[..stride])[object];
            if id <= previous {
                return (count, None);
            }
            previous = id;
            for (a, b) in template
                .chunks_exact_mut(stride)
                .zip(block.chunks_exact_mut(stride))
            {
                poll();
                let current = read(b);
                if current[object] != id || !same_witness(read(a), current, object) {
                    return (count, None);
                }
            }
        }
        (count, Some(width))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn duplicate_inputs_require_exact_complete_output_copies() {
        let mut flat = [1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 3, 4].map(TermId);
        let mut polls = 0;
        let (first, rest) = verified_copies(&mut flat, 2, 3, &|r| r, &mut || polls += 1).unwrap();
        assert_eq!((first.len(), rest.len(), polls), (4, 8, 4));
        assert!(verified_copies(&mut flat[..10], 2, 3, &|r| r, &mut || {}).is_none());
        assert!(verified_copies(&mut flat[..9], 2, 2, &|r| r, &mut || {}).is_none());
        assert!(verified_copies(&mut flat[..0], 2, 3, &|r| r, &mut || {}).is_none());
        for i in [6, 11] {
            let mut wrong = flat;
            wrong[i] = TermId(9);
            assert!(verified_copies(&mut wrong, 2, 3, &|r| r, &mut || {}).is_none());
        }
        let mut interleaved = [[1, 2], [1, 2], [3, 4], [3, 4]].map(|r| r.map(TermId));
        assert!(verified_copies(&mut interleaved, 1, 2, &|r| &mut r[0], &mut || {}).is_none());
    }

    fn inspect(objects: &[u64], witnesses: &[u64]) -> (usize, Option<usize>) {
        let mut rows: Vec<_> = objects
            .iter()
            .zip(witnesses)
            .flat_map(|(&o, &w)| [TermId(w), TermId(o), TermId(7)])
            .collect();
        let mut polls = 0;
        let result =
            Subject::Fixed(TermId(7)).inspect(&mut rows, 3, 1, None, &|r| r, &mut || polls += 1);
        assert!(polls <= 2 * objects.len());
        result
    }

    #[test]
    fn all_blocks_must_be_complete_increasing_and_identical_except_for_the_leaf() {
        let ordered = [1, 1, 1, 2, 2, 2, 3, 3, 3];
        let repeated = [4, 5, 6, 4, 5, 6, 4, 5, 6];
        assert_eq!(inspect(&ordered, &repeated), (9, Some(3)));
        for objects in [
            &[1, 1, 1, 2, 2, 2, 3, 3][..], // partial last block
            &[1, 1, 1, 2, 3, 2, 3, 3, 3],  // split middle block
            &[1, 1, 1, 2, 2, 2, 2, 2, 2],  // repeated ID
            &[1, 1, 1, 3, 3, 3, 2, 2, 2],  // decreasing ID
        ] {
            assert_eq!(inspect(objects, &repeated), (objects.len(), None));
        }
        let mut different = repeated;
        different[7] = 9;
        assert_eq!(inspect(&ordered, &different), (9, None));
        different = repeated;
        different.swap(4, 5);
        assert_eq!(inspect(&ordered, &different), (9, None));
    }

    #[test]
    fn compare_both_sides_of_the_leaf_and_stop_at_the_next_subject() {
        let mut rows = [
            [1, 2, 4, 7],
            [1, 2, 5, 7],
            [1, 3, 4, 7],
            [1, 3, 5, 7],
            [8, 2, 4, 7],
        ]
        .map(|r| r.map(TermId));
        let inspect = |rows: &mut [[TermId; 4]]| {
            Subject::Column(0).inspect(rows, 1, 1, None, &|r| &mut r[0], &mut || {})
        };
        assert_eq!(inspect(&mut rows), (4, Some(2)));
        rows[3][3] = TermId(8);
        assert_eq!(inspect(&mut rows), (4, None));
    }

    #[test]
    fn mixed_inputs_need_a_complete_prefix_on_each_side_of_a_reset() {
        let mut rows = [
            [7, 4, 1],
            [7, 4, 2],
            [7, 8, 1],
            [7, 8, 2],
            [7, 4, 3],
            [7, 8, 3],
            [9, 4, 3],
        ]
        .map(|r| r.map(TermId));
        let inspect = |rows: &mut [[TermId; 3]], degree| {
            Subject::Column(0).inspect(rows, 1, 1, Some(degree), &|r| &mut r[0], &mut || {})
        };
        assert_eq!(inspect(&mut rows, 2), (4, Some(2)));
        assert_eq!(inspect(&mut rows[4..], 2), (2, Some(1)));
        assert_eq!(inspect(&mut rows, 3), (4, None));
        assert_eq!(inspect(&mut rows, 1), (4, None));
        assert_eq!(inspect(&mut rows[1..], 2), (3, None));
        rows[3][2] = TermId(99);
        assert_eq!(inspect(&mut rows, 2), (4, None));
    }
}
