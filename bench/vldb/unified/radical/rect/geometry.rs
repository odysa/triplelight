//! Tile the matrix from maximal vertical runs. A horizontal sweep
//! has two events per run even when it represents many RDF edges.
use super::super::grammar::Production;
use super::chords::{self, Chord};
use super::price::Price;
use super::{Cover, GeometryWork, Target};
use std::collections::{BTreeMap, BTreeSet};
use std::ops::Range;

pub(super) type Tile = [Range<usize>; 2];

struct Runs {
    spans: Vec<Range<usize>>,
    offsets: Vec<usize>,
    owners: Vec<usize>,
}

pub(super) fn partition(
    rules: impl Iterator<Item = Production>,
    subjects: &[u64],
    target: Target,
    work: &mut GeometryWork,
) -> (Vec<[u64; 2]>, Vec<Tile>) {
    let mut spans = Vec::new();
    let mut posts = Vec::new();
    for (h, (span, labels)) in rules.enumerate() {
        spans.push(span);
        posts.extend(labels.into_iter().map(|key| (key, h)));
    }
    posts.sort_unstable();
    let mut keys = Vec::new();
    let mut offsets = Vec::new();
    let mut owners = Vec::with_capacity(posts.len());
    for (key, h) in posts {
        if keys.last() != Some(&key) {
            keys.push(key);
            offsets.push(owners.len());
        }
        owners.push(h);
    }
    offsets.push(owners.len());
    let runs = Runs {
        spans,
        offsets,
        owners,
    };
    work.runs = runs.owners.len();
    let tiles = match target {
        Target::Priced(unit, queries) => {
            runs.minimum(Some(queries.compile(subjects, &keys, unit)), work)
        }
        Target::Fixed(cover) => match cover {
            Cover::Minimum => runs.minimum(None, work),
            Cover::Classes => runs.classes(),
            Cover::Vertical => runs.vertical(),
            Cover::Horizontal => runs.horizontal(),
            Cover::Best => {
                let v = runs.vertical();
                let h = runs.horizontal();
                if v.len() <= h.len() {
                    v
                } else {
                    h
                }
            }
        },
    };
    (keys, tiles)
}

impl Runs {
    fn lists(&self) -> impl Iterator<Item = &[usize]> {
        self.offsets.windows(2).map(|s| &self.owners[s[0]..s[1]])
    }

    fn classes(&self) -> Vec<Tile> {
        let mut tiles = Vec::new();
        let mut lists = self.lists().enumerate().peekable();
        while let Some((first, owners)) = lists.next() {
            let mut end = first + 1;
            while lists.next_if(|&(_, v)| v == owners).is_some() {
                end += 1;
            }
            tiles.extend(owners.iter().map(|&h| [self.spans[h].clone(), first..end]));
        }
        tiles
    }

    fn vertical(&self) -> Vec<Tile> {
        let mut tiles: Vec<Tile> = Vec::new();
        let mut prior = vec![usize::MAX; self.spans.len()];
        for (t, list) in self.lists().enumerate() {
            for &h in list {
                if let Some([_, labels]) = tiles.get_mut(prior[h]) {
                    if labels.end == t {
                        labels.end += 1;
                        continue;
                    }
                }
                prior[h] = tiles.len();
                tiles.push([self.spans[h].clone(), t..t + 1]);
            }
        }
        tiles
    }

    fn events(&self) -> Vec<Event> {
        let mut events = Vec::with_capacity(2 * self.owners.len());
        for (t, list) in self.lists().enumerate() {
            for &h in list {
                events.push((self.spans[h].start, t, t + 1, true));
                events.push((self.spans[h].end, t, t + 1, false));
            }
        }
        events.sort_unstable();
        events
    }

    fn horizontal(&self) -> Vec<Tile> {
        Sweep::tile(&self.events(), &[], None)
    }

    /// Every overlapping pair gives a common segment. Both endpoints
    /// are reflex precisely when neither endpoint of the pair agrees.
    fn vertical_chords(&self) -> Vec<Chord> {
        let mut chords = Vec::new();
        for (i, bounds) in self.offsets.windows(3).enumerate() {
            let (mut a, mut b) = (bounds[0], bounds[1]);
            while a < bounds[1] && b < bounds[2] {
                let x = &self.spans[self.owners[a]];
                let y = &self.spans[self.owners[b]];
                let lo = x.start.max(y.start);
                let hi = x.end.min(y.end);
                if lo < hi && x.start != y.start && x.end != y.end {
                    chords.push((i + 1, lo, hi));
                }
                a += usize::from(x.end <= y.end);
                b += usize::from(y.end <= x.end);
            }
        }
        chords
    }

