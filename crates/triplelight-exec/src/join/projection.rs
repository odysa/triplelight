//! Evaluate a whole SELECT made only of unary identity projections.
//! The right projection normally starts from one unbound row, then
//! joins its solutions to its input. It can therefore compute that
//! inner result before the left leaf, preserving the join arguments.
use crate::model::Perm;
use crate::sparql::{GraphPattern as Pattern, NamedNodePattern, TermPattern};
use crate::storage::Snapshot;
use crate::{Ctx, MemoryBudget, ProjectionOrder, Row, TermId, phase};
use triplelight_rdf::{NamedNode, Term, Variable};

type Prefix<'a> = (&'a NamedNode, &'a NamedNode);

fn identity<'a>(p: &'a Pattern, x: &Variable) -> Option<&'a Pattern> {
    let Pattern::Project { inner, variables } = p else {
        return None;
    };
    (variables.as_slice() == std::slice::from_ref(x)).then_some(inner)
}

fn unary<'a>(p: &'a Pattern, x: &Variable) -> Option<Prefix<'a>> {
    let Pattern::Bgp { patterns } = p else {
        return None;
    };
    let [t] = patterns.as_slice() else {
        return None;
    };
    let (
        TermPattern::Variable(subject),
        NamedNodePattern::NamedNode(pred),
        TermPattern::NamedNode(obj),
    ) = (&t.subject, &t.predicate, &t.object)
    else {
        return None;
    };
    (subject == x).then_some((pred, obj))
}

/// Check every scope before any speculative count or materialization.
/// Reuse the borrowed tree. There is no per-leaf plan allocation.
fn chain(root: &Pattern, check: impl Fn()) -> Option<(&Pattern, [Prefix<'_>; 2])> {
    let Pattern::Project { inner, variables } = root else {
        return None;
    };
    let [x] = variables.as_slice() else {
        return None;
    };
    let mut next = inner.as_ref();
    while let Pattern::Join { left, right } = next {
        check();
        let a = unary(identity(left, x)?, x)?;
        next = identity(right, x)?;
        if let Some(b) = unary(next, x) {
            return Some((inner, [a, b]));
        }
    }
    None
}

pub(crate) fn evaluate<S: Snapshot + ?Sized>(
    ctx: &Ctx<'_, S>,
    budget: &MemoryBudget,
    pattern: &Pattern,
    order: ProjectionOrder,
) -> Option<Vec<Row>> {
    let (inner, [a, b]) = chain(pattern, || ctx.check())?;
    let root = ctx.begin_op(pattern, 1);
    let size = |(p, o): Prefix<'_>| {
        let resolve = |node: &NamedNode| {
            ctx.check();
            ctx.lookup(&Term::NamedNode(node.clone()))
        };
        let Some(p) = resolve(p) else {
            return 0;
        };
        let Some(o) = resolve(o) else {
            return 0;
        };
        ctx.check();
        budget.projection_count();
        let rows = ctx.count(Perm::Pos, &[p, o]);
        ctx.check();
        rows
    };
    let schedule = Schedule {
        ctx,
        budget,
        outer_first: order == ProjectionOrder::OuterFirst,
        reverse_bottom: order == ProjectionOrder::SmallerBottom && size(a) > size(b),
    };
    let out = schedule.run(inner, Held::default());
    Some(ctx.finish_op(root, out))
}

struct Schedule<'ctx, 'a, S: Snapshot + ?Sized> {
    ctx: &'ctx Ctx<'a, S>,
    budget: &'ctx MemoryBudget,
    outer_first: bool,
    reverse_bottom: bool,
}

/// Only simultaneously live, disjoint buffers contribute to a sum.
/// Payload excludes allocator metadata and any enclosing stack frame.
#[derive(Clone, Copy, Default)]
struct Held {
    rows: u64,
    bytes: u64,
}

impl Held {
    fn with(self, other: Self) -> Self {
        Self {
            rows: self.rows + other.rows,
            bytes: self.bytes + other.bytes,
        }
    }
}

struct Input {
    rows: Vec<Row>,
    cost: Held,
}

impl<S: Snapshot + ?Sized> Schedule<'_, '_, S> {
    fn input(&self, rows: Vec<Row>) -> Input {
        let mut cost = Held::default();
        if self.budget.accounting_enabled() {
            cost.rows = rows.len() as u64;
            cost.bytes = (rows.capacity() * size_of::<Row>()) as u64;
            for chunk in rows.chunks(4096) {
                self.ctx.check();
                for row in chunk {
                    cost.bytes += (row.capacity() * size_of::<TermId>()) as u64;
                }
            }
        }
        Input { rows, cost }
    }

    fn suspend(&self, ancestors: Held, first: &Input) -> Held {
        let held = ancestors.with(first.cost);
        self.budget.projection_wait(held.rows, held.bytes);
        held
    }

    fn leaf(&self, p: &Pattern) -> Input {
        self.input(self.ctx.eval(p, vec![self.ctx.empty_row()]))
    }

    fn run(&self, p: &Pattern, ancestors: Held) -> Vec<Row> {
        let Pattern::Join { left, right } = p else {
            return self.ctx.eval(p, vec![self.ctx.empty_row()]);
        };
        let Pattern::Project { inner, .. } = right.as_ref() else {
            unreachable!("the borrowed chain was validated before execution");
        };
        let op = self.ctx.begin_op(p, 1);
        let bottom = matches!(inner.as_ref(), Pattern::Bgp { .. });
        let (l, r) = if self.outer_first || (bottom && !self.reverse_bottom) {
            let l = self.leaf(left);
            let held = self.suspend(ancestors, &l);
            let r = self.input(self.run(inner, held));
            (l, r)
        } else {
            let r = self.input(self.run(inner, ancestors));
            self.suspend(ancestors, &r);
            let l = self.leaf(left);
            (l, r)
        };

        // Both sides always run. An empty sibling must not mask a
        // storage error, cancellation or resource-limit failure.
        let projection = self.ctx.begin_op(right, l.rows.len());
        let pair = l.cost.with(r.cost);
        let live = ancestors.with(pair);
        self.budget
            .projection_pair(live.rows, live.bytes, pair.bytes);
        let rows = phase::join(|| self.ctx.join_within_budget(l.rows, r.rows));
        self.ctx.check();
        let rows = self.ctx.finish_op(projection, rows);
        self.ctx.finish_op(op, rows)
    }
}
