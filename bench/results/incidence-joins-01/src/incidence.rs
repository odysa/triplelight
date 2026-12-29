//! The two directions share IDs. The optional permutation stores only positions.
use super::{
    Result, ensure,
    packed::{Codec, Column},
};
use std::ops::Range;

pub struct Side {
    keys: Column,
    labels: Column,
    ends: Column,
    order: Column,
}

impl Side {
    pub fn anchors(values: impl Iterator<Item = u64> + Clone, codec: Codec) -> Self {
        let keys = Column::encode(values, codec);
        let n = keys.len() as u64;
        Self {
            keys,
            labels: Column::encode(0..n, codec),
            ends: Column::encode(1..1 + n, codec),
            order: Column::encode(std::iter::empty(), codec),
        }
    }
    pub fn memberships(keys: Column, ids: &[u32], groups: usize, codec: Codec) -> Self {
        let mut ends = vec![0u32; groups];
        for &g in ids {
            ends[g as usize] += 1
        }
        let mut total = 0;
        for end in &mut ends {
            total += *end;
            *end = total
        }
        let labels = Column::encode(ids.iter().map(|&i| i as u64), codec);
        let directory = Column::encode(ends.iter().map(|&i| i as u64), codec);
        let mut rank = Vec::new();
        if !ids.is_sorted() {
            rank.resize(ids.len(), 0u32);
            for (i, &g) in ids.iter().enumerate().rev() {
                let at = &mut ends[g as usize];
                *at -= 1;
                rank[*at as usize] = i as u32;
            }
        }
        drop(ends);
        let order = Column::encode(rank.iter().map(|&x| x as u64), codec);
        Self {
            keys,
            labels,
            ends: directory,
            order,
        }
    }
    pub fn build(mut pairs: Vec<(u64, usize)>, groups: usize, codec: Codec) -> Self {
        pairs.sort_unstable();
        let n = pairs.len();
        let mut ends = vec![0usize; groups];
        for &(_, g) in &pairs {
            ends[g] += 1
        }
        let mut start = 0;
        for x in &mut ends {
            start += *x;
            *x = start
        }
        let mut rank = Vec::new();
        if !pairs.iter().map(|p| p.1).is_sorted() {
            rank.resize(n, 0);
            // Stable counting sort. Scattering backwards lets the cursor
            // start at each exclusive end.
            let mut next = ends.clone();
            for (i, &(_, g)) in pairs.iter().enumerate().rev() {
                next[g] -= 1;
                rank[next[g]] = i as u64;
            }
        }
        Self {
            keys: Column::encode(pairs.iter().map(|p| p.0), codec),
            labels: Column::encode(pairs.iter().map(|p| p.1 as u64), codec),
            ends: Column::encode(ends.iter().map(|&i| i as u64), codec),
            order: Column::encode(rank.iter().copied(), codec),
        }
    }

    pub fn len(&self) -> usize {
        self.keys.len()
    }
    pub fn key(&self, i: usize) -> u64 {
        self.keys.at(i)
    }
    pub fn label(&self, i: usize) -> u64 {
        self.labels.at(i)
    }
    pub fn group(&self, g: usize) -> Range<usize> {
        let start = if g == 0 {
            0
        } else {
            self.ends.at(g - 1) as usize
        };
        start..self.ends.at(g) as usize
    }
    pub fn member(&self, r: usize) -> u64 {
        self.key(self.slot(r))
    }
    fn slot(&self, r: usize) -> usize {
        if self.order.len() == 0 {
            r
        } else {
            self.order.at(r) as usize
        }
    }
    pub fn next_key(&self, i: usize) -> usize {
        let key = self.key(i);
        let mut end = i + 1;
        while end < self.len() && self.key(end) == key {
            end += 1
        }
        end
    }
    /// A grouped layout must coalesce equal neighborhoods. The reader
    /// already checked the stable inverse, so an exact match can occur
    /// only among groups whose *first* term is this key. Never build
    /// the expanded relation, even for these deep checks.
    pub fn check_distinct(&self, limit: usize) -> Result<()> {
        let mut starts = Vec::new();
        let mut first = 0;
        while first < self.len() {
            let end = self.next_key(first);
            if end > first + 1 {
                starts.clear();
                for i in first..end {
                    let r = self.group(self.label(i) as usize);
                    if self.slot(r.start) == i {
                        ensure(starts.len() < limit, "check grouping cell limit")?;
                        starts.push(r);
                    }
                }
                let cmp = |a: &Range<usize>, b: &Range<usize>| {
                    a.len().cmp(&b.len()).then_with(|| {
                        a.clone()
                            .map(|i| self.member(i))
                            .cmp(b.clone().map(|i| self.member(i)))
                    })
                };
                starts.sort_unstable_by(cmp);
                ensure(
                    starts.windows(2).all(|v| cmp(&v[0], &v[1]).is_ne()),
                    "equal neighborhoods not grouped",
                )?;
            }
            first = end;
        }
        Ok(())
    }
    pub fn singleton_order(&self) -> bool {
        self.order.len() == 0 && self.ends.len() == self.keys.len()
    }
    /// Exponential bound from a monotone cursor.
    pub fn skip_to(&self, mut from: usize, target: u64) -> usize {
        let mut step = 1;
        while from < self.len() && self.key(from) < target {
            let mut high = (from + step + 1).min(self.len());
            from += 1;
            if high == self.len() || self.key(high) >= target {
                while from < high {
                    let mid = from + (high - from) / 2;
                    if self.key(mid) < target {
                        from = mid + 1
                    } else {
                        high = mid
                    }
                }
                return from;
            }
            from = high;
            step *= 2;
        }
        from
    }
    pub fn seek(&self, key: u64) -> usize {
        let (mut a, mut b) = (0, self.len());
        while a < b {
            let m = a + (b - a) / 2;
            if self.key(m) < key { a = m + 1 } else { b = m }
        }
        a
    }
    pub fn bytes(&self) -> usize {
        self.keys.bytes() + self.labels.bytes() + self.ends.bytes() + self.order.bytes()
    }
    pub fn navigation(&self) -> usize {
        self.ends.bytes() + self.order.bytes()
    }
    pub fn pack(&self, out: &mut Vec<u8>) {
        for c in [&self.keys, &self.labels, &self.ends, &self.order] {
            c.pack(out)
        }
    }

