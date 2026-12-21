//! Fuse two endpoint sets through a directed association. The label
//! dictionary is local to one predicate and at most 128 values wide.
//! For each outer label remember which inner labels have been decided.
//! Every unseen bit is a real demand, in the original first-use order.
mod column;
#[cfg(test)]
mod tests;

use super::{Demands, fan};
use crate::{
    Ctx, Row, UNBOUND,
    bgp::DISCONNECTED_COST,
    model::{Perm, TermId},
    path::physical::Scope,
    pattern::Slot,
    sparql::TriplePattern,
    storage::Snapshot,
    storage_failure,
};
use column::Layout;
use std::sync::OnceLock;

#[derive(Clone, Copy)]
enum Policy {
    Scalar,
    Bits,
    Span,
    Byte,
    Packed,
    Low,
    LowByte,
}

fn policy() -> Option<Policy> {
    static CHOICE: OnceLock<Option<Policy>> = OnceLock::new();
    *CHOICE.get_or_init(|| match std::env::var("TL_CRJ_DOMAIN").as_deref() {
        Ok("scalar") => Some(Policy::Scalar),
        Ok("bits") => Some(Policy::Bits),
        Ok("span") => Some(Policy::Span),
        Ok("byte") => Some(Policy::Byte),
        Ok("packed") => Some(Policy::Packed),
        Ok("low") => Some(Policy::Low),
        Ok("low-byte") => Some(Policy::LowByte),
        _ => None,
    })
}

pub(super) struct Plan {
    policy: Policy,
    labels: TermId,
    link: TermId,
    guard: Option<[TermId; 2]>,
    both: bool,
    slots: [usize; 4],
    reversed: bool,
    label_edges: u64,
    link_edges: u64,
}

fn seek<G: Snapshot + ?Sized>(g: &G, prefix: &[TermId], from: TermId) -> Option<TermId> {
    g.probe(Perm::Pos)
        .seek(prefix, from)
        .unwrap_or_else(|e| storage_failure(e))
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Prove that the ordinary greedy producer emits (a,x,b,y) in this
    /// lexicographic order. Keeping guards as filters preserves that order.
    pub(super) fn domain_plan(&self, patterns: &[TriplePattern], ends: [usize; 2]) -> Option<Plan> {
        let policy = policy()?;
        if self.stats.is_some() || self.auto_wide_tables || self.force_wide_tables {
            return None;
        }
        let [first, second, edge, rest @ ..] = patterns else {
            return None;
        };
        let [Slot::Var(a), Slot::Const(Some(labels)), Slot::Var(x)] = self.slots(first) else {
            return None;
        };
        let [Slot::Var(b), Slot::Const(Some(other)), Slot::Var(y)] = self.slots(second) else {
            return None;
        };
        let [Slot::Var(u), Slot::Const(Some(link)), Slot::Var(v)] = self.slots(edge) else {
            return None;
        };
        let slots = [a, x, b, y];
        if labels != other
            || (u, v) != (a, b)
            || (ends != [x, y] && ends != [y, x])
            || slots
                .iter()
                .enumerate()
                .any(|(i, k)| slots[..i].contains(k))
        {
            return None;
        }
        let guard = match rest {
            [] => None,
            [one] | [one, _] => {
                let [Slot::Var(root), Slot::Const(Some(p)), Slot::Const(Some(c))] = self.slots(one)
                else {
                    return None;
                };
                if root != a
                    || (rest.len() == 2
                        && self.slots(&rest[1])
                            != [Slot::Var(b), Slot::Const(Some(p)), Slot::Const(Some(c))])
                {
                    return None;
                }
                Some([p, c])
            }
            _ => return None,
        };
        let label_edges = self.count(Perm::Pso, &[labels]);
        let link_edges = self.count(Perm::Pso, &[link]);
        let least = guard.map_or(label_edges, |g| self.count(Perm::Pos, &g).min(label_edges));
        // Avoid both a disconnected step and a tie affected by floating point rounding.
        if label_edges > link_edges
            || link_edges >= least.saturating_mul(DISCONNECTED_COST)
            || link_edges > 1 << 52
        {
            return None;
        }
        if let Some(prefix) = guard
            && least < label_edges
        {
            // A unary first step fixes a. The next step must bind x before b.
            let first = on_data!(self, |g| seek(g, &prefix, UNBOUND))?;
            if self.count(Perm::Pso, &[labels, first]) > self.count(Perm::Pso, &[link, first]) {
                return None;
            }
        }
        Some(Plan {
            policy,
            labels,
            link,
            guard,
            both: rest.len() == 2,
            slots,
            reversed: ends[0] == y,
            label_edges,
            link_edges,
        })
    }

    pub(super) fn domain_filter(
        &self,
        plan: Plan,
        input: &Row,
        batch: &mut Demands<'_>,
    ) -> Option<Vec<Row>> {
        let mut stats = Stats::default();
        let result = on_data!(self, |graph| {
            let scope = Scope {
                graph,
                budget: self.budget,
                interrupt: self.interrupt,
            };
            plan.evaluate(&scope, self.row_bytes(), input, batch, &mut stats)
        });
        stats.report(&plan, result.is_some(), batch.count);
        result
    }
}

