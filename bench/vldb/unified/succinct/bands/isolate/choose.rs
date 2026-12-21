//! Head and tail cut at a fixed projection depth. A PS row contributes
//! two bits for every distinct active prefix. Detaching all labels in one
//! prefix releases those two bits. Patricia contraction gives at most one
//! joint reward per branch, even across long runs of unary prefixes.
use super::{cut, price, width, Bits, Code};

const NONE: usize = usize::MAX;
const UNITS: i64 = 64;
const RATE: i64 = 9;
const CELL: i64 = RATE * 2;
const LEVELS: usize = u32::BITS as usize;

struct Column {
    code: usize,
    count: usize,
    charge: i64,
    single: [u32; LEVELS],
}

// Every non-leaf below an eligible branch is also eligible. Numbering
// children before their parents permits linear passes in both directions.
struct Grant {
    sides: [u32; 2],
    start: u8,
    end: u8,
}

struct Costs {
    depth: usize,
    counts: Vec<usize>,
    columns: Vec<Column>,
    grants: Vec<Grant>,
}

pub(super) struct Plan {
    pub(super) depth: usize,
    pub(super) selected: Vec<(usize, usize)>,
    pub(super) bytes: usize,
}

fn mass(len: usize) -> usize {
    Bits::stream_bytes(len) as usize
}

fn suffix(depth: usize, h: usize) -> usize {
    if h == depth {
        0
    } else {
        1 + depth - h
    }
}

impl Costs {
    fn profile<C: Code>(values: &[C], positions: &[usize], alphabet: usize, toll: u32) -> Self {
        let m = positions.len();
        let depth = width(alphabet);
        let mut slot = vec![0; alphabet];
        for label in values {
            slot[label.value()] += 1;
        }
        let mut columns = Vec::new();
        for (code, entry) in slot.iter_mut().enumerate() {
            let count = *entry;
            *entry = NONE;
            if count == 0 {
                continue;
            }
            let charge = price(m, count) as i64 + i64::from(toll);
            // A single occurrence can free at most one cell per level.
            if CELL * depth as i64 * count as i64 <= charge * UNITS {
                continue;
            }
            *entry = columns.len();
            columns.push(Column {
                code,
                count,
                charge,
                single: [0; LEVELS],
            });
        }
        let mut out = Self {
            depth,
            counts: vec![0; depth + 1],
            columns,
            grants: Vec::new(),
        };
        out.counts[0] = m;
        for (start, &position) in positions.iter().enumerate() {
            let stop = positions.get(start + 1).copied().unwrap_or(values.len());
            out.branch(&values[position..stop], 0, &slot);
        }
        for i in 1..=depth {
            out.counts[i] += out.counts[i - 1];
        }
        debug_assert_eq!(out.counts[depth], values.len());
        out
    }

    fn branch<C: Code>(&mut self, labels: &[C], start: usize, slot: &[usize]) -> usize {
        let first = labels[0].value();
        if labels.len() == 1 {
            let id = slot[first];
            if id != NONE && start < self.depth {
                self.columns[id].single[start] += 1;
            }
            return id;
        }
        let last = labels[labels.len() - 1].value();
        let bit = (first ^ last).ilog2() as usize;
        let end = self.depth - bit;
        self.counts[end] += 1;
        let split = labels.partition_point(|x| x.value() & (1 << bit) == 0);
        let left = self.branch(&labels[..split], end, slot);
        let right = self.branch(&labels[split..], end, slot);
        if left == NONE || right == NONE {
            return NONE;
        }
        let id = self.columns.len() + self.grants.len();
        self.grants.push(Grant {
            sides: [left as u32, right as u32],
            start: start as u8,
            end: end as u8,
        });
        id
    }

