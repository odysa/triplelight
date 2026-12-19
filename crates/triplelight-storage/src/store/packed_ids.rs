//! Frame-of-reference bit-packed `u64` arrays for wide-table columns (#140).
//!
//! Values are cut into blocks of `BLOCK` (1024, the scan batch size). A block stores its minimum and the bit width
//! of `value - minimum`; codes are packed little-endian into `u64` words and may straddle a word boundary. Sorted
//! columns (subjects, offsets) and columns of IDs of one kind pack to a few bits per value. A range test
//! `lo <= v < hi` runs on the codes of a block without decoding it (`select_in_range`).

/// Values per block; equal to the table scan's batch size so a dense batch is exactly one block.
pub const BLOCK: usize = 1024;

/// How a packed block's value bounds relate to a half-open filter range `lo..hi`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum RangeFit {
    /// Every value in the block is inside `lo..hi`.
    All,
    /// No value in the block is inside `lo..hi`.
    None,
    /// Some values may be inside `lo..hi`; the block must be decoded.
    Partial,
}

#[derive(Debug, Clone, Default)]
pub struct PackedIds {
    len: usize,
    /// Per block: minimum value.
    base: Vec<u64>,
    /// Per block: bits per code (0..=64).
    width: Vec<u8>,
    /// Per block: index of its first word in `words`.
    start: Vec<u32>,
    words: Vec<u64>,
}

impl PackedIds {
    pub fn from_slice(values: &[u64]) -> Self {
        let mut p = PackedIds { len: values.len(), ..Default::default() };
        for chunk in values.chunks(BLOCK) {
            let (min, max) = chunk.iter().fold((u64::MAX, 0), |(lo, hi), &v| (lo.min(v), hi.max(v)));
            let w = 64 - (max - min).leading_zeros();
            p.base.push(min);
            p.width.push(w as u8);
            p.start.push(u32::try_from(p.words.len()).expect("packed column over 2^32 words"));
            if w == 0 { continue }
            let mut acc: u128 = 0;
            let mut bits = 0u32;
            for &v in chunk {
                acc |= ((v - min) as u128) << bits;
                bits += w;
                while bits >= 64 { p.words.push(acc as u64); acc >>= 64; bits -= 64 }
            }
            if bits > 0 { p.words.push(acc as u64) }
        }
        p
    }

    pub fn len(&self) -> usize { self.len }

    /// Heap bytes of the encoding.
    pub fn bytes(&self) -> u64 { (self.base.len() * 8 + self.width.len() + self.start.len() * 4 + self.words.len() * 8) as u64 }

    #[inline]
    fn code(&self, b: usize, j: usize) -> u64 {
        let w = self.width[b] as usize;
        if w == 0 { return 0 }
        let bit = j * w;
        let at = self.start[b] as usize + bit / 64;
        let shift = bit % 64;
        let lo = self.words[at] >> shift;
        let v = if shift + w > 64 { lo | (self.words[at + 1] << (64 - shift)) } else { lo };
        if w == 64 { v } else { v & ((1u64 << w) - 1) }
    }

    #[inline]
    pub fn get(&self, i: usize) -> u64 {
        debug_assert!(i < self.len);
        let (b, j) = (i / BLOCK, i % BLOCK);
        self.base[b] + self.code(b, j)
    }

    /// For ascending values: the number of values below `x` (the index of the first value `>= x`).
    pub fn partition_point(&self, x: u64) -> usize {
        // blocks whose base is below x, then a binary search inside the last of them
        let b = self.base.partition_point(|&m| m < x);
        if b == 0 { return 0 }
        let blk = b - 1;
        let n = (self.len - blk * BLOCK).min(BLOCK);
        let (mut lo, mut hi) = (0, n);
        while lo < hi { let mid = (lo + hi) / 2; if self.base[blk] + self.code(blk, mid) < x { lo = mid + 1 } else { hi = mid } }
        blk * BLOCK + lo
    }