    fn minimum(&self, price: Option<Price>, work: &mut GeometryWork) -> Vec<Tile> {
        let events = self.events();
        let mut horizontal = Vec::new();
        let base = Sweep::tile(&events, &[], Some(&mut horizontal));
        let vertical = self.vertical_chords();
        work.vertical_chords = vertical.len();
        work.horizontal_chords = horizontal.len();
        let (primary, other) = if price.as_ref().is_some_and(Price::reversed) {
            (&horizontal, &vertical)
        } else {
            (&vertical, &horizontal)
        };
        let unit = price.as_ref().map_or(1, Price::coefficient);
        let weights = price
            .as_ref()
            .map_or_else(|| vec![1; primary.len()], |p| p.weights(primary));
        let barriers = chords::choose(primary, other, unit, &weights, work);
        if let Some(price) = price {
            if price.reversed() {
                if barriers.is_empty() {
                    return self.vertical();
                }
                // Each horizontal tile adds or removes a whole interval
                // of subject ranks. Its interior sees no barrier change.
                let mut opposite = Vec::with_capacity(2 * base.len());
                for [s, t] in base {
                    opposite.extend([
                        (t.start, s.start, s.end, true),
                        (t.end, s.start, s.end, false),
                    ]);
                }
                opposite.sort_unstable();
                let mut tiles = Sweep::tile(&opposite, &barriers, None);
                for tile in &mut tiles {
                    tile.swap(0, 1);
                }
                return tiles;
            }
            if barriers.is_empty() {
                return base;
            }
            return Sweep::tile(&events, &barriers, None);
        }
        if work.flow as usize == vertical.len().min(horizontal.len()) {
            return if vertical.len() >= horizontal.len() {
                self.vertical()
            } else {
                base
            };
        }
        let goal = base.len() + work.flow as usize - vertical.len();
        drop(base);
        let tiles = Sweep::tile(&events, &barriers, None);
        assert_eq!(tiles.len(), goal);
        tiles
    }
}

type Event = (usize, usize, usize, bool);

#[derive(Default)]
struct Sweep {
    active: BTreeMap<usize, (usize, usize)>,
    blocked: BTreeSet<usize>,
    finished: Vec<Tile>,
}

impl Sweep {
    fn tile(
        events: &[Event],
        barriers: &[Chord],
        mut chords: Option<&mut Vec<Chord>>,
    ) -> Vec<Tile> {
        let mut changes = Vec::with_capacity(2 * barriers.len());
        for &(column, first, last) in barriers {
            changes.extend([(first, column, true), (last, column, false)]);
        }
        changes.sort_unstable();
        let mut changes = changes.into_iter().peekable();
        let mut sweep = Self::default();
        for batch in events.chunk_by(|a, b| a.0 == b.0) {
            let row = batch[0].0;
            for &(_, col, stop, insert) in batch {
                if !insert {
                    sweep.remove(row, col, stop);
                }
            }
            // After removing departures and before inserting arrivals, the
            // active intervals are the common runs of the adjacent rows.
            if let Some(found) = chords.as_deref_mut() {
                for pair in batch.windows(2) {
                    let (a, b) = (pair[0].2, pair[1].1);
                    if a < b && sweep.active.get(&a).is_some_and(|&(end, _)| end == b) {
                        found.push((row, a, b));
                    }
                }
            }
            // At a chord endpoint one side of the split is absent from
            // the common cells. No surviving interval needs splitting.
            while let Some((_, col, start)) = changes.next_if(|c| c.0 == row) {
                if start {
                    sweep.blocked.insert(col);
                } else {
                    sweep.blocked.remove(&col);
                }
            }
            for &(_, col, stop, insert) in batch {
                if insert {
                    sweep.insert(row, col, stop);
                }
            }
        }
        debug_assert!(sweep.active.is_empty());
        debug_assert!(sweep.blocked.is_empty() && changes.next().is_none());
        sweep.finished
    }

    fn close(&mut self, at: usize, start: usize) -> usize {
        let (end, birth) = self.active.remove(&start).unwrap();
        // Intermediate intervals formed within a boundary have zero height.
        if birth < at {
            self.finished.push([birth..at, start..end]);
        }
        end
    }

    fn remove(&mut self, at: usize, col: usize, stop: usize) {
        let left = *self.active.range(..=col).next_back().unwrap().0;
        let end = self.close(at, left);
        debug_assert!(col < stop && stop <= end);
        if left < col {
            self.active.insert(left, (col, at));
        }
        if stop < end {
            self.active.insert(stop, (end, at));
        }
    }

