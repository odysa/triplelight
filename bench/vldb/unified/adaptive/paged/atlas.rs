//! A group of pure strips may move one physical coordinate into
//! a shared, endpoint-major sequence of (label, owner) incidences.
//! Its local matrices then use ordinal IDs on that coordinate.
//! The original directory corners always stay in global ID space.
use super::{checksum, guard, Entry, ARITY, CHECK};
use std::io;

const PREFIX: usize = 4;
const MAX_LABELS: usize = 1 << 20;
const MAX_BYTES: usize = (1 << 25) - 1;

#[derive(Clone, Copy)]
pub(super) struct Header {
    pub(super) axis: usize,
    pub(super) strips: usize,
    pub(super) bytes: usize,
}

impl Header {
    /// The high word of a first-level descriptor names the optional
    /// group immediately preceding the ordinary ordinal-image body.
    pub(super) fn join(first: Option<Self>, length: u64) -> io::Result<u64> {
        guard(length > 0 && u32::try_from(length).is_ok())?;
        let code = if let Some(h) = first {
            guard(
                matches!(h.axis, 0 | 2)
                    && (1..=ARITY).contains(&h.strips)
                    && h.bytes > PREFIX + CHECK
                    && h.bytes <= MAX_BYTES,
            )?;
            (h.bytes << 7) | (h.axis << 5) | (h.strips - 1)
        } else {
            0
        };
        Ok(((code as u64) << 32) | length)
    }

    pub(super) fn split(tag: u64) -> io::Result<(Option<Self>, u64)> {
        let length = tag & u64::from(u32::MAX);
        guard(length > 0)?;
        let code = (tag >> 32) as usize;
        let header = if code == 0 {
            None
        } else {
            let bytes = code >> 7;
            guard(bytes > PREFIX + CHECK)?;
            Some(Self {
                axis: (code >> 5) & 2,
                strips: (code & 63) + 1,
                bytes,
            })
        };
        Ok((header, length))
    }

    pub(super) fn physical(tag: u64) -> io::Result<u64> {
        let (extra, len) = Self::split(tag)?;
        Ok(len + extra.map_or(0, |h| h.bytes as u64))
    }
}

#[derive(Default, Clone, Copy)]
pub(super) struct Envelope {
    base: u64,
    high: (u64, usize),
    owners: usize,
}

impl Envelope {
    pub(super) fn push(&mut self, low: u64, high: u64) {
        self.base = if self.owners == 0 {
            low
        } else {
            self.base.min(low)
        };
        self.high = self.high.max((high, self.owners));
        self.owners += 1;
    }

    fn position(&self, label: u64, owner: usize) -> u128 {
        u128::from(label - self.base) * self.owners as u128 + owner as u128
    }

    /// For q incidences x_i increasing strictly, store y_i=x_i-i.
    /// The sequence is monotone. Its maximum is fixed by directory
    /// corners and q, even before the owners are merged.
    fn layout(&self, q: usize) -> Option<Layout> {
        if !(1..=ARITY).contains(&self.owners) || !(self.owners..=MAX_LABELS).contains(&q) {
            return None;
        }
        let last = self.position(self.high.0, self.high.1);
        let gap = (last + 1).checked_sub(q as u128)?;
        let width = (gap / q as u128).max(1).ilog2() as usize;
        let bits = q * (1 + width) + (gap >> width) as usize;
        (width <= 64 && PREFIX + bits.div_ceil(8) + CHECK <= MAX_BYTES).then_some(Layout {
            q,
            width,
            bits,
        })
    }

    pub(super) fn bytes(&self, q: usize) -> Option<usize> {
        self.layout(q).map(Layout::bytes)
    }

    pub(super) fn encode(&self, lists: &[&[u64]]) -> io::Result<Vec<u8>> {
        guard(lists.len() == self.owners)?;
        let q = lists.iter().map(|l| l.len()).sum();
        let Some(layout) = self.layout(q) else {
            return Err(io::Error::other("oversized axis group"));
        };
        let mut positions = Vec::with_capacity(q);
        for (i, list) in lists.iter().enumerate() {
            positions.extend(list.iter().map(|&label| self.position(label, i)));
        }
        positions.sort_unstable();
        Ok(layout.pack(positions))
    }
}

