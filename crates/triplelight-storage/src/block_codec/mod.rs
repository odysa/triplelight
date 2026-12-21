//! Internal codec for one block of sorted triple IDs.
mod adaptive;
pub(super) mod scratch;
mod gap_mask;
pub(super) use gap_mask::GapMask;
pub(super) use adaptive::Policy;
use crate::model::TermId;
use std::io::{self, ErrorKind};

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, message)
}

/// Bytes before the packed columns of an `N`-column block: `N` bases and `N` bit widths.
pub(super) const fn header_len(n: usize) -> usize { n * 9 }

/// Width-byte flag (`RDFIDX04`/`RDFQIX02` and later): the column's values are stored as `id.rotate_left(TAG_BITS)`,
/// which moves the 4-bit term tag (`id >> 60`) to the bottom. A block whose column mixes term kinds (an SPO object
/// column holding IRIs, literals and inline numbers) then spans the kinds' rank ranges instead of about 2^62. Widths
/// are at most 64, so the top bit of the width byte is free; older formats reject it.
pub(super) const ROTATED: u8 = 0x80;
pub(super) const TAG_BITS: u32 = 4;

fn bit_width(span: u64) -> u8 { (64 - span.leading_zeros()) as u8 }

fn col_span<const N: usize>(rows: &[[TermId; N]], col: usize, f: impl Fn(u64) -> u64) -> u64 {
    let (lo, hi) = rows.iter().fold((u64::MAX, 0), |(l, h), r| {
        let v = f(r[col].0);
        (l.min(v), h.max(v))
    });
    hi - lo
}

/// Two algorithms for the same V5 bitstream. The reader and writer
/// choose independently. Adaptive frames always use the grouped codec.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Packing {
    Standard,
    Fast,
}

/// Exact rotated V5 frame cost, including the header and independent lane
/// padding. A projection writer can compare costs without packing a loser.
pub(super) fn v5_len<const N: usize>(rows: &[[TermId; N]]) -> io::Result<usize> {
    if rows.is_empty() || rows.len() > 256 {
        return Err(invalid("invalid block row count"));
    }
    let mut bytes = header_len(N);
    let mut buffer = [0; 256];
    for col in 0..N {
        let values = &mut buffer[..rows.len()];
        for (v, row) in values.iter_mut().zip(rows) {
            *v = row[col].0;
        }
        let (_, flag) = adaptive::baseline(values, col == 0)?;
        bytes += (rows.len() * usize::from(flag & !ROTATED)).div_ceil(8);
    }
    Ok(bytes)
}

/// `N` 64-bit bases, `N` bit widths, then `N` tightly packed columns (`N` = 3 for triples, 4 for quads; the 3-column
/// layout is unchanged). First column is delta-coded from the preceding row; the others use block minima, of the IDs
/// or, if `rotate` allows and it is narrower, of the tag-rotated IDs (flag `ROTATED` in that column's width byte).
pub(super) fn encode<const N: usize>(
    rows: &[[TermId; N]],
    rotate: bool,
    packing: Packing,
) -> io::Result<Vec<u8>> {
    if rows.is_empty() || rows.len() > 256 {
        return Err(invalid("invalid block row count"));
    }
    // Per column after the first: rotate when that gives a narrower span (ties keep the plain IDs).
    let rotated: [bool; N] = std::array::from_fn(|c| {
        c > 0
            && rotate
            && bit_width(col_span(rows, c, |v| v.rotate_left(TAG_BITS)))
                < bit_width(col_span(rows, c, |v| v))
    });
    let stored = |c: usize, v: u64| if rotated[c] { v.rotate_left(TAG_BITS) } else { v };
    let base: [u64; N] = std::array::from_fn(|c| if c == 0 { rows[0][0].0 } else { rows.iter().map(|r| stored(c, r[c].0)).min().unwrap() });
    let count = rows.len();
    let mut values = [[0u64; 256]; N];
    let mut max_vals = [0u64; N];
    let mut prev = base[0];
    for (r, row) in rows.iter().enumerate() {
        let first = row[0]
            .0
            .checked_sub(prev)
            .ok_or_else(|| invalid("unsorted first column"))?;
        values[0][r] = first;
        max_vals[0] |= first;
        prev = row[0].0;
        for c in 1..N {
            let v = stored(c, row[c].0) - base[c];
            values[c][r] = v;
            max_vals[c] |= v;
        }
    }
    let widths = max_vals.map(bit_width);
    let body_len: usize = widths.iter().map(|&w| (count * w as usize).div_ceil(8)).sum();
    let mut out = Vec::with_capacity(header_len(N) + body_len);
    for n in base {
        out.extend_from_slice(&n.to_le_bytes());
    }
    out.extend(widths.iter().zip(rotated).map(|(w, r)| if r { w | ROTATED } else { *w }));
    for col in 0..N {
        let width = widths[col] as usize;
        if width == 0 {
            continue;
        }
        pack(&values[col][..count], width, &mut out, packing);
    }
    Ok(out)
}

