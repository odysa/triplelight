//! Query-local reservation for sparse heads and retained packet windows.
//! Independently of interleaving, a single cursor can have at most one
//! unfinished window, bounded by the retained outputs it has already sent.
mod report;
mod root;
use super::{
    forks::{Packet, Walk},
    width, Bands, Work,
};
pub(in super::super) use report::Purchase;
pub(super) use report::{Quote, Report};
use std::mem::size_of;
use std::ops::Range;

// Two 256 KiB planes at most. The fixed-size control can read ahead
// immediately. Credit requires an equivalent prefix of observed output.
const MAX: usize = 1 << 16;
const MIN: usize = 64;

#[derive(Clone, Copy, Default, PartialEq, Eq)]
pub(in super::super) enum WindowMode {
    #[default]
    Off,
    Credit,
    Fixed,
    Cached,
    Ranked,
    Prepaid,
    Refund,
    // Only the unsplit root path can attribute every scalar row.
    Observed,
}

impl WindowMode {
    pub(super) fn accounts(self) -> bool {
        matches!(self, Self::Prepaid | Self::Refund | Self::Observed)
    }
}

#[derive(Default)]
struct Meter {
    plans: u64,
    plan_reads: u64,
    windows: u64,
    loaded: u64,
    consumed: u64,
    delivered: u64,
    largest: u64,
    denied: u64,
    lower: u64,
    deferred: u64,
    loaded_bytes: u64,
    reserved_bytes: u64,
    recovered: u64,
    refused: u64,
}

pub(super) struct Space {
    limit: usize,
    used: usize,
    peak: usize,
    headroom: usize,
    count: Meter,
    buyer: report::Buyer,
    walk: Walk,
}

impl Space {
    pub(super) fn new(words: usize) -> Self {
        Self {
            limit: words.saturating_mul(4),
            used: 0,
            peak: 0,
            headroom: 0,
            count: Meter::default(),
            buyer: report::Buyer::default(),
            walk: Walk::requested(),
        }
    }
    /// Guard all possible future head-array growth separately from
    /// window storage. Head permits continue to see the original grant.
    pub(super) fn protect(&mut self, bytes: usize) {
        self.headroom = bytes;
    }
    fn window_bytes(&self) -> usize {
        (self.limit - self.used).saturating_sub(self.headroom)
    }
    pub(super) fn permit(&mut self, bytes: usize) -> bool {
        if bytes > self.limit - self.used {
            return false;
        }
        self.used += bytes;
        self.peak = self.peak.max(self.used);
        true
    }
    pub(super) fn give_back(&mut self, bytes: usize) {
        self.used -= bytes;
    }
    pub(super) fn peak(&self) -> u64 {
        self.peak as u64
    }
    pub(super) fn counters(&self) -> [u64; 15] {
        let m = &self.count;
        [
            m.plans,
            m.plan_reads,
            m.windows,
            m.loaded,
            m.consumed,
            m.delivered,
            m.largest,
            m.denied,
            m.lower,
            m.deferred,
            m.loaded_bytes,
            m.reserved_bytes,
            m.recovered,
            m.refused,
            self.headroom as u64,
        ]
    }
}

pub(super) struct Credit {
    mode: WindowMode,
    end: usize,
    served: usize,
    skip: usize,
    expense: u64,
    rebate: u64,
    seen: usize,
    retry: usize,
    pending: bool,
    packet: Packet,
}

impl Credit {
    pub(super) fn directory(
        slots: usize,
        mode: WindowMode,
        objects: usize,
        space: &mut Space,
        w: &mut Work,
    ) -> Vec<Self> {
        if mode == WindowMode::Off || objects > 1 << 31 {
            return Vec::new();
        }
        let bytes = slots * size_of::<Self>();
        if bytes > space.window_bytes() || !space.permit(bytes) {
            space.count.denied += 1;
            return Vec::new();
        }
        w.buffered += slots as u64;
        (0..slots)
            .map(|_| Self {
                mode,
                end: 0,
                served: 0,
                skip: 0,
                expense: 0,
                rebate: 0,
                seen: 0,
                retry: 0,
                pending: false,
                packet: Packet::default(),
            })
            .collect()
    }

    /// Guarded modes can pay for support conversion only after enough
    /// retained callbacks. Other modes preserve their original ledger.
    pub(super) fn bind(
        &mut self,
        end: usize,
        w: &mut Work,
        local: impl FnOnce(usize, &mut Work) -> usize,
    ) {
        self.pending = self.mode.accounts();
        self.end = if self.pending { end } else { local(end, w) };
    }

