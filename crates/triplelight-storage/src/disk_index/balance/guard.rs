//! Extend a capped layout only while preserving each of its realized
//! POS payload, requested bytes and OSP request counts. One compact menu
//! per frame occupies the same memory as the eventual directory.
mod menu;
use super::{
    FIRST, Frame, INLINE, LAST, MERGED, PREFIX, SLICE, SUFFIX, TRAILER, WHOLE, calls, invalid,
    length,
};
use crate::{
    block_codec,
    disk_index::{IndexVersion, shared},
};
use menu::{Cost, Menu, Profile, Record};
use std::io;

#[derive(Clone, Copy, PartialEq, Debug)]
pub(in crate::disk_index) enum Policy {
    Raw,
    Local,
    Price,
    Best,
}

impl Policy {
    pub(in crate::disk_index) fn selected() -> io::Result<Self> {
        match std::env::var("TL_POS_GUARD").as_deref() {
            Ok("raw") => Ok(Self::Raw),
            Ok("local") => Ok(Self::Local),
            Ok("price") => Ok(Self::Price),
            Ok("best") | Err(std::env::VarError::NotPresent) => Ok(Self::Best),
            _ => Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "TL_POS_GUARD must be raw, local, price or best",
            )),
        }
    }
}

impl Frame<'_> {
    /// Exact physical lengths before any price is applied. The second
    /// scatter only needs the selected tag and original frame identity.
    pub(in crate::disk_index) fn menu(self, id: u32) -> io::Result<Record> {
        let mut menu = Menu::default();
        if let Some(data) = self.whole {
            menu.offer(WHOLE, data.len(), length(data, 10) + length(data, 16), 1)?;
        }
        if self.rows[0][0] != self.rows[self.rows.len() - 1][0] {
            menu.offer(INLINE, self.version.encode(self.rows)?.len(), 0, 0)?;
            return menu.pack(id);
        }
        let policy = match self.version {
            IndexVersion::V6(policy) => Some(policy),
            _ => None,
        };
        let (flag, objects, subjects) = block_codec::projected_lanes(self.rows, policy)?;
        menu.offer(INLINE, super::FRAME_HEADER + objects + subjects, 0, 0)?;
        let copied = if flag == 0 { 0 } else { 8 + objects };
        if let Some(span) = self.slice
            && let Some((size, source, calls, merged)) = span.measure(self.rows.len(), copied)
            && flag != block_codec::DICTIONARY
            && size <= shared::MAX_BYTES
        {
            menu.offer(SLICE, size, source, calls)?;
            if let Some(joined) = merged {
                menu.offer(MERGED, size, joined, 1)?;
            }
        }
        for donor in self.donors.into_iter().flatten() {
            let rows = donor.residual(self.rows);
            let (_, other, remainder) = block_codec::projected_lanes(rows, policy)?;
            let size = super::FRAME_HEADER + other + remainder + TRAILER;
            menu.offer(donor.side, size, donor.source_bytes(), 1)?;
            if let Some((tag, size, source)) = donor.packed_cost(copied, remainder) {
                menu.offer(tag, size, source, usize::from(source > 0))?;
            }
        }
        menu.pack(id)
    }
}

#[derive(Clone, Copy, Default, Debug, PartialEq)]
struct Totals {
    stored: u64,
    bytes: u64,
    calls: u64,
}

impl Totals {
    fn add(&mut self, item: Cost) {
        let [s, b, c] = item.totals();
        self.stored += s;
        self.bytes += b;
        self.calls += c;
    }

    fn fits(self, base: Self) -> bool {
        self.stored <= base.stored && self.bytes <= base.bytes && self.calls <= base.calls
    }

    fn score(self, rate: u32) -> u128 {
        1000 * u128::from(self.stored) + u128::from(rate) * u128::from(self.bytes)
    }
}

