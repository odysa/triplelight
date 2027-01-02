//! Order-independent sums and extrema with a PSO tie witness.
//! Produce a scalar without accessing the query dictionary or buffers.
use crate::{
    expr::Num,
    model::{TermId, id_tag},
    sparql::{AggregateExpression as Agg, AggregateFunction as Func, Expression},
};
use rust_decimal::Decimal;
use triplelight_core::value_id::signed;
use triplelight_rdf::Variable;

pub(super) enum Scalar {
    Count(usize),
    Existing(TermId),
    Computed(Num),
}

pub(super) enum Fold {
    Count,
    Sum {
        average: bool,
        acc: Accumulator,
    },
    Extreme {
        maximum: bool,
        best: Option<([TermId; 2], Decimal)>,
        tie: bool,
    },
}

#[derive(Default)]
pub(super) struct Accumulator {
    integer_mass: i128,
    decimal: bool,
    scale: u32,
    total: i128,
    mass: i128,
}

impl Accumulator {
    // At the largest observed scale, the absolute mass bounds every
    // possible prefix. Integer-only prefixes have a separate i64 bound.
    fn add(&mut self, number: Num, n: usize) -> Option<()> {
        match number {
            Num::Int(v) => {
                self.integer_mass = self
                    .integer_mass
                    .checked_add(i128::from(v).abs().checked_mul(n as i128)?)?;
                if self.integer_mass > i128::from(i64::MAX) {
                    return None;
                }
                self.add_scaled(i128::from(v), 0, n)?;
            }
            Num::Dec(v) => {
                self.add_decimal(v.mantissa(), v.scale(), n)?;
            }
            _ => return None,
        };

        (self.mass < 1i128 << 96).then_some(())
    }
    fn add_scaled(&mut self, m: i128, s: u32, n: usize) -> Option<()> {
        if s > 28 {
            return None;
        }
        if s > self.scale {
            let factor = 10_i128.pow(s - self.scale);
            self.mass = self.mass.checked_mul(factor)?;
            self.total = self.total.checked_mul(factor)?;
            self.scale = s;
        }
        let x = m
            .checked_mul(10_i128.pow(self.scale - s))?
            .checked_mul(n as i128)?;
        self.mass = self.mass.checked_add(x.checked_abs()?)?;
        // The checked unsigned magnitude bound also bounds the signed sum.
        self.total += x;
        Some(())
    }
    fn add_decimal(&mut self, m: i128, s: u32, n: usize) -> Option<()> {
        self.decimal = true;
        self.add_scaled(m, s, n)
    }

    fn finish(&self, average: bool, n: usize) -> Option<Scalar> {
        if self.mass >= 1i128 << 96 {
            // A representable total with excessive prefix mass is ambiguous:
            // cancellation or removable zeros might save some addition orders.
            // Only an unrepresentable normalized total proves every order
            // fails, including AVG's required sum before division.
            let mut coefficient = self.total;
            let mut scale = self.scale;
            while scale > 0 && coefficient % 10 == 0 {
                coefficient /= 10;
                scale -= 1;
            }
            return (coefficient.unsigned_abs() >= 1u128 << 96)
                .then_some(Scalar::Existing(crate::UNBOUND));
        }

        let sum = self.value()?;
        let value = if average && n != 0 {
            crate::expr::num_div_count(sum, n.try_into().ok()?)?
        } else {
            sum
        };
        Some(Scalar::Computed(value))
    }

    fn value(&self) -> Option<Num> {
        if self.decimal {
            Some(Num::Dec(
                Decimal::try_from_i128_with_scale(self.total, self.scale)
                    .ok()?
                    .normalize(),
            ))
        } else {
            Some(Num::Int(self.total.try_into().ok()?))
        }
    }
}

pub(super) fn number(id: TermId) -> Option<Num> {
    match id_tag::of(id) {
        id_tag::INLINE_INT => Some(Num::Int(super::integer(id))),
        id_tag::SIGNED_DECIMAL => {
            let (m, s) = signed::parts(id)?;
            Some(Num::Dec(
                Decimal::try_from_i128_with_scale(m.into(), s).ok()?,
            ))
        }
        _ => None,
    }
}

impl Fold {
    pub(super) fn new(agg: &Agg, object: &Variable) -> Option<Self> {
        let name = match agg {
            Agg::CountSolutions { distinct: false } => return Some(Self::Count),
            Agg::FunctionCall {
                name,
                expr: Expression::Variable(v),
                distinct: false,
            } if v == object => name,
            _ => return None,
        };
        match name {
            Func::Sum | Func::Avg => Some(Self::Sum {
                average: matches!(name, Func::Avg),
                acc: Accumulator::default(),
            }),
            Func::Min | Func::Max => Some(Self::Extreme {
                maximum: matches!(name, Func::Max),
                best: None,
                tie: false,
            }),
            _ => None,
        }
    }