    pub(super) fn map_end(
        &mut self,
        index: &Bands,
        objects: usize,
        space: &mut Space,
        w: &mut Work,
        local: impl FnOnce(usize, &mut Work) -> usize,
    ) {
        if !self.pending || self.served < MIN || index.scalar_floor(width(objects)) == 0 {
            return;
        }
        let before = w.read_bytes;
        self.end = local(self.end, w);
        self.pending = false;
        let bytes = w.read_bytes - before;
        // At most 32 accesses to packed omissions, or one dense rank.
        debug_assert!(bytes <= 256);
        self.expense += bytes;
        space.count.plan_reads += bytes;
    }

    fn refuse(&mut self, space: &mut Space) {
        if self.mode.accounts() {
            self.retry = self.served.saturating_mul(2);
            space.count.refused += 1;
        }
    }

    fn release(&mut self, space: &mut Space) {
        space.give_back(self.packet.bytes());
        self.packet = Packet::default();
    }

    pub(super) fn reset(&mut self, space: &mut Space) {
        self.release(space);
        self.end = 0;
        self.served = 0;
        self.skip = 0;
        self.expense = 0;
        self.rebate = 0;
        self.seen = 0;
        self.retry = 0;
        self.pending = false;
    }

    fn prepare(
        &mut self,
        index: &Bands,
        row: usize,
        objects: usize,
        space: &mut Space,
        w: &mut Work,
    ) {
        if self.pending || row < self.skip || self.served < self.retry {
            space.count.deferred += 1;
            return;
        }
        let earned = if self.mode != WindowMode::Fixed {
            self.served.min(MAX)
        } else {
            MAX
        };
        if earned < MIN {
            return;
        }
        let walk = space.walk;
        let available = walk.capacity(index, space.window_bytes().min(MAX * 8));
        if available < MIN {
            space.count.denied += 1;
            return;
        }
        let before = w.read_bytes;
        let bits = width(objects);
        let floor = index.scalar_floor(bits);
        let total = if self.mode == WindowMode::Ranked || self.mode.accounts() {
            self.served as u64 * floor / 4 + self.rebate
        } else {
            u64::MAX
        };
        let allowance = total - self.expense;
        let ceiling = before.saturating_add(allowance);
        let mut capacity = earned.min(available);
        let plan = if self.mode.accounts() {
            // The rate estimate sets only the requested range. Admission
            // still needs the structural upper bound below.
            let priced = (allowance / (floor * 3 / 2 + 64)).min(MAX as u64) as usize;
            capacity = capacity.min(priced);
            if capacity < MIN {
                return;
            }
            let groups = (capacity * self.seen / self.served).max(1);
            let last = self.end.min(row + groups);
            index.fit_packet::<true>(row..last, capacity, ceiling, walk, w)
        } else {
            index.fit_packet::<false>(row..self.end, capacity, ceiling, walk, w)
        };
        debug_assert!(w.read_bytes <= ceiling);
        self.expense += w.read_bytes - before;
        space.count.plans += 1;
        space.count.plan_reads += w.read_bytes - before;
        let Some((rows, n, bound)) = plan else {
            self.refuse(space);
            return;
        };
        if n < MIN {
            if !matches!(self.mode, WindowMode::Credit | WindowMode::Fixed) {
                self.skip = rows.end;
            }
            self.refuse(space);
            return;
        }
        if self.mode.accounts() && bound > total - self.expense {
            self.refuse(space);
            return;
        }
        let reservation = walk.bytes(index, n);
        if n > capacity || !space.permit(reservation) {
            space.count.denied += 1;
            return;
        }
        let start = w.read_bytes;
        self.packet = index.load_packet(rows, n, walk, w);
        let charged = w.read_bytes - start;
        space.count.loaded_bytes += charged;
        if self.mode.accounts() {
            debug_assert!(charged <= bound);
            self.expense += charged;
            space.count.reserved_bytes += bound;
            self.retry = 0;
        }
        space.give_back(reservation - n * 4);
        space.count.windows += 1;
        space.count.loaded += n as u64;
        space.count.largest = space.count.largest.max(n as u64);
    }

