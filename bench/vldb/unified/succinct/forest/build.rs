//! Build exact support classes and compile a selected cover into one
//! subject-to-atom matrix. No subject list survives construction.
use super::super::bits::{width, Bits, Code, Matrix};
use super::{cost, cover, Core, Forest, Program, LIMIT};
use std::collections::BTreeMap;

pub(super) fn gcd(mut a: u32, mut b: u32) -> u32 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

/// Break equal-length runs at the earliest start. A progression spanning
/// the whole support uses the gcd step and wins only with fewer holes.
fn contract(values: &[u32], signed: bool) -> (Core, Vec<u32>) {
    let (mut start, mut len) = (0, 1);
    let (mut run, mut step, mut span) = (0, 0, 0);
    for (i, pair) in values.windows(2).enumerate() {
        let gap = pair[1] - pair[0];
        if gap != step {
            step = gap;
            run = i;
        }
        if i + 2 - run > len {
            (start, len) = (run, i + 2 - run);
        }
        if signed && span != 1 {
            span = gcd(span, gap);
        }
    }
    if span != 0 {
        let size = (values[values.len() - 1] - values[0]) as usize / span as usize + 1;
        if size - values.len() < values.len() - len {
            let mut holes = Vec::with_capacity(size - values.len());
            for pair in values.windows(2) {
                let mut hole = pair[0] + span;
                while hole < pair[1] {
                    holes.push(hole);
                    hole += span;
                }
            }
            return (
                Core {
                    first: values[0],
                    step: span,
                    count: size as u32,
                    before: 0,
                    subtract: true,
                },
                holes,
            );
        }
    }
    let first = values[start];
    let step = if len == 1 {
        1
    } else {
        values[start + 1] - first
    };
    let mut extra = Vec::with_capacity(values.len() - len);
    extra.extend_from_slice(&values[..start]);
    extra.extend_from_slice(&values[start + len..]);
    (
        Core {
            first,
            step,
            count: len as u32,
            before: start as u32,
            subtract: false,
        },
        extra,
    )
}

#[derive(Clone, Copy)]
struct Choice {
    raw: usize,
    rest: usize,
    core: Core,
}

struct Classes {
    atoms: Vec<Vec<u32>>,
    predicates: Vec<Choice>,
}

impl Classes {
    fn new<C: Code>(starts: &[usize], labels: &[C], sigma: usize, mode: &str) -> Self {
        let mut supports = vec![Vec::new(); sigma];
        for (s, &begin) in starts.iter().enumerate() {
            let end = starts.get(s + 1).copied().unwrap_or(labels.len());
            for p in &labels[begin..end] {
                supports[p.value()].push(s as u32);
            }
        }
        let mut ids = BTreeMap::from([(Vec::new(), 0usize)]);
        let mut intern = |v| {
            let next = ids.len();
            *ids.entry(v).or_insert(next)
        };
        let mut predicates = Vec::with_capacity(sigma);
        for values in supports {
            let (core, rest) = if mode == "direct" {
                (Core::empty(), Vec::new())
            } else {
                contract(&values, mode != "positive")
            };
            let raw = intern(values);
            let rest = intern(rest);
            predicates.push(Choice { raw, rest, core });
        }
        let mut atoms = vec![Vec::new(); ids.len()];
        for (values, id) in ids {
            atoms[id] = values;
        }
        Self { atoms, predicates }
    }

    fn choose(&self, subjects: usize, mode: &str) -> Vec<bool> {
        if matches!(mode, "direct" | "positive" | "strip") {
            let mut chosen = vec![false; self.atoms.len()];
            chosen[0] = true;
            for c in &self.predicates {
                chosen[if mode == "direct" { c.raw } else { c.rest }] = true;
            }
            return chosen;
        }
        let weights: Vec<_> = self.atoms.iter().map(Vec::len).collect();
        let mut parent = vec![0; self.atoms.len()];
        for c in &self.predicates {
            parent[c.raw] = c.rest;
        }
        cover::solve(&weights, &parent, subjects)
    }

