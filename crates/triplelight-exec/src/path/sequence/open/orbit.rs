//! Count an entire weighted cohort from one certified predecessor orbit.
//! On failure, admit individual functional paths and adjacent reciprocal
//! keys. General roots still go through the existing compact posting union.
use super::pivot::{Lazy, Volume};
use super::{Diagnostics, Perm, Probe, Scope, Snapshot, Suffix, TermId, UNBOUND, count, seek};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Method {
    Chain,
    Cover,
    Reciprocal,
    Orbit,
}

impl Method {
    pub(super) fn named(value: &str) -> Option<Self> {
        match value {
            "chain" => Some(Self::Chain),
            "cover" => Some(Self::Cover),
            "reciprocal" => Some(Self::Reciprocal),
            "orbit" => Some(Self::Orbit),
            _ => None,
        }
    }

    pub(super) fn label(self) -> &'static str {
        match self {
            Self::Chain => "open-chain",
            Self::Cover => "open-cover",
            Self::Reciprocal => "open-reciprocal",
            Self::Orbit => "open-orbit",
        }
    }
}

#[derive(Clone, Copy)]
struct Orbit {
    // A terminal has no incoming posting. A cycle has a positive period.
    tail: u64,
    period: u64,
}

impl Orbit {
    fn root(self) -> Option<Answer> {
        Some(Answer {
            extra: self.tail.checked_add(self.period.saturating_sub(1))?,
            volume: Volume::functional(self.tail.checked_add(self.period)?, 1)?,
        })
    }
}

#[derive(Clone, Copy, Default)]
struct Answer {
    extra: u64,
    volume: Volume,
}

#[derive(Default)]
struct Total {
    roots: usize,
    sum: Answer,
}

impl Total {
    fn contribute(&mut self, answer: Answer, degree: u64) -> Option<()> {
        if degree != 0 {
            self.sum.extra = self
                .sum
                .extra
                .checked_add(degree.checked_mul(answer.extra)?)?;
            self.sum.volume.add(answer.volume)?;
            self.roots = self.roots.checked_add(1)?;
        }
        Some(())
    }
}

struct Search<'a> {
    incoming: Box<dyn Probe + 'a>,
    outgoing: Box<dyn Probe + 'a>,
    predicate: TermId,
    edges: u64,
    allowance: u64,
    attempts: u64,
    advanced: u64,
    partial: usize,
    shared: usize,
    compact: usize,
    exact: usize,
    covered: usize,
}

impl Search<'_> {
    const BYTES: u64 = (size_of::<Self>()
        + 2 * size_of::<Total>()
        + size_of::<Option<(TermId, Answer)>>()
        + size_of::<Option<(TermId, Orbit)>>()) as u64;

    fn charge(&mut self) -> Option<()> {
        self.allowance = self.allowance.checked_sub(1)?;
        Some(())
    }

    fn degree(&mut self, id: TermId) -> Option<u64> {
        self.charge()?;
        Some(count(&mut *self.incoming, &[self.predicate, id]))
    }

    /// Call only after certifying the key has exactly one predecessor.
    fn step(&mut self, id: TermId) -> Option<TermId> {
        self.charge()?;
        seek(&mut *self.incoming, &[self.predicate, id], UNBOUND)
    }

    /// Brent's checkpoints use constant state. A repeated checkpoint
    /// identifies the period. Offset a second walker by that period to
    /// recover the prefix length without a visited set.
    fn discover(&mut self, root: TermId, check: &impl Fn()) -> Option<Orbit> {
        self.attempts += 1;
        let mut at = root;
        let mut anchor = root;
        let mut span = 1u64;
        let mut period = 0;
        let mut length = 0;
        loop {
            check();
            match self.degree(at)? {
                0 => {
                    return Some(Orbit {
                        tail: length,
                        period: 0,
                    });
                }
                1 => at = self.step(at)?,
                _ => return None,
            }
            length += 1;
            period += 1;
            if at == root {
                return Some(Orbit {
                    tail: 0,
                    period: length,
                });
            }
            if at == anchor {
                break;
            }
            if period == span {
                anchor = at;
                span = span.checked_mul(2)?;
                period = 0;
            }
        }
        let mut lead = root;
        for _ in 0..period {
            check();
            lead = self.step(lead)?;
        }
        let mut lag = root;
        let mut tail = 0;
        while lag != lead {
            check();
            lead = self.step(lead)?;
            lag = self.step(lag)?;
            tail += 1;
        }
        Some(Orbit { tail, period })
    }

    /// Certify two directed links before reusing the previous cardinality.
    /// Mutual reachability implies the two predecessor sets are equal.
    fn reciprocal(&mut self, a: TermId, b: TermId) -> Option<bool> {
        self.charge()?;
        if seek(&mut *self.incoming, &[self.predicate, a], b) != Some(b) {
            return Some(false);
        }
        self.charge()?;
        Some(seek(&mut *self.incoming, &[self.predicate, b], a) == Some(a))
    }

    /// Extend the reverse path in the other direction, if possible.
    /// Each extension must be the sole incoming link of its destination.
    fn extend(&mut self, id: TermId) -> Option<TermId> {
        let row = [self.predicate, id];
        self.charge()?;
        if count(&mut *self.outgoing, &row) != 1 {
            return None;
        }
        self.charge()?;
        let next = seek(&mut *self.outgoing, &row, UNBOUND)?;
        if self.degree(next)? != 1 {
            return None;
        }
        self.advanced += 1;
        Some(next)
    }

    /// The overlap scan gives an exact count of required keys. On the
    /// certified simple part, each distinct active key with a nonempty
    /// suffix contributes once. Equality therefore certifies completeness,
    /// even with arbitrary other edges in the graph.
    fn cover<S: Snapshot + ?Sized>(
        &mut self,
        ctx: &Scope<'_, S>,
        start: (TermId, Orbit),
        edge: TermId,
        hits: usize,
        weight: u64,
    ) -> Option<Total> {
        let (root, path) = start;
        let check = || ctx.check();
        if hits == 1 || path.period == self.edges {
            // A period as large as the predicate consumes every edge.
            // In that case every overlap key is on this same cycle.
            let mut answer = path.root()?;
            answer.extra = answer.extra.checked_mul(weight)?;
            answer.volume = Volume::functional(path.tail.checked_add(path.period)?, hits as u64)?;
            return Some(Total {
                roots: hits,
                sum: answer,
            });
        }
        let mut suffix = ctx.graph.probe(Perm::Pso);
        let mut total = Total::default();
        let mut at = root;
        for i in 0..path.tail.checked_add(path.period)? {
            check();
            if i != 0 {
                at = self.step(at)?;
            }
            self.charge()?;
            let links = count(&mut *suffix, &[edge, at]);
            let rest = Orbit {
                tail: path.tail.saturating_sub(i),
                period: path.period,
            };
            total.contribute(rest.root()?, links)?;
            if total.roots == hits {
                return Some(total);
            }
        }
        if path.period != 0 {
            self.partial = total.roots;
            return None;
        }
        // The terminal source has indegree zero. Returning to the
        // current simple path would require a second incoming edge.
        let mut path = path;
        at = root;
        while total.roots < hits {
            check();
            self.partial = total.roots;
            at = self.extend(at)?;
            path.tail = path.tail.checked_add(1)?;
            self.charge()?;
            let links = count(&mut *suffix, &[edge, at]);
            total.contribute(path.root()?, links)?;
        }
        self.partial = 0;
        Some(total)
    }

    fn report(&self, t: &mut Diagnostics) {
        t.note("orbit_bytes", Self::BYTES);
        t.note("orbit_attempts", self.attempts);
        t.note(
            "orbit_probes",
            self.edges.saturating_mul(16) - self.allowance,
        );
        t.note("orbit_extensions", self.advanced);
        t.note("partial_roots", self.partial);
        t.note("cover_roots", self.covered);
        t.note("chain_roots", self.exact);
        t.note("reciprocal_roots", self.shared);
        t.note("compact_roots", self.compact);
    }
}