    fn insert(&mut self, at: usize, col: usize, mut end: usize) {
        let mut start = col;
        if let Some((&first, &(last, _))) = self.active.range(..col).next_back() {
            if last == col && !self.blocked.contains(&col) {
                self.close(at, first);
                start = first;
            }
        }
        if self.active.contains_key(&end) && !self.blocked.contains(&end) {
            end = self.close(at, end);
        }
        self.active.insert(start, (end, at));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn columns(mask: u16, transpose: bool) -> Runs {
        let mut spans = Vec::new();
        let mut offsets = vec![0];
        let mut owners = Vec::new();
        for x in 0..4 {
            let bit = |y: usize| {
                let pos = if transpose { y * 4 + x } else { x * 4 + y };
                mask >> pos & 1 != 0
            };
            let mut i = 0;
            while i < 4 {
                let first = i;
                while i < 4 && bit(i) {
                    i += 1;
                }
                if first == i {
                    i += 1;
                    continue;
                }
                let span = first..i;
                let h = spans.iter().position(|v| v == &span).unwrap_or_else(|| {
                    spans.push(span);
                    spans.len() - 1
                });
                owners.push(h);
            }
            offsets.push(owners.len());
        }
        Runs {
            spans,
            offsets,
            owners,
        }
    }

    fn verify(mask: u16, tiles: &[Tile]) {
        let mut covered = 0;
        for [r, c] in tiles {
            assert!(!r.is_empty() && !c.is_empty());
            for x in c.clone() {
                for y in r.clone() {
                    let b = 1u16 << (x * 4 + y);
                    assert_eq!(covered & b, 0);
                    covered |= b;
                }
            }
        }
        assert_eq!(mask, covered);
    }

    #[test]
    fn event_sweep_matches_full_transpose_on_every_four_by_four_grid() {
        for mask in 0..=u16::MAX {
            let x = columns(mask, false);
            let vertical = x.vertical();
            let horizontal = x.horizontal();
            let classes = x.classes();
            verify(mask, &vertical);
            verify(mask, &horizontal);
            verify(mask, &classes);
            assert!(vertical.len() <= classes.len());
            let sorted = |tiles: Vec<Tile>, transpose: bool| {
                let mut ids = Vec::new();
                for mut tile in tiles {
                    if transpose {
                        tile.swap(0, 1);
                    }
                    ids.push(tile.map(|s| (s.start, s.end)));
                }
                ids.sort_unstable();
                ids
            };
            let opposite = columns(mask, true).vertical();
            assert_eq!(sorted(horizontal, false), sorted(opposite, true));
        }
    }
    fn exact(mask: u16, memo: &mut [u8]) -> u8 {
        if mask == 0 {
            return 0;
        }
        if memo[mask as usize] != 0 {
            return memo[mask as usize];
        }
        let bit = mask.trailing_zeros();
        let mut best = 16;
        let (x, y) = (bit / 4, bit % 4);
        for last in x..4 {
            let mut area = 0;
            for end in y..4 {
                for i in x..=last {
                    area |= 1u16 << (4 * i + end);
                }
                if mask & area != area {
                    break;
                }
                best = best.min(1 + exact(mask ^ area, memo));
            }
        }
        memo[mask as usize] = best;
        best
    }

    #[test]
    fn run_event_partition_is_minimum_on_every_four_by_four_grid() {
        let mut answers = vec![0; 65536];
        let mut strict = 0;
        for mask in 0..=u16::MAX {
            let input = columns(mask, false);
            let mut work = GeometryWork::default();
            let tiles = input.minimum(None, &mut work);
            verify(mask, &tiles);
            assert_eq!(
                tiles.len(),
                exact(mask, &mut answers) as usize,
                "mask {mask}"
            );
            let best = input.vertical().len().min(input.horizontal().len());
            strict += usize::from(tiles.len() < best);
            assert_eq!(
                best - tiles.len(),
                work.vertical_chords.min(work.horizontal_chords) - work.flow as usize
            );
        }
        assert_eq!(strict, 1422);
    }
    fn optimal_weight(mask: u16, loss: &impl Fn(&Tile) -> u128, memo: &mut [Option<u128>]) -> u128 {
        if mask == 0 {
            return 0;
        }
        if let Some(v) = memo[mask as usize] {
            return v;
        }
        let bit = mask.trailing_zeros() as usize;
        let mut best = u128::MAX;
        let (x, y) = (bit / 4, bit % 4);
        for last in x..4 {
            let mut area = 0;
            for end in y..4 {
                for i in x..=last {
                    area |= 1u16 << (4 * i + end);
                }
                if mask & area != area {
                    break;
                }
                let own = loss(&[y..end + 1, x..last + 1]);
                best = best.min(own + optimal_weight(mask ^ area, loss, memo));
            }
        }
        memo[mask as usize] = Some(best);
        best
    }

    #[test]
    fn one_axis_prices_match_exhaustive_tilings_for_both_orientations() {
        use super::super::{Probe, Workload};
        let subjects = [0, 3, 8, u64::MAX];
        let keys = [[0, 0], [0, 8], [2, 5], [u64::MAX, 7]];
        let forward = [
            Probe {
                key: 0,
                low: [0, 0],
                high: None,
                weight: 1,
            },
            Probe {
                key: 3,
                low: [0, 1],
                high: Some([3, 0]),
                weight: 5,
            },
            Probe {
                key: 3,
                low: [0, 1],
                high: Some([3, 0]),
                weight: 3,
            },
            Probe {
                key: 8,
                low: [0, 0],
                high: Some([1, 0]),
                weight: 2,
            },
            Probe {
                key: u64::MAX,
                low: [1, 0],
                high: None,
                weight: u32::MAX,
            },
            Probe {
                key: 2,
                low: [0, 0],
                high: None,
                weight: u32::MAX,
            },
        ];
        let reverse = [
            Probe {
                key: [0, 0],
                low: 0,
                high: None,
                weight: 3,
            },
            Probe {
                key: [0, 8],
                low: 0,
                high: Some(9),
                weight: 2,
            },
            Probe {
                key: [2, 5],
                low: 4,
                high: None,
                weight: 4,
            },
            Probe {
                key: [u64::MAX, 7],
                low: 2,
                high: Some(9),
                weight: 1,
            },
            Probe {
                key: [1, 1],
                low: 0,
                high: None,
                weight: 9,
            },
        ];
        for workload in [Workload::Subjects(&forward), Workload::Labels(&reverse)] {
            for unit in [0, 4] {
                let loss = |tile: &Tile| {
                    let [rows, cols] = tile;
                    let penalty: u128 = match workload {
                        Workload::Subjects(q) => q
                            .iter()
                            .filter(|p| {
                                subjects[rows.clone()].contains(&p.key)
                                    && keys[cols.clone()]
                                        .iter()
                                        .any(|&k| p.low <= k && p.high.is_none_or(|hi| k < hi))
                            })
                            .map(|p| u128::from(p.weight))
                            .sum(),
                        Workload::Labels(q) => q
                            .iter()
                            .filter(|p| {
                                keys[cols.clone()].contains(&p.key)
                                    && subjects[rows.clone()]
                                        .iter()
                                        .any(|&k| p.low <= k && p.high.is_none_or(|hi| k < hi))
                            })
                            .map(|p| u128::from(p.weight))
                            .sum(),
                    };
                    penalty + u128::from(unit)
                };
                let mut answers = vec![None; 65536];
                for mask in 0..=u16::MAX {
                    let input = columns(mask, false);
                    let mut work = GeometryWork::default();
                    let tiles =
                        input.minimum(Some(workload.compile(&subjects, &keys, unit)), &mut work);
                    verify(mask, &tiles);
                    let score = tiles.iter().map(loss).sum::<u128>();
                    let desired = optimal_weight(mask, &loss, &mut answers);
                    assert_eq!(score, desired, "mask {mask}");
                    let fallback = match workload {
                        Workload::Subjects(_) => input.horizontal(),
                        Workload::Labels(_) => input.vertical(),
                    };
                    assert_eq!(
                        fallback.iter().map(loss).sum::<u128>() - score,
                        work.savings
                    );
                }
            }
        }
    }
    #[test]
    fn both_directions_together_can_require_a_different_family() {
        // Rows 1111, 1100, 1000, 1000. There are no double-reflex
        // chords. The two strip partitions each pay 14. Taking the
        // shared 2×2 corner and two dominoes instead pays 13.
        let input = columns(4415, false);
        let score = |tile: &Tile| 1 + tile[0].len() as u128 + tile[1].len() as u128;
        assert!(input.vertical_chords().is_empty());
        assert!(columns(4415, true).vertical_chords().is_empty());
        for strips in [input.vertical(), input.horizontal()] {
            assert_eq!(strips.iter().map(score).sum::<u128>(), 14);
        }
        assert_eq!(optimal_weight(4415, &score, &mut vec![None; 65536]), 13);
    }
}
