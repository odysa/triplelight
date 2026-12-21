//! Full-scan experiment. Invert whole bitplanes instead of issuing
//! rank/select probes for every edge. All scratch dies with this call.
//! This path does not participate in prefix probes or seek.
use super::Relation;
mod windows;
use crate::contract::{Order, Triple, Work};

const TRANSIENT_BYTES: usize = 64 << 20;
const FULL: usize = (TRANSIENT_BYTES - 1024) / 48;
type Pair = [u32; 2];
type Sink<'a> = dyn FnMut([u32; 3], &mut Work) -> bool + 'a;

fn starts(values: &[u32], domain: usize, w: &mut Work) -> Vec<u32> {
    let mut next = vec![0; domain];
    for &v in values {
        next[v as usize] += 1;
    }
    let mut cursor = 0;
    for offset in &mut next {
        let count = *offset;
        *offset = cursor;
        cursor += count;
    }
    w.buffered += domain as u64;
    next
}

fn advance(next: &mut [u32], key: u32) -> usize {
    let i = &mut next[key as usize];
    let slot = *i;
    *i += 1;
    slot as usize
}

struct Columns {
    objects: Vec<u32>,
    cuts: Vec<u32>,
}

impl Columns {
    fn row(&self, r: usize) -> &[u32] {
        &self.objects[self.cuts[r] as usize..self.cuts[r + 1] as usize]
    }

    /// The predicate histogram reconstructs the stable PS position of
    /// each successive SP row with no per-group matrix lookup.
    fn subjects_first(
        &self,
        index: &Relation,
        labels: &[u32],
        mut next: Vec<u32>,
        sop: bool,
        w: &mut Work,
        emit: &mut Sink,
    ) {
        let groups = index.subjects.cuts(w);
        let mut pairs = Vec::new();
        for (s, span) in groups.windows(2).enumerate() {
            pairs.clear();
            for &p in &labels[span[0] as usize..span[1] as usize] {
                let r = advance(&mut next, p);
                for &o in self.row(r) {
                    if sop {
                        pairs.push([o, p]);
                    } else if !emit([s as u32, p, o], w) {
                        return;
                    }
                }
            }
            if sop {
                w.buffered += pairs.len() as u64;
                w.sorted += pairs.len() as u64;
                pairs.sort_unstable();
                for &[o, p] in &pairs {
                    if !emit([s as u32, p, o], w) {
                        return;
                    }
                }
            }
        }
    }

    fn predicates_first(&self, rows: &[Pair], pos: bool, w: &mut Work, emit: &mut Sink) {
        let mut r = 0;
        let mut pairs = Vec::new();
        for group in rows.chunk_by(|a, b| a[0] == b[0]) {
            pairs.clear();
            for &[p, s] in group {
                for &o in self.row(r) {
                    if pos {
                        pairs.push([o, s]);
                    } else if !emit([s, p, o], w) {
                        return;
                    }
                }
                r += 1;
            }
            if pos {
                let p = group[0][0];
                w.buffered += pairs.len() as u64;
                w.sorted += pairs.len() as u64;
                pairs.sort_unstable();
                for &[o, s] in &pairs {
                    if !emit([s, p, o], w) {
                        return;
                    }
                }
            }
        }
    }

    fn objects_first(
        &self,
        rows: &[Pair],
        domain: usize,
        osp: bool,
        w: &mut Work,
        emit: &mut Sink,
    ) {
        let mut next = starts(&self.objects, domain, w);
        let mut pairs = vec![[0; 2]; self.objects.len()];
        for (r, &[p, s]) in rows.iter().enumerate() {
            for &o in self.row(r) {
                pairs[advance(&mut next, o)] = if osp { [s, p] } else { [p, s] };
            }
        }
        // Stable counting scatter is a query-time sort as well.
        w.sorted += pairs.len() as u64;
        w.buffered += pairs.len() as u64;
        let mut start = 0;
        for (o, end) in next.into_iter().enumerate() {
            let group = &mut pairs[start..end as usize];
            if osp && group.len() > 1 {
                w.sorted += group.len() as u64;
                group.sort_unstable();
            }
            for &[x, y] in group.iter() {
                let [s, p] = if osp { [x, y] } else { [y, x] };
                if !emit([s, p, o as u32], w) {
                    return;
                }
            }
            start = end as usize;
        }
    }
}

impl Relation {
    pub(super) fn use_columns(&self) -> bool {
        // Worst case: two u32 columns, two delimiter arrays, counters,
        // one u32 pair per group, and a growing vector of u32 pairs.
        // The bound includes capacity growth (2x) and guard space.
        let n = self.bands.edges();
        !self.bands.is_transposed()
            && !self.bands.is_paired()
            && (256..=u32::MAX as usize).contains(&n)
            && (n <= FULL || self.bands.flat().is_some())
    }

    pub(super) fn columns(&self, order: Order, w: &mut Work, out: &mut dyn FnMut(Triple) -> bool) {
        let n = self.bands.edges();
        if n > FULL {
            return self.windowed(order, 1 << 19, w, out);
        }
        let m = self.subjects.len();
        let (objects, cuts) = self
            .bands
            .unpack(super::bits::width(self.domain[2].len()), w);
        let cols = Columns { objects, cuts };
        let labels = self.predicates.unpack(m, w);
        let mut next = starts(&labels, self.domain[1].len(), w);
        let mut previous = [u32::MAX; 3];
        let mut last = [0; 3];
        let mut emit = |row: [u32; 3], w: &mut Work| {
            for j in 0..3 {
                if previous[j] != row[j] {
                    last[j] = self.domain[j].get(row[j] as usize, w);
                    previous[j] = row[j];
                }
            }
            w.decoded += 1;
            out(last)
        };
        if order[0] == 0 {
            return cols.subjects_first(self, &labels, next, order[1] == 2, w, &mut emit);
        }
        let mut rows = vec![[0; 2]; m];
        for (i, &p) in labels.iter().enumerate() {
            let r = advance(&mut next, p);
            rows[r] = [p, self.subjects.owner(i, w) as u32];
        }
        w.buffered += m as u64;
        w.sorted += m as u64;
        drop(labels);
        drop(next);
        if order[0] == 1 {
            cols.predicates_first(&rows, order[1] == 2, w, &mut emit);
        } else {
            cols.objects_first(&rows, self.domain[2].len(), order[1] == 0, w, &mut emit);
        }
    }
}
