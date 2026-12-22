//! Page-local weighted optimization. A pure axis supplies the
//! universal baseline. Two-axis optima can be extended on unused
//! points or restricted by geometric crossing cuts.

mod adjacency;
mod order;
mod select;

use super::word::{capacity, emit, low, BYTES, LOW, PAGE, SHIFT, WIDTH};
use adjacency::Lines;
use order::Program;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Policy {
    Literal,
    Posting,
    Single,
    Universal,
    Scheduled,
}

#[derive(Default, Debug)]
pub struct Construction {
    pages: [u64; 4],
    savings: [u64; 3],
    discovered: [u64; 3],
    networks: u64,
    arcs: u64,
    phases: u64,
    crossing_tests: u64,
    cycles: u64,
}

impl Construction {
    pub fn report(&self) {
        let [points, canonical, ordered, replayed] = self.pages;
        let [subjects, predicates, objects] = self.discovered;
        let [single, dual, actual] = self.savings;
        println!("construction plain={points} canonical={canonical} common={ordered} scheduled={replayed} s_bonds={subjects} p_bonds={predicates} o_bonds={objects} single_saved={single} pair_saved={dual} actual_saved={actual} networks={} arcs={} phases={} crossing_tests={} cyclic_candidates={}",self.networks,self.arcs,self.phases,self.crossing_tests,self.cycles);
    }
}

#[derive(Clone, Copy)]
struct Bond {
    first: usize,
    last: usize,
    axis: usize,
}

fn saving(axis: usize) -> usize {
    6 - BYTES[axis]
}
fn weight(items: &[Bond]) -> usize {
    items
        .first()
        .map_or(0, |edge| saving(edge.axis) * items.len())
}

fn line(mut values: &[u64], axis: usize, out: &mut Vec<u8>) {
    let tag = if values.len() > 1 {
        (axis as u64 + 1) << 46
    } else {
        0
    };
    emit(values[0] | tag, 6, out);
    values = &values[1..];
    let limit = capacity(axis);
    while !values.is_empty() {
        let n = values.len().min(limit);
        let code = if values.len() > n { limit } else { n - 1 };
        let first = low(values[0], axis) | ((code as u64) << WIDTH[axis]);
        emit(first, BYTES[axis], out);
        for &item in &values[1..n] {
            emit(low(item, axis), BYTES[axis], out);
        }
        values = &values[n..];
    }
}

fn uniform(raw: &[u64], axis: usize, out: &mut Vec<u8>) {
    let bits = LOW[axis] << SHIFT[axis];
    let mut ordered = [0; PAGE];
    let rows = if axis == 0 {
        raw
    } else {
        ordered[..raw.len()].copy_from_slice(raw);
        ordered[..raw.len()].sort_unstable_by_key(|&x| (x & !bits, x & bits));
        &ordered[..raw.len()]
    };
    // A fixed lexicographic order respects every axial line.
    out.push(if axis == 0 { 1 } else { 2 });
    for run in rows.chunk_by(|a, b| (a ^ b) & !bits == 0) {
        line(run, axis, out);
    }
}

#[derive(Default)]
struct Best {
    price: usize,
    plan: Option<Program>,
}

impl Best {
    fn test(
        &mut self,
        n: usize,
        selection: &[Bond],
        all: &Lines,
        policy: Policy,
        bill: &mut Construction,
    ) -> bool {
        let saved: usize = selection.iter().map(|bond| saving(bond.axis)).sum();
        if saved <= self.price {
            return true;
        }
        let program = Program::construct(n, selection, all);
        if program.scheduled() {
            bill.cycles += 1;
            if policy != Policy::Scheduled {
                return false;
            }
        }
        self.price = saved;
        self.plan = Some(program);
        true
    }

    fn explore(
        &mut self,
        raw: &[u64],
        all: &Lines,
        policy: Policy,
        bill: &mut Construction,
    ) -> usize {
        let mut dual = self.price;
        for (a, b, z) in [(0, 1, 2), (0, 2, 1), (1, 2, 0)] {
            let (x, y) = (all.axis(a), all.axis(b));
            let mut kept = select::pair(raw, x, y, false, bill);
            dual = dual.max(kept.iter().map(|e| saving(e.axis)).sum());
            if !self.test(raw.len(), &kept, all, policy, bill) {
                let safe = select::pair(raw, x, y, true, bill);
                assert!(self.test(raw.len(), &safe, all, policy, bill));
            }
            if !all.axis(z).is_empty() {
                let mut used = [false; PAGE];
                for edge in &kept {
                    used[edge.first] = true;
                    used[edge.last] = true;
                }
                kept.extend(
                    all.axis(z)
                        .iter()
                        .copied()
                        .filter(|e| !used[e.first] && !used[e.last]),
                );
                self.test(raw.len(), &kept, all, policy, bill);
            }
        }
        dual
    }
}

/// Input is in increasing POS order, so S-line adjacency is immediate.
pub(super) fn encode(raw: &[u64], policy: Policy, out: &mut Vec<u8>, bill: &mut Construction) {
    assert!(!raw.is_empty() && raw.len() <= PAGE);
    let start = out.len();
    if policy == Policy::Literal || raw.len() == 1 {
        out.push(0);
        for &i in raw {
            emit(i, 6, out);
        }
    } else if policy == Policy::Posting {
        uniform(raw, 0, out);
    } else {
        let all = Lines::discover(raw);
        let best_axis = all.best();
        let single = weight(all.axis(best_axis));
        for (axis, total) in bill.discovered.iter_mut().enumerate() {
            *total += all.axis(axis).len() as u64;
        }
        bill.savings[0] += single as u64;
        let mut best = Best {
            price: single,
            plan: None,
        };
        if single > 0 && policy != Policy::Single {
            let pair = if all.joint() {
                let selection: Vec<_> = all.bonds().copied().collect();
                assert!(best.test(raw.len(), &selection, &all, policy, bill));
                let scores = [0, 1, 2].map(|a| weight(all.axis(a)));
                scores.iter().sum::<usize>() - scores.iter().min().unwrap()
            } else {
                best.explore(raw, &all, policy, bill)
            };
            bill.savings[1] += pair as u64;
        }
        if let Some(plan) = best.plan {
            plan.write(raw, out);
        } else if single > 0 {
            uniform(raw, best_axis, out);
        } else {
            out.push(0);
            for &i in raw {
                emit(i, 6, out);
            }
        }
        assert_eq!(out.len() - start, 1 + 6 * raw.len() - best.price);
    }
    bill.pages[out[start] as usize] += 1;
    bill.savings[2] += (1 + 6 * raw.len() - (out.len() - start)) as u64;
}

#[cfg(test)]
mod exact;
