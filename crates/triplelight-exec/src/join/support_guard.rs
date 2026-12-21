//! Optional necessary-condition check for one disconnected mandatory
//! SELECT component. A complete, witness-free reverse closure proves the
//! entire product empty. A witness never licenses emitting any solution.
mod flow;
mod frontier;
#[cfg(test)]
mod tests;

use crate::limits::component::{Attempt, Step};
use crate::model::Perm;
use crate::sparql::{
    GraphPattern as Pattern, NamedNodePattern, PropertyPathExpression as Path,
    TermPattern as TermSlot, TriplePattern,
};
use crate::storage::Snapshot;
use crate::{ComponentOutcome as Stop, MemoryBudget, TermId, UNBOUND, storage_failure};
use triplelight_rdf::{NamedNode, Term, Variable};

const MAX: usize = 16;

#[derive(Clone, Copy)]
struct Spoke<T> {
    predicate: T,
    incoming: bool,
    fixed: Option<T>,
}

struct Star<T> {
    anchor: T,
    closure: T,
    leading: Option<T>,
    spokes: [Option<Spoke<T>>; MAX],
}

fn slots(patterns: &[TriplePattern]) -> impl Iterator<Item = &TermSlot> {
    patterns.iter().flat_map(|t| [&t.subject, &t.object])
}

fn projected(patterns: &[TriplePattern], variables: &[Variable]) -> bool {
    // Reject hidden or repeated columns. The closure's starting column
    // must also occur in the ordinary pattern, possibly as an existential.
    variables.len() <= 2 * patterns.len()
        && variables.iter().enumerate().all(|(i, v)| {
            !variables[..i].contains(v)
                && slots(patterns).any(|t| matches!(t, TermSlot::Variable(x) if x == v))
        })
        && slots(patterns).all(|t| match t {
            TermSlot::Variable(x) => variables.contains(x),
            TermSlot::NamedNode(_) | TermSlot::BlankNode(_) => true,
            _ => false,
        })
}

impl<'a> Star<&'a NamedNode> {
    /// Check the entire algebra before looking up any constant. The
    /// parser lowers a sequence to one triple with a fresh blank object
    /// and the remaining path with that same blank as its subject.
    fn admit(root: &'a Pattern) -> Option<Self> {
        let Pattern::Project { inner, variables } = root else {
            return None;
        };
        let Pattern::Join { left, right } = inner.as_ref() else {
            return None;
        };
        let Pattern::Bgp { patterns } = left.as_ref() else {
            return None;
        };
        let Pattern::Path {
            subject: start,
            path: Path::ZeroOrMore(edge),
            object: TermSlot::NamedNode(anchor),
        } = right.as_ref()
        else {
            return None;
        };
        let Path::NamedNode(closure) = edge.as_ref() else {
            return None;
        };
        if !(3..=MAX).contains(&patterns.len()) || !projected(patterns, variables) {
            return None;
        }
        let (center, leading) = match start {
            TermSlot::Variable(_) => (start, None),
            TermSlot::BlankNode(_) => {
                let t = patterns.iter().find(|t| &t.object == start)?;
                let NamedNodePattern::NamedNode(p) = &t.predicate else {
                    return None;
                };
                if !matches!(t.subject, TermSlot::Variable(_)) {
                    return None;
                }
                (&t.subject, Some(p))
            }
            _ => return None,
        };

        let mut blanks = 0;
        let mut independent = false;
        let mut spokes = [None; MAX];
        let mut used = 0;
        for t in patterns {
            let NamedNodePattern::NamedNode(predicate) = &t.predicate else {
                return None;
            };
            if matches!(t.subject, TermSlot::BlankNode(_)) {
                return None;
            }
            if matches!(t.object, TermSlot::BlankNode(_)) {
                if &t.object != start || blanks != 0 {
                    return None;
                }
                blanks += 1;
                continue;
            }
            let (incoming, leaf) = if &t.subject == center {
                (false, &t.object)
            } else if &t.object == center {
                (true, &t.subject)
            } else {
                if !matches!(t.subject, TermSlot::Variable(_))
                    && !matches!(t.object, TermSlot::Variable(_))
                {
                    return None;
                }
                independent = true;
                continue;
            };
            let fixed = match leaf {
                TermSlot::NamedNode(id) => Some(id),
                TermSlot::Variable(_)
                    if leaf != center && slots(patterns).filter(|&x| x == leaf).count() == 1 =>
                {
                    None
                }
                _ => return None,
            };
            spokes[used] = Some(Spoke {
                predicate,
                incoming,
                fixed,
            });
            used += 1;
        }
        (independent && used != 0).then_some(Self {
            anchor,
            closure,
            leading,
            spokes,
        })
    }

