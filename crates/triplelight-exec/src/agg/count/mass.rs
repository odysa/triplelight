//! Weighted counts over mandatory stars with private or dependent
//! optional arms. A root occurrence always contributes at least one row
//! per OPTIONAL. Correct that baseline only at non-unit degrees.
mod guarded;
mod intersect;
mod live;
mod optional_chain;
mod route;
mod stream;
#[cfg(test)]
mod tests;
mod value;

use crate::model::TermId;
use crate::pattern::Slot;
use crate::pattern::star::{MAX_ATOMS, Proof};
use crate::sparql::{GraphPattern, TermPattern, TriplePattern};
use crate::storage::Snapshot;
use crate::{Ctx, MemoryBudget, plan_trace};
pub(super) use guarded::Guarded;
use stream::Spoke;
use value::Mass;

#[derive(Clone, Copy)]
enum Mode {
    Direct,
    DirectPacked,
    Exceptions,
    Auto,
    Race,
    Intersect,
    Union,
    Joined,
    Follow,
    JoinedPacked,
    FollowPacked,
    Defer,
    DeferPacked,
}
impl Mode {
    fn parse(setting: &str) -> Option<Self> {
        match setting {
            "direct" if Self::packed_requested() => Some(Self::DirectPacked),
            "direct" => Some(Self::Direct),
            "exceptions" => Some(Self::Exceptions),
            "auto" => Some(Self::Auto),
            "race" => Some(Self::Race),
            "intersect" => Some(Self::Intersect),
            "union" => Some(Self::Union),
            "joined" if Self::packed_requested() => Some(Self::JoinedPacked),
            "follow" if Self::packed_requested() => Some(Self::FollowPacked),
            "joined" => Some(Self::Joined),
            "follow" => Some(Self::Follow),
            "defer" if Self::packed_requested() => Some(Self::DeferPacked),
            "defer" => Some(Self::Defer),
            _ => None,
        }
    }

    fn packed_requested() -> bool {
        std::env::var("TL_OPTIONAL_ROOTS").as_deref() == Ok("packed")
    }

    fn packed(self) -> bool {
        matches!(
            self,
            Self::DirectPacked | Self::JoinedPacked | Self::FollowPacked | Self::DeferPacked
        )
    }

    fn defers(self) -> bool {
        matches!(self, Self::Defer | Self::DeferPacked)
    }

    fn follows(self) -> bool {
        matches!(self, Self::Follow | Self::FollowPacked) || self.defers()
    }

    fn joins(self) -> bool {
        matches!(self, Self::Joined | Self::JoinedPacked) || self.follows()
    }

    fn consumes_roots(self) -> bool {
        self.joins() || matches!(self, Self::DirectPacked)
    }

    fn merges(self) -> bool {
        matches!(self, Self::Union) || self.joins()
    }

    fn intersects(self) -> bool {
        matches!(self, Self::Intersect) || self.merges()
    }

    fn races(self) -> bool {
        matches!(self, Self::Race) || self.intersects()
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
    races: usize,
    abandoned: u128,
    intersections: usize,
    meetings: u128,
    last_candidates: usize,
    unions: usize,
    sources: usize,
    aliases: usize,
    joined: usize,
    live: u128,
    base_probes: u128,
    credits: u128,
    point_reads: u128,
    point_hits: u128,
    initial_reads: u128,
    deferred_misses: u128,
    root_requests: usize,
    root_lists: usize,
    root_declines: usize,
    root_keys: u128,
}

impl Work {
    fn probes(&self) -> u128 {
        self.seeks + self.counts
    }

    fn record(&self, t: &mut plan_trace::Trace, mode: Mode) {
        t.note("components", self.components);
        t.note("exceptions", self.exceptions);
        t.note("seeks", self.seeks);
        t.note("counts", self.counts);
        t.note("repeated", self.repeated);
        t.note("corrections", self.corrections);
        if mode.races() {
            t.note("races", self.races);
            t.note("abandoned", self.abandoned);
        }
        if mode.intersects() {
            t.note("intersections", self.intersections);
            t.note("meetings", self.meetings);
            t.note("last_candidates", self.last_candidates);
        }
        if mode.merges() {
            t.note("unions", self.unions);
            t.note("sources", self.sources);
            t.note("aliases", self.aliases);
        }
        if mode.consumes_roots() {
            t.note("joined", self.joined);
            t.note("live", self.live);
            t.note("base_probes", self.base_probes);
        }
        if mode.follows() {
            t.note("credits", self.credits);
            t.note("point_reads", self.point_reads);
            t.note("point_hits", self.point_hits);
        }
        if mode.defers() {
            t.note("initial_reads", self.initial_reads);
            t.note("deferred_misses", self.deferred_misses);
        }
        if mode.packed() {
            t.note("root_requests", self.root_requests);
            t.note("root_lists", self.root_lists);
            t.note("root_declines", self.root_declines);
            t.note("root_keys", self.root_keys);
        }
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
        self.groups(|i, spoke| {
            let degree = match owner {
                Some((j, n)) if i == j => n,
                _ => spoke.degree(self.graph, key, work),
            };
            (degree <= 1 || !owner.is_some_and(|(j, _)| i < j)).then_some(degree)
        })
    }