    /// Replaces `out` with block `blk`'s values, decoded sequentially (one pass over its words).
    pub fn decode_block(&self, blk: usize, out: &mut Vec<u64>) {
        out.clear();
        let n = (self.len - blk * BLOCK).min(BLOCK);
        let (base, w) = (self.base[blk], self.width[blk] as usize);
        if w == 0 { out.resize(n, base); return }
        out.reserve(n);
        let words = &self.words[self.start[blk] as usize..];
        match w {
            64 => out.extend(words[..n].iter().map(|&v| base + v)),
            32 => {
                for &word in &words[..n / 2] {
                    out.push(base + (word & 0xffff_ffff));
                    out.push(base + (word >> 32));
                }
                if n & 1 != 0 {
                    out.push(base + (words[n / 2] & 0xffff_ffff));
                }
            }
            16 => {
                for &word in &words[..n / 4] {
                    out.push(base + (word & 0xffff));
                    out.push(base + ((word >> 16) & 0xffff));
                    out.push(base + ((word >> 32) & 0xffff));
                    out.push(base + (word >> 48));
                }
                let tail = n % 4;
                if tail != 0 {
                    let mut word = words[n / 4];
                    for _ in 0..tail {
                        out.push(base + (word & 0xffff));
                        word >>= 16;
                    }
                }
            }
            8 => {
                for &word in &words[..n / 8] {
                    out.push(base + (word & 0xff));
                    out.push(base + ((word >> 8) & 0xff));
                    out.push(base + ((word >> 16) & 0xff));
                    out.push(base + ((word >> 24) & 0xff));
                    out.push(base + ((word >> 32) & 0xff));
                    out.push(base + ((word >> 40) & 0xff));
                    out.push(base + ((word >> 48) & 0xff));
                    out.push(base + (word >> 56));
                }
                let tail = n % 8;
                if tail != 0 {
                    let mut word = words[n / 8];
                    for _ in 0..tail {
                        out.push(base + (word & 0xff));
                        word >>= 8;
                    }
                }
            }
            _ => {
                let mask = (1u64 << w) - 1;
                let main_words = (n * w) / 64;
                let mut wi = 0usize;
                let mut acc = 0u64;
                let mut bits = 0usize;
                let mut rem = n;
                // Main loop: every refill stays within the block's full words and guarantees
                // every extracted value fits within `rem`.
                while wi < main_words {
                    let word = words[wi];
                    wi += 1;
                    let code = (acc | (word << bits)) & mask;
                    let used = w - bits;
                    acc = word >> used;
                    bits = 64 - used;
                    out.push(base + code);
                    rem -= 1;
                    while bits >= w {
                        out.push(base + (acc & mask));
                        acc >>= w;
                        bits -= w;
                        rem -= 1;
                    }
                }
                // Tail: at most one word remains and holds all remaining values together with `acc`.
                if rem > 0 {
                    let word = words[wi];
                    let code = (acc | (word << bits)) & mask;
                    let used = w - bits;
                    acc = word >> used;
                    out.push(base + code);
                    for _ in 1..rem {
                        out.push(base + (acc & mask));
                        acc >>= w;
                    }
                }
            }
        }
    }

    /// Appends the encoding to `out` (little-endian): the length, the block count, the four arrays as they are held
    /// (`base`, `width`, `start`), the word count and the words. `read` reverses it without decoding anything.
    pub fn write(&self, out: &mut Vec<u8>) {
        out.extend_from_slice(&(self.len as u64).to_le_bytes());
        out.extend_from_slice(&(self.base.len() as u64).to_le_bytes());
        for b in &self.base { out.extend_from_slice(&b.to_le_bytes()) }
        out.extend_from_slice(&self.width);
        for s in &self.start { out.extend_from_slice(&s.to_le_bytes()) }
        out.extend_from_slice(&(self.words.len() as u64).to_le_bytes());
        for w in &self.words { out.extend_from_slice(&w.to_le_bytes()) }
    }

