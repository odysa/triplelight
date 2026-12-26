//! When a leaf is bound before another mandatory join, each object may
//! produce a whole block of witnesses. Sorting just the object column is
//! legal only if the rest of the rows repeat exactly, in the same order.
use crate::model::TermId;

#[derive(Clone, Copy)]
pub(super) enum Subject {
    Fixed,
    Column(usize),
}

pub(super) fn same_witness(a: &[TermId], b: &[TermId], object: usize) -> bool {
    a[..object] == b[..object] && a[object + 1..] == b[object + 1..]
}

impl Subject {
    /// Return the number of rows for this subject and, only when proved,
    /// the number of witnesses per object. A failed proof still consumes
    /// the entire subject for candidate detection, avoiding suffix retries.
    pub(super) fn inspect<T>(
        self,
        rows: &mut [T],
        stride: usize,
        object: usize,
        read: &impl Fn(&mut [T]) -> &mut [TermId],
        poll: &mut impl FnMut(),
    ) -> (usize, Option<usize>) {
        let first = read(&mut rows[..stride]);
        let subject = match self {
            Self::Column(i) => Some((i, first[i])),
            Self::Fixed => None,
        };
        let mut previous = first[object];
        let mut count = 0usize;
        let mut width = 0;
        for chunk in rows.chunks_exact_mut(stride) {
            poll();
            let row = read(chunk);
            if subject.is_some_and(|(i, id)| row[i] != id) {
                break;
            }
            if width == count && row[object] == previous {
                width += 1;
            }
            count += 1;
        }
        if width < 2 || width == count || !count.is_multiple_of(width) {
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

    fn inspect(objects: &[u64], witnesses: &[u64]) -> (usize, Option<usize>) {
        let mut rows: Vec<_> = objects
            .iter()
            .zip(witnesses)
            .flat_map(|(&o, &w)| [TermId(w), TermId(o), TermId(7)])
            .collect();
        let mut polls = 0;
        let result = Subject::Fixed.inspect(&mut rows, 3, 1, &|r| r, &mut || polls += 1);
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
            Subject::Column(0).inspect(rows, 1, 1, &|r| &mut r[0], &mut || {})
        };
        assert_eq!(inspect(&mut rows), (4, Some(2)));
        rows[3][3] = TermId(8);
        assert_eq!(inspect(&mut rows), (4, None));
    }
}