    fn prepare(
        self,
        mut resolve: impl FnMut(&NamedNode) -> Result<TermId, Stop>,
    ) -> Result<Star<TermId>, Stop> {
        let mut spokes = [None; MAX];
        let mut fixed = 0;
        for (i, s) in self.spokes.into_iter().flatten().enumerate() {
            spokes[i] = Some(Spoke {
                predicate: resolve(s.predicate)?,
                incoming: s.incoming,
                fixed: s.fixed.map(&mut resolve).transpose()?,
            });
            // Both sequence arms test the same fixed spokes first, in
            // source order. A gap skips only centers the scalar arm
            // would reject. Preserve the lookup order in both arms.
            if self.leading.is_some() && s.fixed.is_some() {
                spokes[fixed..=i].rotate_right(1);
                fixed += 1;
            }
        }
        Ok(Star {
            anchor: resolve(self.anchor)?,
            closure: resolve(self.closure)?,
            leading: self.leading.map(&mut resolve).transpose()?,
            spokes,
        })
    }
}

struct Search<'a> {
    graph: &'a dyn Snapshot,
    budget: &'a MemoryBudget,
    check: &'a dyn Fn(),
    meter: Attempt<'a>,
}

fn invalid_id() -> ! {
    storage_failure(std::io::Error::new(
        std::io::ErrorKind::InvalidData,
        "invalid component lookup or seek",
    ))
}

impl Search<'_> {
    fn lookup(&mut self, iri: &NamedNode) -> Result<TermId, Stop> {
        (self.check)();
        let n = iri.as_str().len();
        let _charge = self
            .budget
            .try_charge(n as u64)
            .map_err(|_| Stop::Workspace)?;
        let mut name = String::new();
        name.try_reserve_exact(n).map_err(|_| Stop::Workspace)?;
        if name.capacity() != n {
            return Err(Stop::Workspace);
        }
        name.push_str(iri.as_str());
        let term = Term::NamedNode(NamedNode::new_unchecked(name));
        self.meter.step(Step::Lookup)?;
        let id = self
            .graph
            .lookup(&term)
            .unwrap_or_else(|e| storage_failure(e));
        (self.check)();
        if id == Some(UNBOUND) {
            invalid_id()
        }
        id.ok_or(Stop::UnknownTerm)
    }

    fn seek(
        &mut self,
        kind: Step,
        perm: Perm,
        prefix: [TermId; 2],
        target: TermId,
    ) -> Result<Option<TermId>, Stop> {
        (self.check)();
        self.meter.step(kind)?;
        let hit = self
            .graph
            .seek(perm, &prefix, target)
            .unwrap_or_else(|e| storage_failure(e));
        (self.check)();
        if hit.is_some_and(|id| id == UNBOUND || id < target) {
            invalid_id()
        }
        Ok(hit)
    }

    fn contains(&mut self, s: &Spoke<TermId>, center: TermId) -> Result<bool, Stop> {
        let perm = if s.incoming { Perm::Pos } else { Perm::Pso };
        let keys = [s.predicate, center, s.fixed.unwrap_or(UNBOUND)];
        let prefix = &keys[..2 + usize::from(s.fixed.is_some())];
        (self.check)();
        self.meter.step(Step::Count)?;
        let count = self
            .graph
            .count(perm, prefix)
            .unwrap_or_else(|e| storage_failure(e));
        (self.check)();
        Ok(count != 0)
    }

    fn fixed_end(
        &mut self,
        s: &Spoke<TermId>,
        value: TermId,
        center: TermId,
    ) -> Result<Option<TermId>, Stop> {
        let perm = if s.incoming { Perm::Pso } else { Perm::Pos };
        self.seek(Step::Spoke, perm, [s.predicate, value], center)
    }

    fn supports(
        &mut self,
        rule: &Star<TermId>,
        center: TermId,
        fixed_checked: bool,
    ) -> Result<bool, Stop> {
        for s in rule.spokes.iter().flatten() {
            if fixed_checked && s.fixed.is_some() {
                continue;
            }
            if !self.contains(s, center)? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    /// For a sequence, enumerate leading-edge centers. Optionally skip
    /// a whole half-open interval using a missing fixed-spoke posting.
    fn witness(&mut self, rule: &Star<TermId>, x: TermId) -> Result<bool, Stop> {
        let Some(p) = rule.leading else {
            return self.supports(rule, x, false);
        };
        let align = self.meter.aligned();
        let mut from = UNBOUND;
        'centers: while let Some(c) = self.seek(Step::Leading, Perm::Pos, [p, x], from)? {
            if align {
                for s in rule.spokes.iter().flatten() {
                    let Some(value) = s.fixed else { continue };
                    let Some(y) = self.fixed_end(s, value, c)? else {
                        return Ok(false);
                    };
                    if y > c {
                        from = y;
                        continue 'centers;
                    }
                }
            }
            if self.supports(rule, c, align)? {
                return Ok(true);
            }
            let Some(next) = c.0.checked_add(1) else {
                break;
            };
            from = TermId(next);
        }
        Ok(false)
    }

    fn expand(
        &mut self,
        closure: TermId,
        x: TermId,
        queue: &mut frontier::Queue<'_>,
    ) -> Result<(), Stop> {
        let mut from = UNBOUND;
        while let Some(y) = self.seek(Step::Closure, Perm::Pos, [closure, x], from)? {
            queue.discover(y, &mut self.meter)?;
            let Some(next) = y.0.checked_add(1) else {
                break;
            };
            from = TermId(next);
        }
        Ok(())
    }
}

