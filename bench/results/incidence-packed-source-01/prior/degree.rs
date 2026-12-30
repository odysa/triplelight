//! Temporary degree index over compressed subject runs. Each 64-slot tile
//! needs just one boundary word and two positions in the surrounding runs.
use crate::{Cost, Result, ensure, filled, wire::Frame};

const MIXED: u32 = u32::MAX;

fn update(weight: &mut u32, d: u32) {
    if *weight == 0 {
        *weight = d;
    } else if *weight != d {
        *weight = MIXED;
    }
}

#[derive(Clone, Copy, Default)]
struct Tile {
    starts: u64,
    before: u32,
    after: u32,
}

#[derive(Clone, Copy, Default)]
pub(crate) struct Block {
    subjects: u32,
    uniform: u32,
    sum: u64,
}

impl Block {
    fn see(&mut self, degree: u32) {
        self.subjects += 1;
        self.sum += degree as u64;
        update(&mut self.uniform, degree);
    }

    /// A single object can match at most once per local subject. A full
    /// posting therefore contains each such subject exactly once.
    pub(crate) fn known(&self, n: usize) -> Result<Option<(u64, bool)>> {
        ensure(n <= self.subjects as usize, "too many local subjects")?;
        if self.uniform != MIXED {
            Ok(Some((self.uniform as u64 * n as u64, false)))
        } else if n == self.subjects as usize {
            Ok(Some((self.sum, true)))
        } else {
            Ok(None)
        }
    }
}

pub(crate) struct Runs {
    tiles: Vec<Tile>,
    blocks: Vec<Block>,
    uniform: u32,
    total: u64,
}

impl Runs {
    pub(crate) fn build<const TRACE: bool>(
        f: &Frame<'_>,
        guarded: bool,
        cost: &mut Cost,
    ) -> Result<Self> {
        let mut runs = Self {
            tiles: filled(f.n.div_ceil(64), Tile::default())?,
            blocks: filled(if guarded { f.q } else { 0 }, Block::default())?,
            uniform: 0,
            total: 0,
        };
        if TRACE {
            cost.tiles_bytes = runs.tiles.capacity() * size_of::<Tile>();
            cost.blocks_bytes = runs.blocks.capacity() * size_of::<Block>();
        }
        let (mut last_id, mut start) = (0u64, 0usize);
        let mut mask = 0u64;
        f.subjects.scan::<TRACE>(&mut cost.s, |i, x| {
            ensure(x >= last_id, "unsorted S")?;
            if i == 0 || x != last_id {
                if i != 0 {
                    runs.finish(start, i, f.b);
                }
                start = i;
                last_id = x;
                mask |= 1u64 << (i % 64);
            }
            if i % 64 == 0 {
                runs.tiles[i / 64].before = start as u32;
            }
            if i % 64 == 63 {
                runs.tiles[i / 64].starts = mask;
                mask = 0;
            }
            Ok(())
        })?;
        if !f.n.is_multiple_of(64) {
            runs.tiles[f.n / 64].starts = mask;
        }
        runs.finish(start, f.n, f.b);
        let mut after = f.n as u32;
        for (i, tile) in runs.tiles.iter_mut().enumerate().rev() {
            tile.after = after;
            if tile.starts != 0 {
                after = i as u32 * 64 + tile.starts.trailing_zeros();
            }
        }
        ensure(after == 0, "missing S origin")?;
        Ok(runs)
    }

    fn finish(&mut self, start: usize, end: usize, b: usize) {
        let d = (end - start) as u32;
        // sum d^2 <= n^2 <= 9e16. The weight of every slot in a split
        // subject is its entire frame degree. Count the run once per
        // intersected block for the complete-column guard.
        self.total += d as u64 * d as u64;
        update(&mut self.uniform, d);
        if !self.blocks.is_empty() {
            for block in &mut self.blocks[(start >> b)..=((end - 1) >> b)] {
                block.see(d);
            }
        }
    }

    pub(crate) fn total(&self) -> u128 {
        self.total as u128
    }

    pub(crate) fn uniform(&self) -> Option<u64> {
        (self.uniform != MIXED).then_some(self.uniform as u64)
    }

    pub(crate) fn block(&self, j: usize) -> Block {
        self.blocks[j]
    }

    #[inline(always)]
    pub(crate) fn at<const TRACE: bool>(&self, i: usize, cost: &mut Cost) -> u64 {
        let t = self.tiles[i / 64];
        let k = i % 64;
        let up_to = t.starts << (63 - k);
        let beyond = (t.starts >> k) & !1;
        let start = if up_to == 0 {
            t.before
        } else {
            i as u32 - up_to.leading_zeros()
        };
        let stop = if beyond == 0 {
            t.after
        } else {
            i as u32 + beyond.trailing_zeros()
        };
        if TRACE {
            cost.neighbor_words += u64::from(up_to == 0 || beyond == 0);
        }
        u64::from(stop - start)
    }
}

/// Most frequent in-degree among edges, not among objects. A long posting
/// consumes at least 1025 rows and thus one of at most floor(n / 1025)
/// exceptional positions. Sorting that short vector keeps space explicit.
pub(crate) fn pivot<const TRACE: bool>(f: &Frame<'_>, cost: &mut Cost) -> Result<u64> {
    const BINS: usize = 1025;
    let mut small = filled(BINS, 0u32)?;
    let mut large = Vec::<u32>::new();
    large.try_reserve_exact(f.n / BINS)?;
    if TRACE {
        cost.mode_bytes = (small.capacity() + large.capacity()) * size_of::<u32>();
    }
    let mut at = 0;
    f.ends.scan::<TRACE>(&mut cost.e, |_, end| {
        ensure(at < end && end <= f.n as u64, "invalid E for pivot")?;
        let d = (end - at) as usize;
        if d >= BINS {
            large.push(d as u32);
        } else {
            small[d] += 1;
        }
        at = end;
        Ok(())
    })?;
    ensure(at == f.n as u64, "incomplete E")?;
    if TRACE {
        cost.long_objects = large.len();
    }
    let (mut best, mut mass) = (0, 0);
    let mut try_degree = |d: usize, count: usize| {
        if d * count > mass {
            mass = d * count;
            best = d as u64;
        }
    };
    for (d, &freq) in small.iter().enumerate() {
        try_degree(d, freq as usize);
    }
    large.sort_unstable();
    for equal in large.chunk_by(|a, b| a == b) {
        try_degree(equal[0] as usize, equal.len());
    }
    Ok(best)
}