fn pack(values: &[u64], width: usize, out: &mut Vec<u8>, packing: Packing) {
    let mut acc = 0u128;
    let mut bits = 0usize;
    let mut append = |value: u64, len: usize| {
        acc |= u128::from(value) << bits;
        bits += len;
        if bits >= 64 {
            out.extend_from_slice(&(acc as u64).to_le_bytes());
            acc >>= 64;
            bits -= 64;
        }
    };
    // Group up to one machine word per shift into the accumulator.
    // Each value already fits its width, including in the partial tail.
    let tail = if packing == Packing::Fast && width <= 16 {
        let (groups, tail) = values.as_chunks::<4>();
        for &[a, b, c, d] in groups {
            append((a | b << width) | ((c | d << width) << (2 * width)), 4 * width);
        }
        tail
    } else if packing == Packing::Fast && width <= 32 {
        let (pairs, tail) = values.as_chunks::<2>();
        for &[a, b] in pairs {
            append(a | b << width, 2 * width);
        }
        tail
    } else {
        values
    };
    for &value in tail {
        append(value, width);
    }
    while bits >= 8 {
        out.push(acc as u8);
        acc >>= 8;
        bits -= 8;
    }
    if bits != 0 {
        out.push(acc as u8);
    }
}

#[inline(always)]
fn emit<const N: usize, const DELTA: bool, const CHECKED: bool>(
    row: &mut [TermId; N],
    col: usize,
    state: &mut u64,
    delta: u64,
) -> io::Result<()> {
    let value = if CHECKED {
        state
            .checked_add(delta)
            .ok_or_else(|| invalid("compressed ID overflow"))?
    } else {
        state.wrapping_add(delta)
    };
    row[col] = TermId(value);
    if DELTA {
        *state = value;
    }
    Ok(())
}

// One byte holds a whole number of 1-, 2- or 4-bit values. Shifting
// out each consumed value also exposes nonzero padding in a short tail.
#[inline(always)]
fn unpack_subbyte<const N: usize, const DELTA: bool, const CHECKED: bool, const BITS: usize>(
    slice: &[u8],
    rows: &mut [[TermId; N]],
    col: usize,
    state: &mut u64,
) -> io::Result<()> {
    let mask = (1u8 << BITS) - 1;
    for (chunk, &byte) in rows.chunks_mut(8 / BITS).zip(slice) {
        let mut bits = byte;
        for row in chunk {
            emit::<N, DELTA, CHECKED>(row, col, state, u64::from(bits & mask))?;
            bits >>= BITS;
        }
        if bits != 0 {
            return Err(invalid("nonzero compressed padding"));
        }
    }
    Ok(())
}