// Byte 22 holds the base choice (low three bits) and the most recent
// expanded choice (upper bits). Byte 23 is scratch for the allocator.
fn solve(entries: &mut [Record], price: u32, cap: u64, expanded: bool) -> Totals {
    for entry in entries.iter_mut() {
        Menu::unpack(entry).profile(price, expanded).cache(entry);
    }
    calls::assign_by(entries, cap, |r| Profile::load(r, price, expanded).gains);
    let mut result = Totals::default();
    for entry in entries {
        let selected = Profile::load(entry, price, expanded).choices[usize::from(entry[23])];
        result.add(Menu::unpack(entry).cost(selected));
        entry[22] = if expanded {
            entry[22] & 7 | (selected as u8) << 3
        } else {
            selected as u8
        };
    }
    result
}

/// Comparing the two optimality inequalities for prices x < y gives
/// x ΔB <= 1000 ΔS <= y ΔB, where ΔS=S(y)-S(x) and ΔB=B(x)-B(y).
/// Thus S rises and B falls with price. Feasible prices form an interval,
/// and the price closest to the target minimizes its score on this set.
fn search(rate: u32, base: Totals, mut probe: impl FnMut(u32) -> Totals) -> Option<(u32, Totals)> {
    let target = probe(rate);
    if target.fits(base) {
        return Some((rate, target));
    }
    let price = if target.stored > base.stored {
        let (mut lo, mut hi) = (0, rate);
        while hi - lo > 1 {
            let mid = lo + (hi - lo) / 2;
            if probe(mid).stored <= base.stored {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        lo
    } else {
        let (mut lo, mut hi, mut step) = (rate, rate, 1u32);
        while hi < u32::MAX {
            lo = hi;
            hi = hi.saturating_add(step);
            if probe(hi).bytes <= base.bytes {
                break;
            }
            step = step.saturating_mul(2);
        }
        while hi - lo > 1 {
            let mid = lo + (hi - lo) / 2;
            if probe(mid).bytes > base.bytes {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        hi
    };
    let chosen = probe(price);
    chosen.fits(base).then_some((price, chosen))
}

#[derive(Clone, Copy)]
enum Selection {
    Base,
    Local,
    Current,
}

impl Selection {
    fn choice(self, entry: &Record, rate: u32) -> usize {
        let base = usize::from(entry[22] & 7);
        match self {
            Self::Base => base,
            Self::Local => Menu::unpack(entry).local(rate, base),
            Self::Current => usize::from(entry[22] >> 3),
        }
    }
}

pub(in crate::disk_index) fn assign(
    entries: &mut [Record],
    rate: u32,
    cap: u64,
    policy: Policy,
) -> io::Result<()> {
    let base = solve(entries, rate, cap, false);
    let (mut best, mut selected) = (base, Selection::Base);
    if policy == Policy::Raw {
        best = solve(entries, rate, cap, true);
        selected = Selection::Current;
    } else {
        if policy != Policy::Local
            && let Some((_, result)) = search(rate, base, |p| solve(entries, p, base.calls, true))
        {
            best = result;
            selected = Selection::Current;
        }
        if policy != Policy::Price {
            let mut local = Totals::default();
            for entry in entries.iter() {
                let menu = Menu::unpack(entry);
                let base = usize::from(entry[22] & 7);
                local.add(menu.cost(menu.local(rate, base)));
            }
            if (local.score(rate), local.calls) < (best.score(rate), best.calls) {
                best = local;
                selected = Selection::Local;
            }
        }
    }
    if best.calls > cap
        || best.score(rate) > base.score(rate)
        || policy != Policy::Raw && !best.fits(base)
    {
        return Err(invalid("POS layout exceeded its predicted limits"));
    }
    for entry in entries {
        let id = u32::from_le_bytes(entry[..4].try_into().unwrap());
        let tag = Menu::tag(selected.choice(entry, rate));
        *entry = calls::record(id, [(0, tag); 3]);
    }
    Ok(())
}

#[cfg(test)]
mod tests;
