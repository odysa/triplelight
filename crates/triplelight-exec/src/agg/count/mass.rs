//! A weighted count over independent mandatory stars with private
//! optional arms. A root occurrence always contributes at least one row
//! per OPTIONAL. Correct that baseline only at non-unit degrees.
mod shape;
mod stream;
#[cfg(test)]
mod tests;
mod value;

use crate::model::TermId;
use crate::pattern::Slot;
use crate::sparql::{GraphPattern, TriplePattern};
use crate::storage::Snapshot;
use crate::{Ctx, MemoryBudget, plan_trace};
use shape::Proof;
use stream::Spoke;
use value::Mass;

const MAX_ATOMS: usize = 16;
#[derive(Clone, Copy)]
enum Mode {
    Direct,
    Exceptions,
    Auto,
}
impl Mode {
    fn configured() -> Option<Self> {
        match std::env::var("TL_OPTIONAL_MASS").as_deref() {
            Ok("direct") => Some(Self::Direct),
            Ok("exceptions") => Some(Self::Exceptions),
            Ok("auto") => Some(Self::Auto),
            _ => None,
        }
    }
}

#[derive(Default)]
struct Work {
    seeks: u128,
    counts: u128,
    repeated: u128,
    corrections: u128,
    components: usize,
    exceptions: usize,
}

impl Work {
    fn record(&self, t: &mut plan_trace::Trace) {
        t.note("components", self.components);
        t.note("exceptions", self.exceptions);
        t.note("seeks", self.seeks);
        t.note("counts", self.counts);
        t.note("repeated", self.repeated);
        t.note("corrections", self.corrections);
    }
}

struct Star<'a, S: Snapshot + ?Sized> {
    graph: &'a S,
    mandatory: &'a [Spoke],
    optional: &'a [Spoke],
}

impl<S: Snapshot + ?Sized> Star<'_, S> {
    fn weight(&self, key: TermId, known: Option<(usize, u64)>, work: &mut Work) -> Mass {
        let mut weight = Mass::ONE;
        for (i, spoke) in self.mandatory.iter().enumerate() {
            let degree = match known {
                Some((j, n)) if i == j => n,
                _ => spoke.degree(self.graph, key, work),
            };
            if degree == 0 {
                return Mass::ZERO;
            }
            weight = weight.times(degree.into());
        }
        weight
    }

    /// The first repeated optional spoke owns the correction. Keep testing
    /// earlier degrees even after a zero in a conjunction. A failed arm
    /// may still contain the first repeated spoke of a different live arm.
    fn multiplier(&self, key: TermId, owner: Option<(usize, u64)>, work: &mut Work) -> Mass {
        let mut mass = Mass::ONE;
        let mut group = 0;
        let mut product = Mass::ONE;
        for (i, spoke) in self.optional.iter().enumerate() {
            if group != spoke.group {
                mass = mass.times(product.padded());
                product = Mass::ONE;
                group = spoke.group;
            }
            let degree = match owner {
                Some((j, n)) if i == j => n,
                _ => spoke.degree(self.graph, key, work),
            };
            if degree > 1 && owner.is_some_and(|(j, _)| i < j) {
                return Mass::ONE;
            }
            product = product.times(degree.into());
        }
        mass.times(product.padded())
    }

    fn mass(&self, mode: Mode, work: &mut Work, check: &dyn Fn()) -> Mass {
        work.components += 1;
        let (first, rows) = self
            .mandatory
            .iter()
            .enumerate()
            .map(|(i, s)| (i, s.total(self.graph, work)))
            .min_by_key(|(_, n)| *n)
            .expect("mandatory key");
        if rows == 0 {
            return Mass::ZERO;
        }
        let singleton = self.mandatory.len() == 1;
        let sparse = !self.optional.is_empty()
            && match mode {
                Mode::Direct => false,
                Mode::Exceptions => true,
                Mode::Auto => {
                    singleton
                        && self
                            .optional
                            .iter()
                            .filter(|s| s.can_repeat())
                            .map(|s| u128::from(s.total(self.graph, work)))
                            .sum::<u128>()
                            <= u128::from(rows)
                }
            };
        let mut total = Mass::ZERO;
        if singleton && (sparse || self.optional.is_empty()) {
            total = rows.into();
        } else {
            self.mandatory[first].roots(self.graph, work, check, |key, n, work| {
                let mut w = self.weight(key, Some((first, n)), work);
                if !sparse && w != Mass::ZERO {
                    w = w.times(self.multiplier(key, None, work));
                }
                total = total.plus(w);
            });
        }
        if !sparse || total == Mass::ZERO {
            return total;
        }
        work.exceptions += 1;
        for (i, source) in self
            .optional
            .iter()
            .enumerate()
            .filter(|(_, s)| s.can_repeat())
        {
            source.roots(self.graph, work, check, |key, n, work| {
                if n <= 1 {
                    return;
                }
                work.repeated += 1;
                let w = self.weight(key, None, work);
                if w == Mass::ZERO {
                    return;
                }
                let extra = self.multiplier(key, Some((i, n)), work).excess();
                if extra != Mass::ZERO {
                    work.corrections += 1;
                    total = total.plus(w.times(extra));
                }
            });
        }
        total
    }
}

fn execute<S: Snapshot + ?Sized>(
    proof: &Proof<'_>,
    mode: Mode,
    graph: &S,
    budget: Option<&MemoryBudget>,
    compile: impl Fn(&TriplePattern) -> [Slot; 3],
    check: &dyn Fn(),
    trace: &mut Option<plan_trace::Trace>,
) -> Option<u64> {
    let bytes = proof.width().checked_mul(size_of::<Spoke>())? as u64;
    if let Some(t) = trace {
        t.note("descriptor_bytes", bytes)
    }
    let _held = budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
    let mut buffer = Vec::with_capacity(proof.width());
    let mut work = Work::default();
    let mut count = Mass::ONE;
    proof.visit(|key, parts| {
        check();
        buffer.clear();
        buffer.extend(parts.map(|(p, group)| Spoke::new(compile(p), key, group)));
        let required = buffer.partition_point(|s| s.group == 0);
        let (mandatory, optional) = buffer.split_at(required);
        let star = Star {
            graph,
            mandatory,
            optional,
        };
        count = count.times(star.mass(mode, &mut work, check));
        count != Mass::ZERO
    });
    if let Some(t) = trace {
        work.record(t)
    }
    Some(count.exact())
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn try_star_product(&self, inner: &GraphPattern) -> Option<u64> {
        let mode = Mode::configured()?;
        let proof = Proof::recognize(inner, |v| self.var(v))?;
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let result = on_data!(self, |g| execute(
            &proof,
            mode,
            g,
            self.budget,
            |p| self.slots(p),
            &|| self.check(),
            &mut trace
        ));
        if let Some(mut t) = trace {
            t.note(
                "outcome",
                if result.is_some() {
                    "accepted"
                } else {
                    "budget"
                },
            );
            t.finish("optional-mass", usize::from(result.is_some()));
        }
        result
    }
}