    fn compile<C: Code>(
        self,
        subjects: usize,
        chosen: &[bool],
        r: usize,
        mode: &str,
    ) -> (Bits, Matrix, Forest) {
        // In first-use order, all atoms needed by a predicate prefix
        // fit into that prefix of logical rows. A reverse scan can grow
        // the atom tape into PS owners without a second allocation.
        let mut identifiers = vec![0u32; self.atoms.len()];
        let mut order = Vec::new();
        let mut base = 0usize;
        let programs = self
            .predicates
            .iter()
            .map(|c| {
                let (id, core) = if chosen[c.raw] && !matches!(mode, "strip" | "positive") {
                    (c.raw, Core::empty())
                } else {
                    (c.rest, c.core)
                };
                assert!(chosen[id]);
                if id != 0 && identifiers[id] == 0 {
                    order.push(id);
                    identifiers[id] = order.len() as u32;
                }
                let program = Program::new(base as u32, core, identifiers[id]);
                base += self.atoms[c.raw].len();
                program
            })
            .collect();
        let mut offsets = Vec::with_capacity(order.len());
        let mut begin = 0u64;
        let mut cursors = vec![0usize; if r == 0 { 0 } else { subjects }];
        for &id in &order {
            let v = &self.atoms[id];
            offsets.push(begin);
            begin += v.len() as u64;
            for &s in v {
                cursors[s as usize] += 1;
            }
        }
        assert_eq!(begin, r as u64);
        let mut current = 0;
        let cuts = Bits::starts(
            cursors.len() + r,
            cursors.iter_mut().enumerate().map(|(s, c)| {
                let first = current;
                current += *c;
                *c = first;
                first + s
            }),
        );
        let mut symbols = vec![C::default(); r];
        for id in order {
            for &s in &self.atoms[id] {
                let position = &mut cursors[s as usize];
                symbols[*position] = C::ordinal(identifiers[id] as usize - 1);
                *position += 1;
            }
        }
        let matrix = C::finish(symbols, offsets.len(), true);
        (
            cuts,
            matrix,
            Forest {
                offsets,
                programs,
                incidences: r,
            },
        )
    }
}

impl Forest {
    pub(in super::super) fn build<C: Code>(
        starts: &[usize],
        labels: &[C],
        sigma: usize,
        mode: &str,
    ) -> Option<(Bits, Matrix, Self)> {
        if !matches!(mode, "direct" | "positive" | "strip" | "cover" | "auto")
            || !(1..=LIMIT).contains(&sigma)
            || u32::try_from(labels.len()).is_err()
        {
            return None;
        }
        let classes = Classes::new(starts, labels, sigma, mode);
        let chosen = classes.choose(starts.len(), mode);
        let k = chosen.iter().filter(|&&c| c).count() - 1;
        let r = classes
            .atoms
            .iter()
            .zip(&chosen)
            .filter(|&(_, &c)| c)
            .map(|(a, _)| a.len())
            .sum();
        assert!(r <= labels.len() && k <= sigma);
        let actual = 16 + 24 * sigma as u128 + cost(starts.len(), k, r);
        let ordinary = (1 + width(sigma)) as u128 * Bits::stream_bytes(labels.len());
        if mode == "auto" && actual >= ordinary {
            return None;
        }
        Some(classes.compile::<C>(starts.len(), &chosen, r, mode))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_small_subsets_have_exact_signed_rank() {
        for mask in 1..1u32 << 13 {
            let support: Vec<_> = (0u32..13).filter(|v| mask >> v & 1 != 0).collect();
            for signed in [false, true] {
                let (core, rest) = contract(&support, signed);
                assert!(rest.len() < support.len());
                for t in 0..=13 {
                    let residual = rest.partition_point(|&v| v < t);
                    let expected = support.partition_point(|&v| v < t);
                    assert_eq!(
                        core.rank(t as usize, residual),
                        expected,
                        "{support:?}, {t}"
                    );
                }
            }
        }
    }
}
