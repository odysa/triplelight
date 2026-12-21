//! Charge each released prefix to its least frequent label. An arbitrary
//! selection may collect too much from that label, so this relaxes the
//! closure objective. A frequency prefix collects exactly the true gain.
//! One traversal builds all depth bounds in integer arithmetic.
use super::{mass, suffix, Costs, Plan, CELL, LEVELS, RATE, UNITS};
use std::cmp::Reverse;

struct Bounds {
    lower: [i64; LEVELS + 1],
    chosen: Vec<u64>,
    last: Vec<u32>,
}

impl Bounds {
    fn new(c: &Costs) -> Self {
        let k = c.columns.len();
        let mut last = Vec::with_capacity(c.grants.len());
        let mut diff = if c.grants.is_empty() {
            Vec::new()
        } else {
            vec![[0i64; LEVELS + 1]; k]
        };
        for grant in &c.grants {
            let [a, b] = grant.sides.map(|x| {
                if (x as usize) < k {
                    x
                } else {
                    last[x as usize - k]
                }
            });
            let score = |x: u32| (c.columns[x as usize].count, Reverse(x));
            let pay = if score(a) < score(b) { a } else { b };
            let row = &mut diff[pay as usize];
            row[grant.start as usize] += i64::from(grant.copies);
            row[grant.end as usize] -= i64::from(grant.copies);
            last.push(pay);
        }
        let mut lower = [0; LEVELS + 1];
        let mut prefix = (16 + mass(c.counts[0])) as i64 * UNITS;
        for (h, amount) in lower.iter_mut().take(c.depth + 1).enumerate() {
            if h > 0 {
                prefix += CELL * c.counts[h - 1] as i64;
            }
            let frame = if h > 0 { 8 * (1 + h) } else { 0 };
            *amount = prefix
                + UNITS * frame as i64
                + RATE * suffix(c.depth, h) as i64 * c.counts[c.depth] as i64;
        }
        let mut chosen = vec![0u64; k];
        for (id, (label, selected)) in c.columns.iter().zip(&mut chosen).enumerate() {
            let share = diff.get(id).unwrap_or(&[0; LEVELS + 1]);
            let (mut here, mut cells) = (0, 0);
            for (h, amount) in lower.iter_mut().take(c.depth + 1).enumerate() {
                if h > 0 {
                    here += i64::from(label.single[h - 1]) + share[h - 1];
                    cells += here;
                }
                let gain = RATE * suffix(c.depth, h) as i64 * label.count as i64 + CELL * cells
                    - UNITS * label.charge;
                if gain > 0 {
                    *amount -= gain;
                    *selected |= 1 << h;
                }
            }
        }
        Self {
            lower,
            chosen,
            last,
        }
    }

    // All positive owners must be selected to attain the bound. If this
    // set supports every reward it claims, no smaller optimum exists.
    fn certificate(&self, c: &Costs, h: usize) -> Option<Vec<bool>> {
        let mut granted: Vec<_> = self.chosen.iter().map(|set| set & (1 << h) != 0).collect();
        granted.reserve(c.grants.len());
        for (&owner, g) in self.last.iter().zip(&c.grants) {
            let [a, b] = g.sides;
            let ok = granted[a as usize] && granted[b as usize];
            if !ok && h > g.start as usize && granted[owner as usize] {
                return None;
            }
            granted.push(ok);
        }
        granted.truncate(c.columns.len());
        Some(granted)
    }
}

/// A stack pass already reassigned every eligible prefix to one
/// owner. A selected owner is allowed to claim those cells only if
/// all higher-scoring candidates are also selected. At depth zero
/// there are no shared cells and this test is vacuous.
fn upper_set(c: &Costs, yes: &[bool]) -> bool {
    let mut weakest = (usize::MAX, Reverse(0));
    let mut strongest = (0, Reverse(usize::MAX));
    for (i, (col, &picked)) in c.columns.iter().zip(yes).enumerate() {
        let score = (col.count, Reverse(i));
        if picked {
            weakest = weakest.min(score)
        } else {
            strongest = strongest.max(score)
        }
    }
    strongest < weakest
}

pub(super) fn certify(c: &Costs) -> Option<(Plan, usize)> {
    debug_assert!(c.grants.is_empty());
    visit(c, true).map(|(plan, proofs, _)| (plan, proofs))
}

