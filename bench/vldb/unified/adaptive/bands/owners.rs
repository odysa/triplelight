//! Project every requested subset in a strip in one forward pass.
//! A word can straddle source bands and a target can straddle words.
//! Keep the plane cache on the word and carry the unfinished target.
use super::{choice::MAX_BITS, Bands};
use crate::contract::Work;

struct Word<'a> {
    ends: u64,
    columns: [usize; 64],
    available: u64,
    stored: &'a [u64],
    loaded: u16,
    cache: [u64; MAX_BITS],
}

impl Word<'_> {
    fn plane(&mut self, bit: usize) -> u64 {
        if self.loaded & (1 << bit) == 0 {
            self.cache[bit] = self.stored[bit];
            self.loaded |= 1 << bit;
        }
        self.cache[bit]
    }

    /// Restrict each dyadic source interval to masks relevant in this
    /// word. Constant intervals need none of the remaining source bits.
    fn divide(
        &mut self,
        rows: &[u64],
        bits: usize,
        mut live: u64,
        columns: &[u64],
        emit: &mut impl FnMut(usize, u64, u64),
    ) {
        if live == 0 || self.available == 0 {
            return;
        }
        let first = rows[0] & self.available;
        if rows[1..].iter().any(|&mask| mask & self.available != first) {
            let half = 1usize << (bits - 1);
            if half >= rows.len() {
                self.divide(rows, bits - 1, live, columns, emit);
            } else {
                let high = self.plane(bits - 1) & live;
                self.divide(&rows[..half], bits - 1, live ^ high, columns, emit);
                self.divide(&rows[half..], bits - 1, high, columns, emit);
            }
            return;
        }
        if first == 0 {
            return;
        }
        while live != 0 {
            let before = live.isolate_lowest_one() - 1;
            let slot = (self.ends & before).count_ones() as usize;
            let target = self.columns[slot];
            let after = self.ends & !before;
            let last = after.isolate_lowest_one();
            let selected = live & (last | last.wrapping_sub(1));
            let owners = first & columns[target];
            if owners != 0 {
                emit(target, owners, u64::from(selected.count_ones()));
            }
            live ^= selected;
        }
    }
}

impl Bands {
    /// Return terminal and source words inspected and the full source
    /// plane budget. The inverse directory is never read by this plan.
    pub(in super::super) fn owned(
        &self,
        rows: &[u64],
        columns: &[u64],
        sweep: bool,
        w: &mut Work,
        emit: impl FnMut(usize, u64, u64),
    ) -> (u64, u64, u64) {
        let (terminals, sources, buffered) = if sweep {
            let spans = self
                .occurrences
                .0
                .sweep(w)
                .enumerate()
                .map(|(i, n)| i + 1 + n as usize);
            let targets = self.targets.sweep(w).map(|id| id as usize);
            self.pass(rows, columns, spans, targets, emit)
        } else {
            let mut boundaries = Work::default();
            let spans =
                (0..self.occurrences.len()).map(|i| self.occurrences.range(i, &mut boundaries).end);
            let targets = (0..self.targets.len()).map(|i| self.targets.get(i, w) as usize);
            let result = self.pass(rows, columns, spans, targets, emit);
            w.read_bytes += boundaries.read_bytes;
            result
        };
        w.buffered += buffered;
        w.read_bytes += 1 + 8 * (sources + terminals);
        (terminals, sources, terminals * self.bits as u64)
    }

    fn pass(
        &self,
        rows: &[u64],
        columns: &[u64],
        mut spans: impl Iterator<Item = usize>,
        mut targets: impl Iterator<Item = usize>,
        mut emit: impl FnMut(usize, u64, u64),
    ) -> (u64, u64, u64) {
        let mut group = 0;
        let mut end = spans.next();
        let mut buffered = 0;
        let mut carried = None;
        let mut sources = 0;
        let mut terminals = 0;
        let blocks = self.data.blocks();
        let chunks = blocks.len();
        for (i, block) in blocks.enumerate() {
            let start = i * 64;
            let mut word = Word {
                ends: block[0],
                columns: [0; 64],
                available: 0,
                stored: &block[1..],
                loaded: 0,
                cache: [0; MAX_BITS],
            };
            terminals += 1;
            let complete = word.ends.count_ones() as usize;
            let partial = word.ends >> 63 == 0 && i + 1 < chunks;
            let count = complete + usize::from(partial);
            for dest in &mut word.columns[..count] {
                let col = carried.take().unwrap_or_else(|| targets.next().unwrap());
                *dest = col;
                word.available |= columns[col];
            }
            buffered += count as u64;
            if partial {
                carried = Some(word.columns[complete]);
            }
            let mut at = start;
            while at < start + 64 {
                let Some(boundary) = end else { break };
                let stop = boundary.min(start + 64);
                let live = (u64::MAX << (at - start)) & (u64::MAX >> (start + 64 - stop));
                let base = group << self.bits;
                let members = &rows[base..(base + (1 << self.bits)).min(rows.len())];
                word.divide(members, self.bits, live, columns, &mut emit);
                at = stop;
                if at == boundary {
                    group += 1;
                    end = spans.next();
                }
            }
            sources += u64::from(word.loaded.count_ones());
        }
        debug_assert!(targets.next().is_none() && end.is_none() && carried.is_none());
        (terminals, sources, buffered)
    }
}
