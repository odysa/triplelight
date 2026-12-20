//! A single subject interval plus a locally packed residual. The head
//! can precede the tail by arbitrarily many OSP frames. Capture only
//! its descriptor, restarts and selection bits while the OSP frame is live.
use super::{
    Format, HEADER, PIECE, RESTART, ROWS, Window, adaptive, decode_lane, decode_piece, gaps,
    invalid, take, width,
};
use crate::model::TermId;
use std::io;

const FIRST: u8 = 250;
const LAST: u8 = 251;
const FIXED: usize = 36;

pub(crate) fn endpoint(bytes: &[u8]) -> bool {
    matches!(bytes.get(24).copied(), Some(FIRST | LAST))
}

pub(crate) struct Endpoint {
    span: u16,
    resets: u8,
    source: u16,
    data: Vec<u8>,
}

impl Window {
    /// On the planning pass only lengths are needed. The second pass
    /// saves a self-contained descriptor before the block is evicted.
    pub(crate) fn endpoint(&self, cut: usize, first: bool, emit: bool) -> Option<Endpoint> {
        let frame = &self.current;
        let range = if first { cut..ROWS } else { 0..cut + 1 };
        if range.end > frame.subjects.len() {
            return None;
        }
        let part = frame.part(range.clone())?;
        let mut data = Vec::new();
        if emit {
            let mut piece = [0; PIECE];
            let mut mask = [0u8; ROWS / 8];
            let predicate = frame.subjects[cut][1];
            let mut selected = 0;
            for (i, &[_, p]) in frame.subjects[range.clone()].iter().enumerate() {
                if p == predicate {
                    mask[i / 8] |= 1 << (i % 8);
                    selected += 1;
                }
            }
            let size = if selected == range.len() {
                0
            } else {
                range.len().div_ceil(8)
            };
            data.reserve_exact(FIXED + RESTART * part.restarts.len() + size);
            data.resize(FIXED, 0);
            part.describe(&mut piece, &mut data);
            data[..PIECE].copy_from_slice(&piece);
            data[24] = if first { FIRST } else { LAST };
            data.extend_from_slice(&mask[..size]);
        }
        Some(Endpoint {
            span: range.len() as u16,
            resets: part.restarts.len() as u8,
            source: part.source.len() as u16,
            data,
        })
    }
}

impl Endpoint {
    /// Includes the complete local object lane, the residual subject
    /// body and the selection bits when other predicates interrupt it.
    pub(crate) fn measure(&self, hits: usize, object: usize, residual: usize) -> (usize, usize) {
        let span = usize::from(self.span);
        let mask = if hits == span { 0 } else { span.div_ceil(8) };
        let size = FIXED + RESTART * usize::from(self.resets) + mask + object + residual;
        (size, usize::from(self.source))
    }

    pub(crate) fn encode(
        mut self,
        count: usize,
        hits: usize,
        local: &[u8],
        residual: &[u8],
    ) -> io::Result<Vec<u8>> {
        if self.data.len() < FIXED || !(1..count).contains(&hits) {
            return Err(invalid("missing packed endpoint"));
        }
        let mut data = std::mem::take(&mut self.data);
        data[25..28].copy_from_slice(&[local[25], residual[26], hits as u8]);
        data[28..36].copy_from_slice(&residual[16..24]);
        if local[25] != 0 {
            let end = object_end(local, count)?;
            data.extend_from_slice(&local[8..16]);
            data.extend_from_slice(&local[HEADER..end]);
        }
        let start = object_end(residual, count - hits)?;
        data.extend_from_slice(&residual[start..]);
        Ok(data)
    }
}

// Only used on freshly encoded homogeneous POS frames. Predicate width
// vanishes, so the object lane begins directly after the ordinary header.
fn object_end(data: &[u8], rows: usize) -> io::Result<usize> {
    let flag = data[25];
    if flag == adaptive::DICTIONARY {
        let n = usize::from(data[HEADER]);
        let bits = usize::from(data[HEADER + 1] & 127);
        let codes = (usize::BITS - (n - 1).leading_zeros()) as usize;
        return Ok(HEADER + 2 + (bits * n).div_ceil(8) + (codes * rows).div_ceil(8));
    }
    let bits = width(flag).ok_or_else(|| invalid("bad local object flag"))?;
    let extra = if gaps(flag) {
        1 + RESTART * usize::from(data[HEADER])
    } else {
        0
    };
    Ok(HEADER + extra + (bits * rows).div_ceil(8))
}

fn local_lane<const N: usize>(
    codec: Format,
    body: &mut &[u8],
    flag: u8,
    base: u64,
    rows: &mut [[TermId; N]],
    col: usize,
) -> io::Result<()> {
    if flag == adaptive::DICTIONARY && codec == Format::Adaptive {
        adaptive::decode_lane(body, rows, col, base, flag)
    } else {
        decode_lane(codec, body, flag, base, rows, col)
    }
}

pub(super) fn project<const N: usize>(
    codec: Format,
    data: &[u8],
    n: usize,
    last: [TermId; N],
    out: &mut Vec<[TermId; N]>,
    read: &mut impl FnMut(u64, &mut [u8]) -> io::Result<()>,
) -> io::Result<()> {
    if N != 3 || data.len() < FIXED || !(2..=ROWS).contains(&n) {
        return Err(invalid("invalid endpoint dimensions"));
    }
    let first = data[24] == FIRST;
    let hits = usize::from(data[27]);
    let span = usize::from(data[20]) + 1;
    let skip = usize::from(data[22]);
    if !(1..n).contains(&hits)
        || hits > span
        || if first {
            skip + span != ROWS
        } else {
            skip != 0
        }
    {
        return Err(invalid("invalid endpoint bounds"));
    }
    out.clear();
    out.resize(n, last);
    let mut body = &data[FIXED..];
    let split = if first { hits } else { n - hits };
    let (a, b) = out.split_at_mut(split);
    let selected = if first { a } else { b };
    if span == hits {
        decode_piece(codec, data, &mut body, selected, read)?;
    } else {
        let mut values = [[TermId(0)]; ROWS];
        decode_piece(codec, data, &mut body, &mut values[..span], read)?;
        let mask = take(&mut body, span.div_ceil(8))?;
        let edge = if first { 0 } else { span - 1 };
        if mask[edge / 8] & (1 << (edge % 8)) == 0
            || !span.is_multiple_of(8) && mask[span / 8] >> (span % 8) != 0
        {
            return Err(invalid("invalid endpoint mask"));
        }
        let mut target = selected.iter_mut();
        for (i, &[value]) in values[..span].iter().enumerate() {
            if mask[i / 8] & (1 << (i % 8)) != 0 {
                target
                    .next()
                    .ok_or_else(|| invalid("excess endpoint hits"))?[2] = value;
            }
        }
        if target.next().is_some() {
            return Err(invalid("missing endpoint hits"));
        }
    }
    if data[25] != 0 {
        let base = u64::from_le_bytes(take(&mut body, 8)?.try_into().unwrap());
        local_lane(codec, &mut body, data[25], base, out, 1)?;
    }
    let base = u64::from_le_bytes(data[28..36].try_into().unwrap());
    let local = if first {
        &mut out[split..]
    } else {
        &mut out[..split]
    };
    local_lane(codec, &mut body, data[26], base, local, 2)?;
    if !body.is_empty() {
        return Err(invalid("trailing endpoint data"));
    }
    Ok(())
}