    /// Reads one `write` encoding from the front of `input` and advances it. Refuses an encoding whose arrays do not
    /// fit together (block count against length, widths over 64, a block's codes running past the words), so a
    /// file that passed its checksum but came from a faulty writer cannot make `get` or a scan read out of bounds.
    pub fn read(input: &mut &[u8]) -> std::io::Result<PackedIds> {
        let bad = |what: &str| std::io::Error::new(std::io::ErrorKind::InvalidData, format!("packed column: {what}"));
        let len = usize::try_from(take_u64(input)?).map_err(|_| bad("length"))?;
        let blocks = usize::try_from(take_u64(input)?).map_err(|_| bad("block count"))?;
        if blocks != len.div_ceil(BLOCK) { return Err(bad("block count does not match the length")) }
        let base = (0..blocks).map(|_| take_u64(input)).collect::<std::io::Result<Vec<u64>>>()?;
        let width = take(input, blocks)?.to_vec();
        let start = (0..blocks).map(|_| take(input, 4).map(|b| u32::from_le_bytes(b.try_into().unwrap()))).collect::<std::io::Result<Vec<u32>>>()?;
        let words_len = usize::try_from(take_u64(input)?).map_err(|_| bad("word count"))?;
        if words_len > input.len() / 8 { return Err(bad("word count past the end")) }
        let words = (0..words_len).map(|_| take_u64(input)).collect::<std::io::Result<Vec<u64>>>()?;
        for b in 0..blocks {
            let w = width[b] as usize;
            if w > 64 { return Err(bad("width over 64")) }
            let n = (len - b * BLOCK).min(BLOCK);
            let need = (n * w).div_ceil(64);
            if start[b] as usize + need > words.len() || (b > 0 && start[b] < start[b - 1]) { return Err(bad("block runs past its words")) }
        }
        Ok(PackedIds { len, base, width, start, words })
    }

    /// Classifies block `blk` against the half-open range `lo..hi` using only its frame-of-reference bounds.
    #[inline]
    pub(super) fn block_range_fit(&self, blk: usize, lo: u64, hi: u64) -> RangeFit {
        let base = self.base[blk];
        if lo >= hi || hi <= base { return RangeFit::None }
        let clo = lo.saturating_sub(base);
        let w = self.width[blk];
        let max_code = if w >= 64 { u64::MAX } else { (1u64 << w) - 1 };
        if clo == 0 && hi - base > max_code { return RangeFit::All }
        if clo > max_code { return RangeFit::None }
        RangeFit::Partial
    }

    /// Keeps in `sel` (positions relative to block `blk`'s first value, ascending) those whose value is in
    /// `lo..hi`. The block's base and width settle blocks wholly inside or outside without decoding.
    #[cfg(test)]
    pub fn select_in_range(&self, blk: usize, lo: u64, hi: u64, scratch: &mut Vec<u64>, sel: &mut Vec<u32>) {
        match self.block_range_fit(blk, lo, hi) {
            RangeFit::All => {}
            RangeFit::None => sel.clear(),
            RangeFit::Partial => {
                // partly inside: decode the block once, then compare (`scratch` is overwritten)
                self.decode_block(blk, scratch);
                sel.retain(|&r| { let v = scratch[r as usize]; v >= lo && v < hi });
            }
        }
    }
}

/// The first `n` bytes of `input`, advancing it.
pub(super) fn take<'a>(input: &mut &'a [u8], n: usize) -> std::io::Result<&'a [u8]> {
    if input.len() < n { return Err(std::io::Error::new(std::io::ErrorKind::UnexpectedEof, "table file ends early")) }
    let (head, rest) = input.split_at(n);
    *input = rest;
    Ok(head)
}

