//! An opt-in anchored chain over a whole SELECT. Each cut carries
//! exact prefix multiplicities. Only the terminal atom emits bindings.
//! No candidate rows escape on a resource refusal.
mod contacts;
mod plan;
#[cfg(test)]
mod tests;
mod wave;

use super::super::{Ctx, GraphPattern, PathBuffer, Perm, Snapshot, TermId, TermPattern, UNBOUND};
use super::Scope;
use crate::limits::chain::{Attempt, Charge};
use crate::storage::{Probe, StorageError};
use crate::{ChainMode, ChainOutcome, IdSolutions, Options, storage_failure};
use contacts::Contacts;
use plan::{Columns, Link, Plan, Step};
use triplelight_rdf::Term;
use wave::Wave;

type Trial<T> = Result<T, ChainOutcome>;

#[derive(Clone, Copy)]
struct Seed(TermId, u64);

struct Output<'a> {
    ids: PathBuffer<'a, TermId>,
    columns: Columns,
}

impl Output<'_> {
    fn emit(
        &mut self,
        Seed(parent, copies): Seed,
        target: TermId,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        for _ in 0..copies {
            meter.charge(Charge::Row)?;
            let row = match self.columns {
                Columns::Last => &[target][..],
                Columns::Both => &[parent, target][..],
                Columns::Swapped => &[target, parent][..],
            };
            let needed = self
                .ids
                .len()
                .checked_add(row.len())
                .ok_or(ChainOutcome::Overflow)?;
            if needed > self.ids.values.capacity() {
                let next = self
                    .ids
                    .len()
                    .checked_mul(2)
                    .ok_or(ChainOutcome::Overflow)?
                    .max(4);
                self.ids
                    .stage_capacity(next)
                    .ok_or(ChainOutcome::Workspace)?;
            }
            self.ids.values.extend_from_slice(row);
        }
        Ok(())
    }
}

