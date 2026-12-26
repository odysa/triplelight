//! Frame-local, lagged difference coding for recurring records.
//!
//! Values at the same offset in nearby records often change by a small
//! number of distinct amounts even when adjacent IDs span the full domain.
//! For lag L keep L anchors and store a palette of differences, wrapping
//! mod 2^64. A miss stores the absolute ID, restarting just that chain.
//! Neither the record shape nor a global dictionary is needed at read time.
use super::{Packing, bit_width, invalid, pack, take, unpack};
use crate::model::TermId;
use std::io;

pub(super) const FLAG: u8 = 195;
const LIMIT: usize = 32;
const COLORS: usize = 15;
const ROWS: usize = 256;
const FACTOR: u64 = 0x9e37_79b9_7f4a_7c15;

/// The first value uses the ordinary lane base. The three counts, all
/// other anchors, every delta, ordinal padding and restarts are charged.
fn width(colors: usize, misses: usize) -> u8 {
    bit_width((colors - 1 + usize::from(misses != 0)) as u64)
}

fn bytes(n: usize, lag: usize, colors: usize, misses: usize) -> usize {
    let bits = usize::from(width(colors, misses));
    3 + 8 * (lag - 1 + colors + misses) + ((n - lag) * bits).div_ceil(8)
}

/// A prefix sketch ranks proposals only. A collision, or a record
/// changing shape later in the block, cannot affect exact reconstruction
/// or the final comparison against the already selected encoding.
fn shortlist(ids: &[u64], limit: usize) -> [usize; 2] {
    let mut best = [(usize::MAX, 0); 2];
    for lag in 1..=LIMIT {
        if bytes(ids.len(), lag, 1, 0) >= limit {
            break;
        }
        let mut seen = 0_u64;
        for i in 0..24 {
            let d = ids[lag + i].wrapping_sub(ids[i]);
            seen |= 1_u64 << (d.wrapping_mul(FACTOR) >> 58);
        }
        let cost = seen.count_ones() as usize * 8 + lag;
        if cost < best[1].0 {
            best[1] = (cost, lag);
            if best[1] < best[0] {
                best.swap(0, 1);
            }
        }
    }
    best.map(|(_, lag)| lag)
}

#[derive(Clone, Copy, Default)]
struct Symbol {
    delta: u64,
    count: u8,
}

/// For a fixed lag and palette size, the most frequent differences
/// minimize the number of absolute escapes. Evaluate every size up to
/// the cap. An additional symbol can widen every ordinal in the lane.
fn choose(ids: &[u64], lag: usize, best: &mut usize) -> Option<Plan> {
    let mut table = [0_u8; 512];
    let mut symbols = [Symbol::default(); ROWS];
    let mut n = 0_usize;
    for (&prev, &value) in ids.iter().zip(&ids[lag..]) {
        let delta = value.wrapping_sub(prev);
        let mut slot = (delta.wrapping_mul(FACTOR) >> 55) as usize;
        while table[slot] != 0 && symbols[usize::from(table[slot])].delta != delta {
            slot = (slot + 1) & 511;
        }
        if table[slot] == 0 {
            n += 1;
            // Every distinct difference needs a palette word or at
            // least one absolute escape. After two differences even
            // the narrowest ordinal stream needs one bit per row.
            if bytes(ids.len(), lag, 1, n - 1) >= *best {
                return None;
            }
            table[slot] = n as u8;
            symbols[n].delta = delta;
        }
        symbols[usize::from(table[slot])].count += 1;
    }
    let mut misses = ids.len() - lag;
    let ranked = &mut symbols[1..=n];
    ranked.sort_unstable_by_key(|s| (u8::MAX - s.count, s.delta));
    let mut result = None;
    let mut deltas = [0; COLORS];
    for (i, symbol) in ranked.iter().take(COLORS).enumerate() {
        deltas[i] = symbol.delta;
        misses -= usize::from(symbol.count);
        let size = bytes(ids.len(), lag, i + 1, misses);
        if size < *best {
            *best = size;
            result = Some(Plan {
                lag,
                colors: i + 1,
                misses,
                deltas,
            });
        }
    }
    result
}