pub(super) fn optimize(c: &Costs) -> (Plan, usize, usize) {
    visit(c, false).unwrap()
}

fn visit(c: &Costs, owners_only: bool) -> Option<(Plan, usize, usize)> {
    let bounds = Bounds::new(c);
    let mut order: Vec<_> = (0..=c.depth).collect();
    order.sort_unstable_by_key(|&h| (bounds.lower[h], h));
    let mut best: Option<Plan> = None;
    let (mut proved, mut solved) = (0, 0);
    for h in order {
        if let Some(p) = &best {
            if (bounds.lower[h], h) >= (UNITS * p.bytes as i64, p.depth) {
                break;
            }
        }
        let selected = match bounds.certificate(c, h) {
            Some(set) => {
                if owners_only && h != 0 && !upper_set(c, &set) {
                    return None;
                }
                proved += 1;
                set
            }
            None => {
                solved += 1;
                c.solve(h)
            }
        };
        let proposal = c.plan(h, selected);
        assert!(UNITS * proposal.bytes as i64 >= bounds.lower[h]);
        if best
            .as_ref()
            .is_none_or(|p| (proposal.bytes, h) < (p.bytes, p.depth))
        {
            best = Some(proposal);
        }
    }
    Some((best.unwrap(), proved, solved))
}

#[cfg(test)]
mod tests {
    use super::super::tests::flatten;
    use super::*;

    #[test]
    fn lower_bounds_and_owner_certificates_never_change_the_plan() {
        let mut seed = 123u64;
        let mut random = || {
            seed = seed.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1);
            (seed >> 32) as usize
        };
        let (mut skipped, mut certified, mut flow) = (0, 0, 0);
        let (mut stacked, mut declined) = (0, 0);
        for labels in [2, 5, 11, 19, 31] {
            let all = (1 << labels) - 1;
            for i in 0..19 {
                let mut rows = vec![all];
                for _ in 0..(71 + random() % 200) {
                    let mask = match i % 4 {
                        0 => all,
                        1 => all << (random() % labels) & all,
                        2 => random() & all,
                        _ => random() & random() & all,
                    };
                    rows.push(mask.max(1));
                }
                let (values, starts) = flatten(&rows);
                for toll in [0, 8, 41, 120, 512] {
                    let direct = Costs::compile(&values, &starts, labels, toll, false);
                    let shared = Costs::compile(&values, &starts, labels, toll, true);
                    let bounds = Bounds::new(&shared);
                    let (mut linear, id) = Costs::inventory(&values, &starts, labels, toll);
                    linear.owner_histogram(&values, &starts, &id);
                    let compressed = Bounds::new(&linear);
                    assert_eq!(compressed.lower, bounds.lower);
                    assert_eq!(compressed.chosen, bounds.chosen);
                    assert_eq!(linear.counts, shared.counts);
                    for h in 0..=shared.depth {
                        let expected = direct.solve(h);
                        let p = direct.plan(h, expected.clone());
                        assert_eq!(expected, shared.solve(h));
                        assert_eq!(p, shared.plan(h, expected.clone()));
                        let sel = compressed.certificate(&linear, h).unwrap();
                        if h == 0 || upper_set(&linear, &sel) {
                            assert_eq!(sel, expected);
                            assert_eq!(linear.plan(h, sel), p);
                        }
                        assert!(bounds.lower[h] <= p.bytes as i64 * UNITS);
                        if let Some(proof) = bounds.certificate(&shared, h) {
                            assert_eq!(proof, expected);
                        }
                    }
                    let (chosen, proofs, runs) = optimize(&shared);
                    skipped += shared.depth + 1 - proofs - runs;
                    certified += proofs;
                    flow += runs;
                    assert_eq!(chosen, direct.all());
                    let (ready, fast) =
                        super::super::owners::prepare(&values, &starts, labels, toll);
                    if let Some((proposal, _)) = fast {
                        assert!(ready.grants.is_empty());
                        assert_eq!(proposal, chosen);
                        stacked += 1;
                    } else if !ready.columns.is_empty() {
                        assert_eq!(optimize(&ready).0, chosen);
                        declined += 1;
                    }
                }
            }
        }
        assert!(skipped > 0 && certified > 0 && flow > 0);
        assert!(stacked > 0 && declined > 0);
    }
}