    /// Fold groups in syntax order. An absent value indicates that
    /// another occurrence already owns the complete key correction.
    fn groups(&self, mut lookup: impl FnMut(usize, &Spoke) -> Option<u64>) -> Mass {
        let mut mass = Mass::ONE;
        let mut group = 0;
        let mut product = Mass::ONE;
        for (i, spoke) in self.optional.iter().enumerate() {
            if group != spoke.group {
                mass = mass.times(product.padded());
                product = Mass::ONE;
                group = spoke.group;
            }
            let Some(degree) = lookup(i, spoke) else {
                return Mass::ONE;
            };
            product = product.times(degree.into());
        }
        mass.times(product.padded())
    }

    fn base(&self, key: TermId, first: usize, n: u64, correct: bool, work: &mut Work) -> Mass {
        let w = self.weight(key, Some((first, n)), work);
        if correct || w == Mass::ZERO {
            w
        } else {
            w.times(self.multiplier(key, None, work))
        }
    }

    fn correction(
        &self,
        key: TermId,
        owner: usize,
        degree: u64,
        known_mandatory: Option<(usize, u64)>,
        work: &mut Work,
    ) -> Mass {
        if degree <= 1 {
            return Mass::ZERO;
        }
        work.repeated += 1;
        let w = self.weight(key, known_mandatory, work);
        if w == Mass::ZERO {
            return w;
        }
        Self::excess(w, self.multiplier(key, Some((owner, degree)), work), work)
    }

    fn excess(w: Mass, multiplier: Mass, work: &mut Work) -> Mass {
        let extra = multiplier.excess();
        if extra != Mass::ZERO {
            work.corrections += 1;
        }
        w.times(extra)
    }
}

/// Upper bound before any dictionary access. A compiled constant
/// can remove a posting, never introduce another repeatable one.
fn union_width(proof: &Proof<'_>, joined: bool) -> usize {
    let mut width = 0;
    for (_, atoms) in proof.stars() {
        let (mut base, mut optional, mut binary) = (0, 0, 0);
        for (triple, group) in atoms {
            if group == 0 {
                base += 1;
            } else {
                optional += 1;
                if matches!(triple.subject, TermPattern::Variable(_))
                    && matches!(triple.object, TermPattern::Variable(_))
                {
                    binary += 1;
                }
            }
        }
        if (base == 1 && binary > 1) || (joined && base > 1 && binary > 0) {
            width = width.max(optional);
        }
    }
    width
}

// A single buffer is reused across stars. Count admission belongs to
// the consumer alongside the choice of whether to merge optional heads.
fn descriptor_count(proof: &Proof<'_>) -> usize {
    proof
        .stars()
        .map(|(_, parts)| parts.count())
        .max()
        .unwrap_or(0)
}

fn descriptors(proof: &Proof<'_>) -> Option<u64> {
    Some(descriptor_count(proof).checked_mul(size_of::<Spoke>())? as u64)
}

/// The caller holds the descriptor charge across every component. A
/// zero component annihilates all products, even after earlier overflow.
fn visit_components<S: Snapshot + ?Sized>(
    proof: &Proof<'_>,
    selected: Mode,
    graph: &S,
    compile: impl Fn(&TriplePattern) -> [Slot; 3],
    check: &dyn Fn(),
    mut emit: impl FnMut(Mass),
) -> Work {
    let mut buffer = Vec::with_capacity(descriptor_count(proof));
    let mut work = Work::default();
    for (key, parts) in proof.stars() {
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
        let component = route::count(&star, selected, &mut work, check);
        emit(component);
        if component == Mass::ZERO {
            break;
        }
    }
    work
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
    let bytes = descriptors(proof)?;
    if let Some(t) = trace {
        t.note("descriptor_bytes", bytes)
    }
    let _held = budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
    let mut selected = mode;
    let heads = if mode.merges() {
        intersect::workspace(union_width(proof, mode.joins()))
    } else {
        0
    };
    // The scratch reservation remains live across all components.
    // Failure selects the already charged two-cursor policy before
    // compiling constants or consulting the snapshot.
    let _scratch = if heads > 0 {
        match budget.map(|b| b.try_charge(heads)).transpose() {
            Ok(held) => held,
            Err(_) => {
                selected = Mode::Intersect;
                None
            }
        }
    } else {
        None
    };
    if mode.merges()
        && let Some(t) = trace
    {
        let refused = matches!(selected, Mode::Intersect);
        t.note("heads_bytes", if refused { 0 } else { heads });
        t.note("heads_refused", usize::from(refused));
    }
    let mut count = Mass::ONE;
    let work = visit_components(proof, selected, graph, compile, check, |n| {
        count = count.times(n)
    });
    if let Some(t) = trace {
        work.record(t, mode)
    }
    Some(count.exact())
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn try_star_product(&self, inner: &GraphPattern) -> Option<u64> {
        // Independent stars and dependent pairs have disjoint proofs
        // and execution policies. Only the root source is shared.
        let setting = std::env::var("TL_OPTIONAL_MASS").ok()?;
        let Some(mode) = Mode::parse(&setting) else {
            let plan = optional_chain::Plan::parse(&setting)?;
            return self.try_optional_chain(inner, plan, Mode::packed_requested());
        };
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