    /// One leaf value represents the product of the other branches'
    /// matching degrees. An independent star has no PSO tie guarantee.
    pub(super) fn weighted(
        &mut self,
        id: TermId,
        subject: TermId,
        value: Num,
        multiplicity: usize,
    ) -> Option<()> {
        match self {
            Self::Sum { acc, .. } => acc.add(value, multiplicity),
            _ => self.observe(&[[id, subject]], value),
        }
    }

    pub(super) fn observe(&mut self, run: &[[TermId; 2]], value: Num) -> Option<()> {
        match self {
            Self::Count => {}
            Self::Sum { acc, .. } => acc.add(value, run.len())?,
            Self::Extreme { maximum, best, tie } => {
                let v = match value {
                    Num::Int(x) => Decimal::from(x),
                    Num::Dec(x) => x,
                    _ => return None,
                };
                // Within POS, each object's subjects are ordered. The ordinary
                // single-predicate PSO producer visits the smallest (s,o)
                // first and the largest last, including same-subject peers.
                let &[id, subject] = if *maximum { run.last()? } else { run.first()? };
                let key = [subject, id];
                if let Some((prev, x)) = best {
                    if *x == v {
                        *tie |= prev[1] != id;
                        if (key > *prev) == *maximum {
                            *prev = key
                        }
                        return Some(());
                    }
                    if (v > *x) != *maximum {
                        return Some(());
                    }
                }
                *best = Some((key, v));
                *tie = false;
            }
        }
        Some(())
    }

    // Build a separate accumulator so a late refusal cannot pollute
    // the ordinary interval fold. The sum already includes multiplicity.
    pub(super) fn subtotals(
        &self,
        snap: &(impl crate::storage::Snapshot + ?Sized),
        predicate: TermId,
        cuts: std::ops::Range<(i64, bool)>,
    ) -> Option<(Scalar, usize)> {
        let Self::Sum { average, .. } = self else {
            return None;
        };
        let mut acc = Accumulator::default();
        let mut rows = Some(0usize);
        let complete = snap.decimal_subtotals(predicate, cuts, &mut |m, s, n| {
            rows = rows.and_then(|count| {
                if n == 0 {
                    return None;
                }
                acc.add_decimal(m, s, 1)?;
                count.checked_add(n)
            });
        });
        if !complete {
            return None;
        }
        let n = rows?;
        let value = acc.finish(*average, n)?;
        Some((value, n))
    }

    pub(super) fn interval(&mut self, mut rows: &[[TermId; 2]], check: impl Fn()) -> Option<()> {
        match self {
            Self::Count => return Some(()),
            Self::Extreme { maximum, .. } => {
                // All spellings tied at an edge form one contiguous band.
                // Seek from run to run, without visiting interior subjects.
                let reverse = *maximum;
                let mut edge = None;
                while !rows.is_empty() {
                    check();
                    let id = if reverse { rows.last()?[0] } else { rows[0][0] };
                    let value = number(id)?;
                    let numeric = match value {
                        Num::Int(x) => Decimal::from(x),
                        Num::Dec(x) => x,
                        _ => return None,
                    };
                    if *edge.get_or_insert(numeric) != numeric {
                        break;
                    }
                    let (run, rest) = if reverse {
                        let (prefix, run) = rows.split_at(rows.partition_point(|r| r[0] < id));
                        (run, prefix)
                    } else {
                        rows.split_at(super::run_len(rows, id))
                    };
                    self.observe(run, value)?;
                    rows = rest;
                }
                return Some(());
            }
            Self::Sum { .. } => {}
        }
        while let Some(&[id, _]) = rows.first() {
            check();
            let n = super::run_len(rows, id);
            self.observe(&rows[..n], number(id)?)?;
            rows = &rows[n..];
        }
        Some(())
    }

    pub(super) fn finish(&self, n: usize, pso_order: bool) -> Option<Scalar> {
        Some(match self {
            Self::Count => Scalar::Count(n),
            Self::Extreme { tie: true, .. } if !pso_order => return None,
            Self::Extreme { best, .. } => {
                Scalar::Existing(best.map_or(crate::UNBOUND, |([_, id], _)| id))
            }
            Self::Sum { average, acc } => acc.finish(*average, n)?,
        })
    }
}
