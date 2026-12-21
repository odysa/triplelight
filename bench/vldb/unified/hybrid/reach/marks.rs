//! The stable terminal interval for an owner is already in RDF ID order.
//! One bit per alias position selects the first live member in each joint
//! cell. No stored crossing ID or secondary physical arc is required.
use super::{merge, Failure, Fibers, Preparation, Work};
use std::{collections::HashSet, ops::Range};

pub(super) enum Mask {
    All,
    None,
    Plane(Vec<u64>),
    Sparse(Vec<u32>),
}

impl Mask {
    pub(super) fn build<const JOINT: bool>(
        db: &Fibers<JOINT>,
        axis: usize,
        live_only: bool,
        words: &mut usize,
        limit: usize,
        prep: &mut Preparation,
    ) -> Result<Self, Failure> {
        let directory = db.directory(axis).unwrap();
        let n = directory.aliases().len();
        prep.positions += n;
        // Both roles coincide for joint aliases. Their leader is always
        // first in both orders, so no member needs a second expansion.
        if JOINT || n == 0 {
            return Ok(Self::None);
        }
        let len = n.div_ceil(64);
        *words = words.checked_sub(len).ok_or(Failure::Budget)?;
        let mut plane = vec![0u64; len];
        let mut seen = HashSet::new();
        let mut owners = Work::default();
        let mut live = 0usize;
        let mut refused = false;
        'heads: for id in directory.owners(&mut owners) {
            seen.clear();
            let span = directory.span(id, 0, None, &mut prep.work);
            for slot in std::iter::once(None).chain(span.map(Some)) {
                let x = slot.map_or(id, |i| directory.member(i, &mut prep.work));
                let other = db.role(2 - axis, x, &mut prep.work);
                if live_only && other.is_none() {
                    continue;
                };
                if seen.contains(&other) {
                    continue;
                }
                if seen.len() == limit {
                    refused = true;
                    break 'heads;
                }
                seen.insert(other);
                prep.work.buffered += 1;
                prep.peak_owner_keys = prep.peak_owner_keys.max(seen.len());
                if let Some(i) = slot {
                    plane[i / 64] |= 1 << (i % 64);
                    live += 1;
                }
            }
        }
        merge(&mut prep.work, owners);
        if refused {
            return Err(Failure::Budget);
        }
        prep.retained_aliases += live;
        if live == n || live == 0 {
            *words += len;
            return Ok(if live == n { Self::All } else { Self::None });
        }
        // Count both vectors while converting. A tight build budget
        // retains the dense plane even when the final sparse form fits.
        let packed = live.div_ceil(2);
        if packed < len && packed <= *words && u32::try_from(n).is_ok() {
            let mut positions = Vec::with_capacity(live);
            for (block, mut bits) in plane.into_iter().enumerate() {
                while bits != 0 {
                    let i = block * 64 + bits.trailing_zeros() as usize;
                    positions.push(i as u32);
                    bits &= bits - 1;
                }
            }
            *words += len - packed;
            prep.work.read_bytes += 8 * len as u64;
            prep.work.buffered += live as u64;
            prep.mask_bytes += live * 4;
            return Ok(Self::Sparse(positions));
        }
        prep.mask_bytes += len * 8;
        Ok(Self::Plane(plane))
    }

    pub(super) fn first(&self, span: Range<usize>, w: &mut Work) -> Option<usize> {
        let mut at = span.start;
        if at >= span.end {
            return None;
        }
        let bits = match self {
            Self::None => return None,
            Self::All => return Some(at),
            Self::Plane(bits) => bits,
            Self::Sparse(positions) => {
                let i = positions.partition_point(|&position| {
                    w.read_bytes += 4;
                    (position as usize) < at
                });
                let &value = positions.get(i)?;
                w.read_bytes += 4;
                return ((value as usize) < span.end).then_some(value as usize);
            }
        };
        while at < span.end {
            w.read_bytes += 8;
            let found = bits[at / 64] >> (at % 64);
            if found != 0 {
                let index = at + found.trailing_zeros() as usize;
                return (index < span.end).then_some(index);
            }
            at += 64 - at % 64;
        }
        None
    }
}
