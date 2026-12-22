//! Compose two stable projections without a row mask. The first owner
//! boundary collapses accepted edges to PS groups. The predicate gate then
//! expands these flags into SP order. A second boundary collapses to S.
//! Intermediates cross the unequal lengths through one 127-bit queue.
use super::stream::{future, Gate, Prefix};
use super::RowPath;
use super::{extract, low, scatter, Bits, Relation, Span, Work};

struct Ends<'a> {
    bits: &'a Bits,
    gate: Option<Gate>,
    borrow: bool,
}

impl<'a> Ends<'a> {
    fn new(bits: &'a Bits, span: &Span, owners: usize, cost: &mut u64, w: &mut Work) -> Self {
        let gate = (span.len() != owners).then(|| {
            debug_assert!(span.len() > owners && owners > 0);
            // All occurrences belong to complete owner groups. The
            // rightmost delimiter is implied even at the physical end.
            let ends = span.start + 1..span.end;
            *cost += future(&ends);
            w.buffered += 1;
            Gate::at(bits, ends.start, w)
        });
        Self {
            bits,
            gate,
            borrow: false,
        }
    }

    /// An accepted bit subtracts through the current field until its
    /// delimiter. Uniqueness rules out a second bit before the same end.
    fn collapse(&mut self, hits: u64, n: usize, last: bool, w: &mut Work) -> (u64, usize) {
        let Some(gate) = &mut self.gate else {
            return (hits, n);
        };
        let read = n - usize::from(last);
        let mut ends = if read == 0 {
            0
        } else {
            gate.read(self.bits, read, w)
        };
        if last {
            ends |= 1 << read;
        }
        let (v, first) = ends.overflowing_sub(hits);
        let (v, second) = v.overflowing_sub(u64::from(self.borrow));
        self.borrow = first || second;
        debug_assert!(!last || !self.borrow);
        let selected = ends & !v;
        let width = ends.count_ones() as usize;
        let packed = if ends == selected {
            low(width)
        } else {
            extract(selected, ends)
        };
        (packed, width)
    }
}

struct EdgeFlags<'a> {
    objects: Prefix<'a>,
    residue: Option<(&'a Bits, Gate)>,
    rows: Ends<'a>,
    left: usize,
    pending: u128,
    width: usize,
}

impl EdgeFlags<'_> {
    /// Always enter with fewer than 64 residual flags. A refill may
    /// produce 64 more, or none when a group spans the entire word.
    fn take(&mut self, n: usize, w: &mut Work) -> u64 {
        debug_assert!(self.width < 64 && n <= 64);
        while self.width < n {
            let k = self.left.min(64);
            assert_ne!(k, 0);
            let mut mask = self.objects.take::<true>(k, w);
            if mask != 0 {
                if let Some((bits, gate)) = &mut self.residue {
                    let keep = gate.read(bits, mask.count_ones() as usize, w);
                    mask = scatter(keep, mask);
                }
            }
            self.left -= k;
            let (bits, count) = self.rows.collapse(mask, k, self.left == 0, w);
            self.pending |= (bits as u128) << self.width;
            self.width += count;
            w.buffered += count as u64;
        }
        let flags = self.pending as u64 & low(n);
        self.pending >>= n;
        self.width -= n;
        flags
    }
}

pub(in super::super::super) struct SubjectFlow<'a> {
    source: Prefix<'a>,
    path: RowPath<'a>,
    subjects: Ends<'a>,
    flags: EdgeFlags<'a>,
    groups: usize,
    first: usize,
}

impl<'a> SubjectFlow<'a> {
    /// Pay endpoint rank and any initial partial words now. Future
    /// reads equal the remaining payload words on every successful path.
    pub(in super::super::super) fn seed(
        index: &'a Relation,
        subjects: Span,
        predicate: usize,
        object: usize,
        w: &mut Work,
    ) -> Option<(Self, Span, u64)> {
        let mut path = RowPath::default();
        let mut pending = 0;
        let groups = index.subjects.expand(subjects.clone(), w);
        let (source, rows) = Prefix::seed(
            &index.predicates,
            groups.clone(),
            (0, predicate as u32),
            w,
            |span| pending += future(span),
        )?;
        let (rows, objects, label) = index.bands.flag_path(rows, object, &mut path, w)?;
        let delimiters = index.bands.starts();
        let edges = if delimiters.len() == 0 {
            rows.clone()
        } else {
            delimiters.expand(rows.clone(), w)
        };
        let (objects, mut terminal) =
            Prefix::seed(objects, edges.clone(), (0, label as u32), w, |span| {
                pending += future(span)
            })?;
        let residue = path.finish(&mut terminal, &mut pending, w);
        let flags = EdgeFlags {
            objects,
            residue,
            rows: Ends::new(delimiters, &edges, rows.len(), &mut pending, w),
            left: edges.len(),
            pending: 0,
            width: 0,
        };
        let stream = Self {
            source,
            path,
            subjects: Ends::new(&index.subjects, &groups, subjects.len(), &mut pending, w),
            flags,
            groups: groups.len(),
            first: subjects.start,
        };
        Some((stream, terminal, pending))
    }

    /// Return each nonempty (subject origin, matching flags) in order.
    /// Partial words are consecutive in source coordinates, so a zero
    /// word advances the origin even when the caller sees no output.
    pub(in super::super::super) fn next(&mut self, w: &mut Work) -> Option<(usize, u64)> {
        while self.groups > 0 {
            let k = self.groups.min(64);
            let allowed = self.source.take::<true>(k, w);
            let n = allowed.count_ones() as usize;
            let selected = self.path.pull(n, w, |k, w| self.flags.take(k, w));
            let hits = if selected == 0 {
                0
            } else if selected == low(n) {
                allowed
            } else {
                scatter(selected, allowed)
            };
            self.groups -= k;
            let (mask, width) = self.subjects.collapse(hits, k, self.groups == 0, w);
            let first = self.first;
            self.first += width;
            if mask != 0 {
                return Some((first, mask));
            }
        }
        debug_assert_eq!((self.flags.left, self.flags.width), (0, 0));
        None
    }
}
