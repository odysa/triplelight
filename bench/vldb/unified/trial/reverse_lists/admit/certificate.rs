//! Full POS/OPS scans of nonempty runs at least as long as the census stride.
//! Prices are logical reader bytes, including the directory, never elapsed time.
use super::super::posting::ENTRY;
use super::{
    materialize, route, Candidate, Index, NonZeroUsize, Posting, Price, Relation, Triple, Work,
    FRAME, OPS, PROBE,
};
use std::io;

#[derive(Clone, Copy, serde::Serialize)]
struct Cost {
    key: [u64; 2],
    rows: usize,
    // Lower bound only for keys already forced with zero lookup charge.
    shared: u64,
    wire: usize,
    #[serde(skip_serializing_if = "zero")]
    repeated: usize,
}
fn zero(n: &usize) -> bool {
    *n == 0
}
impl Cost {
    fn packed(self) -> u128 {
        (self.wire - ENTRY + self.repeated) as u128 + 8
    }
    fn violates(self, bytes: u128, lookup: u128) -> bool {
        2 * (bytes + lookup) > 3 * self.packed()
    }
}

fn overhead(n: usize) -> u128 {
    if n == 0 {
        0
    } else {
        16 * (1 + (n - 1).checked_ilog2().map_or(0, |v| u128::from(v) + 1))
    }
}

// A violation forces that key into every feasible directory. Reprice
// misses until no new key becomes mandatory at the next search depth.
fn choose(costs: &[Cost], budget: usize) -> io::Result<(usize, Vec<bool>)> {
    let mut n = 0;
    loop {
        let lookup = overhead(n);
        let take: Vec<_> = costs
            .iter()
            .map(|c| c.violates(c.shared.into(), lookup))
            .collect();
        let next = take.iter().filter(|&&x| x).count();
        if next != n {
            n = next;
            continue;
        }
        let mut need = if n > 0 { FRAME } else { 0 };
        for (c, &keep) in costs.iter().zip(&take) {
            if keep {
                if c.violates(c.packed(), lookup) {
                    return Err(io::Error::other(format!(
                        "lookup exceeds 3/2 cap for {:?}",
                        c.key
                    )));
                }
                need = need
                    .checked_add(c.wire)
                    .ok_or_else(|| io::Error::other("price overflow"))?;
            }
        }
        if need > budget {
            return Err(io::Error::other(format!(
                "3/2 cap requires {need} bytes, available {budget}"
            )));
        }
        return Ok((need, take));
    }
}

// A stopped visit is a prefix of the same deterministic reader walk.
// Only nonnegative charges incurred by that prefix enter the lower bound.
fn scan(
    base: &Relation,
    order: [usize; 3],
    prefix: [u64; 2],
    limit: usize,
    total: usize,
) -> io::Result<u64> {
    let mut seen = 0;
    let mut work = Work::default();
    base.visit(order, &prefix, 0, None, &mut work, &mut |_| {
        seen += 1;
        limit == total || seen < limit
    });
    if seen != limit {
        return Err(io::Error::other("reverse prefix length mismatch"));
    }
    Ok(work.read_bytes)
}