    /// None means a lower direct code stopped the sink before this
    /// retained object was observed. Some(false) counts the final
    /// observed retained object and also stops without further pulls.
    pub(super) fn visit(
        &mut self,
        index: &Bands,
        row: usize,
        objects: &Range<usize>,
        space: &mut Space,
        w: &mut Work,
        mut emit: impl FnMut(usize, &mut Work) -> Option<bool>,
    ) -> bool {
        debug_assert!(self.pending || row < self.end);
        if self.packet.empty() {
            self.prepare(index, row, objects.end, space, w);
        }
        self.seen += 1;
        let loaded = !self.packet.empty();
        let unit = index.scalar_floor(width(objects.end));
        let prior = self.served;
        let start = w.read_bytes;
        let range = (!loaded).then(|| index.axis().group(row, w));
        let packet = loaded.then(|| self.packet.group());
        if let Some(group) = &packet {
            space.group_length(group.len());
        } else if !index.is_forked() {
            space.group_length(range.as_ref().unwrap().len());
        }
        let mut visit = |o, w: &mut Work| {
            let before = w.read_bytes;
            let result = emit(o, w);
            let Some(more) = space.after(index, row, before, w, result) else {
                return false;
            };
            self.served += 1;
            space.count.lower += unit;
            if loaded && matches!(self.mode, WindowMode::Refund | WindowMode::Observed) {
                self.rebate += unit;
                space.count.recovered += unit;
            }
            space.count.delivered += 1;
            space.count.consumed += u64::from(loaded);
            more
        };
        if let Some(range) = range {
            if self.mode != WindowMode::Observed {
                return index.row(range, objects.clone(), w, &mut visit);
            }
            // Only the scalar walk for this row is guaranteed on the
            // unsplit control. Never bank planning, callback or dictionary
            // reads. An interrupted walk gets credit only up to the stop.
            let mut outside = 0;
            let more = index.row(range, objects.clone(), w, &mut |o, w| {
                let before = w.read_bytes;
                let send = visit(o, w);
                outside += w.read_bytes - before;
                send
            });
            let paid = w.read_bytes - start - outside;
            let basic = (self.served - prior) as u64 * unit;
            debug_assert!(paid >= basic);
            let surplus = paid.saturating_sub(basic);
            // Keep the same slot size. The meter distinguishes the
            // measured scalar top-up from loaded-plane reimbursements.
            self.rebate += surplus / 4;
            space.count.lower += surplus;
            return more;
        }
        let more = packet.unwrap().all(|o| visit(o, w));
        if self.packet.empty() {
            self.release(space);
        }
        more
    }
}

#[cfg(test)]
mod tests {
    use super::super::Orientation;
    use super::*;

    fn data() -> (Vec<u32>, Vec<usize>) {
        let mut titles = vec![];
        let mut starts = vec![];
        for i in 0..193 {
            starts.push(titles.len());
            let d = if i == 83 { 8192 } else { 1 + (i * 7) % 13 };
            let mut set = (0..d)
                .map(|j| ((i * 17 + j * 179) % 8192) as u32)
                .collect::<Vec<_>>();
            set.sort_unstable();
            titles.extend(set);
        }
        (titles, starts)
    }

    #[test]
    fn inverse_allocation_respects_every_partial_word_and_cap() {
        let (values, starts) = data();
        let index = Bands::forks(values, starts, 8192, Orientation::Ternary(Some(0)));
        let n = 65536usize;
        for walk in [Walk::Recursive, Walk::Held, Walk::Sweep, Walk::Priced] {
            for k in [0, 1, 63, 64, 65, 127, 128, 129, n - 1, n] {
                let bytes = walk.bytes(&index, k);
                assert_eq!(walk.capacity(&index, bytes), k);
                assert_eq!(walk.capacity(&index, bytes + 7), k);
                if k > 0 {
                    assert_eq!(walk.capacity(&index, bytes - 1), k - 1);
                }
            }
            let grant = 8 * n;
            let m = walk.capacity(&index, grant);
            assert_eq!(m < n, walk != Walk::Recursive);
            assert!(walk.bytes(&index, m) <= grant);
            assert!(walk.bytes(&index, m + 1) > grant);
        }
    }

