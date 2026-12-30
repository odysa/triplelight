//! Stable slots within a single block suffice for the I residual, even when
//! successive input positions belong to the same subject and straddle a cut.
use crate::{
    Spec, bytes,
    counts::{Counts, insert},
    ensure, fill, width, word,
};
use std::io::{self, Write};

struct Stream<'a, W> {
    out: &'a mut W,
    current: u64,
    bits: usize,
}
impl<'a, W: Write> Stream<'a, W> {
    fn new(out: &'a mut W) -> Self {
        Self {
            out,
            current: 0,
            bits: 0,
        }
    }
    #[inline]
    fn push(&mut self, x: usize, w: usize) -> io::Result<()> {
        debug_assert!(w <= 32 && x >> w == 0);
        let offset = self.bits % 64;
        self.current |= (x as u64) << offset;
        self.bits += w;
        if offset + w >= 64 {
            word(self.out, self.current)?;
            self.current = (x as u64) >> (64 - offset);
        }
        Ok(())
    }
    fn finish(self, expected: usize) -> io::Result<()> {
        ensure(self.bits == expected, "wrong residual length")?;
        if !self.bits.is_multiple_of(64) {
            word(self.out, self.current)?;
        }
        Ok(())
    }
}

fn scatter(
    labels: &[u32],
    input: impl Iterator<Item = u32> + Clone,
    shift: usize,
    bits: usize,
    buckets: &mut [u32],
    output: &mut [u32],
) {
    let mask = (1usize << bits) - 1;
    let active = &mut buckets[..mask + 1];
    active.fill(0);
    let key = |i: u32| (labels[i as usize] as usize >> shift) & mask;
    for i in input.clone() {
        active[key(i)] += 1;
    }
    let mut base = 0;
    for n in active.iter_mut() {
        let count = *n;
        *n = base;
        base += count;
    }
    for i in input {
        let offset = &mut active[key(i)];
        output[*offset as usize] = i;
        *offset += 1;
    }
}

fn inverse(
    s: Spec,
    labels: &[u32],
    counts: &mut Counts,
    samples: &mut [u64],
    out: &mut Stream<'_, impl Write>,
) -> io::Result<()> {
    let block = 1usize << s.b;
    let w = width(s.g - 1);
    let low = if w <= 15 { w } else { w.div_ceil(2) };
    let mut buckets = fill(1usize << low, 0u32)?;
    let mut order = fill(block.min(s.n), 0u32)?;
    let mut local = fill(if low < w { order.len() } else { 0 }, 0u32)?;
    for (j, chunk) in labels.chunks(block).enumerate() {
        let len = chunk.len();
        let range = 0..len as u32;
        if low == w {
            scatter(chunk, range, 0, w, &mut buckets, &mut order);
        } else {
            scatter(chunk, range, 0, low, &mut buckets, &mut local);
            scatter(
                chunk,
                local[..len].iter().copied(),
                low,
                w - low,
                &mut buckets,
                &mut order,
            );
        }
        let mut start = 0;
        let mut group = 0;
        let mut next = s.r;
        while start < len {
            let x = chunk[order[start] as usize] as usize;
            while next <= x {
                insert(samples, (group * s.q + j) * (s.b + 1), s.b + 1, start);
                group += 1;
                next += s.r;
            }
            let mut end = start;
            while end < len && chunk[order[end] as usize] as usize == x {
                out.push(order[end] as usize, s.b)?;
                end += 1;
            }
            counts.add(x, j, end - start);
            start = end;
        }
        while next < s.g {
            insert(samples, (group * s.q + j) * (s.b + 1), s.b + 1, len);
            group += 1;
            next += s.r;
        }
        ensure(group == (s.g - 1) / s.r, "missing group sample")?;
    }
    Ok(())
}

#[inline]
fn tag(h: [usize; 3], x: usize) -> usize {
    if x == h[0] {
        1
    } else if x == h[1] {
        2
    } else if x == h[2] {
        3
    } else {
        0
    }
}

pub(super) fn write(
    s: Spec,
    labels: Vec<u32>,
    counts: &mut Counts,
    out: &mut impl Write,
) -> io::Result<Vec<u64>> {
    let mut packed = Stream::new(out);
    let mut samples = fill(bytes(s.sample) / 8, 0u64)?;
    let hot = counts.hot();
    match s.mode {
        b'I' => inverse(s, &labels, counts, &mut samples, &mut packed)?,
        b'F' => {
            let w = width(s.g - 1);
            for (i, &v) in labels.iter().enumerate() {
                counts.add(v as usize, i >> s.b, 1);
                packed.push(v as usize, w)?;
            }
        }
        _ => {
            let mut cold = 0usize;
            for (j, chunk) in labels.chunks(1 << s.b).enumerate() {
                if j > 0 {
                    insert(&mut samples, 32 * (j - 1), 32, cold);
                }
                for &v in chunk {
                    let x = v as usize;
                    counts.add(x, j, 1);
                    let k = tag(hot, x);
                    packed.push(k, 2)?;
                    cold += usize::from(k == 0);
                }
            }
            ensure(cold == s.n - s.hot, "wrong cold count")?;
        }
    }
    packed.finish(s.main)?;
    if s.tail > 0 {
        let mut tail = Stream::new(out);
        let w = width(s.g - 4);
        for v in labels {
            let x = v as usize;
            if tag(hot, x) == 0 {
                let rem =
                    usize::from(x > hot[0]) + usize::from(x > hot[1]) + usize::from(x > hot[2]);
                tail.push(x - rem, w)?;
            }
        }
        tail.finish(s.tail)?;
    }
    Ok(samples)
}
