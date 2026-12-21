//! Bounded two-pass placement. Charge each frame in completion order,
//! then refund legal coalescences in rank order. Never retain the source
//! directories, the output directory, a spool, or an array of last keys.
mod place;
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
    // Completion ordinal first, then logical byte offset after the header.
    offset: u64,
    crc: u32,
    flags: u16,
    choices: u16,
}

const _: () = assert!(size_of::<Slot>() == 16);
const FIXED: usize = 2 * READ_BYTES + (128 << 10);
const MIXED: u16 = 1 << 14;
const CONTINUES: u16 = 1 << 15;
const _: () = assert!(27 + 24 * super::ROWS < MIXED as usize);

impl Slot {
    fn local(self) -> u16 {
        self.flags & !(MIXED | CONTINUES)
    }

    fn size(self, arm: usize) -> u16 {
        if self.choices & (1 << arm) != 0 {
            shared::REFERENCE as u16
        } else {
            self.local()
        }
    }
}

struct Plan {
    slots: Vec<Slot>,
    body: u64,
    local: u64,
    peak: usize,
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
        })
    }

    /// The writer has one policy. The audit starts with unpriced sharing
    /// and evaluates additional prices at the same eligible descriptors.
    fn collect<const N: usize>(
        input: &Inputs,
        share: bool,
        arms: [(&str, Price); N],
        trace: bool,
    ) -> io::Result<Option<Self>> {
        const { assert!(N > 0 && N <= u16::BITS as usize) };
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
                    let flags = local.len() as u16
                        | if keys > 1 { MIXED } else { 0 }
                        | if continues { CONTINUES } else { 0 };
                    *slot = Slot {
                        offset: seq,
                        flags,
                        crc: block_codec::crc32c(bytes),
                        choices: 0,
                    };
                    seq += 1;
                    independent.account(keys, slot.local(), 0);
                    for (i, &(_, price)) in arms.iter().enumerate() {
                        let borrow =
                            donor != 0 && (i == 0 || price.borrow(keys, local.len(), donor.into()));
                        slot.choices |= u16::from(borrow) << i;
                        ordered[i].account(keys, slot.size(i), if borrow { donor } else { 0 });
                    }
                    Ok(())
                })?;

        // A completed frame always has positive length. No matter how
        // many bytes a price saves, scatter adjacency is ordinal adjacency.
        let mut scatter = ordered.clone();
        let mut next = None;
        for slot in &mut plan.slots {
            let mixed = slot.flags & MIXED != 0;
            let continues = slot.flags & CONTINUES != 0;
            let adjacent = next == Some(slot.offset);
            next = Some(slot.offset + 1);
            independent.coalesce(slot.local(), mixed, continues);
            for i in 0..N {
                ordered[i].coalesce(slot.size(i), mixed, continues);
                scatter[i].coalesce(slot.size(i), mixed, continues && adjacent);
            }
            slot.offset = plan.body;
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
        Ok(arms[0].1.accepts(&ordered[0], &independent).then_some(plan))
    }

    fn replay(
        &self,
        input: &Inputs,
        mut emit: impl FnMut(u32, Slot, &[Key], &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        let peak = input
            .osp
            .scatter(input.ranges.clone(), |id, rows, descriptor, _| {
                let slot = self.slots[id as usize];
                let local;
                let bytes: &[u8] = if slot.choices & 1 == 0 {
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
    let Some(plan) = Plan::collect(&input, share, [("configured", price)], trace)? else {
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
    let plan = Plan::collect(&input, true, arms, true)?
        .ok_or_else(|| invalid("unpriced POS source declined"))?;
    plan.verify(dir, input)
}