    #[test]
    fn capped_arithmetic_finds_only_safe_whole_groups_on_every_axis() {
        let (values, mut offsets) = data();
        offsets.push(values.len());
        for depth in [0, 1, 5, 13] {
            let rel = Bands::forks(
                values.clone(),
                offsets[..193].to_vec(),
                8192,
                Orientation::Ternary(Some(depth)),
            );
            for first in [0, 1, 63, 72, 82, 83, 84, 103, 192] {
                for cap in [0, 1, 7, 29, 64, 1024, 8191, 8192, 10000] {
                    let mut w = Work::default();
                    let Some((range, n, bound)) = rel.fit_packet::<true>(
                        first..193,
                        cap,
                        u64::MAX,
                        Walk::requested(),
                        &mut w,
                    ) else {
                        assert!(offsets[first + 1] - offsets[first] > cap);
                        assert_eq!(w.buffered, 0);
                        continue;
                    };
                    assert_eq!(range.start, first);
                    assert!(n > 0 && n <= cap && range.end <= 193);
                    assert_eq!(offsets[range.end] - offsets[first], n);
                    if depth == 0 && range.end < 193 {
                        assert!(offsets[range.end + 1] - offsets[first] > cap);
                    }
                    let before = w.read_bytes;
                    let mut packet = rel.load_packet(range.clone(), n, Walk::requested(), &mut w);
                    assert!(w.read_bytes - before <= bound);
                    for i in range {
                        assert_eq!(
                            packet.group().map(|x| x as u32).collect::<Vec<_>>(),
                            values[offsets[i]..offsets[i + 1]]
                        );
                    }
                    assert!(packet.empty());
                }
            }
        }
    }

    #[test]
    fn admitted_windows_never_run_past_observed_credit_even_when_lower_heads_interrupt() {
        let (values, offsets) = data();
        for depth in [0, 4, 13] {
            let rel = Bands::forks(
                values.clone(),
                offsets.clone(),
                8192,
                Orientation::Ternary(Some(depth)),
            );
            for stop in [1, 31, 64, 65, 128, 512, 1024, 8192, values.len()] {
                for before in [true, false] {
                    let mut w = Work::default();
                    let mut space = Space::new(1 << 18);
                    let mut slots =
                        Credit::directory(1, WindowMode::Credit, 8192, &mut space, &mut w);
                    let actual = &mut slots[0];
                    actual.bind(offsets.len(), &mut w, |i, _| i);
                    let mut seen = vec![];
                    for i in 0..offsets.len() {
                        if !actual.visit(&rel, i, &(0..8192), &mut space, &mut w, |code, _| {
                            if before && seen.len() + 1 == stop {
                                return None;
                            }
                            seen.push(code as u32);
                            Some(seen.len() < stop)
                        }) {
                            break;
                        }
                    }
                    assert_eq!(seen, values[..stop - usize::from(before)]);
                    let [_, _, windows, loaded, consumed, delivered, _, denied, ..] =
                        space.counters();
                    assert_eq!(delivered, seen.len() as u64);
                    assert_eq!(denied, 0);
                    assert!(consumed <= delivered && loaded - consumed <= delivered);
                    if stop <= 64 {
                        assert_eq!(windows, 0);
                    }
                    if stop == values.len() {
                        assert!(windows > 0);
                    }
                    actual.reset(&mut space);
                    assert_eq!(space.used, size_of::<Credit>());
                }
            }
        }
        let mut space = Space::new(1);
        let mut w = Work::default();
        assert!(Credit::directory(2, WindowMode::Credit, 8192, &mut space, &mut w).is_empty());
        assert_eq!(space.counters()[7], 1);
        assert!(
            Credit::directory(1, WindowMode::Fixed, (1 << 31) + 1, &mut space, &mut w).is_empty()
        );
    }
    #[test]
    fn plan_reads_obey_cumulative_rank_floor_through_skew_and_interruption() {
        let (values, offsets) = data();
        for depth in [0, 1, 7, 12, 13] {
            let index = Bands::forks(
                values.clone(),
                offsets.clone(),
                8192,
                Orientation::Ternary(Some(depth)),
            );
            let per_object = index.scalar_floor(13);
            assert_eq!(per_object, ((13 - depth) * 16) as u64);
            for first in [0, 12, 58, 82, 83, 84, 131, 192] {
                for amount in [0, 1, 255, 511, 512, 513, 1024, 4096, 8192] {
                    let mut w = Work {
                        read_bytes: 753,
                        ..Work::default()
                    };
                    let _ = index.fit_packet::<true>(
                        first..193,
                        65536,
                        753 + amount,
                        Walk::requested(),
                        &mut w,
                    );
                    assert!(w.read_bytes <= 753 + amount);
                    assert_eq!(w.buffered, 0);
                }
            }
            for stop in [1, 64, 127, 512, 4053, values.len()] {
                let mut w = Work::default();
                let mut space = Space::new(1 << 18);
                let mut slots = Credit::directory(1, WindowMode::Ranked, 8192, &mut space, &mut w);
                let cursor = &mut slots[0];
                cursor.bind(offsets.len(), &mut w, |i, _| i);
                let mut seen = Vec::new();
                for row in 0..offsets.len() {
                    let more =
                        cursor.visit(&index, row, &(0..8192), &mut space, &mut w, |code, _| {
                            seen.push(code as u32);
                            Some(seen.len() < stop)
                        });
                    assert_eq!(space.count.lower, seen.len() as u64 * per_object);
                    assert!(space.count.plan_reads * 4 <= space.count.lower);
                    if !more {
                        break;
                    }
                }
                assert_eq!(seen, values[..stop]);
                let mut baseline = Work::default();
                let mut scalar = 0;
                for row in 0..offsets.len() {
                    if !index.row(
                        index.axis().group(row, &mut baseline),
                        0..8192,
                        &mut baseline,
                        &mut |_, _| {
                            scalar += 1;
                            scalar < stop
                        },
                    ) {
                        break;
                    }
                }
                assert_eq!(scalar, stop);
                assert!(baseline.read_bytes >= space.count.lower);
            }
        }
    }