/// One seek is a lower-bound request, including a terminal miss.
/// Prefix scan buffers stay on the storage side of this interface.
fn neighbors(
    index: &mut dyn Probe,
    prefix: [TermId; 2],
    meter: &mut Attempt<'_>,
    mut visit: impl FnMut(TermId, &mut Attempt<'_>) -> Trial<()>,
) -> Trial<()> {
    let mut next = UNBOUND;
    loop {
        meter.charge(Charge::Seek)?;
        let Some(id) = index
            .seek(&prefix, next)
            .unwrap_or_else(|e| storage_failure(e))
        else {
            break;
        };
        if id < next || id == UNBOUND {
            storage_failure(StorageError::other("unordered chain posting"))
        }
        visit(id, meter)?;
        let Some(value) = id.0.checked_add(1) else {
            break;
        };
        next = TermId(value);
    }
    Ok(())
}

struct Stage<'a, 'o> {
    wave: Wave<'a>,
    output: Option<&'o mut Output<'a>>,
}

impl Stage<'_, '_> {
    fn reduce(
        &mut self,
        seed: Seed,
        target: TermId,
        slot: Option<u32>,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        meter.charge(Charge::Reduce)?;
        match self.output.as_mut() {
            Some(out) => out.emit(seed, target, meter),
            None => self.wave.add(target, slot, seed.1, meter),
        }
    }

    fn reduce_bits(
        &mut self,
        seeds: &[Seed],
        target: TermId,
        slot: u32,
        mut bits: u32,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        while bits != 0 {
            self.reduce(
                seeds[bits.trailing_zeros() as usize],
                target,
                Some(slot),
                meter,
            )?;
            bits &= bits - 1;
        }
        Ok(())
    }

    fn seed_layer(
        &mut self,
        seeds: &[Seed],
        index: &mut dyn Probe,
        p: TermId,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        let mut contacts = Contacts::new(seeds.len());
        for (i, &Seed(id, _)) in seeds.iter().enumerate() {
            let (target, slot, bits) = self
                .wave
                .pop()
                .expect("one queued entry per distinct source");
            debug_assert_eq!((target, bits), (id, 1 << i));
            let bits = contacts.source(i, slot, meter)?;
            neighbors(index, [p, target], meter, |y, m| {
                self.wave.contact(&mut contacts, y, bits, m)
            })?;
        }
        self.wave.seal(&mut contacts, meter)?;
        for (&Seed(id, _), slot) in seeds.iter().zip(contacts.slots()) {
            let bits = self.wave.sent(slot);
            self.reduce_bits(seeds, id, slot, bits, meter)?;
        }
        Ok(())
    }

    fn propagate(
        &mut self,
        seeds: &[Seed],
        index: &mut dyn Probe,
        predicate: Option<TermId>,
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        self.wave.restart(meter.mode())?;
        for (i, seed) in seeds.iter().enumerate() {
            meter.charge(Charge::Seed)?;
            self.wave.arrive(seed.0, 1 << i, meter)?;
        }
        if seeds.len() > 1
            && meter.mode().contacts()
            && let Some(p) = predicate
        {
            self.seed_layer(seeds, index, p, meter)?;
        }
        while let Some((target, slot, delta)) = self.wave.pop() {
            self.reduce_bits(seeds, target, slot, delta, meter)?;
            if let Some(p) = predicate {
                neighbors(index, [p, target], meter, |y, m| {
                    self.wave.arrive(y, delta, m)
                })?;
            }
        }
        Ok(())
    }

    fn branch<S: Snapshot + ?Sized>(
        &mut self,
        graph: &S,
        link: Link<'_>,
        star: bool,
        input: &[Seed],
        meter: &mut Attempt<'_>,
    ) -> Trial<()> {
        meter.charge(Charge::Lookup)?;
        let predicate = graph
            .lookup(&link.predicate.clone().into())
            .unwrap_or_else(|e| storage_failure(e));
        let order = if link.inverse { Perm::Pos } else { Perm::Pso };
        let mut index = graph.probe(order);
        let policy = meter.mode();
        let mut group = |seeds: &[Seed]| {
            if star {
                // Absent predicates still contribute the identity.
                self.propagate(seeds, &mut *index, predicate, meter)
            } else {
                for &seed in seeds {
                    meter.charge(Charge::Seed)?;
                    if let Some(p) = predicate {
                        neighbors(&mut *index, [p, seed.0], meter, |y, m| {
                            self.reduce(seed, y, None, m)
                        })?;
                    }
                }
                Ok(())
            }
        };
        match policy {
            ChainMode::Replay => {
                for &Seed(id, copies) in input {
                    for _ in 0..copies {
                        group(&[Seed(id, 1)])?
                    }
                }
            }
            mode => {
                let width = if mode == ChainMode::Weighted { 1 } else { 32 };
                for seeds in input.chunks(width) {
                    group(seeds)?
                }
            }
        }
        Ok(())
    }
}

fn anchor<S: Snapshot + ?Sized>(
    graph: &S,
    term: &TermPattern,
    meter: &mut Attempt<'_>,
) -> Trial<Option<TermId>> {
    let term = match term {
        TermPattern::NamedNode(n) => Term::NamedNode(n.clone()),
        TermPattern::Literal(l) => Term::Literal(l.clone()),
        _ => unreachable!("validated anchor"),
    };
    meter.charge(Charge::Lookup)?;
    if let Some(id) = graph.lookup(&term).unwrap_or_else(|e| storage_failure(e)) {
        // The adjacent atom has variable endpoints. It cannot accept a
        // zero-length identity outside the active node domain.
        for order in [Perm::Spo, Perm::Osp] {
            meter.charge(Charge::Lookup)?;
            if graph
                .count(order, &[id])
                .unwrap_or_else(|e| storage_failure(e))
                > 0
            {
                return Ok(Some(id));
            }
        }
    }
    Ok(None)
}

fn evaluate<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    plan: Plan<'_>,
    meter: &mut Attempt<'_>,
) -> Trial<IdSolutions> {
    let (columns, vars) = plan.result();
    let mut output = Output {
        ids: scope.list(size_of::<TermId>() as u64),
        columns,
    };
    let mut input = scope.list(size_of::<Seed>() as u64);
    if let Some(id) = anchor(scope.graph, plan.anchor(), meter)? {
        input.stage(|| Seed(id, 1)).ok_or(ChainOutcome::Workspace)?;
    }
    let mut steps = plan.steps().peekable();
    while let Some(step) = steps.next() {
        if input.is_empty() {
            break;
        }
        let last = steps.peek().is_none();
        let mut stage = Stage {
            wave: Wave::new(scope),
            output: last.then_some(&mut output),
        };
        match step {
            Step::Edge(link) => stage.branch(scope.graph, link, false, &input, meter)?,
            Step::Star(link, alternative) => {
                stage.branch(scope.graph, link, true, &input, meter)?;
                // Distinct alternative arms count independently, even
                // if they share both their label and their endpoint.
                if let Some(other) = alternative {
                    stage.branch(scope.graph, other, true, &input, meter)?
                }
            }
        }
        if !last {
            stage.wave.transfer(scope, &mut input, meter)?
        }
    }
    scope.check();
    Ok(IdSolutions {
        vars: vars.to_vec(),
        rows: output.ids.len() / vars.len(),
        ids: output.ids.values,
        scratch: Default::default(),
    })
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn try_chain_ids(
        &self,
        pattern: &GraphPattern,
        opts: &Options<'_>,
    ) -> Option<IdSolutions> {
        let budget = self.budget?;
        if !budget.chain_enabled() || !self.simple_select(opts) {
            return None;
        }
        let plan = Plan::compile(pattern)?;
        let mut meter = budget.begin_chain(self.interrupt)?;
        let scope = Scope {
            graph: self.snap,
            budget: Some(budget),
            interrupt: self.interrupt,
        };
        let trace = (meter.mode() == ChainMode::PaidPivots && crate::plan_trace::enabled())
            .then(|| crate::plan_trace::Trace::new(&[], 1));
        let result = evaluate(&scope, plan, &mut meter);
        let answer = meter.finish(result);
        if let Some(mut trace) = trace {
            meter.paid_pivot_notes(|key, value| trace.note(key, value));
            trace.finish("anchored-chain", answer.as_ref().map_or(0, |ids| ids.rows));
        }
        answer
    }
}