/// A little-endian `u64` from the front of `input`, advancing it.
pub(super) fn take_u64(input: &mut &[u8]) -> std::io::Result<u64> { take(input, 8).map(|b| u64::from_le_bytes(b.try_into().unwrap())) }

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trips_and_filters_like_the_plain_array() {
        let mut x = 0x9E37_79B9_7F4A_7C15u64;
        let mut rnd = || { x ^= x << 13; x ^= x >> 7; x ^= x << 17; x };
        let cases: Vec<Vec<u64>> = vec![
            vec![],
            vec![7; 3000],
            (0..2500).collect(),
            (0..3000).map(|_| rnd()).collect(),
            (0..2049).map(|_| (1u64 << 62) | (rnd() % 100_000)).collect(),
            vec![0, u64::MAX, 5, u64::MAX - 1],
        ];
        for v in &cases {
            let p = PackedIds::from_slice(v);
            assert_eq!(p.len(), v.len());
            for (i, &e) in v.iter().enumerate() { assert_eq!(p.get(i), e) }
            let mut bytes = Vec::new();
            p.write(&mut bytes);
            let mut input = bytes.as_slice();
            let q = PackedIds::read(&mut input).unwrap();
            assert!(input.is_empty(), "read consumes exactly its encoding");
            for (i, &e) in v.iter().enumerate() { assert_eq!(q.get(i), e) }
            if !bytes.is_empty() { assert!(PackedIds::read(&mut &bytes[..bytes.len() - 1]).is_err(), "a truncated encoding is refused") }
            let (mut d, mut blk) = (Vec::new(), Vec::new());
            for b in 0..v.len().div_ceil(BLOCK) { p.decode_block(b, &mut blk); d.extend_from_slice(&blk) }
            assert_eq!(&d, v);
            for _ in 0..20 {
                let (a, b) = { let (a, b) = (rnd(), rnd()); if v.is_empty() { (a.min(b), a.max(b)) } else { let (a, b) = (v[(a % v.len() as u64) as usize], v[(b % v.len() as u64) as usize]); (a.min(b), a.max(b).saturating_add(rnd() % 2)) } };
                for blk in 0..v.len().div_ceil(BLOCK) {
                    let n = (v.len() - blk * BLOCK).min(BLOCK);
                    let mut sel: Vec<u32> = (0..n as u32).collect();
                    p.select_in_range(blk, a, b, &mut Vec::new(), &mut sel);
                    let want: Vec<u32> = (0..n as u32).filter(|&r| { let e = v[blk * BLOCK + r as usize]; e >= a && e < b }).collect();
                    assert_eq!(sel, want);
                }
            }
        }
        assert!(PackedIds::from_slice(&(0..4096).collect::<Vec<_>>()).bytes() < 4096 * 2, "a sorted run packs to ~10 bits per value");
        let sorted: Vec<u64> = { let mut v: Vec<u64> = (0..3000).map(|_| rnd() % 50_000).collect(); v.sort(); v };
        let p = PackedIds::from_slice(&sorted);
        for x in [0, 1, 25_000, 49_999, 50_000, u64::MAX].into_iter().chain(sorted.iter().copied().step_by(97)) {
            assert_eq!(p.partition_point(x), sorted.partition_point(|&v| v < x), "x={x}");
        }
    }

    #[test]
    fn decode_block_parity_across_widths() {
        let mut x = 0x517C_C1B7_2722_0A95u64;
        let mut rnd = || { x ^= x << 13; x ^= x >> 7; x ^= x << 17; x };
        let widths = [0u32, 1, 5, 8, 13, 16, 27, 32, 48, 63, 64];
        let lengths = [1usize, 3, 7, 8, 17, 63, 64, 65, BLOCK - 1, BLOCK, BLOCK + 1, BLOCK + 37];
        let mut buf = Vec::new();
        for &w in &widths {
            let max_code = if w == 64 { u64::MAX } else { (1u64 << w) - 1 };
            let base = if w == 64 { 0 } else { 1_000_000 };
            for &len in &lengths {
                let mut vals: Vec<u64> = (0..len).map(|i| {
                    let pos = i % BLOCK;
                    if w == 0 || pos == 0 {
                        base
                    } else if pos == 1 {
                        base + max_code
                    } else {
                        base + (rnd() & max_code)
                    }
                }).collect();
                if len == 1 && w > 0 { vals[0] = base + (rnd() & max_code); }
                let p = PackedIds::from_slice(&vals);
                for blk in 0..len.div_ceil(BLOCK) {
                    let start = blk * BLOCK;
                    let end = (start + BLOCK).min(len);
                    if end - start >= 2 {
                        assert_eq!(p.width[blk] as u32, w, "width={w} len={len} blk={blk}");
                    }
                    // Pre-fill `buf` to verify `decode_block` clears stale data.
                    buf.clear();
                    buf.extend_from_slice(&[u64::MAX; 5]);
                    p.decode_block(blk, &mut buf);
                    assert_eq!(buf.as_slice(), &vals[start..end], "width={w} len={len} blk={blk}");
                    for (j, &got) in buf.iter().enumerate() {
                        assert_eq!(got, p.get(start + j), "get mismatch width={w} len={len} idx={}", start + j);
                    }
                }
            }
        }
    }

    #[test]
    fn block_range_fit_boundaries() {
        // w == 0: all values equal to 100
        let p0 = PackedIds::from_slice(&[100; 10]);
        assert_eq!(p0.block_range_fit(0, 0, 100), RangeFit::None);
        assert_eq!(p0.block_range_fit(0, 101, 200), RangeFit::None);
        assert_eq!(p0.block_range_fit(0, 100, 100), RangeFit::None);
        assert_eq!(p0.block_range_fit(0, 150, 100), RangeFit::None);
        assert_eq!(p0.block_range_fit(0, 100, 101), RangeFit::All);
        assert_eq!(p0.block_range_fit(0, 50, 200), RangeFit::All);

        // base = 100, max = 107 -> width = 3, max_code = 7 (covers [100..=107])
        let p3 = PackedIds::from_slice(&[100, 103, 107]);
        assert_eq!(p3.width[0], 3);
        assert_eq!(p3.block_range_fit(0, 0, 100), RangeFit::None);
        assert_eq!(p3.block_range_fit(0, 108, 200), RangeFit::None);
        assert_eq!(p3.block_range_fit(0, 102, 102), RangeFit::None);
        assert_eq!(p3.block_range_fit(0, 105, 102), RangeFit::None);
        assert_eq!(p3.block_range_fit(0, 100, 108), RangeFit::All);
        assert_eq!(p3.block_range_fit(0, 50, u64::MAX), RangeFit::All);
        assert_eq!(p3.block_range_fit(0, 100, 107), RangeFit::Partial);
        assert_eq!(p3.block_range_fit(0, 101, 108), RangeFit::Partial);
        assert_eq!(p3.block_range_fit(0, 107, 108), RangeFit::Partial);

        // w == 64: full domain can never be strictly exceeded by u64 hi - base
        let p64 = PackedIds::from_slice(&[0, u64::MAX]);
        assert_eq!(p64.width[0], 64);
        assert_eq!(p64.block_range_fit(0, 0, u64::MAX), RangeFit::Partial);
        assert_eq!(p64.block_range_fit(0, 0, 0), RangeFit::None);
        assert_eq!(p64.block_range_fit(0, u64::MAX, u64::MAX), RangeFit::None);

        // High base near u64::MAX with w == 0
        let phi = PackedIds::from_slice(&[u64::MAX; 4]);
        assert_eq!(phi.block_range_fit(0, 0, u64::MAX), RangeFit::None);
        assert_eq!(phi.block_range_fit(0, u64::MAX, u64::MAX), RangeFit::None);
    }
}
