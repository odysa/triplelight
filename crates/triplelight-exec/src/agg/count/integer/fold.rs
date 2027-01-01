//! Order-independent folds. Decline before emitting if a different
//! traversal order could change an intermediate error or a lexical tie.
use crate::{
    expr::Num,
    model::{TermId, id_tag},
    sparql::{AggregateExpression as Agg, AggregateFunction as Func, Expression},
};
use rust_decimal::Decimal;
use triplelight_core::value_id::signed;
use triplelight_rdf::Variable;

pub(super) enum Fold {
    Count,
    Sum {
        average: bool,
        acc: Accumulator,
    },
    Extreme {
        maximum: bool,
        best: Option<(TermId, Decimal)>,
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
        let (m, s) = match number {
            Num::Int(v) => {
                self.integer_mass = self
                    .integer_mass
                    .checked_add(i128::from(v).abs().checked_mul(n as i128)?)?;
                if self.integer_mass > i128::from(i64::MAX) {
                    return None;
                }
                (i128::from(v), 0)
            }
            Num::Dec(v) => {
                self.decimal = true;
                (v.mantissa(), v.scale())
            }
            _ => return None,
        };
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
        if self.mass >= 1i128 << 96 {
            return None;
        }
        self.total += x;
        Some(())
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

fn number(id: TermId) -> Option<Num> {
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

    pub(super) fn observe(&mut self, id: TermId, value: Num, n: usize) -> Option<()> {
        match self {
            Self::Count => {}
            Self::Sum { acc, .. } => acc.add(value, n)?,
            Self::Extreme { maximum, best, tie } => {
                let v = match value {
                    Num::Int(x) => Decimal::from(x),
                    Num::Dec(x) => x,
                    _ => return None,
                };
                if let Some((prev, x)) = best {
                    if *x == v {
                        *tie |= *prev != id;
                        return Some(());
                    }
                    if (v > *x) != *maximum {
                        return Some(());
                    }
                }
                *best = Some((id, v));
                *tie = false;
            }
        }
        Some(())
    }

    pub(super) fn interval(&mut self, mut rows: &[[TermId; 2]], check: impl Fn()) -> Option<()> {
        match self {
            Self::Count => return Some(()),
            Self::Extreme { maximum, .. } => {
                // Only the edge and its next distinct ID can determine
                // whether the extremal value has a second spelling.
                let edge = if *maximum { rows.last() } else { rows.first() };
                let Some(&[id, _]) = edge else {
                    return Some(());
                };
                let other = if *maximum {
                    rows[..rows.partition_point(|r| r[0] < id)].last()
                } else {
                    rows.get(rows.partition_point(|r| r[0] == id))
                };
                self.observe(id, number(id)?, 1)?;
                if let Some(&[next, _]) = other {
                    self.observe(next, number(next)?, 1)?
                }
                return Some(());
            }
            Self::Sum { .. } => {}
        }
        while let Some(&[id, _]) = rows.first() {
            check();
            let n = super::run_len(rows, id);
            self.observe(id, number(id)?, n)?;
            rows = &rows[n..];
        }
        Some(())
    }

    pub(super) fn finish<S: crate::storage::Snapshot + ?Sized>(
        &self,
        ctx: &crate::Ctx<'_, S>,
        n: usize,
    ) -> Option<TermId> {
        Some(match self {
            Self::Count => ctx.count_literal(n),
            Self::Extreme { tie: true, .. } => return None,
            Self::Extreme { best, .. } => best.map_or(crate::UNBOUND, |(id, _)| id),
            Self::Sum { average, acc } => {
                let sum = acc.value()?;
                let value = if *average && n != 0 {
                    crate::expr::num_div_count(sum, n.try_into().ok()?)?
                } else {
                    sum
                };
                ctx.intern(&value.term())
            }
        })
    }
}
