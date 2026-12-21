//! Restore every PS owner in the ordinary m-slot workspace, including
//! overlaps between atom sources and their expanded destinations.
use super::{Core, Forest, Program, Relation, Span, Work};

fn complement(core: Core, holes: impl Iterator<Item = u32>, output: &mut [u32]) {
    let mut holes = holes.peekable();
    let mut at = 0;
    for j in 0..core.count as usize {
        let s = core.value(j) as u32;
        if holes.peek() == Some(&s) {
            holes.next();
        } else {
            output[at] = s;
            at += 1;
        }
    }
    debug_assert!(holes.next().is_none() && at == output.len());
}

impl Forest {
    fn source(&self, entry: Program, w: &mut Work) -> Span {
        entry
            .atom()
            .map_or(0..0, |c| self.atom_start(c, w)..self.atom_end(c, w))
    }

    /// Decode one program. Negative lists need one inverse per actual
    /// hole, independent of the length of their progression.
    pub(in super::super) fn support(
        &self,
        index: &Relation,
        p: usize,
        output: &mut [u32],
        w: &mut Work,
    ) {
        let program = self.program(p, w);
        let core = program.core();
        if core.subtract {
            let holes = self.source(program, w).map(|r| {
                let (_, g) = index.predicates.back(r, w);
                (index.subjects.select(false, g, w) - g - 1) as u32
            });
            complement(core, holes, output);
        } else {
            for (j, slot) in output.iter_mut().enumerate() {
                *slot = self.subject(index, program, j, w) as u32;
            }
        }
    }

    /// A37 images may use another order. Certify the weaker address
    /// inequalities directly, with no first-use side table.
    fn safe(&self, m: usize, spare: usize, w: &mut Work) -> bool {
        let mut end = m;
        for p in (0..self.programs.len()).rev() {
            let entry = self.program(p, w);
            let row = entry.base();
            let source = self.source(entry, w);
            if source.start > row
                || source.end > end
                || (entry.core().subtract && source.len() > spare)
            {
                return false;
            }
            end = row;
        }
        true
    }

    fn atoms(&self, index: &Relation, owners: &mut [u32], tmp: &mut [u32], w: &mut Work) {
        let mut s = 0;
        index.subjects.runs(0..index.subjects.len(), w, |span, _| {
            // Remove one marker per previously visited subject and one
            // from the current run. Empty incidences produce empty spans.
            owners[span.start - s..span.end - s - 1].fill(s as u32);
            s += 1;
            true
        });
        w.buffered += owners.len() as u64;
        index.predicates.reorder(owners, tmp, w);
    }

    /// Every previous predicate's source ends no later than this row's
    /// start. For a positive core, copy the high residual first and use
    /// memmove semantics within each potentially overlapping slice.
    pub(in super::super) fn expand(
        &self,
        index: &Relation,
        owners: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) {
        debug_assert!(tmp.len() >= owners.len() / 2);
        w.buffered += owners.len() as u64;
        if !self.safe(owners.len(), tmp.len(), w) {
            for p in 0..self.programs.len() {
                let range = self.rows(p, owners.len(), w);
                self.support(index, p, &mut owners[range], w);
            }
            return;
        }
        self.atoms(index, &mut owners[..self.incidences], tmp, w);
        let mut end = owners.len();
        for p in (0..self.programs.len()).rev() {
            let program = self.program(p, w);
            let row = program.base();
            let core = program.core();
            let rest = self.source(program, w);
            if core.subtract {
                let holes = &mut tmp[..rest.len()];
                holes.copy_from_slice(&owners[rest]);
                w.buffered += holes.len() as u64;
                complement(core, holes.iter().copied(), &mut owners[row..end]);
            } else {
                let a = core.before as usize;
                let size = core.count as usize;
                debug_assert_eq!(end - row, size + rest.len());
                owners.copy_within(rest.start + a..rest.end, row + a + size);
                for (j, slot) in owners[row + a..row + a + size].iter_mut().enumerate() {
                    *slot = core.value(j) as u32;
                }
                owners.copy_within(rest.start..rest.start + a, row);
            }
            end = row;
        }
    }
}