impl Plan {
    fn evaluate<G: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, G>,
        row_bytes: u64,
        input: &Row,
        batch: &mut Demands<'_>,
        stats: &mut Stats,
    ) -> Option<Vec<Row>> {
        let graph = ctx.graph;
        let palette = Palette::read(graph, self.labels)?;
        stats.width = palette.width;
        let mut layout = Layout::plan(self.label_edges)?;
        if matches!(
            self.policy,
            Policy::Span | Policy::Packed | Policy::Low | Policy::LowByte
        ) {
            let mut probe = graph.probe(Perm::Pso);
            layout.fit_span(|from| {
                ctx.check();
                stats.span_seeks += 1;
                probe
                    .seek(&[self.labels], from)
                    .unwrap_or_else(|e| storage_failure(e))
            });
        }
        if matches!(self.policy, Policy::Low | Policy::LowByte) {
            layout.fit_low();
            stats.low_groups = layout.low_groups();
        }
        if matches!(self.policy, Policy::Byte | Policy::Packed | Policy::LowByte) {
            layout.fit_bytes(palette.width);
        }
        stats.span_pages = layout.span_pages();
        stats.code_width = layout.code_width();
        let width = self.link_edges.clamp(128, 65536) as usize;
        let bytes = layout
            .bytes()
            .checked_add((width as u64) * 8 + row_bytes * 2)?;
        stats.requested = bytes;
        stats.row_bytes = row_bytes;
        let _held = ctx.budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
        stats.reserved = bytes;
        let mut column = layout.allocate(|| ctx.check())?;
        let mut group = Vec::new();
        group.try_reserve_exact(width).ok()?;
        if group.capacity() != width {
            return None;
        }
        let mut cache = (UNBOUND, 0);
        fan(
            graph,
            self.labels,
            &mut group,
            |key, members| {
                let mut word = 0;
                for &label in members {
                    if label != cache.0 {
                        cache = (label, palette.bit(label)?);
                    }
                    word |= cache.1;
                }
                stats.subjects += 1;
                stats.multi += usize::from(members.len() > 1);
                column.append(key, word)
            },
            || ctx.check(),
        )?;
        group.clear();
        if let Some(guard) = self.guard {
            for batch in graph.scan(Perm::Pos, &guard) {
                ctx.check();
                let b = batch.unwrap_or_else(|e| storage_failure(e));
                for &key in &b.cols[2] {
                    column.mark(key);
                }
            }
        }
        let mut relations = Relations::default();
        let mut out = ctx.list(row_bytes);
        let mut row = input.clone();
        let [a, x, b, y] = self.slots;
        fan(
            graph,
            self.link,
            &mut group,
            |center, neighbors| {
                row[a] = center;
                let mut first = column.get(center, self.guard.is_some());
                while first != 0 {
                    let i = take(&mut first);
                    row[x] = palette.at(i);
                    for (position, &other) in neighbors.iter().enumerate() {
                        if position.is_multiple_of(4096) {
                            ctx.check()
                        }
                        let labels = column.get(other, self.both);
                        if labels == 0 {
                            continue;
                        }
                        stats.groups += 1;
                        row[b] = other;
                        batch.count = batch.count.checked_add(labels.count_ones() as usize)?;
                        let mut emit = relations.resolve(i, labels, self.policy, |j| {
                            let pair = (palette.at(i), palette.at(j));
                            stats.pivots += 1;
                            if self.reversed {
                                batch.crj.test(pair.1, pair.0)
                            } else {
                                batch.crj.test(pair.0, pair.1)
                            }
                        })?;
                        while emit != 0 {
                            row[y] = palette.at(take(&mut emit));
                            out.stage(|| row.clone())?;
                            stats.emitted += 1;
                        }
                    }
                }
                Some(())
            },
            || ctx.check(),
        )?;
        Some(out.values)
    }
}

