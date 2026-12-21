//! Two monotone deletion sets share one immutable column order. A
//! deleted span is global to a layer. A reverse hit is private to the
//! current first label and indexed by the existing BFS arrival ordinal.
use super::{END, Space, Stats};

#[derive(Clone, Copy)]
struct Span {
    owner: u32,
    start: u32,
    stop: u32,
}

impl Span {
    const LIVE: Self = Self {
        owner: END,
        start: 0,
        stop: 0,
    };

    fn size(self) -> u32 {
        self.stop - self.start
    }
}

#[derive(Default)]
pub(super) struct Layer {
    spans: Vec<Span>,
    links: Vec<u32>,
}

impl Layer {
    pub(super) fn charge(n: usize) -> usize {
        size_of::<Span>() * n
    }

    pub(super) fn prepare(&mut self, n: usize, space: &Space<'_>) -> Option<()> {
        self.spans.try_reserve_exact(n).ok()?;
        while self.spans.len() < n {
            space.check();
            self.spans
                .resize(n.min(self.spans.len() + 4096), Span::LIVE);
        }
        Some(())
    }

    fn span(&self, k: u32) -> Option<Span> {
        let owner = self.spans.get(k as usize)?.owner;
        (owner != END).then(|| self.spans[owner as usize])
    }

    pub(super) fn interval(&self, k: u32) -> Option<(u32, u32)> {
        self.span(k).map(|span| (span.start, span.stop))
    }

    /// Rank intervals are row-local. Clear only positions activated
    /// during the prior row. The caller supplies all such positions.
    pub(super) fn reset(&mut self, positions: &mut Vec<u32>, space: &Space<'_>) {
        debug_assert!(self.links.is_empty());
        for (i, k) in positions.drain(..).enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            self.spans[k as usize] = Span::LIVE;
        }
    }

    pub(super) fn advance(&self, k: u32) -> u32 {
        self.span(k).map_or(k, |span| span.stop)
    }

    /// Joining two adjacent intervals rewrites only the smaller one.
    /// Every rewritten position belongs to a block twice as large.
    pub(super) fn erase(&mut self, k: u32, space: &Space<'_>) {
        if self.span(k).is_some() {
            return;
        }
        let left = k.checked_sub(1).and_then(|i| self.span(i));
        let right = self.span(k + 1);
        let owner = match (left, right) {
            (Some(a), Some(b)) => {
                let (big, small) = if a.size() >= b.size() { (a, b) } else { (b, a) };
                for i in small.start..small.stop {
                    if i.is_multiple_of(4096) {
                        space.check()
                    }
                    self.spans[i as usize].owner = big.owner;
                }
                big.owner
            }
            (Some(a), None) | (None, Some(a)) => a.owner,
            (None, None) => k,
        };
        self.spans[k as usize].owner = owner;
        self.spans[owner as usize] = Span {
            owner,
            start: left.map_or(k, |v| v.start),
            stop: right.map_or(k + 1, |v| v.stop),
        };
    }

    /// A denied growth drops only a shortcut. Existing compressed
    /// jumps remain sound, and a miss uses one uncached successor.
    fn link(&mut self, id: u32, stats: &mut Stats, space: &mut Space<'_>) -> Option<&mut u32> {
        let i = id as usize;
        if i >= self.links.len() && !stats.throttled {
            let cap = (i + 1).checked_next_power_of_two()?.max(4);
            let before = self.links.capacity();
            if space.grow(&mut self.links, cap).is_none() {
                stats.throttled = true;
                return None;
            }
            stats.jump_bytes += ((self.links.capacity() - before) * size_of::<u32>()) as u64;
            while self.links.len() < cap {
                space.check();
                self.links.resize(cap.min(self.links.len() + 4096), 0);
            }
        }
        self.links.get_mut(i)
    }

    /// Each hit is one distinct retained reverse arrival for this
    /// label. Temporarily reverse the links of the traversed chain,
    /// then compress them all to the first surviving position. A
    /// later deletion can only move that position farther right.
    pub(super) fn successor(
        &mut self,
        start: u32,
        hit: impl Fn(u32) -> Option<u32>,
        stats: &mut Stats,
        space: &mut Space<'_>,
    ) -> u32 {
        let mut k = self.advance(start);
        let mut chain = END;
        while let Some(id) = hit(k) {
            if stats.hops.is_multiple_of(4096) {
                space.check()
            }
            stats.hops += 1;
            let step = if let Some(link) = self.link(id, stats, space) {
                let next = std::mem::replace(link, chain);
                chain = id;
                next.max(k + 1)
            } else {
                k + 1
            };
            k = self.advance(step);
        }
        let mut n = 0usize;
        while chain != END {
            if n.is_multiple_of(4096) {
                space.check()
            }
            chain = std::mem::replace(&mut self.links[chain as usize], k);
            n += 1;
        }
        k
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::MemoryBudget;

    #[test]
    fn monotone_global_and_sparse_deletions_match_a_fresh_scan_even_when_growth_is_denied() {
        let n = 113u32;
        for limit in [0, 128, 1 << 20] {
            let budget = MemoryBudget::new(limit);
            {
                let mut space = Space::new(Some(&budget), 0, None).unwrap();
                let mut stats = Stats::default();
                let mut layer = Layer::default();
                layer.prepare(n as usize, &space).unwrap();
                let mut deleted = vec![false; n as usize];
                for step in 0..n {
                    let gone = (step * 61) % n;
                    deleted[gone as usize] = true;
                    layer.erase(gone, &space);
                    layer.erase(gone, &space);
                    for label in 0..4 {
                        let hit = |k: u32| {
                            (k < n && (17 * k + 3 * label) % n <= step).then_some(label * n + k)
                        };
                        for start in (0..=n).step_by(3) {
                            let want = (start..n)
                                .find(|&k| !deleted[k as usize] && hit(k).is_none())
                                .unwrap_or(n);
                            assert_eq!(layer.successor(start, hit, &mut stats, &mut space), want);
                        }
                    }
                }
                assert_eq!(stats.throttled, limit < 1 << 20);
                assert_eq!(stats.jump_bytes, budget.used());
                assert!(space.peak() <= limit);
            }
            assert_eq!(budget.used(), 0);
        }
    }
}
