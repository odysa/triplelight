//! Bounded two-pass placement. Charge each frame in completion order,
//! then refund legal coalescences in rank order. Never retain the source
//! directories, the output directory, a spool, or an array of last keys.
mod journal;
mod place;
mod schedule;
#[cfg(test)]
mod tests;

use super::{
    HEADER, IndexVersion, Key, PER_PREDICATE, block_codec, choose,
    cost::{Cost, Price},
    invalid, shared,
    source::Source,
};
use crate::disk_index::reader::READ_BYTES;
use std::{io, path::Path};

/// One bit per plan. Audit variants differ only at complete borrows.
/// Every arm therefore has exactly the same physical adjacency relation.
#[derive(Clone, Copy, Default)]
struct Slot {
    // The low 16 bits retain the local length and the primary choice.
    // Before placement, the remaining bits hold alternative choices and
    // the inverse completion permutation. Afterwards they hold the offset.
    packed: u64,
    arrival: u32,
    crc: u32,
}

const _: () = assert!(size_of::<Slot>() == 16);
const FIXED: usize = 2 * READ_BYTES + (128 << 10);
const BORROW: u64 = 1 << 13;
const MIXED: u64 = 1 << 14;
const CONTINUES: u64 = 1 << 15;
const _: () = assert!(27 + 24 * super::ROWS < BORROW as usize);
const _: () = assert!((u32::MAX as u64) * 6171 < (1 << 48));

impl Slot {
    fn local(self) -> u16 {
        (self.packed & (BORROW - 1)) as u16
    }

    fn choice(arm: usize) -> u64 {
        if arm == 0 { BORROW } else { 1 << (15 + arm) }
    }

    fn size(self, arm: usize) -> u16 {
        if self.packed & Self::choice(arm) != 0 {
            shared::REFERENCE as u16
        } else {
            self.local()
        }
    }

    fn place(&mut self, offset: u64) {
        self.packed = (offset << 16) | (self.packed & (MIXED - 1));
    }

    fn offset(self) -> u64 {
        self.packed >> 16
    }
}

struct Plan {
    slots: Vec<Slot>,
    body: u64,
    local: u64,
    peak: usize,
    writer: schedule::Choice,
}

fn fixed(blocks: usize, predicates: usize) -> usize {
    blocks
        .saturating_mul(size_of::<Slot>())
        .saturating_add(predicates.saturating_mul(PER_PREDICATE))
        .saturating_add(FIXED)
}

struct Inputs {
    osp: Source,
    ranges: super::Buckets,
    header: [u8; HEADER as usize],
    version: IndexVersion,
}

impl Inputs {
    fn open(dir: &Path, budget: usize, trace: bool) -> io::Result<Option<Self>> {
        let Some(pso) = Source::open(&dir.join("pso"))? else {
            return Ok(None);
        };
        let minimum = fixed(pso.blocks(), 0);
        let Some(available) = budget.checked_sub(minimum) else {
            if trace {
                eprintln!("pos_stream decision=budget budget={budget} minimum={minimum}");
            }
            return Ok(None);
        };
        let limit = available / PER_PREDICATE;
        let Some((ranges, decoded)) = pso.buckets(limit)? else {
            if trace {
                eprintln!("pos_stream decision=predicates budget={budget} limit={limit}");
            }
            return Ok(None);
        };
        let Some(osp) = Source::open(&dir.join("osp"))? else {
            return Ok(None);
        };
        if osp.rows() != pso.rows() {
            return Err(invalid("POS source counts differ"));
        }
        let (header, version) = osp.encoding()?;
        if trace {
            eprintln!(
                "pos_stream decision=admit budget={budget} fixed={} rows={} blocks={} predicates={} pso_decoded={decoded} stage=0 spills=0",
                fixed(osp.blocks(), ranges.len()),
                osp.rows(),
                osp.blocks(),
                ranges.len(),
            );
        }
        Ok(Some(Self {
            osp,
            ranges,
            header,
            version,
        }))
    }
}

impl Plan {
    fn allocate(blocks: usize) -> io::Result<Self> {
        let mut slots = Vec::new();
        slots.try_reserve_exact(blocks).map_err(io::Error::other)?;
        if slots.capacity() != blocks {
            return Err(invalid("POS slot allocation exceeded budget"));
        }
        slots.resize(blocks, Slot::default());
        Ok(Self {
            slots,
            body: 0,
            local: 0,
            peak: 0,
            writer: schedule::Choice::default(),
        })
    }