fn take(bits: &mut u128) -> usize {
    let index = bits.trailing_zeros();
    *bits &= *bits - 1;
    index as usize
}

struct Palette {
    ids: [TermId; 128],
    width: usize,
}

impl Palette {
    fn read<G: Snapshot + ?Sized>(graph: &G, labels: TermId) -> Option<Self> {
        let mut ids = [UNBOUND; 128];
        let mut width = 0;
        let mut start = UNBOUND;
        let mut probe = graph.probe(Perm::Pos);
        while let Some(id) = probe
            .seek(&[labels], start)
            .unwrap_or_else(|e| storage_failure(e))
        {
            *ids.get_mut(width)? = id;
            width += 1;
            let Some(next) = id.0.checked_add(1) else {
                break;
            };
            start = TermId(next);
        }
        Some(Self { ids, width })
    }

    fn bit(&self, id: TermId) -> Option<u128> {
        Some(1u128 << self.ids[..self.width].binary_search(&id).ok()?)
    }

    fn at(&self, index: usize) -> TermId {
        self.ids[index]
    }
}

struct Relations {
    seen: [u128; 128],
    positive: [u128; 128],
}

impl Default for Relations {
    fn default() -> Self {
        Self {
            seen: [0; 128],
            positive: [0; 128],
        }
    }
}

impl Relations {
    fn resolve(
        &mut self,
        i: usize,
        labels: u128,
        policy: Policy,
        mut test: impl FnMut(usize) -> Option<bool>,
    ) -> Option<u128> {
        let mut need = match policy {
            Policy::Scalar => labels,
            _ => labels & !self.seen[i],
        };
        while need != 0 {
            let j = take(&mut need);
            if test(j)? {
                self.positive[i] |= 1 << j;
            }
        }
        self.seen[i] |= labels;
        Some(labels & self.positive[i])
    }
}

#[derive(Default)]
struct Stats {
    width: usize,
    reserved: u64,
    requested: u64,
    row_bytes: u64,
    span_pages: usize,
    span_seeks: usize,
    low_groups: usize,
    code_width: u64,
    multi: usize,
    subjects: usize,
    groups: usize,
    pivots: usize,
    emitted: usize,
}

impl Stats {
    fn report(&self, plan: &Plan, complete: bool, rows: usize) {
        use std::io::Write;
        let Some(path) = std::env::var_os("TL_CRJ_DOMAIN_LOG") else {
            return;
        };
        let strategy = match plan.policy {
            Policy::Scalar => "scalar",
            Policy::Bits => "bits",
            Policy::Span => "span",
            Policy::Byte => "byte",
            Policy::Packed => "packed",
            Policy::Low => "low",
            Policy::LowByte => "low-byte",
        };
        let extra = if matches!(plan.policy, Policy::Low | Policy::LowByte) {
            format!(",\"low_groups\":{}", self.low_groups)
        } else {
            String::new()
        };
        let result = std::fs::OpenOptions::new().create(true).append(true).open(path).and_then(|mut file| {
            writeln!(file,
                "{{\"strategy\":\"{strategy}\",\"complete\":{complete},\"rows\":{rows},\
                 \"width\":{},\"reserved\":{},\"subjects\":{},\"groups\":{},\"pivots\":{},\"emitted\":{},\
                 \"label_edges\":{},\"link_edges\":{},\"row_bytes\":{},\"requested\":{},\
                 \"span_pages\":{},\"span_seeks\":{},\"code_width\":{},\"multi\":{}{extra}}}",
                self.width, self.reserved, self.subjects, self.groups, self.pivots, self.emitted,
                plan.label_edges, plan.link_edges, self.row_bytes, self.requested,
                self.span_pages, self.span_seeks, self.code_width, self.multi)
        });
        if let Err(e) = result {
            eprintln!("TL_CRJ_DOMAIN_LOG write failed: {e}")
        }
    }
}