fn unpack_column<const N: usize, const DELTA: bool, const CHECKED: bool>(
    slice: &[u8],
    rows: &mut [[TermId; N]],
    col: usize,
    base: u64,
    width: usize,
    packing: Packing,
) -> io::Result<()> {
    let mut state = base;
    match width {
        1 if packing == Packing::Fast => unpack_subbyte::<N, DELTA, CHECKED, 1>(slice, rows, col, &mut state)?,
        2 if packing == Packing::Fast => unpack_subbyte::<N, DELTA, CHECKED, 2>(slice, rows, col, &mut state)?,
        4 if packing == Packing::Fast => unpack_subbyte::<N, DELTA, CHECKED, 4>(slice, rows, col, &mut state)?,
        8 => {
            for (row, &b) in rows.iter_mut().zip(slice) {
                emit::<N, DELTA, CHECKED>(row, col, &mut state, u64::from(b))?;
            }
        }
        16 => {
            for (row, &chunk) in rows.iter_mut().zip(slice.as_chunks::<2>().0) {
                let delta = u64::from(u16::from_le_bytes(chunk));
                emit::<N, DELTA, CHECKED>(row, col, &mut state, delta)?;
            }
        }
        32 => {
            for (row, &chunk) in rows.iter_mut().zip(slice.as_chunks::<4>().0) {
                let delta = u64::from(u32::from_le_bytes(chunk));
                emit::<N, DELTA, CHECKED>(row, col, &mut state, delta)?;
            }
        }
        64 => {
            for (row, &chunk) in rows.iter_mut().zip(slice.as_chunks::<8>().0) {
                let delta = u64::from_le_bytes(chunk);
                emit::<N, DELTA, CHECKED>(row, col, &mut state, delta)?;
            }
        }
        // At most seven leading bits and 57 payload bits fit a u64.
        // Clamp the last window to the end of this lane, so the final
        // extraction cannot borrow a byte from the next one.
        1..=57 if packing == Packing::Fast && slice.len() >= 8 => {
            let mask = (1u64 << width) - 1;
            let padding = rows.len() * width % 8;
            if padding != 0 && slice[slice.len() - 1] >> padding != 0 {
                return Err(invalid("nonzero compressed padding"));
            }
            for (i, row) in rows.iter_mut().enumerate() {
                let bit = i * width;
                let start = (bit / 8).min(slice.len() - 8);
                let word = u64::from_le_bytes(slice[start..start + 8].try_into().unwrap());
                let delta = (word >> (bit - start * 8)) & mask;
                emit::<N, DELTA, CHECKED>(row, col, &mut state, delta)?;
            }
        }
        _ => {
            let max_delta = (1u64 << width) - 1;
            let (mut acc, mut bits, mut at, mut i) = (0u128, 0usize, 0usize, 0usize);
            let count = rows.len();
            // Main loop: refill 8 bytes at a time without per-byte bounds checks.
            while i < count {
                if bits < width {
                    if at + 8 > slice.len() {
                        break;
                    }
                    let word = u64::from_le_bytes(slice[at..at + 8].try_into().unwrap());
                    acc |= u128::from(word) << bits;
                    bits += 64;
                    at += 8;
                }
                while bits >= width && i < count {
                    let delta = (acc as u64) & max_delta;
                    acc >>= width;
                    bits -= width;
                    emit::<N, DELTA, CHECKED>(&mut rows[i], col, &mut state, delta)?;
                    i += 1;
                }
            }
            // Tail loop: fewer than 8 bytes remain in `slice`.
            while i < count {
                while bits < width {
                    acc |= u128::from(slice[at]) << bits;
                    bits += 8;
                    at += 1;
                }
                let delta = (acc as u64) & max_delta;
                acc >>= width;
                bits -= width;
                emit::<N, DELTA, CHECKED>(&mut rows[i], col, &mut state, delta)?;
                i += 1;
            }
            if acc != 0 || slice[at..].iter().any(|&b| b != 0) {
                return Err(invalid("nonzero compressed padding"));
            }
        }
    }
    Ok(())
}

/// Decodes one block directly into `out`, reusing its allocation.
const CRC32C_POLY: u32 = 0x82f6_3b78;
const CRC32C_TABLE: [u32; 256] = {
    let mut table = [0u32; 256];
    let mut i = 0;
    while i < 256 {
        let mut c = i as u32;
        let mut j = 0;
        while j < 8 {
            c = if c & 1 != 0 { (c >> 1) ^ CRC32C_POLY } else { c >> 1 };
            j += 1;
        }
        table[i] = c;
        i += 1;
    }
    table
};

/// Castagnoli CRC-32C (RFC 3720) with runtime-detected hardware acceleration and table-lookup fallback.
/// Used for per-block accidental-corruption detection in `RDFIDX05` / `RDFQIX03`.
pub(super) fn crc32c(bytes: &[u8]) -> u32 {
    #[cfg(target_arch = "aarch64")]
    if std::arch::is_aarch64_feature_detected!("crc") {
        // SAFETY: guarded by runtime feature detection for ARMv8 CRC instructions.
        return unsafe { crc32c_aarch64(bytes) };
    }
    #[cfg(target_arch = "x86_64")]
    if std::arch::is_x86_feature_detected!("sse4.2") {
        // SAFETY: guarded by runtime feature detection for SSE4.2 CRC32C instructions.
        return unsafe { crc32c_x86_64(bytes) };
    }
    crc32c_soft(bytes)
}

fn crc32c_soft(bytes: &[u8]) -> u32 {
    let mut crc = !0u32;
    for &b in bytes {
        crc = CRC32C_TABLE[((crc ^ u32::from(b)) & 0xff) as usize] ^ (crc >> 8);
    }
    !crc
}

#[cfg(target_arch = "aarch64")]
#[target_feature(enable = "crc")]
unsafe fn crc32c_aarch64(mut bytes: &[u8]) -> u32 {
    use std::arch::aarch64::{__crc32cb, __crc32cd};
    let mut crc = !0u32;
    while bytes.len() >= 8 {
        let word = u64::from_le_bytes(bytes[..8].try_into().unwrap());
        crc = __crc32cd(crc, word);
        bytes = &bytes[8..];
    }
    for &b in bytes {
        crc = __crc32cb(crc, b);
    }
    !crc
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "sse4.2")]
unsafe fn crc32c_x86_64(mut bytes: &[u8]) -> u32 {
    use std::arch::x86_64::{_mm_crc32_u8, _mm_crc32_u64};
    let mut crc = u64::from(!0u32);
    while bytes.len() >= 8 {
        let word = u64::from_le_bytes(bytes[..8].try_into().unwrap());
        crc = _mm_crc32_u64(crc, word);
        bytes = &bytes[8..];
    }
    let mut crc32 = crc as u32;
    for &b in bytes {
        crc32 = _mm_crc32_u8(crc32, b);
    }
    !crc32
}