    /// The writer has one policy. The audit starts with unpriced sharing
    /// and evaluates additional prices at the same eligible descriptors.
    fn collect<const N: usize>(
        input: &Inputs,
        share: bool,
        arms: [(&str, Price); N],
        trace: bool,
        policy: schedule::Mode,
    ) -> io::Result<Option<Self>> {
        const { assert!(N > 0 && N <= u16::BITS as usize) };
        let mut journal = journal::capture::<N>(input.osp.blocks())?;
        let mut plan = Self::allocate(input.osp.blocks())?;
        let mut independent = Cost::default();
        let mut ordered: [Cost; N] = std::array::from_fn(|_| Cost::default());
        let mut seq = 0;
        plan.peak =
            input
                .osp
                .scatter(input.ranges.clone(), |id, rows, descriptor, continues| {
                    let slot = &mut plan.slots[id as usize];
                    if slot.local() != 0 {
                        return Err(invalid("duplicate POS slot"));
                    }
                    let local = input.version.encode(rows)?;
                    let (bytes, keys, donor) = choose(
                        rows,
                        &local,
                        descriptor.as_ref().filter(|_| share),
                        arms[0].1,
                    );
                    let flags = local.len() as u64
                        | if keys > 1 { MIXED } else { 0 }
                        | if continues { CONTINUES } else { 0 };
                    *slot = Slot {
                        arrival: seq,
                        packed: flags,
                        crc: block_codec::crc32c(bytes),
                    };
                    seq += 1;
                    independent.account(keys, slot.local(), 0);
                    for (i, &(_, price)) in arms.iter().enumerate() {
                        let borrow =
                            donor != 0 && (i == 0 || price.borrow(keys, local.len(), donor.into()));
                        if borrow {
                            slot.packed |= Slot::choice(i);
                        }
                        ordered[i].account(keys, slot.size(i), if borrow { donor } else { 0 });
                    }
                    if let Some(out) = &mut journal {
                        out.append(id, *slot, keys, donor)?;
                    }
                    Ok(())
                })?;
        if let Some(out) = journal {
            out.finish()?;
        }

        // A completed frame always has positive length. No matter how
        // many bytes a price saves, scatter adjacency is ordinal adjacency.
        let mut scatter = ordered.clone();
        let mut next = None;
        for slot in &plan.slots {
            let mixed = slot.packed & MIXED != 0;
            let continues = slot.packed & CONTINUES != 0;
            let adjacent = next == Some(slot.arrival);
            next = Some(slot.arrival + 1);
            independent.coalesce(slot.local(), mixed, continues);
            for i in 0..N {
                ordered[i].coalesce(slot.size(i), mixed, continues);
                scatter[i].coalesce(slot.size(i), mixed, continues && adjacent);
            }
            plan.body += u64::from(slot.size(0));
            plan.local += u64::from(slot.local());
        }
        if trace {
            for (i, (scenario, price)) in arms.iter().copied().enumerate() {
                eprintln!(
                    "pos_price scenario={scenario} ordered={} scatter={}",
                    price.accepts(&ordered[i], &independent),
                    price.accepts(&scatter[i], &independent)
                );
                independent.trace("independent", price);
                scatter[i].trace("scatter", price);
                ordered[i].trace("ordered", price);
            }
            eprintln!(
                "pos_placement payload={} local={} partial_peak={}",
                plan.body, plan.local, plan.peak
            );
        }
        if !arms[0].1.accepts(&ordered[0], &independent) {
            return Ok(None);
        }
        plan.writer = schedule::choose(&mut plan.slots, policy, &arms, trace)?;
        let mut offset = 0;
        for slot in &mut plan.slots {
            slot.place(offset);
            offset += u64::from(slot.size(0));
        }
        Ok(Some(plan))
    }

    fn replay(
        &self,
        input: &Inputs,
        mut emit: impl FnMut(u32, Slot, &[Key], &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut arrival = 0;
        let peak = input
            .osp
            .scatter(input.ranges.clone(), |id, rows, descriptor, _| {
                let slot = self.slots[id as usize];
                let local;
                if slot.arrival != arrival {
                    return Err(invalid("POS replay changed completion order"));
                }
                arrival += 1;
                let bytes: &[u8] = if slot.packed & BORROW == 0 {
                    local = input.version.encode(rows)?;
                    &local
                } else {
                    descriptor
                        .as_ref()
                        .ok_or_else(|| invalid("missing OSP donor during replay"))?
                };
                if bytes.len() != usize::from(slot.size(0))
                    || block_codec::crc32c(bytes) != slot.crc
                {
                    return Err(invalid("POS replay changed"));
                }
                emit(id, slot, rows, bytes)
            })?;
        if peak != self.peak {
            return Err(invalid("POS replay changed routing"));
        }
        Ok(())
    }
}

pub(super) fn build(
    dir: &Path,
    share: bool,
    budget: usize,
    price: Price,
    trace: bool,
) -> io::Result<Option<[u8; 32]>> {
    let Some(input) = Inputs::open(dir, budget, trace)? else {
        return Ok(None);
    };
    let Some(plan) = Plan::collect(
        &input,
        share,
        [("configured", price)],
        trace,
        schedule::Mode::configured()?,
    )?
    else {
        return Ok(None);
    };
    plan.write(dir, input, trace).map(Some)
}

/// Read-only audit of immutable PSO, OSP and independent POS. Every
/// candidate frame is checked against the canonical store in a second pass.
pub fn audit_pos(dir: &Path, budget: usize) -> io::Result<()> {
    let input = Inputs::open(dir, budget, true)?
        .ok_or_else(|| invalid("unsupported or over-budget POS source"))?;
    let arms = [
        ("unpriced", Price::new(None, 0)),
        ("light", Price::new(Some(100), 256)),
        ("heavy", Price::new(Some(1000), 64)),
        ("highcall", Price::new(Some(1000), 256)),
        ("light_transfer", Price::new(Some(100), 0)),
        ("transfer", Price::new(Some(1000), 0)),
    ];
    let plan = Plan::collect(&input, true, arms, true, schedule::Mode::configured()?)?
        .ok_or_else(|| invalid("unpriced POS source declined"))?;
    plan.verify(dir, input)
}
