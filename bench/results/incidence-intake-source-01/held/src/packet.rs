//! TLSLSD01 / TLSLSD02. The packet size follows from its dimensions
//! and subject events. Only after strict byte admission do we build planes.
use crate::{fill, reserve, word};
use std::{
    cmp::Reverse,
    io::{self, Write},
};

struct Hot {
    groups: [usize; 3],
    count: usize,
}

impl Hot {
    fn top(ends: &[u32]) -> (Self, usize) {
        let mut top = [(0u32, Reverse(usize::MAX)); 3];
        let mut previous = 0;
        for (i, &end) in ends.iter().enumerate() {
            assert!(end > previous);
            let mut x = (end - previous, Reverse(i));
            previous = end;
            for v in &mut top {
                if x > *v {
                    std::mem::swap(v, &mut x);
                }
            }
        }
        let tail = previous - top.iter().map(|v| v.0).sum::<u32>();
        let mut groups = top.map(|(_, Reverse(i))| i);
        groups.sort_unstable();
        (
            Self {
                groups,
                count: ends.len().min(3),
            },
            tail as usize,
        )
    }

    #[inline]
    fn classify(&self, g: u32) -> Result<u32, u32> {
        self.groups[..self.count]
            .binary_search(&(g as usize))
            .map(|i| i as u32 + 1)
            .map_err(|i| g - i as u32)
    }
}

pub struct Packet {
    hot: Hot,
    n: usize,
    tail: usize,
    radix: usize,
    ids: Vec<u32>,
    starts: Vec<u64>,
}

fn cuts(n: usize, d: usize) -> usize {
    (((n - 1) >> 8) * (1 << d) * if n <= 65536 { 2 } else { 4 }).next_multiple_of(8)
}

fn size(n: usize, d: usize) -> usize {
    8 * d * n.div_ceil(64) + cuts(n, d)
}

// Emit two 64-lane masks at a time. Only the trailing cuts of this
// level need buffering. Return exclusive bucket starts for a stable pass.
fn level(
    n: usize,
    d: usize,
    mut digit: impl FnMut(usize) -> usize,
    out: &mut impl Write,
) -> io::Result<[usize; 4]> {
    let mut directory = reserve::<u8>(cuts(n, d))?;
    let mut counts = [0usize; 4];
    for block in 0..n.div_ceil(64) {
        if block > 0 && block.is_multiple_of(4) {
            for &count in &counts[..1 << d] {
                if n <= 65536 {
                    directory.extend((count as u16).to_le_bytes());
                } else {
                    directory.extend((count as u32).to_le_bytes());
                }
            }
        }
        let mut lo = 0;
        let mut hi = 0;
        for i in block * 64..n.min((block + 1) * 64) {
            let v = digit(i);
            debug_assert!(v < 1 << d);
            counts[v] += 1;
            lo |= (v as u64 & 1) << (i % 64);
            hi |= (v as u64 >> 1) << (i % 64);
        }
        word(out, lo)?;
        if d == 2 {
            word(out, hi)?;
        }
    }
    directory.resize(directory.len().next_multiple_of(8), 0);
    assert_eq!(directory.len(), cuts(n, d));
    out.write_all(&directory)?;
    let mut total = 0;
    for x in &mut counts {
        let k = *x;
        *x = total;
        total += k;
    }
    assert_eq!(total, n);
    Ok(counts)
}

impl Packet {
    pub fn plan(subjects: &[u32], labels: &[u32], ends: &[u32]) -> io::Result<Self> {
        let (hot, tail) = Hot::top(ends);
        let n = subjects.len();
        let mut ids = reserve(n.div_ceil(64))?;
        let mut starts = reserve(n.div_ceil(64))?;
        let mut previous = None;
        let mut seen = 0u32;
        // Each event records the original subject boundary mask and
        // the incoming state even if a subject spans multiple blocks.
        for block in 0..n.div_ceil(64) {
            let incoming = seen;
            let mut active = false;
            let mut start = 0;
            for i in block * 64..n.min((block + 1) * 64) {
                let s = subjects[i];
                if previous != Some(s) {
                    previous = Some(s);
                    start |= 1u64 << (i % 64);
                    seen = 0;
                }
                if let Ok(digit) = hot.classify(labels[i]) {
                    active |= seen != 0;
                    seen |= 1 << (digit - 1);
                }
            }
            if active {
                ids.push(((block as u32) << hot.count) | incoming);
                starts.push(start);
            }
        }
        let radix = (usize::BITS - ends.len().saturating_sub(4).leading_zeros()) as usize;
        Ok(Self {
            hot,
            n,
            tail,
            radix,
            ids,
            starts,
        })
    }

    pub fn bytes(&self) -> usize {
        let mut len = 16 + size(self.n, 2) + 8 * self.starts.len() + 8 * self.ids.len().div_ceil(2);
        for shift in (0..self.radix).step_by(2) {
            len += size(self.tail, (self.radix - shift).min(2));
        }
        len
    }

    pub fn write(self, mut labels: Vec<u32>, out: &mut impl Write) -> io::Result<()> {
        let magic = if self.n <= 65536 {
            b"TLSLSD01"
        } else {
            b"TLSLSD02"
        };
        out.write_all(magic)?;
        word(out, 2 | ((self.ids.len() as u64) << 32))?;
        let mut cold = 0;
        // Filtering cannot overwrite an unread label. Unseen rows are at
        // strictly higher addresses than the compacted cold prefix.
        level(
            self.n,
            2,
            |i| match self.hot.classify(labels[i]) {
                Ok(d) => d as usize,
                Err(x) => {
                    labels[cold] = x;
                    cold += 1;
                    0
                }
            },
            out,
        )?;
        assert_eq!(cold, self.tail);
        labels.truncate(cold);
        let mut work = fill(if self.radix > 2 { cold } else { 0 }, 0u32)?;
        for shift in (0..self.radix).step_by(2) {
            let d = (self.radix - shift).min(2);
            let digit = |x: u32| ((x as usize) >> shift) & ((1 << d) - 1);
            let mut starts = level(cold, d, |i| digit(labels[i]), out)?;
            // No later level observes the final permutation.
            if shift + d < self.radix {
                for &x in &labels {
                    let at = &mut starts[digit(x)];
                    work[*at] = x;
                    *at += 1;
                }
                std::mem::swap(&mut labels, &mut work);
            }
        }
        for pair in self.ids.chunks(2) {
            word(
                out,
                u64::from(pair[0]) | (u64::from(pair.get(1).copied().unwrap_or(0)) << 32),
            )?;
        }
        for m in self.starts {
            word(out, m)?;
        }
        Ok(())
    }
}