/// In a full frame with two constant leading keys the last column is
/// strictly ascending. The 256 offsets have no padding at any bit width.
/// Restrict this projection to plain FOR lanes. The ordinary decoder
/// handles mixed tags, wide deltas and older formats.
pub(super) fn plain_tail(bytes: &[u8], last: TermId) -> bool {
    let Some([0, 0, width @ 8..=32]) = bytes.get(24..27) else { return false };
    // Tight sparse reservations use a bound on the *minimal* encoded
    // span. Valid wider encodings or nonminimal bases are repacked via
    // the ordinary decoder, even with two constant leading columns.
    let base = u64::from_le_bytes(bytes[16..24].try_into().unwrap());
    last.0.checked_sub(base).is_some_and(|d| bit_width(d) == *width)
        && bytes.get(27..31).is_some_and(|b| {
            let v = u32::from_le_bytes(b.try_into().unwrap());
            v & (u32::MAX >> (32 - *width)) == 0
        })
}

/// Consume one checked frame as aligned nonempty 64-bit ID masks. Validate
/// all 256 offsets, including the order and upper fence, before publication.
/// The caller discards all accumulated words on any error.
pub(super) fn tail_words<'a>(
    bytes: &'a [u8], previous: Option<[TermId; 3]>, last: [TermId; 3],
    add: &mut impl FnMut(u64, u64) -> io::Result<()>,
) -> io::Result<(u64,u8,&'a [u8])> {
    const DENSE: [u8; 256] = {
        let mut bytes = [0; 256];
        let mut i = 0;
        while i < 256 {
            bytes[i] = i as u8;
            i += 1;
        }
        bytes
    };
    if !plain_tail(bytes, last[2]) || previous.is_some_and(|p| p >= last) { return Err(invalid("invalid packed tail")) }
    let [a,b,base] = std::array::from_fn(|i| u64::from_le_bytes(bytes[i*8..i*8+8].try_into().unwrap()));
    let width = bytes[26] as usize;
    let body = &bytes[27..];
    if width * 32 != body.len() || a == 0 || b == 0 || [TermId(a),TermId(b)] != last[..2] {
        return Err(invalid("invalid packed tail header"));
    }
    if width == 8 {
        // 256 distinct ascending bytes have exactly one encoding.
        if body != DENSE || base == 0 || base.checked_add(255) != Some(last[2].0)
            || previous.is_some_and(|p| p >= [last[0],last[1],TermId(base)])
        {
            return Err(invalid("invalid dense tail"));
        }
        let word = base >> 6;
        let first = u64::MAX << (base & 63);
        add(word, first)?;
        for i in 1..4 { add(word + i, u64::MAX)? }
        if first != u64::MAX { add(word + 4, !first)? }
        return Ok((base, width as u8, body));
    }
    let limit = last[2].0.checked_sub(base).ok_or_else(|| invalid("invalid packed tail fence"))?;
    let mut prev = previous.filter(|p| p[..2] == last[..2]).map_or(0, |p| p[2].0);
    let mask = (1u64 << width)-1;
    let (mut word, mut bits) = (0,0);
    for i in 0..256 {
        let bit = i * width;
        let start = (bit/8).min(body.len()-8);
        let lane = u64::from_le_bytes(body[start..start+8].try_into().unwrap());
        let delta = (lane >> (bit-start*8)) & mask;
        if delta > limit { return Err(invalid("invalid packed tail offset")) }
        let x = base + delta;
        if x <= prev { return Err(invalid("unsorted packed tail")) }
        prev = x;
        let next = x >> 6;
        if next != word {
            if bits != 0 { add(word,bits)? }
            word = next;
            bits = 0;
        }
        bits |= 1 << (x & 63);
    }
    if prev != last[2].0 { return Err(invalid("invalid packed tail fence")) }
    add(word,bits)?;
    Ok((base, width as u8, body))
}

/// Only a versioned adaptive index can interpret reserved width codes.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Format {
    Plain,
    Rotated(Packing),
    Adaptive,
}