    pub fn read(
        src: &mut &[u8],
        n: usize,
        c: usize,
        partition: bool,
        stars: bool,
        scratch: usize,
    ) -> Result<Self> {
        let keys = Column::read(src, n)?;
        let n = keys.len();
        let labels = Column::read(src, n)?;
        let ends = Column::read(src, c)?;
        let order = Column::read(src, n)?;
        ensure(
            n >= c
                && labels.len() == n
                && ends.len() == c
                && (order.len() == 0 || order.len() == n),
            "column lengths",
        )?;
        let s = Self {
            keys,
            labels,
            ends,
            order,
        };
        let mapped = s.order.len() != 0;
        // A small group directory fits better than a random probe into the
        // endpoint table. Advance the next expected rank per group in
        // (key,label) order. The final end check certifies every slot.
        let direct = mapped && c <= n / 16 && c <= 1 << 20 && c <= scratch;
        let mut next = if direct {
            Vec::with_capacity(c)
        } else {
            Vec::new()
        };
        let mut cursor = 0usize;
        for g in 0..c {
            let high = s.ends.at(g) as usize;
            ensure(
                cursor < high && high <= n && (!stars || high == cursor + 1),
                "invalid group extent",
            )?;
            if direct {
                next.push(cursor as u32)
            }
            cursor = high;
        }
        ensure(cursor == n, "incomplete group directory")?;
        // Stage the expected stable inverse only when it fits a bounded
        // scratch allocation. Compare every encoded slot in a sequential
        // pass rather than decoding unpredictable pages in the inner loop.
        let stage = direct && n <= 16_777_216 && n <= scratch;
        let mut order = if stage { vec![0u32; n] } else { Vec::new() };
        let mut monotone = true;
        let (mut last_key, mut last_label) = (0, 0);
        let mut keys = [0u64; 64];
        let mut ids = [0u64; 64];
        for first in (0..n).step_by(64) {
            let count = (n - first).min(64);
            s.keys.block(first, &mut keys[..count]);
            s.labels.block(first, &mut ids[..count]);
            for k in 0..count {
                let i = first + k;
                let key = keys[k];
                let g = ids[k] as usize;
                ensure(g < c, "unknown rectangle")?;
                if i > 0 {
                    ensure(
                        last_key < key || (!partition && last_key == key && last_label < g),
                        "bad incidence order or overlapping anchors",
                    )?;
                    monotone &= last_label <= g;
                }
                (last_key, last_label) = (key, g);
                if direct {
                    let rank = next[g] as usize;
                    ensure(rank < n, "unmapped rank")?;
                    if stage {
                        order[rank] = i as u32
                    } else {
                        ensure(s.slot(rank) == i, "wrong group permutation")?
                    }
                    next[g] += 1;
                }
            }
        }
        if stage {
            ensure(s.order.matches(&order), "wrong group permutation")?
        }
        ensure(monotone != mapped, "redundant or missing navigation")?;
        if direct {
            for (g, count) in next.into_iter().enumerate() {
                ensure(count as u64 == s.ends.at(g), "group extent mismatch")?;
            }
        } else if !mapped {
            // Sorted labels, nonempty runs, and the last label of each run
            // alone do not rule out an early transition. Check both ends.
            for g in 0..c {
                let run = s.group(g);
                ensure(
                    s.label(run.start) == g as u64 && s.label(run.end - 1) == g as u64,
                    "bad sorted extent",
                )?;
            }
        } else {
            // Key order is strict within one label. Testing monotone
            // positions certifies sorted group members without re-reading keys.
            for g in 0..c {
                let mut lo = 0;
                for rank in s.group(g) {
                    let i = s.slot(rank);
                    ensure(
                        i >= lo && i < n && s.label(i) == g as u64,
                        "bad membership address",
                    )?;
                    lo = i + 1;
                }
            }
        }
        Ok(s)
    }
}