    // Return the smallest optimal set of paid columns. The capacity
    // objective smooths only projection and suffix stream word padding.
    fn solve(&self, h: usize) -> Vec<bool> {
        let k = self.columns.len();
        let mut weights = Vec::with_capacity(k + self.grants.len());
        for column in &self.columns {
            let isolated: i64 = column.single[..h]
                .iter()
                .enumerate()
                .map(|(i, &n)| (h - i) as i64 * i64::from(n))
                .sum();
            weights.push(
                RATE * suffix(self.depth, h) as i64 * column.count as i64 + CELL * isolated
                    - UNITS * column.charge,
            );
        }
        for g in &self.grants {
            let len = h.min(g.end as usize).saturating_sub(g.start as usize);
            weights.push(CELL * len as i64);
        }
        // Bound each column's marginal reward by giving it every
        // ancestor's full reward. A nonpositive maximum can be dropped
        // from the inclusion-minimal optimum. A strictly profitable
        // column is forced even without its dependencies.
        let mut upper = weights.clone();
        for (j, grant) in self.grants.iter().enumerate().rev() {
            let gain = upper[k + j];
            for child in grant.sides {
                upper[child as usize] += gain;
            }
        }
        const ACCEPT: usize = usize::MAX - 1;
        let mut nodes = Vec::new();
        let mut needs = Vec::new();
        let mut mapping = Vec::with_capacity(weights.len());
        for i in 0..k {
            let id = if upper[i] <= 0 {
                NONE
            } else if weights[i] > 0 {
                ACCEPT
            } else {
                nodes.push(weights[i]);
                nodes.len() - 1
            };
            mapping.push(id);
        }
        for (j, grant) in self.grants.iter().enumerate() {
            let value = weights[k + j];
            let sides = grant.sides.map(|id| mapping[id as usize]);
            let id = match sides {
                [NONE, _] | [_, NONE] => NONE,
                [ACCEPT, ACCEPT] => ACCEPT,
                [u, ACCEPT] | [ACCEPT, u] => {
                    nodes[u] += value;
                    u
                }
                [left, right] => {
                    let id = nodes.len();
                    nodes.push(value);
                    needs.extend([(id, left), (id, right)]);
                    id
                }
            };
            mapping.push(id);
        }
        let (_, picked) = cut::closure(&nodes, &needs);
        mapping
            .into_iter()
            .take(k)
            .map(|id| id == ACCEPT || (id != NONE && picked[id]))
            .collect()
    }

    fn plan(&self, h: usize, mut taken: Vec<bool>) -> Plan {
        let k = self.columns.len();
        let mut active = self.counts.clone();
        let mut selected = Vec::new();
        let mut charge = 0usize;
        for (column, &accept) in self.columns.iter().zip(&taken) {
            if !accept {
                continue;
            }
            selected.push((column.code, column.count));
            charge += column.charge as usize;
            let mut lost = 0;
            for (i, a) in active.iter_mut().take(h).enumerate() {
                lost += column.single[i] as usize;
                *a -= lost;
            }
            active[self.depth] -= column.count;
        }
        for grant in &self.grants {
            let [left, right] = grant.sides;
            let accept = taken[left as usize] && taken[right as usize];
            taken.push(accept);
            if accept {
                for a in &mut active[grant.start as usize..grant.end as usize] {
                    *a -= 1;
                }
            }
        }
        debug_assert_eq!(taken.len(), k + self.grants.len());
        // TLSUCC14 + column count/suffix flag + retained row membership.
        charge += 16 + mass(self.counts[0]);
        // A positive depth carries one depth word and one format per level.
        if h != 0 {
            charge += 8 * (h + 1) + 2 * active[..h].iter().map(|&n| mass(n)).sum::<usize>();
        }
        charge += suffix(self.depth, h) * mass(active[self.depth]);
        Plan {
            depth: h,
            selected,
            bytes: charge,
        }
    }
}