impl Format {
    pub(super) fn decode_into<const N: usize>(
        self,
        data: &[u8],
        count: usize,
        out: &mut Vec<[TermId; N]>,
    ) -> io::Result<()> {
        out.clear();
        if count == 0 || count > 256 || data.len() < header_len(N) {
            return Err(invalid("invalid compressed block"));
        }
        out.resize(count, [TermId(0); N]);
        self.decode_columns(data, out).inspect_err(|_| out.clear())
    }

    fn decode_columns<const N: usize>(
        self,
        data: &[u8],
        out: &mut [[TermId; N]],
    ) -> io::Result<()> {
        let mut body = &data[header_len(N)..];
        for col in 0..N {
            let base = u64::from_le_bytes(data[col * 8..col * 8 + 8].try_into().unwrap());
            self.decode_one(&mut body, out, col, base, data[N * 8 + col], col == 0)?;
        }
        if !body.is_empty() {
            return Err(invalid("compressed block trailing bytes"));
        }
        Ok(())
    }

    // The destination can be a single contiguous lane. Delta coding and
    // allowed flags follow the physical column, not its output position.
    #[inline]
    fn decode_one<const N: usize>(
        self,
        body: &mut &[u8],
        out: &mut [[TermId; N]],
        dest: usize,
        base: u64,
        flag: u8,
        leading: bool,
    ) -> io::Result<()> {
        let width = flag & !ROTATED;
        if width > 64 && self == Self::Adaptive {
            return adaptive::decode_lane(body, out, dest, base, flag, leading);
        }
        let rotated = flag & ROTATED != 0;
        if width > 64 || (rotated && (self == Self::Plain || leading)) {
            return Err(invalid("invalid column bit width"));
        }
        let packing = match self {
            Self::Plain => Packing::Standard,
            Self::Rotated(packing) => packing,
            Self::Adaptive => Packing::Fast,
        };
        unpack(body, out, dest, base, width, leading, packing)?;
        if rotated {
            for row in out {
                row[dest] = TermId(row[dest].0.rotate_right(TAG_BITS));
            }
        }
        Ok(())
    }

    /// Project a sorted triple lane only when both other columns are
    /// constant over the entire frame. OSP donor rows [o,s,p] project the
    /// middle lane with the logical POS key [p,o]. Mixed frames decline.
    /// On success report whether the selected lane used gap coding.
    pub(super) fn ordered_lane<const LANE: usize>(
        self,
        data: &[u8],
        key: [TermId; 2],
        out: &mut [TermId],
    ) -> io::Result<Option<bool>> {
        const { assert!(LANE == 1 || LANE == 2) }
        let (first, second) = if LANE == 2 { (0, 1) } else { (2, 0) };
        if out.is_empty() || out.len() > 256 || data.len() < header_len(3) {
            return Err(invalid("invalid compressed lane"));
        }
        let base = |i: usize| u64::from_le_bytes(data[i*8..i*8+8].try_into().unwrap());
        if data[24 + first] != 0 || data[24 + second] != 0
            || [TermId(base(first)), TermId(base(second))] != key
        {
            return Ok(None);
        }
        if key.iter().any(|x| x.0 == 0) {
            return Err(invalid("zero projected prefix"));
        }
        let mut body = &data[header_len(3)..];
        let flag = data[24 + LANE];
        // A dictionary has strictly fewer symbols than rows. A valid
        // constant-prefix lane cannot encode distinct IDs that way.
        if flag == adaptive::DICTIONARY { return Ok(None); }
        self.decode_one(&mut body, out.as_chunks_mut::<1>().0, 0, base(LANE), flag, false)?;
        if !body.is_empty() || out[0].0 == 0 || out.array_windows().any(|[a, b]| a >= b) {
            return Err(invalid("invalid ordered lane"));
        }
        Ok(Some((adaptive::GAP..ROTATED).contains(&flag)))
    }
}

fn take<'a>(body: &mut &'a [u8], len: usize) -> io::Result<&'a [u8]> {
    let (slice, rest) = body.split_at_checked(len)
        .ok_or_else(|| invalid("truncated compressed column"))?;
    *body = rest;
    Ok(slice)
}

/// Consume exactly one bit stream. Width and row count are bounded by the format.
fn unpack<const N: usize>(
    body: &mut &[u8],
    out: &mut [[TermId; N]],
    col: usize,
    base: u64,
    width: u8,
    delta: bool,
    packing: Packing,
) -> io::Result<()> {
    if width == 0 {
        for row in out {
            row[col] = TermId(base);
        }
        return Ok(());
    }
    let width = usize::from(width);
    let slice = take(body, (out.len() * width).div_ceil(8))?;
    if delta {
        let no_overflow = width < 64 && {
            let max_delta = (1u64 << width) - 1;
            (out.len() as u64)
                .checked_mul(max_delta)
                .and_then(|total| base.checked_add(total))
                .is_some()
        };
        if no_overflow {
            unpack_column::<N, true, false>(slice, out, col, base, width, packing)
        } else {
            unpack_column::<N, true, true>(slice, out, col, base, width, packing)
        }
    } else if width < 64 && base.checked_add((1u64 << width) - 1).is_some() {
        unpack_column::<N, false, false>(slice, out, col, base, width, packing)
    } else {
        unpack_column::<N, false, true>(slice, out, col, base, width, packing)
    }
}