#[derive(Clone, Copy)]
struct Layout {
    q: usize,
    width: usize,
    bits: usize,
}

impl Layout {
    fn bytes(self) -> usize {
        PREFIX + self.bits.div_ceil(8) + CHECK
    }

    fn pack(self, positions: Vec<u128>) -> Vec<u8> {
        let mut bytes = vec![0; self.bytes() - CHECK];
        bytes[..PREFIX].copy_from_slice(&(self.q as u32).to_le_bytes());
        let payload = &mut bytes[PREFIX..];
        let mask = (1u128 << self.width) - 1;
        for (i, x) in positions.into_iter().enumerate() {
            let y = x - i as u128;
            let at = i * self.width;
            let low = ((y & mask) << (at % 8)).to_le_bytes();
            let start = at / 8;
            let end = (at + self.width).div_ceil(8);
            for (dst, v) in payload[start..end].iter_mut().zip(low) {
                *dst |= v;
            }
            let one = self.q * self.width + i + (y >> self.width) as usize;
            payload[one / 8] |= 1 << (one % 8);
        }
        bytes.extend(checksum(&bytes));
        bytes
    }

    fn unpack(self, bits: &[u8], mut add: impl FnMut(u128) -> io::Result<()>) -> io::Result<()> {
        let offset = self.q * self.width;
        let mask = (1u128 << self.width) - 1;
        let mut n = 0;
        let mut prior = None;
        for one in offset..self.bits {
            if bits[one / 8] & (1 << (one % 8)) == 0 {
                continue;
            }
            guard(n < self.q)?;
            let at = n * self.width;
            let range = &bits[at / 8..(at + self.width).div_ceil(8)];
            let mut raw = [0; 16];
            raw[..range.len()].copy_from_slice(range);
            let low = (u128::from_le_bytes(raw) >> (at % 8)) & mask;
            let high = (one - offset - n) as u128;
            let x = ((high << self.width) | low) + n as u128;
            guard(prior.is_none_or(|p| p < x))?;
            add(x)?;
            prior = Some(x);
            n += 1;
        }
        guard(n == self.q && (self.bits..bits.len() * 8).all(|i| bits[i / 8] & (1 << (i % 8)) == 0))
    }
}

pub(super) fn decode(
    entries: &[Entry],
    axis: usize,
    data: &[u8],
    cap: u64,
) -> io::Result<Vec<Vec<u64>>> {
    guard(data.len() > PREFIX + CHECK)?;
    let (raw, tail) = data.split_at(data.len() - CHECK);
    guard(checksum(raw) == tail)?;
    let q = u32::from_le_bytes(raw[..PREFIX].try_into().unwrap()) as usize;
    let mut domain = Envelope::default();
    for e in entries {
        guard(e.low[1] == e.high[1])?;
        domain.push(e.low[axis], e.high[axis]);
    }
    let Some(layout) = domain.layout(q) else {
        return Err(io::Error::other("invalid axis count"));
    };
    guard(layout.bytes() == data.len())?;
    let mut lists = vec![Vec::new(); entries.len()];
    layout.unpack(&raw[PREFIX..], |x| {
        let owner = (x % domain.owners as u128) as usize;
        let id = x / domain.owners as u128 + u128::from(domain.base);
        let e = entries[owner];
        guard((u128::from(e.low[axis])..=u128::from(e.high[axis])).contains(&id))?;
        lists[owner].push(id as u64);
        Ok(())
    })?;
    for (ids, entry) in lists.iter().zip(entries) {
        guard(
            ids.len() as u64 <= cap
                && ids.first() == Some(&entry.low[axis])
                && ids.last() == Some(&entry.high[axis]),
        )?;
    }
    Ok(lists)
}