    #[test]
    fn certified_short_range_is_charged_once_on_consecutive_sparse_groups() {
        let data = (0..100u32).collect::<Vec<_>>();
        let index = Bands::forks(data, (0..100).collect(), 128, Orientation::Ternary(Some(0)));
        for mode in [WindowMode::Credit, WindowMode::Cached, WindowMode::Ranked] {
            let mut space = Space::new(1 << 16);
            let mut w = Work::default();
            let mut slots = Credit::directory(1, mode, 128, &mut space, &mut w);
            let cursor = &mut slots[0];
            cursor.bind(100, &mut w, |i, _| i);
            for row in 0..100 {
                assert!(
                    cursor.visit(&index, row, &(0..128), &mut space, &mut w, |value, _| {
                        assert_eq!(value, row);
                        Some(true)
                    })
                );
            }
            let [plans, _, windows, _, _, _, _, _, _, deferred, ..] = space.counters();
            assert_eq!(windows, 0);
            if mode == WindowMode::Credit {
                assert_eq!((plans, deferred), (36, 0));
            } else {
                assert_eq!((plans, deferred), (1, 35));
            }
        }
    }
    #[test]
    fn every_projection_quote_covers_the_decoder_with_mixed_group_pressure() {
        let mut seed = 17u64;
        for bits in [1, 3, 7, 12, 23, 31] {
            let alphabet = 1usize << bits;
            let mut marks = Vec::new();
            let mut codes = Vec::new();
            for group in 0..129 {
                marks.push(codes.len());
                let n = alphabet.min(1 + group * 7 % 113);
                let mut labels = Vec::new();
                for i in 0..n {
                    seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                    labels.push(if group % 4 == 0 {
                        i as u32
                    } else {
                        (seed % (alphabet as u64)) as u32
                    });
                }
                labels.sort_unstable();
                labels.dedup();
                codes.extend(labels);
            }
            for axis in [
                Orientation::Ternary(Some(0)),
                Orientation::BranchDepth(3),
                Orientation::Ternary(Some(4)),
                Orientation::Binary,
            ] {
                let index = Bands::forks(codes.clone(), marks.clone(), alphabet, axis);
                for first in [0, 1, 37, 62, 63, 64, 65, 126, 128] {
                    for cap in [1, 8, 9, 63, 64, 65, 511, 512, 65536] {
                        let mut w = Work::default();
                        if let Some((rows, n, bound)) = index.fit_packet::<true>(
                            first..129,
                            cap,
                            u64::MAX,
                            Walk::requested(),
                            &mut w,
                        ) {
                            let before = w.read_bytes;
                            let mut packet =
                                index.load_packet(rows.clone(), n, Walk::requested(), &mut w);
                            let last = marks.get(rows.end).copied().unwrap_or(codes.len());
                            let expected = &codes[marks[first]..last];
                            let mut got = Vec::new();
                            for _ in rows {
                                got.extend(packet.group().map(|x| x as u32));
                            }
                            assert_eq!(got, expected);
                            assert!(packet.empty());
                            assert!(
                                w.read_bytes - before <= bound,
                                "bits {bits}, from {first}, cap {cap}"
                            );
                        }
                    }
                }
            }
        }
    }
}