#[cfg(test)]
fn decode_into<const N: usize>(
    data: &[u8],
    count: usize,
    rotate: bool,
    out: &mut Vec<[TermId; N]>,
) -> io::Result<()> {
    let format = if rotate { Format::Rotated(Packing::Standard) } else { Format::Plain };
    format.decode_into(data, count, out)
}

/// `rotate`: the file's format allows tag-rotated columns (`RDFIDX04`/`RDFQIX02`); older blocks never set the flag.
#[cfg(test)]
pub(super) fn decode<const N: usize>(data: &[u8], count: usize, rotate: bool) -> io::Result<Vec<[TermId; N]>> {
    let mut out = Vec::new();
    decode_into(data, count, rotate, &mut out)?;
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn packed_bytes_match_an_independent_bit_stream_at_every_width() {
        let mut rng = 0x87a36d484beab101u64;
        for width in 1..=64usize {
            for count in [1, 2, 3, 4, 5, 7, 8, 9, 63, 64, 65, 253, 254, 255, 256] {
                let mut expected = vec![0u8; (count * width).div_ceil(8)];
                let mut values = Vec::new();
                for i in 0..count {
                    rng ^= rng << 13;
                    rng ^= rng >> 7;
                    rng ^= rng << 17;
                    let value = rng >> (64 - width);
                    values.push(value);
                    for j in 0..width {
                        let bit = i * width + j;
                        expected[bit / 8] |= ((value >> j) as u8 & 1) << (bit % 8);
                    }
                }
                for packing in [Packing::Standard, Packing::Fast] {
                    let mut actual = Vec::new();
                    pack(&values, width, &mut actual, packing);
                    assert_eq!(actual, expected, "width {width}, count {count}");
                    let mut rows = vec![[TermId(0)]; count];
                    let decode = |src: &[u8], out: &mut [[TermId; 1]]| {
                        unpack_column::<1, false, true>(src, out, 0, 0, width, packing)
                    };
                    decode(&actual, &mut rows).unwrap();
                    assert!(rows.iter().zip(&values).all(|(r, &v)| r[0].0 == v));
                    if count * width % 8 != 0 {
                        *actual.last_mut().unwrap() |= 0x80;
                        assert!(decode(&actual, &mut rows).is_err());
                    }
                }
            }
        }
    }

    #[test]
    fn diverse_lengths_and_cross_byte_fields_round_trip() {
        let mut rng = 0x9e3779b97f4a7c15u64;
        for count in [1, 2, 7, 31, 255, 256] {
            let mut first = 1u64;
            let mut rows = Vec::new();
            for _ in 0..count {
                rng ^= rng << 13;
                rng ^= rng >> 7;
                rng ^= rng << 17;
                first += rng & 31;
                rows.push([TermId(first), TermId((rng & 0xffff) + 1), TermId(rng | 1)]);
            }
            let data = encode(&rows, true, Packing::Standard).unwrap();
            assert_eq!(decode::<3>(&data, count, true).unwrap(), rows);
            for cut in [0, 26, data.len() - 1] {
                assert!(decode::<3>(&data[..cut], count, true).is_err());
            }
        }
    }
    #[test]
    fn four_columns_round_trip_and_three_columns_are_unchanged() {
        let mut rng = 0x2545f4914f6cdd1du64;
        for count in [1, 3, 255, 256] {
            let mut first = 1u64;
            let rows: Vec<[TermId; 4]> = (0..count).map(|_| {
                rng ^= rng << 13;
                rng ^= rng >> 7;
                rng ^= rng << 17;
                first += rng & 3;
                [TermId(first), TermId((rng & 0xff) + 1), TermId(rng | 1), TermId((rng >> 3) | 1)]
            }).collect();
            let data = encode(&rows, true, Packing::Standard).unwrap();
            assert_eq!(data[..8], first_base(&rows));
            assert_eq!(decode::<4>(&data, count, true).unwrap(), rows);
            assert!(decode::<4>(&data[..header_len(4) - 1], count, true).is_err());
            assert!(decode::<4>(&data[..data.len() - 1], count, true).is_err());
        }
        // The triple layout is byte-for-byte the pre-generic one: bases, widths, then packed columns.
        let rows = [[TermId(3), TermId(5), TermId(9)], [TermId(4), TermId(6), TermId(9)]];
        assert_eq!(encode(&rows, true, Packing::Standard).unwrap(), [
            3, 0, 0, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0, 0, 0, 9, 0, 0, 0, 0, 0, 0, 0, // bases
            1, 1, 0, // widths: first-column deltas 0,1; second column 0,1; third column constant
            0b10, 0b10, // packed columns 0 and 1 (two 1-bit values each); column 2 has width 0
        ]);
    }
    fn first_base<const N: usize>(rows: &[[TermId; N]]) -> [u8; 8] { rows[0][0].0.to_le_bytes() }
    #[test]
    fn extremes_and_zero_width_round_trip() {
        let rows = vec![
            [TermId(1), TermId(7), TermId(u64::MAX)],
            [TermId(1), TermId(8), TermId(1)],
            [TermId(u64::MAX), TermId(u64::MAX), TermId(9)],
        ];
        let bytes = encode(&rows, true, Packing::Standard).unwrap();
        assert_eq!(decode::<3>(&bytes, rows.len(), true).unwrap(), rows);
        let same = vec![[TermId(5), TermId(6), TermId(7)]; 256];
        assert_eq!(decode::<3>(&encode(&same, true, Packing::Standard).unwrap(), 256, true).unwrap(), same);
        assert!(decode::<3>(&bytes[..26], rows.len(), true).is_err());
        let mut bad = bytes.clone();
        bad[24] = 65;
        assert!(decode::<3>(&bad, rows.len(), true).is_err());
        let mut bad = bytes;
        bad.push(0);
        assert!(decode::<3>(&bad, rows.len(), true).is_err());
    }
    #[test]
    fn mixed_tag_columns_rotate_and_older_formats_reject_the_flag() {
        // An SPO-like block: subjects ascend, predicates are IRIs, objects mix IRIs (tag 1), literals (tag 3) and
        // inline numbers (tag 0xf).
        let tag = |t: u64, rank: u64| TermId((t << 60) | rank);
        let rows: Vec<[TermId; 3]> = (0..256u64)
            .map(|i| [tag(1, 1000 + i / 8), tag(1, 7 + i % 8), tag([1, 3, 0xf][(i % 3) as usize], 50_000 + i * 13)])
            .collect();
        let data = encode(&rows, true, Packing::Standard).unwrap();
        assert_eq!(data[24 + 2] & ROTATED, ROTATED, "the object column is rotated");
        assert_eq!(data[24 + 1] & ROTATED, 0, "a single-tag column is not");
        assert!((data[24 + 2] & !ROTATED) < 32, "rotation narrows the column from about 62 bits");
        assert_eq!(decode::<3>(&data, 256, true).unwrap(), rows);
        assert!(decode::<3>(&data, 256, false).is_err(), "RDFIDX03 readers reject a rotated block");
        let plain = encode(&rows, false, Packing::Standard).unwrap();
        assert!(plain.len() > data.len() + 256 * 3, "the plain encoding needs about 62 bits per object");
        assert_eq!(decode::<3>(&plain, 256, false).unwrap(), rows);
        assert_eq!(decode::<3>(&plain, 256, true).unwrap(), rows, "new readers read old blocks");
        let mut bad = data.clone();
        bad[24] |= ROTATED;
        assert!(decode::<3>(&bad, 256, true).is_err(), "the delta-coded first column is never rotated");
    }
    #[test]
    fn decode_into_covers_all_target_widths_rotation_and_buffer_reuse() {
        let mut reusable: Vec<[TermId; 3]> = vec![[TermId(999); 3]; 128];
        let mut max_cap = reusable.capacity();
        for width in [0u32, 1, 7, 8, 13, 16, 32, 48, 63, 64] {
            let max_val = if width == 64 {
                u64::MAX
            } else {
                (1u64 << width) - 1
            };
            for count in [1usize, 3, 7, 16, 65, 256] {
                let mut rows = Vec::with_capacity(count);
                let mut first = 1u64;
                let mut step_state = 0x1234_5678_9abc_def0u64 ^ ((width as u64) << 16) ^ count as u64;
                for i in 0..count {
                    step_state = step_state.wrapping_mul(6364136223846793005).wrapping_add(1);
                    let delta = if width == 0 || i == 0 {
                        0
                    } else if width == 64 && i == count - 1 {
                        u64::MAX - first
                    } else {
                        let d = step_state & max_val;
                        // Keep col 0 ascending without overflowing u64.
                        d.min((u64::MAX - first) / (count as u64).max(1))
                    };
                    first += delta;
                    let c1 = if width == 0 {
                        42
                    } else if i == count - 1 {
                        10u64.saturating_add(max_val)
                    } else {
                        10u64.saturating_add(step_state & max_val)
                    };
                    let c2 = if width == 0 {
                        7
                    } else if width >= 62 && i % 2 == 0 {
                        ((1 + (i % 3) as u64) << 60) | (step_state & 0x00ff_ffff)
                    } else {
                        (step_state.rotate_left(17)) & max_val
                    };
                    rows.push([TermId(first), TermId(c1), TermId(c2)]);
                }
                for rotate in [false, true] {
                    let encoded = encode(&rows, rotate, Packing::Standard).unwrap();
                    if rotate {
                        assert_eq!(v5_len(&rows).unwrap(), encoded.len());
                        assert_eq!(encode(&rows, true, Packing::Fast).unwrap(), encoded);
                        Format::Rotated(Packing::Fast)
                            .decode_into(&encoded, count, &mut reusable)
                            .unwrap();
                        assert_eq!(reusable, rows);
                    }
                    // Verify decode_into matches encode and reuses capacity once large enough.
                    decode_into(&encoded, count, rotate, &mut reusable).unwrap();
                    assert_eq!(reusable, rows, "width={width} count={count} rotate={rotate}");
                    assert_eq!(decode::<3>(&encoded, count, rotate).unwrap(), rows);
                    if count <= max_cap {
                        assert_eq!(reusable.capacity(), max_cap, "should reuse existing buffer");
                    } else {
                        max_cap = reusable.capacity();
                    }
                    // Truncated column input is rejected and clears out.
                    if encoded.len() > header_len(3) {
                        assert!(decode_into(&encoded[..encoded.len() - 1], count, rotate, &mut reusable).is_err());
                        assert!(reusable.is_empty());
                    }
                }
            }
        }
    }
    #[test]
    fn decode_into_rejects_overflow_including_zero_base_and_bad_padding() {
        let mut out = vec![[TermId(7); 3]; 4];
        // col 0 cumulative overflow with base = 0 and width = 63, count = 3:
        // 3 * (2^63 - 1) > u64::MAX (saturating_mul alone would hide this!).
        let mut raw = Vec::new();
        for b in [0u64, 0, 0] {
            raw.extend_from_slice(&b.to_le_bytes());
        }
        raw.extend_from_slice(&[63, 0, 0]);
        let mut col0 = vec![0u8; (3 * 63usize).div_ceil(8)];
        let (mut acc, mut bits, mut pos) = (0u128, 0usize, 0usize);
        for _ in 0..3 {
            acc |= ((1u128 << 63) - 1) << bits;
            bits += 63;
            while bits >= 8 {
                col0[pos] = acc as u8;
                acc >>= 8;
                bits -= 8;
                pos += 1;
            }
        }
        if bits != 0 {
            col0[pos] = acc as u8;
        }
        raw.extend_from_slice(&col0);
        assert!(decode_into(&raw, 3, true, &mut out).is_err());
        assert!(out.is_empty());

        // col 1 base + delta overflow with width = 8.
        let mut raw = Vec::new();
        for b in [1u64, u64::MAX - 2, 1] {
            raw.extend_from_slice(&b.to_le_bytes());
        }
        raw.extend_from_slice(&[0, 8, 0]);
        raw.extend_from_slice(&[3]);
        assert!(decode_into(&raw, 1, true, &mut out).is_err());
        assert!(out.is_empty());

        // Nonzero padding bits in tail loop are rejected.
        let mut raw = Vec::new();
        for b in [1u64, 1, 1] {
            raw.extend_from_slice(&b.to_le_bytes());
        }
        raw.extend_from_slice(&[1, 0, 0]);
        raw.push(0b1000_0000); // top unused bit set
        assert!(decode_into(&raw, 1, true, &mut out).is_err());
        assert!(out.is_empty());
    }
    #[test]
    fn crc32c_matches_rfc3720_and_software_fallback() {
        assert_eq!(crc32c(b""), 0x0000_0000);
        assert_eq!(crc32c(b"123456789"), 0xe306_9283);
        assert_eq!(crc32c_soft(b"123456789"), 0xe306_9283);
        let zeros = [0u8; 32];
        assert_eq!(crc32c(&zeros), 0x8a91_36aa);
        let ones = [0xffu8; 32];
        assert_eq!(crc32c(&ones), 0x62a8_ab43);
        let ascending: Vec<u8> = (0..32u8).collect();
        assert_eq!(crc32c(&ascending), 0x46dd_794e);
        let data: Vec<u8> = (0..1000usize).map(|i| ((i * 73 + 19) & 0xff) as u8).collect();
        for len in 0..=data.len() {
            assert_eq!(crc32c(&data[..len]), crc32c_soft(&data[..len]), "len={len}");
        }
    }
}
