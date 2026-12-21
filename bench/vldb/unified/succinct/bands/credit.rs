//! Query-local reservation for sparse heads and retained packet windows.
//! Independently of interleaving, a single cursor can have at most one
//! unfinished window, bounded by the retained outputs it has already sent.
use super::{forks::Packet, width, Bands, Work};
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
}

pub(super) struct Space {
    limit: usize,
    used: usize,
    peak: usize,
    count: Meter,
}

impl Space {
    pub(super) fn new(words: usize) -> Self {
        Self {
            limit: words.saturating_mul(4),
            used: 0,
            peak: 0,
            count: Meter::default(),
        }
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
    pub(super) fn counters(&self) -> [u64; 10] {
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
        ]
    }
}

pub(super) struct Credit {
    mode: WindowMode,
    end: usize,
    served: usize,
    skip: usize,
    expense: u64,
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
        if !space.permit(slots * size_of::<Self>()) {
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
                packet: Packet::default(),
            })
            .collect()
    }

    pub(super) fn carry_until(&mut self, end: usize) {
        self.end = end;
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
    }

    fn prepare(
        &mut self,
        index: &Bands,
        row: usize,
        objects: usize,
        space: &mut Space,
        w: &mut Work,
    ) {
        if row < self.skip {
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
        let available = (space.limit - space.used) / 8;
        if available < MIN {
            space.count.denied += 1;
            return;
        }
        let before = w.read_bytes;
        let ceiling = if self.mode == WindowMode::Ranked {
            let total = self.served as u64 * index.scalar_floor(width(objects)) / 4;
            before.saturating_add(total - self.expense)
        } else {
            u64::MAX
        };
        let plan = index.fit_packet(row..self.end, earned.min(available), ceiling, w);
        debug_assert!(w.read_bytes <= ceiling);
        self.expense += w.read_bytes - before;
        space.count.plans += 1;
        space.count.plan_reads += w.read_bytes - before;
        let Some((rows, n)) = plan else {
            return;
        };
        if n < MIN {
            if matches!(self.mode, WindowMode::Cached | WindowMode::Ranked) {
                self.skip = rows.end;
            }
            return;
        }
        if n > earned || !space.permit(n * 8) {
            space.count.denied += 1;
            return;
        }
        self.packet = index.load_packet(rows, n, width(objects), w);
        space.give_back(n * 4);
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
        debug_assert!(row < self.end);
        if self.packet.empty() {
            self.prepare(index, row, objects.end, space, w);
        }
        let loaded = !self.packet.empty();
        let mut visit = |o, w: &mut Work| {
            let Some(more) = emit(o, w) else {
                return false;
            };
            self.served += 1;
            space.count.lower += index.scalar_floor(width(objects.end));
            space.count.delivered += 1;
            space.count.consumed += u64::from(loaded);
            more
        };
        if !loaded {
            return index.row(index.axis().group(row, w), objects.clone(), w, &mut visit);
        }
        let more = self.packet.group().all(|o| visit(o, w));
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
                    let Some((range, n)) = rel.fit_packet(first..193, cap, u64::MAX, &mut w) else {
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
                    let mut packet = rel.load_packet(range.clone(), n, 13, &mut w);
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
                    actual.carry_until(offsets.len());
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
                    let _ = index.fit_packet(first..193, 65536, 753 + amount, &mut w);
                    assert!(w.read_bytes <= 753 + amount);
                    assert_eq!(w.buffered, 0);
                }
            }
            for stop in [1, 64, 127, 512, 4053, values.len()] {
                let mut w = Work::default();
                let mut space = Space::new(1 << 18);
                let mut slots = Credit::directory(1, WindowMode::Ranked, 8192, &mut space, &mut w);
                let cursor = &mut slots[0];
                cursor.carry_until(offsets.len());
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
            cursor.carry_until(100);
            for row in 0..100 {
                assert!(
                    cursor.visit(&index, row, &(0..128), &mut space, &mut w, |value, _| {
                        assert_eq!(value, row);
                        Some(true)
                    })
                );
            }
            let [plans, _, windows, _, _, _, _, _, _, deferred] = space.counters();
            assert_eq!(windows, 0);
            if mode == WindowMode::Credit {
                assert_eq!((plans, deferred), (36, 0));
            } else {
                assert_eq!((plans, deferred), (1, 35));
            }
        }
    }
}
