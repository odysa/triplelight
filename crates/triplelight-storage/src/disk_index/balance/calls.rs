//! Exact cardinality allocation for menus costing zero, one or two
//! donor calls. Temporary records occupy the eventual directory entries.
//! The only global selection workspace is a fixed-size radix histogram.
use super::invalid;
use std::io;

const DIGIT: u32 = 12;
const BINS: usize = 1 << DIGIT;
type Record = [u8; 36];

// The two marginal gains, winning action at each cap, logical block id
// and a slot for the assigned allowance. All are replaced on emission.
pub(super) fn record(id: u32, levels: [(u64, u8); 3]) -> Record {
    let mut out = [0; 36];
    out[..8].copy_from_slice(&(levels[0].0 - levels[1].0).to_le_bytes());
    out[8..16].copy_from_slice(&(levels[1].0 - levels[2].0).to_le_bytes());
    out[16..19].copy_from_slice(&levels.map(|(_, choice)| choice));
    out[19..23].copy_from_slice(&id.to_le_bytes());
    out
}

pub(super) fn choice(record: &Record, id: u32) -> io::Result<u8> {
    if record[19..23] != id.to_le_bytes() || record[23] > 2 {
        return Err(invalid("POS replay changed frame order"));
    }
    Ok(record[16 + usize::from(record[23])])
}

fn gains(entry: &Record) -> [u64; 2] {
    [
        u64::from_le_bytes(entry[..8].try_into().unwrap()),
        u64::from_le_bytes(entry[8..16].try_into().unwrap()),
    ]
}

// Twice the slopes of the upper concave envelope. A rate is at most
// u32::MAX and the local fallback is <= 6,171 bytes, so even doubled
// gains are below 2^46. The envelope changes only increasing pairs.
fn envelope([a, b]: [u64; 2]) -> [u64; 2] {
    if a < b { [a + b; 2] } else { [2 * a, 2 * b] }
}

fn threshold(
    records: &[Record],
    mut remaining: u64,
    gains: &impl Fn(&Record) -> [u64; 2],
) -> (u64, u64) {
    let mut bins = vec![0u64; BINS];
    let mut prefix = 0u64;
    for shift in [3 * DIGIT, 2 * DIGIT, DIGIT, 0] {
        bins.fill(0);
        for entry in records {
            for value in envelope(gains(entry)) {
                if value >> (shift + DIGIT) == prefix {
                    bins[(value >> shift) as usize & (BINS - 1)] += 1;
                }
            }
        }
        for (slot, &count) in bins.iter().enumerate().rev() {
            if remaining <= count {
                prefix = (prefix << DIGIT) | slot as u64;
                break;
            }
            remaining -= count;
        }
    }
    (prefix, remaining)
}

#[derive(Default)]
struct Boundary {
    split: Option<(usize, u64, u64)>,
    add: Option<(u64, usize)>,
    drop: Option<(u64, usize)>,
    start: Option<(u64, usize)>,
    halve: Option<(u64, usize)>,
}

fn better(slot: &mut Option<(u64, usize)>, value: u64, frame: usize, maximize: bool) {
    if slot.is_none_or(|(old, _)| if maximize { value > old } else { value < old }) {
        *slot = Some((value, frame));
    }
}

impl Boundary {
    fn observe(&mut self, id: usize, [a, b]: [u64; 2], used: u8) {
        if a >= b {
            if used < 2 {
                better(&mut self.add, if used == 0 { a } else { b }, id, true);
            }
            if used > 0 {
                better(&mut self.drop, if used == 1 { a } else { b }, id, false);
            }
        } else {
            match used {
                0 => better(&mut self.start, a, id, true),
                1 => self.split = Some((id, a, b)),
                _ => better(&mut self.halve, b, id, false),
            }
        }
    }

    // If the cut splits an increasing pair, all other selected units
    // have slope >= its mean and all unselected units have slope <= it.
    // The exact repair moves at most one slot to or from that frame.
    fn repair(self, entries: &mut [Record]) {
        let Some((split, a, b)) = self.split else {
            return;
        };
        let mut best = a;
        let mut change = None;
        for (candidate, complete) in [
            (self.add, false),
            (self.start, false),
            (self.drop, true),
            (self.halve, true),
        ] {
            if let Some((gain, id)) = candidate {
                let value = if complete {
                    (a + b).saturating_sub(gain)
                } else {
                    gain
                };
                if value > best {
                    change = Some((id, complete));
                    best = value;
                }
            }
        }
        if let Some((id, complete)) = change {
            if complete {
                entries[split][23] = 2;
                entries[id][23] -= 1;
            } else {
                entries[split][23] = 0;
                entries[id][23] += 1;
            }
        }
    }
}

pub(in crate::disk_index) fn assign(entries: &mut [Record], cap: u64) {
    assign_by(entries, cap, gains);
}

/// All planner records reserve byte 23 for the assigned allowance.
pub(super) fn assign_by(entries: &mut [Record], cap: u64, gains: impl Fn(&Record) -> [u64; 2]) {
    if cap == 0 || cap >= 2 * entries.len() as u64 {
        for entry in entries {
            entry[23] = if cap == 0 { 0 } else { 2 };
        }
        return;
    }
    let (cut, mut ties) = threshold(entries, cap, &gains);
    let mut boundary = Boundary::default();
    for (id, entry) in entries.iter_mut().enumerate() {
        let values = gains(entry);
        let mut used = 0;
        for gain in envelope(values) {
            if gain > cut {
                used += 1;
            } else if gain == cut && ties > 0 {
                used += 1;
                ties -= 1;
            }
        }
        entry[23] = used;
        boundary.observe(id, values, used);
    }
    debug_assert_eq!(ties, 0);
    boundary.repair(entries);
}

#[cfg(test)]
mod tests;
