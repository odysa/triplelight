//! Forward an ordered subject list through the predicate support.
//! Low predicate bits separate first, so the traversal order of whole
//! leaves need not be numeric. Each leaf knows its final PS interval.
use super::super::super::Bits;
use super::{Frontier, Matrix, Mode, Monotone, MonotoneWork, Queue, Span, Work};

impl Monotone {
    pub(in super::super::super::super) fn source_bytes(
        subjects: &Bits,
        predicates: &Matrix,
    ) -> usize {
        if predicates.remaining() == 0 && subjects.ones() == subjects.len() {
            return 0;
        }
        Queue::split_limit(subjects.len(), subjects.ones(), predicates.remaining())
    }

    pub(in super::super::super::super) fn source(
        subjects: &Bits,
        predicates: &Matrix,
        w: &mut Work,
        mut visit: impl FnMut(usize, &Span, usize, u32),
    ) -> MonotoneWork {
        let m = subjects.len();
        let plan = Self {
            groups: subjects.ones(),
            edges: m,
            mode: Mode::Off,
            limit: Self::source_bytes(subjects, predicates),
            dense: 0,
        };
        let mut arena = Frontier {
            plan: &plan,
            live: 0,
            stats: MonotoneWork::default(),
            scratch: vec![],
        };
        let root = if subjects.ones() == m {
            Queue::root(m)
        } else {
            let mut root = arena.open(m, w);
            let mut s = 0;
            subjects.runs(0..m, w, |span, _| {
                for _ in span {
                    root.push(s);
                }
                s += 1;
                true
            });
            root
        };
        if predicates.remaining() != 0 {
            w.sorted += m as u64;
        }
        arena.source(predicates, (0, 0), 0..m, root, w, &mut visit);
        debug_assert_eq!(arena.live, 0);
        arena.stats.heap_bytes = arena.stats.queue_bytes;
        arena.stats.finished = true;
        arena.stats
    }
}

impl Frontier<'_> {
    pub(super) fn partition(
        &mut self,
        plane: &Bits,
        start: usize,
        counts: [usize; 2],
        owners: Queue,
        w: &mut Work,
    ) -> [Queue; 2] {
        let n = owners.len();
        debug_assert_eq!(n, counts[0] + counts[1]);
        let mut lists = counts.map(|k| self.open(k, w));
        {
            let mut values = owners.values();
            for i in (0..n).step_by(64) {
                let count = (n - i).min(64);
                let mut word = plane.slice(start + i, count, w);
                for _ in 0..count {
                    lists[(word & 1) as usize].push(values.next().unwrap());
                    word >>= 1;
                }
            }
        }
        self.release(owners);
        lists
    }

    fn source(
        &mut self,
        matrix: &Matrix,
        (depth, code): (usize, usize),
        rows: Span,
        owners: Queue,
        w: &mut Work,
        visit: &mut impl FnMut(usize, &Span, usize, u32),
    ) {
        debug_assert_eq!(rows.len(), owners.len());
        let Some((plane, first, [left, right])) = matrix.owner_step(depth, &rows, w) else {
            let p = matrix.label(code);
            for (row, s) in rows.clone().zip(owners.values()) {
                visit(p, &rows, row, s);
            }
            self.release(owners);
            return;
        };
        if left.is_empty() {
            return self.source(
                matrix,
                (depth + 1, code | (1 << depth)),
                right,
                owners,
                w,
                visit,
            );
        }
        if right.is_empty() {
            return self.source(matrix, (depth + 1, code), left, owners, w, visit);
        }
        let [a, b] = self.partition(plane, first, [left.len(), right.len()], owners, w);
        self.source(matrix, (depth + 1, code), left, a, w, visit);
        self.source(matrix, (depth + 1, code | (1 << depth)), right, b, w, visit);
    }
}
