//! Incremental signed supports. SPO transposes at most one word of S
//! before invoking the consumer. PSO merges one arithmetic progression
//! with the residual atom. Neither materializes every residual label.
use super::super::Span;
use super::{Board, Forest, Lane, Members, Relation, Work};

type SendGroup<'a> = dyn FnMut(usize, usize, usize, &mut Work) -> bool + 'a;

impl Forest {
    pub(in super::super::super) fn online_slots(&self) -> usize {
        let p = self.programs.len();
        let words = p.next_multiple_of(64) + self.offsets.len() + 1;
        p + 2 * words + p * std::mem::size_of::<Lane>() / 4
    }

    /// Returns the number of subject positions transposed, including
    /// any unused suffix of the last board, and the atom labels inspected.
    pub(in super::super::super) fn subject_groups(
        &self,
        index: &Relation,
        band: Span,
        w: &mut Work,
        emit: &mut SendGroup,
    ) -> [u64; 2] {
        if band.is_empty() {
            return [0; 2];
        }
        let mut board = Board::new(self, band.start, w);
        let mut next = vec![u32::MAX; self.programs.len()];
        w.buffered += next.len() as u64;
        let mut send = |s: u32, members: Members<'_>, w: &mut Work| {
            for id in members {
                let (s, p) = (s as usize, id as usize);
                let r = if next[p] == u32::MAX {
                    self.cut(index, p, s, w)
                } else {
                    next[p] as usize
                };
                w.sorted += 1;
                if !emit(s, p, r, w) {
                    return false;
                }
                next[p] = (r + 1) as u32;
                w.buffered += 1;
            }
            true
        };
        if self.incidences == 0 {
            let mut prepared = 0usize;
            for base in band.clone().step_by(64) {
                let count = (band.end - base).min(64);
                prepared += count;
                if !board.send(base, count, w, &mut send) {
                    break;
                }
            }
            return [prepared as u64, 0];
        }
        // Runs are relative to the selected delimiter interval.
        let runs = index.subjects.expand(band.clone(), w);
        let mut atom = runs.start - band.start;
        let mut prepared = 0usize;
        index.subjects.runs(runs.clone(), w, |run, w| {
            for _ in 1..run.len() {
                let c = index.predicates.route(atom, w).0;
                board.atoms[c + 1] |= 1 << (prepared % 64);
                w.buffered += 1;
                atom += 1;
            }
            prepared += 1;
            if prepared.is_multiple_of(64) || prepared == band.len() {
                let base = (prepared - 1) & !63;
                return board.send(band.start + base, prepared - base, w, &mut send);
            }
            true
        });
        [prepared as u64, (atom - (runs.start - band.start)) as u64]
    }

    /// The residual atom is a sorted list of holes or of disjoint extra
    /// subjects. In either case the full support is the symmetric difference.
    /// Count only residual owners actually inverted before a sink stop.
    pub(in super::super::super) fn predicate_groups(
        &self,
        index: &Relation,
        p: usize,
        band: Span,
        w: &mut Work,
        emit: &mut SendGroup,
    ) -> (bool, u64) {
        let program = self.program(p, w);
        let core = program.core();
        let (mut atom, prior) = if let Some(c) = program.atom() {
            let span = index.subjects.expand(band.clone(), w);
            let marks = span.start - band.start..span.end - band.end;
            let positions = index.predicates.map(marks, c, w);
            let prior = positions.start - self.atom_start(c, w);
            (positions, prior)
        } else {
            (0..0, 0)
        };
        let mut row = program.base() + core.rank(band.start, prior);
        let mut progression =
            (core.offset(band.start)..core.offset(band.end)).map(|i| core.value(i));
        if atom.is_empty() {
            return (
                progression.all(|s| {
                    let keep = emit(s, p, row, w);
                    row += 1;
                    keep
                }),
                0,
            );
        }
        let count = atom.len();
        let mut invert = index.predicates.back_cursor(0, true, w);
        let mut pull = |i, w: &mut Work| {
            let (_, g) = invert(i, w);
            w.buffered += 1;
            index.subjects.select(false, g, w) - g - 1
        };
        let mut a = progression.next().unwrap_or(usize::MAX);
        let mut b = atom.next().map_or(usize::MAX, |i| pull(i, w));
        let mut more = true;
        while a != usize::MAX || b != usize::MAX {
            let s = a.min(b);
            if a != b {
                if !emit(s, p, row, w) {
                    more = false;
                    break;
                }
                row += 1;
            }
            if s == a {
                a = progression.next().unwrap_or(usize::MAX);
            }
            if s == b {
                b = atom.next().map_or(usize::MAX, |i| pull(i, w));
            }
        }
        (more, (count - atom.len()) as u64)
    }
}