struct Plan {
    lag: usize,
    colors: usize,
    misses: usize,
    deltas: [u64; COLORS],
}

impl Plan {
    fn emit(&self, ids: &[u64], out: &mut Vec<u8>) {
        out.extend_from_slice(&[self.lag as u8, self.colors as u8, self.misses as u8]);
        let palette = &self.deltas[..self.colors];
        for word in ids[1..self.lag].iter().chain(palette) {
            out.extend_from_slice(&word.to_le_bytes());
        }
        let mut codes = [0; ROWS];
        let mut escapes = [0_u64; ROWS];
        let mut n = 0;
        for (i, &value) in ids[self.lag..].iter().enumerate() {
            let delta = value.wrapping_sub(ids[i]);
            codes[i] = match palette.iter().position(|&d| d == delta) {
                Some(key) => key as u64,
                None => {
                    escapes[n] = value;
                    n += 1;
                    self.colors as u64
                }
            };
        }
        debug_assert_eq!(n, self.misses);
        let bits = width(self.colors, self.misses);
        if bits > 0 {
            pack(
                &codes[..ids.len() - self.lag],
                usize::from(bits),
                out,
                Packing::Fast,
            );
        }
        for value in &escapes[..n] {
            out.extend_from_slice(&value.to_le_bytes());
        }
    }
}

pub(super) fn encode(ids: &[u64], mut limit: usize, begin: usize, out: &mut Vec<u8>) -> bool {
    if ids.len() < 64 || limit < ids.len() {
        return false;
    }
    let mut plan = None;
    for lag in shortlist(ids, limit) {
        if lag != 0
            && let Some(p) = choose(ids, lag, &mut limit)
        {
            plan = Some(p);
        }
    }
    let Some(winner) = plan else { return false };
    out.truncate(begin);
    winner.emit(ids, out);
    debug_assert_eq!(out.len() - begin, limit);
    true
}

fn word(body: &mut &[u8]) -> io::Result<u64> {
    Ok(u64::from_le_bytes(take(body, 8)?.try_into().unwrap()))
}

pub(super) fn decode<const N: usize>(
    body: &mut &[u8],
    rows: &mut [[TermId; N]],
    lane: usize,
    base: u64,
) -> io::Result<()> {
    let header = take(body, 3)?;
    let lag = usize::from(header[0]);
    let colors = usize::from(header[1]);
    let misses = usize::from(header[2]);
    if !(1..=LIMIT).contains(&lag)
        || !(1..=COLORS).contains(&colors)
        || lag + colors + misses > rows.len()
    {
        return Err(invalid("invalid lagged counts"));
    }
    rows[0][lane] = TermId(base);
    for row in &mut rows[1..lag] {
        row[lane] = TermId(word(body)?);
    }
    let mut deltas = [0_u64; COLORS];
    let palette = &mut deltas[..colors];
    for i in 0..colors {
        let delta = word(body)?;
        if palette[..i].contains(&delta) {
            return Err(invalid("duplicate lagged difference"));
        }
        palette[i] = delta;
    }
    unpack(
        body,
        &mut rows[lag..],
        lane,
        0,
        width(colors, misses),
        false,
        Packing::Fast,
    )?;
    let mut escapes = take(body, 8 * misses)?;
    let mut used = 0_u32;
    for i in lag..rows.len() {
        let k = rows[i][lane].0 as usize;
        let prev = rows[i - lag][lane].0;
        let value = if k == colors {
            let absolute = word(&mut escapes)?;
            if palette.contains(&absolute.wrapping_sub(prev)) {
                return Err(invalid("redundant lagged escape"));
            }
            absolute
        } else {
            let delta = palette
                .get(k)
                .ok_or_else(|| invalid("invalid lagged ordinal"))?;
            used |= 1 << k;
            prev.wrapping_add(*delta)
        };
        rows[i][lane] = TermId(value);
    }
    if !escapes.is_empty() || used.count_ones() as usize != colors {
        return Err(invalid("unused lagged entries"));
    }
    Ok(())
}

#[cfg(test)]
mod tests;
