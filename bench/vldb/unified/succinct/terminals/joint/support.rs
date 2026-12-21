//! Disjoint supports have a mergeable cardinality, extent and difference
//! gcd. These suffice to price every ordered role map exactly.
use super::super::super::Alphabet;

#[derive(Clone, Copy, Default)]
pub(super) struct Set {
    pub(super) n: usize,
    min: u64,
    max: u64,
    step: u64,
}

fn gcd(mut a: u64, mut b: u64) -> u64 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

impl Set {
    pub(super) fn add(&mut self, id: u64) {
        self.merge(Self {
            n: 1,
            min: id,
            max: id,
            step: 0,
        });
    }

    pub(super) fn merge(&mut self, rest: Self) {
        if rest.n == 0 {
            return;
        }
        if self.n == 0 {
            *self = rest;
            return;
        }
        self.n += rest.n;
        if self.step != 1 {
            self.step = gcd(gcd(self.step, rest.step), self.min.abs_diff(rest.min));
        }
        self.min = self.min.min(rest.min);
        self.max = self.max.max(rest.max);
    }

    pub(super) fn bytes(self) -> u128 {
        let span = self.max - self.min;
        let progression = match self.n {
            0 => None,
            1 => Some(1),
            _ if (self.n as u64 - 1).checked_mul(self.step) == Some(span) => Some(self.step),
            _ => None,
        };
        Alphabet::modeled_bytes(self.n, span, progression)
    }

    pub(super) fn residual(mut groups: Vec<Self>) -> Vec<Self> {
        let mut total = Self::default();
        for current in groups.iter_mut().rev() {
            total.merge(*current);
            *current = total;
        }
        groups
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::super::Relation;
    use super::*;
    use crate::contract::{Index, ORDERS};

    #[test]
    fn set_union_predicts_arithmetic_and_irregular_alphabets() {
        for limit in [1, 7, 16, 64, 177, 512] {
            for step in [1u64, 3, 128, 1 << 29] {
                for gap in [0, 1, 3, 29] {
                    let mut rows = Vec::new();
                    let mut parts = vec![Set::default(); 3];
                    for i in 0..limit {
                        let id = (i as u64 + if i < limit / 2 { 0 } else { gap }) * step;
                        parts[i % 3].add(id);
                        rows.push([id, 0, id]);
                    }
                    let unique = Set::residual(parts)[0];
                    let relation = Relation::residual::<u32>(
                        &rows,
                        None,
                        vec![],
                        None,
                        "off",
                        None,
                        None.into(),
                    );
                    let mut image = Vec::new();
                    relation.write(&mut image).unwrap();
                    assert_eq!(
                        relation.count(ORDERS[0], &[], &mut Default::default()),
                        limit as u64
                    );
                    let other = 32
                        + 24
                        + super::super::super::super::Bits::stream_bytes(limit)
                            * (2 + super::super::super::super::bits::width(limit) as u128);
                    assert_eq!(
                        image.len() as u128 + relation.span_savings(),
                        other + 2 * unique.bytes()
                    );
                }
            }
        }
        let mut extremes = Set::default();
        extremes.add(0);
        extremes.add(u64::MAX);
        assert_eq!(extremes.bytes(), 32);
    }
}
