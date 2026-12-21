//! Tile the matrix from maximal vertical runs. A horizontal sweep
//! has two events per run even when it represents many RDF edges.
use super::super::grammar::Production;
use super::Cover;
use std::collections::BTreeMap;
use std::ops::Range;

pub(super) type Tile = [Range<usize>; 2];

struct Runs {
    spans: Vec<Range<usize>>,
    offsets: Vec<usize>,
    owners: Vec<usize>,
}

pub(super) fn partition(
    rules: impl Iterator<Item = Production>,
    cover: Cover,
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
    let tiles = match cover {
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

    fn horizontal(&self) -> Vec<Tile> {
        let mut events = Vec::with_capacity(2 * self.owners.len());
        for (t, list) in self.lists().enumerate() {
            for &h in list {
                events.push((self.spans[h].start, true, t));
                events.push((self.spans[h].end, false, t));
            }
        }
        events.sort_unstable();
        let mut sweep = Sweep::default();
        for (row, insert, col) in events {
            if insert {
                sweep.insert(row, col);
            } else {
                sweep.remove(row, col);
            }
        }
        debug_assert!(sweep.active.is_empty());
        sweep.finished
    }
}

#[derive(Default)]
struct Sweep {
    // Map each maximal active column interval's start to its end and birth row.
    active: BTreeMap<usize, (usize, usize)>,
    finished: Vec<Tile>,
}

impl Sweep {
    fn close(&mut self, at: usize, start: usize) -> usize {
        let (end, birth) = self.active.remove(&start).unwrap();
        // Intermediate intervals formed within a boundary have zero height.
        if birth < at {
            self.finished.push([birth..at, start..end]);
        }
        end
    }

    fn remove(&mut self, at: usize, col: usize) {
        let left = *self.active.range(..=col).next_back().unwrap().0;
        let end = self.close(at, left);
        debug_assert!(col < end);
        if left < col {
            self.active.insert(left, (col, at));
        }
        if col + 1 < end {
            self.active.insert(col + 1, (end, at));
        }
    }

    fn insert(&mut self, at: usize, col: usize) {
        let mut start = col;
        let mut end = col + 1;
        if let Some((&first, &(last, _))) = self.active.range(..col).next_back() {
            if last == col {
                self.close(at, first);
                start = first;
            }
        }
        if self.active.contains_key(&end) {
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
}