pub(in crate::reverse_lists) fn certify<const MODE: u8>(
    base: &Relation,
    input: &[Triple],
    minimum: NonZeroUsize,
    budget: usize,
) -> io::Result<Vec<Posting<MODE>>> {
    let keys = base
        .reverse_candidates(minimum, &mut Work::default())
        .ok_or_else(|| io::Error::other("missing reverse census"))?;
    let mut candidates = Vec::new();
    let mut costs = Vec::new();
    for [p, o] in keys {
        let n = base.count(OPS, &[o, p], &mut Work::default()) as usize;
        if n < minimum.get() {
            continue;
        }
        let sample = scan(base, OPS, [o, p], PROBE.min(n), n)?;
        candidates.push(Candidate {
            key: [p, o],
            count: n,
            price: Price::default(),
            work: sample,
        });
        costs.push(Cost {
            key: [p, o],
            rows: n,
            shared: sample,
            wire: 0,
            repeated: 0,
        });
    }
    let keys: Vec<_> = candidates.iter().map(|c| c.key).collect();
    route(input, &keys, |i, s| candidates[i].price.append::<MODE>(s));
    for (cost, c) in costs.iter_mut().zip(&candidates) {
        cost.wire = c.price.bytes::<MODE>();
        cost.repeated = c.price.repeated::<MODE>();
    }
    // The original 64-row OPS sample already belongs to this scan.
    // Stop as soon as even an empty directory cannot save the shared
    // option. Start over for each probe: never add their overlapping costs.
    let mut probed = 0u128;
    let mut forced = 0;
    for cost in &mut costs {
        let [p, o] = cost.key;
        let mut limit = PROBE.min(cost.rows);
        probed += limit as u128;
        while limit < cost.rows && !cost.violates(cost.shared.into(), 0) {
            limit = cost.rows.min(limit.saturating_mul(8));
            let bytes = scan(base, OPS, [o, p], limit, cost.rows)?;
            cost.shared = cost.shared.max(bytes);
            probed += limit as u128;
        }
        if cost.violates(cost.shared.into(), 0) {
            forced += 1;
        } else {
            cost.shared = cost
                .shared
                .max(scan(base, [1, 2, 0], [p, o], cost.rows, cost.rows)?);
            probed += cost.rows as u128;
        }
    }
    let (need, take) = choose(&costs, budget)?;
    let selected: Vec<_> = candidates
        .into_iter()
        .zip(&take)
        .filter_map(|(c, &keep)| keep.then_some(c))
        .collect();
    let lists = materialize::<MODE>(input, selected);
    eprintln!(
        "{}",
        serde_json::json!({"probed":probed,"forced":forced,"stride":minimum,"budget":budget,"bytes":need,"lookup":overhead(lists.len()),"costs":costs,"selected":take})
    );
    Ok(lists)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn minimum_matches_enumeration_including_directory_cascades() {
        for n in 0..=6 {
            for mut code in 0..5usize.pow(n) {
                let costs: Vec<_> = (0..n)
                    .map(|i| {
                        let (wire, shared) =
                            [(64, 100), (132, 151), (132, 141), (132, 120), (140, 40)][code % 5];
                        code /= 5;
                        Cost {
                            key: [i.into(), 0],
                            rows: 1,
                            shared,
                            wire,
                            repeated: 0,
                        }
                    })
                    .collect();
                let brute = (0..(1usize << n))
                    .filter_map(|mask| {
                        let directory = overhead(mask.count_ones() as usize);
                        let mut need = if mask == 0 { 0 } else { FRAME };
                        for (i, c) in costs.iter().enumerate() {
                            let read = if (mask >> i) & 1 == 1 {
                                need += c.wire;
                                c.packed()
                            } else {
                                u128::from(c.shared)
                            };
                            if 2 * (read + directory) > 3 * c.packed() {
                                return None;
                            }
                        }
                        Some(need)
                    })
                    .min();
                assert_eq!(choose(&costs, usize::MAX).ok().map(|v| v.0), brute);
                if let Some(need) = brute {
                    assert_eq!(choose(&costs, need).unwrap().0, need);
                    if need > 0 {
                        assert!(choose(&costs, need - 1).is_err());
                    }
                }
            }
        }
    }

    #[test]
    fn reader_directory_stays_inside_charge() {
        for n in 0..=1024 {
            let keys: Vec<_> = (0..n).map(|x| 2 * x).collect();
            for target in [0, n / 2, n, 2 * n, 2 * n + 1] {
                let mut bytes = 0;
                let _ = keys.binary_search_by_key(&target, |k| {
                    bytes += 16;
                    *k
                });
                assert_eq!(bytes, overhead(n));
            }
        }
    }
}