pub(super) fn best<C: Code>(
    values: &[C],
    positions: &[usize],
    alphabet: usize,
    toll: u32,
) -> Option<Plan> {
    if values.len().saturating_add(alphabet) > u32::MAX as usize || alphabet < 2 {
        return None;
    }
    let costs = Costs::profile(values, positions, alphabet, toll);
    if costs.columns.is_empty() {
        return None;
    }
    (0..=costs.depth)
        .map(|h| costs.plan(h, costs.solve(h)))
        .min_by_key(|p| p.bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn flatten(rows: &[usize]) -> (Vec<usize>, Vec<usize>) {
        let mut values = Vec::new();
        let mut begins = Vec::new();
        for &row in rows {
            begins.push(values.len());
            values.extend((0..usize::BITS as usize).filter(|i| row & (1 << i) != 0));
        }
        (values, begins)
    }

    // Explicitly count surviving cells with no trie or pairwise projection.
    fn exhaustive(rows: &[usize], k: usize, toll: u32) -> Vec<(i64, usize, usize)> {
        let d = width(k);
        let mut best = vec![(i64::MAX, 0, usize::MAX); d + 1];
        let mut table = vec![vec![0; d + 1]; 1 << k];
        for (mask, frequencies) in table.iter_mut().enumerate() {
            for (i, f) in frequencies.iter_mut().enumerate() {
                let unit = 1 << (d - i);
                let range = (1 << unit) - 1;
                *f = (0..k)
                    .step_by(unit)
                    .filter(|&j| (mask >> j) & range != 0)
                    .count();
            }
        }
        for paid in 0..1 << k {
            let charge: usize = (0..k)
                .filter(|i| paid & (1 << i) != 0)
                .map(|i| {
                    let count = rows.iter().filter(|&&r| r & (1 << i) != 0).count();
                    price(rows.len(), count) + toll as usize
                })
                .sum();
            let mut active = vec![0; d + 1];
            for &row in rows {
                for (f, &a) in active.iter_mut().zip(&table[row & !paid]) {
                    *f += a;
                }
            }
            for (h, (opt, intersection, rounded)) in best.iter_mut().enumerate() {
                let suffix = if h == d { 0 } else { 1 + d - h };
                let stream = 2 * active[..h].iter().sum::<usize>() + active[d] * suffix;
                let smooth = 64 * charge as i64 + 9 * stream as i64;
                if smooth < *opt {
                    *opt = smooth;
                    *intersection = paid;
                } else if smooth == *opt {
                    *intersection &= paid;
                }
                let head = 16 + mass(rows.len()) + if h > 0 { 8 * (1 + h) } else { 0 };
                let bytes = charge
                    + head
                    + 2 * active[..h].iter().map(|&a| mass(a)).sum::<usize>()
                    + suffix * mass(active[d]);
                *rounded = (*rounded).min(bytes);
            }
        }
        best
    }

    #[test]
    fn all_depths_and_partitions_agree_with_the_explicit_cell_oracle() {
        let mut state = 923u64;
        let mut rand = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            (state >> 28) as usize
        };
        for k in 2..=8 {
            let all = (1 << k) - 1;
            for trial in 0..8 {
                let mut rows = vec![all];
                let skew = rand() & all;
                for _ in 0..(32 + rand() % 217) {
                    let mut r = rand() & all;
                    if trial % 2 == 0 {
                        r &= skew;
                    }
                    if r == 0 {
                        r = 1 << (rand() % k)
                    }
                    rows.push(r);
                }
                let (values, begins) = flatten(&rows);
                let mut prev = vec![all; width(k) + 1];
                for toll in [0, 3, 15, 41, 99] {
                    let c = Costs::profile(&values, &begins, k, toll);
                    for (h, (_, mask, bytes)) in exhaustive(&rows, k, toll).into_iter().enumerate()
                    {
                        let p = c.plan(h, c.solve(h));
                        let selected = p.selected.iter().fold(0, |z, &(o, _)| z | (1 << o));
                        assert_eq!(selected, mask, "k={k} h={h} t={toll} trial={trial}");
                        assert_eq!(
                            selected & prev[h],
                            selected,
                            "a higher toll admitted an extra column"
                        );
                        assert!((bytes..=bytes + 32 * width(k)).contains(&p.bytes));
                        prev[h] = selected;
                    }
                }
            }
        }
    }

    #[test]
    fn two_individually_unprofitable_columns_can_be_worth_moving_together() {
        let mut rows = vec![0b0011usize; 300];
        rows.extend([0b1100; 52]);
        let (data, begins) = flatten(&rows);
        let c = Costs::profile(&data, &begins, 4, 0);
        let p = c.plan(2, c.solve(2));
        assert_eq!(p.selected, [(0, 300), (1, 300)]);
        let price_for = |mask: usize| {
            c.plan(
                2,
                c.columns
                    .iter()
                    .map(|col| mask & (1 << col.code) != 0)
                    .collect(),
            )
            .bytes
        };
        assert!(price_for(1) > price_for(0) && price_for(2) > price_for(0));
        assert!(price_for(3) < price_for(0));
    }
}