impl Suffix {
    /// Charge the first orbit and count the complete set of requested keys.
    /// A failed discovery can end the scan before the first key is emitted.
    fn cohort<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        trial: &mut Search<'_>,
    ) -> Option<Total> {
        let mut start = None;
        let mut weight = 0u64;
        let check = || ctx.check();
        let hits = self.overlap(ctx.graph, check, |id, suffix| {
            if start.is_none() {
                start = Some((id, trial.discover(id, &check)?));
            }
            trial.charge()?;
            weight = weight.checked_add(count(suffix, &[self.edge, id]))?;
            Some(true)
        })?;
        if hits == 0 {
            return Some(Total::default());
        }
        trial.cover(ctx, start?, self.edge, hits, weight)
    }

    pub(super) fn orbit<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        base: u64,
        method: Method,
        trace: Option<&mut Diagnostics>,
    ) -> Option<u64> {
        let p = self.walk.predicate?;
        let _control = ctx
            .budget
            .map(|b| b.try_charge(Search::BYTES))
            .transpose()
            .ok()?;
        let incoming = self.incoming();
        let outgoing = if incoming == Perm::Pos {
            Perm::Pso
        } else {
            Perm::Pos
        };
        let mut index = ctx.graph.probe(incoming);
        let edges = count(&mut *index, &[p]);
        let mut trial = Search {
            incoming: index,
            outgoing: ctx.graph.probe(outgoing),
            predicate: p,
            edges,
            allowance: edges.saturating_mul(16),
            attempts: 0,
            advanced: 0,
            partial: 0,
            shared: 0,
            compact: 0,
            exact: 0,
            covered: 0,
        };
        let mut compact = None;
        let result = if matches!(method, Method::Cover | Method::Orbit)
            && let Some(total) = self.cohort(ctx, &mut trial)
        {
            trial.covered = total.roots;
            Some(total)
        } else {
            let mut last = None;
            let mut total = Total::default();
            let check = || ctx.check();
            self.overlap(ctx.graph, check, |root, suffix| {
                let answer = if matches!(method, Method::Reciprocal | Method::Orbit)
                    && let Some((prev, answer)) = last
                    && trial.reciprocal(prev, root) == Some(true)
                {
                    trial.shared += 1;
                    answer
                } else if method != Method::Reciprocal
                    && let Some(orbit) = trial.discover(root, &check)
                {
                    trial.exact += 1;
                    orbit.root()?
                } else {
                    if compact.is_none() {
                        compact = Some(Lazy::new(ctx, incoming, p, true)?);
                    }
                    let (extra, volume) = compact.as_mut()?.measured(root, check)?;
                    trial.compact += 1;
                    Answer { extra, volume }
                };
                last = Some((root, answer));
                total.contribute(answer, count(suffix, &[self.edge, root]))?;
                Some(true)
            })
            .map(|_| total)
        };
        if let Some(t) = trace {
            trial.report(t);
            if let Some(c) = compact {
                c.report(t);
            }
            if let Some(total) = &result {
                t.note("overlap_keys", total.roots);
                total.sum.volume.report(t);
            }
        }
        base.checked_add(result?.sum.extra)
    }
}
