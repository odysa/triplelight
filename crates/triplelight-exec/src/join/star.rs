//! Project a flat OPTIONAL star directly into its final ID cells. Each
//! distinct physical posting may serve more than one SPARQL variable.
//! Those variables retain independent digits in the solution product.
use crate::pattern::star::{MAX_ATOMS, Proof};
use crate::{
    Ctx, IdSolutions, Options, UNBOUND,
    model::{Perm, TermId},
    pattern::Slot,
    sparql::GraphPattern,
    storage::{Snapshot, StorageError},
    storage_failure,
};
use triplelight_rdf::Variable;

#[cfg(test)]
mod tests;
mod visit;

#[derive(Clone, Copy, PartialEq)]
enum Mode {
    Direct,
    Gap,
    Alias,
    Share,
}

impl Mode {
    fn select() -> Option<Self> {
        match std::env::var("TL_OPTIONAL_BAG").ok()?.as_str() {
            "direct" => Some(Self::Direct),
            "gap" => Some(Self::Gap),
            "alias" => Some(Self::Alias),
            "share" => Some(Self::Share),
            _ => None,
        }
    }

    fn alias(self) -> bool {
        matches!(self, Self::Alias | Self::Share)
    }

    fn gap(self) -> bool {
        matches!(self, Self::Gap | Self::Share)
    }
}

fn read<T>(value: Result<T, StorageError>) -> T {
    value.unwrap_or_else(|e| storage_failure(e))
}

fn invalid() -> ! {
    storage_failure(std::io::Error::other("inconsistent OPTIONAL posting"))
}

// With a fixed leaf, [predicate, leaf] enumerates roots. With a private
// leaf, [predicate] enumerates roots and [predicate, root] supplies leaves.
// Predicate zero marks a missing dictionary constant in either case.
#[derive(Clone, Copy, PartialEq)]
struct Source {
    order: Perm,
    predicate: TermId,
    fixed: TermId,
}

impl Source {
    const EMPTY: Self = Self {
        order: Perm::Pso,
        predicate: UNBOUND,
        fixed: UNBOUND,
    };

    fn atom(slots: [Slot; 3], root: usize) -> (Self, Option<usize>) {
        let [s, Slot::Const(p), o] = slots else {
            unreachable!("fixed predicate")
        };
        let forward = s == Slot::Var(root);
        let leaf = if forward { o } else { s };
        let (order, fixed, variable) = match leaf {
            Slot::Var(v) => (
                if forward { Perm::Pso } else { Perm::Pos },
                UNBOUND,
                Some(v),
            ),
            Slot::Const(Some(v)) => (if forward { Perm::Pos } else { Perm::Pso }, v, None),
            Slot::Const(None) => return (Self::EMPTY, None),
        };
        let source = p.map_or(Self::EMPTY, |predicate| Self {
            order,
            predicate,
            fixed,
        });
        (source, variable)
    }

    fn prefix(self) -> ([TermId; 2], usize) {
        (
            [self.predicate, self.fixed],
            1 + usize::from(self.fixed != UNBOUND),
        )
    }
}

#[derive(Clone, Copy, Default)]
struct Role {
    group: u8,
    source: usize,
    column: Option<usize>,
}

struct Plan {
    width: usize,
    center: Option<usize>,
    sources: [Source; MAX_ATOMS],
    size: usize,
    required: u16,
    roles: [Role; MAX_ATOMS],
    len: usize,
    mode: Mode,
}

impl Plan {
    fn compile(
        root: usize,
        atoms: impl Iterator<Item = ([Slot; 3], u8)>,
        width: usize,
        column: impl Fn(usize) -> Option<usize>,
        mode: Mode,
    ) -> Self {
        let mut plan = Self {
            width,
            center: column(root),
            sources: [Source::EMPTY; MAX_ATOMS],
            size: 0,
            required: 0,
            roles: [Role::default(); MAX_ATOMS],
            len: 0,
            mode,
        };
        for (pattern, group) in atoms {
            let (key, leaf) = Source::atom(pattern, root);
            let source = plan.source(key);
            if group == 0 {
                plan.required |= 1 << source;
            }
            plan.roles[plan.len] = Role {
                group,
                source,
                column: leaf.and_then(&column),
            };
            plan.len += 1;
        }
        plan
    }

    fn source(&mut self, source: Source) -> usize {
        if self.mode.alias()
            && let Some(i) = self.sources[..self.size].iter().position(|s| *s == source)
        {
            return i;
        }
        let i = self.size;
        self.sources[i] = source;
        self.size += 1;
        i
    }
}

// Counts describe operator calls. A storage probe can read multiple pages.
#[derive(Default)]
struct Counters {
    roots: u64,
    qualified: u64,
    seeks: u64,
    counts: u64,
    // Avoided seeks, including positive hits on a remembered successor.
    gaps: u64,
    visits: u64,
    leaves: u64,
}

impl Plan {
    fn trace(&self, work: &Counters, rows: usize) {
        let mode = match self.mode {
            Mode::Direct => "direct",
            Mode::Gap => "gap",
            Mode::Alias => "alias",
            Mode::Share => "share",
        };
        eprintln!(
            concat!(
                "optional_bag\tmode={}\tstatus=ok\trows={}\troots={}\tqualified={}",
                "\troles={}\tsources={}\tseeks={}\tcounts={}\tgaps={}\tvisits={}\tleaves={}"
            ),
            mode,
            rows,
            work.roots,
            work.qualified,
            self.len,
            self.size,
            work.seeks,
            work.counts,
            work.gaps,
            work.visits,
            work.leaves
        );
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Enter only from the final SELECT on the original snapshot.
    pub(crate) fn optional_bag(
        &self,
        pattern: &GraphPattern,
        opts: &Options<'_>,
    ) -> Option<IdSolutions> {
        let GraphPattern::Project { inner, variables } = pattern else {
            return None;
        };
        if !matches!(inner.as_ref(), GraphPattern::LeftJoin { .. })
            || variables.is_empty()
            || variables.len() > MAX_ATOMS + 1
            || opts.auto_wide_tables
            || !self.plain_default(opts)
        {
            return None;
        }
        self.project_star(inner, variables, Mode::select()?)
    }

    fn project_star(
        &self,
        inner: &GraphPattern,
        vars: &[Variable],
        mode: Mode,
    ) -> Option<IdSolutions> {
        let budget = self.budget?;
        self.check();
        let proof = Proof::recognize(inner, |v| self.var(v))?;
        // Each output cell has a unique writer. Unbound columns stay empty.
        if vars.iter().enumerate().any(|(i, v)| vars[..i].contains(v)) {
            return None;
        }
        let mut stars = proof.stars();
        let (root, atoms) = stars.next()?;
        if stars.next().is_some() {
            return None;
        }
        let plan = Plan::compile(
            root,
            atoms.map(|(t, g)| (self.slots(t), g)),
            vars.len(),
            |v| vars.iter().position(|w| self.var(w) == v),
            mode,
        );
        let mut work = Counters::default();
        let answer = plan.run(self.snap, vars, budget, &|| self.check(), &mut work);
        self.check();
        if std::env::var("TL_OPTIONAL_BAG_TRACE").as_deref() == Ok("1") {
            plan.trace(&work, answer.rows);
        }
        Some(answer)
    }
}