// Traversal owns the FIFO and optional batch. Storage access and
// syntactic admission remain independent of the scheduling choice.
fn walk(search: &mut Search<'_>, rule: Star<TermId>) -> Result<bool, Stop> {
    let mut queue = frontier::Queue::new(search.budget, search.check, rule.anchor);
    let mut x = rule.anchor; // the zero-length member, even on a cycle
    search.meter.add_vertex()?;
    let mut batch = match (rule.leading, search.meter.flow()) {
        (Some(p), Some((width, mode))) => Some(flow::Batch::new(search, p, width, mode)?),
        _ => None,
    };
    loop {
        if let Some(batch) = &mut batch {
            batch.gather(x, &mut queue);
            if batch.witness(search, &rule)? {
                return Ok(true);
            }
            for vertex in batch.vertices() {
                search.expand(rule.closure, vertex, &mut queue)?;
            }
        } else {
            if search.witness(&rule, x)? {
                return Ok(true);
            }
            search.expand(rule.closure, x, &mut queue)?;
        }
        let Some(next) = queue.pop() else {
            return Ok(false);
        };
        x = next;
    }
}

pub(crate) fn empty(
    graph: &dyn Snapshot,
    budget: &MemoryBudget,
    pattern: &Pattern,
    check: &dyn Fn(),
) -> bool {
    check();
    let Some(shape) = Star::admit(pattern) else {
        return false;
    };
    if graph.has_rdf12_terms() {
        return false;
    }
    let Some(meter) = budget.component_attempt() else {
        return false;
    };
    if meter.vertex_limit() == 0 {
        meter.finish(Stop::VertexLimit);
        return false;
    }
    let mut search = Search {
        graph,
        budget,
        meter,
        check,
    };
    let outcome = match shape
        .prepare(|iri| search.lookup(iri))
        .and_then(|plan| walk(&mut search, plan))
    {
        Ok(false) => Stop::Empty,
        Ok(true) => Stop::Witness,
        Err(stop) => stop,
    };
    check();
    search.meter.finish(outcome);
    outcome == Stop::Empty
}
