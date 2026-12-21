//! Exact p+ products over independent weighted endpoint bags. Keep one
//! FIFO per endpoint class, and no materialized query graph.
mod cursor;
#[cfg(any(test, feature = "clock-profile"))]
pub mod lifetime;
mod links;
mod positions;
mod sweep;
pub use cursor::Retirement;

pub use super::budget::Ledger;
use super::{support::Demand, Budget, Endpoint, Exploration, Failure, Relation};
use crate::contract::Work;
use cursor::{Cursor, Meeting, Schedule, Search, Trace};
use links::Graph;
use std::{mem::size_of, ops::Range};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Policy {
    Forward,
    Reverse,
    Paired,
    /// Reuse paid service across requests, balancing packed bytes.
    Credit,
    /// Also pause within individual heads when the immutable layout
    /// supports deterministic packed-read slices.
    Sliced,
    /// Suspend before each packed lookup until its price is covered.
    Funded,
}

#[derive(Debug, Default)]
pub struct Stats {
    /// Positive distinct IDs and contiguous classes, in input side order.
    pub distinct: [usize; 2],
    pub classes: [usize; 2],
    pub seeded: [u64; 2],
    /// Packed reads for predicate bounds and both endpoint signatures.
    pub setup_bytes: [u64; 3],
    /// Packed reads during successive forward and reverse expansions.
    pub expansion_bytes: [u64; 2],
    /// Number of executed units and the largest one on each side.
    pub sliced: bool,
    pub funded: bool,
    /// Credit already assigned to a future packed lookup, unspent at close.
    pub pending: [u64; 2],
    pub completed: [u64; 2],
    pub units: [u64; 2],
    pub maximum: [u64; 2],
    /// Each service byte consumes one residual byte on both sides.
    pub service: u64,
    pub residual: [u64; 2],
    /// Sum per side of each visited cursor's largest atom in bytes.
    pub allowance: [u64; 2],
    pub expanded: [u64; 2],
    pub reached: [u64; 2],
    pub explored: [Exploration; 2],
    /// Lookup attempts on existing frontier pairs and on fresh arrivals.
    pub contacts: [u64; 2],
    /// Initial contacts replaced by a shorter candidate in the same search.
    pub improved: u64,
    /// Class pairs decided without any additional expansion.
    pub reused: u64,
    pub rectangles: usize,
    pub reserved: usize,
    pub paging: Option<Ledger>,
    pub retired: Option<Retirement>,
}

#[derive(Default)]
pub struct Product {
    count: u128,
    stats: Stats,
    left: Vec<Endpoint>,
    right: Vec<Endpoint>,
    forward: Vec<Trace>,
    reverse: Vec<Trace>,
    hits: Vec<Hit>,
}
struct Hit {
    left: Range<usize>,
    right: Range<usize>,
    a: usize,
    b: usize,
    meeting: Meeting,
}
pub struct Witness<'a> {
    db: &'a Product,
    hit: &'a Hit,
}
impl Product {
    fn hit(
        &mut self,
        left: &Demand,
        right: &Demand,
        a: usize,
        b: usize,
        meeting: Meeting,
        trace: bool,
        budget: &mut Budget,
    ) -> Result<(), Failure> {
        let (l, source) = left.block(a);
        let (r, target) = right.block(b);
        let mass = source.checked_mul(target).ok_or(Failure::Overflow)?;
        self.count = self.count.checked_add(mass).ok_or(Failure::Overflow)?;
        self.stats.rectangles += 1;
        if trace {
            budget.push(
                &mut self.hits,
                Hit {
                    left: l,
                    right: r,
                    a,
                    b,
                    meeting,
                },
            )?;
        }
        Ok(())
    }

    pub fn count(&self) -> u128 {
        self.count
    }
    pub fn stats(&self) -> &Stats {
        &self.stats
    }
    /// Returned vector capacities, excluding this object and the
    /// caller's separate path buffer.
    pub fn storage(&self) -> usize {
        let vectors = self.left.capacity() + self.right.capacity();
        let lists = self.forward.capacity() + self.reverse.capacity();
        vectors * size_of::<Endpoint>()
            + lists * size_of::<Trace>()
            + self.hits.capacity() * size_of::<Hit>()
            + self
                .forward
                .iter()
                .chain(&self.reverse)
                .map(Trace::bytes)
                .sum::<usize>()
    }
    pub fn sources(&self) -> &[Endpoint] {
        &self.left
    }
    pub fn targets(&self) -> &[Endpoint] {
        &self.right
    }
    pub fn witnesses(&self) -> impl ExactSizeIterator<Item = Witness<'_>> {
        self.hits.iter().map(|hit| Witness { db: self, hit })
    }
    /// Expand in sorted source-major occurrence order only on demand.
    pub fn pairs(&self) -> impl Iterator<Item = (usize, usize, Witness<'_>)> {
        self.hits
            .chunk_by(|a, b| a.left == b.left)
            .flat_map(move |strip| {
                strip[0].left.clone().flat_map(move |i| {
                    strip.iter().flat_map(move |hit| {
                        hit.right
                            .clone()
                            .map(move |j| (i, j, Witness { db: self, hit }))
                    })
                })
            })
    }
}

impl Witness<'_> {
    pub fn rectangle(&self) -> (Range<usize>, Range<usize>) {
        (self.hit.left.clone(), self.hit.right.clone())
    }
    pub fn edges(&self) -> usize {
        self.hit.meeting.edges()
    }
    /// Number of interior IDs before and after the meeting head.
    pub fn sides(&self) -> [usize; 2] {
        self.hit.meeting.sides()
    }
    pub fn path(&self, i: usize, j: usize, out: &mut Vec<u64>) -> bool {
        let h = self.hit;
        if !h.left.contains(&i) || !h.right.contains(&j) {
            return false;
        }
        out.push(self.db.left[i].0);
        h.meeting
            .interior(&self.db.forward[h.a], &self.db.reverse[h.b], out);
        out.push(self.db.right[j].0);
        true
    }
}

fn bank<'db>(
    trace: bool,
    demand: &Demand,
    backward: bool,
    budget: &mut Budget,
) -> Result<Vec<Cursor<'db>>, Failure> {
    let mut out = Vec::new();
    for i in 0..demand.len() {
        let cursor = Cursor::seed(demand.heads(i), backward, trace, budget)?;
        budget.push(&mut out, cursor)?;
    }
    Ok(out)
}

#[derive(Clone, Copy)]
enum Layout {
    Flat,
    Paged,
    Retire,
}
impl Layout {
    fn paged(self) -> bool {
        !matches!(self, Self::Flat)
    }
    fn serial(self) -> bool {
        matches!(self, Self::Retire)
    }
}

struct Request<'a> {
    predicate: u64,
    left: &'a [Endpoint],
    right: &'a [Endpoint],
    schedule: Schedule,
    trace: bool,
    layout: Layout,
}
impl Request<'_> {
    fn signatures(
        &self,
        db: &Relation,
        terms: &Range<usize>,
        stats: &mut Stats,
        budget: &mut Budget,
        w: &mut Work,
    ) -> Result<(Demand, Demand), Failure> {
        let before = w.read_bytes;
        let left = Demand::group(
            self.left,
            |s, emit, w| {
                stats.distinct[0] += 1;
                db.source_signature(terms, s, emit, w)
            },
            budget,
            w,
        )?;
        stats.setup_bytes[1] = w.read_bytes - before;
        let before = w.read_bytes;
        let right = Demand::group(
            self.right,
            |t, emit, w| {
                stats.distinct[1] += 1;
                db.object_signature(self.predicate, t, emit, w)
            },
            budget,
            w,
        )?;
        stats.setup_bytes[2] = w.read_bytes - before;
        Ok((left, right))
    }

    fn activate(&self, graph: &Graph<'_>, stats: &mut Stats) -> Schedule {
        stats.sliced =
            matches!(self.schedule, Schedule::Charge { sliced: true }) && graph.resumable();
        stats.funded = matches!(self.schedule, Schedule::Funded) && graph.resumable();
        match self.schedule {
            Schedule::Funded if !stats.funded => Schedule::Charge { sliced: false },
            policy => policy,
        }
    }

    fn evaluate(
        &self,
        db: &Relation,
        budget: &mut Budget,
        w: &mut Work,
    ) -> Result<Product, Failure> {
        if !self.trace
            && (!self.left.iter().any(|e| e.1 != 0) || !self.right.iter().any(|e| e.1 != 0))
        {
            return Ok(Product::default());
        }
        let mut product = Product::default();
        let p = self.predicate;
        let start = w.read_bytes;
        let terms = db.predicate_terms(p, w);
        product.stats.setup_bytes[0] = w.read_bytes - start;
        if !self.trace && terms.is_empty() {
            return Ok(product);
        }
        let (left, right) = self.signatures(db, &terms, &mut product.stats, budget, w)?;
        let graph = Graph::new(db, terms);
        let schedule = self.activate(&graph, &mut product.stats);
        product.stats.classes = [left.len(), right.len()];
        if (0..left.len()).any(|i| !left.heads(i).is_empty())
            && (0..right.len()).any(|j| !right.heads(j).is_empty())
        {
            if self.layout.serial() {
                self.sweep(&graph, &left, &right, budget, w, &mut product)?;
            } else {
                let mut forward = bank(self.trace, &left, false, budget)?;
                let mut reverse = bank(self.trace, &right, true, budget)?;
                product.stats.seeded =
                    [&forward, &reverse].map(|side| side.iter().map(Cursor::visits).sum());
                for (a, x) in forward.iter_mut().enumerate() {
                    for (b, y) in reverse.iter_mut().enumerate() {
                        let mut search =
                            Search::new(&graph, schedule, &mut product.stats, budget, w);
                        let Some(meeting) = search.meet(x, y)? else {
                            continue;
                        };
                        product.hit(&left, &right, a, b, meeting, self.trace, budget)?;
                    }
                }
                product.stats.reached =
                    [&forward, &reverse].map(|side| side.iter().map(Cursor::visits).sum());
                for (side, cursors) in [&forward, &reverse].into_iter().enumerate() {
                    for c in cursors {
                        c.account(side, &mut product.stats);
                    }
                }
                if self.trace {
                    for cursor in forward {
                        budget.push(&mut product.forward, cursor.trace())?;
                    }
                    for cursor in reverse {
                        budget.push(&mut product.reverse, cursor.trace())?;
                    }
                }
            }
        }
        if self.trace {
            product.left = left.take();
            product.right = right.take();
        }
        Ok(product)
    }

    fn run(&self, db: &Relation, limit: usize, w: &mut Work) -> Result<Product, Failure> {
        let mut budget = if self.layout.paged() {
            if db.heads() > u32::MAX as usize
                || (self.layout.serial() && db.heads() > usize::MAX / 2)
            {
                return Err(Failure::Overflow);
            }
            let mut budget = Budget::paged(limit)?;
            budget.inputs(
                std::mem::size_of_val(self.left),
                std::mem::size_of_val(self.right),
            )?;
            budget
        } else {
            Budget::new(limit)
        };
        let result = self.evaluate(db, &mut budget, w);
        let result = result.and_then(|product| {
            if self.layout.paged() && self.trace {
                let longest = product
                    .hits
                    .iter()
                    .map(|h| h.meeting.edges() + 1)
                    .max()
                    .unwrap_or(0);
                budget.output(longest)?;
            }
            Ok(product)
        });
        let paging = budget.ledger();
        let bound = budget.finish(w);
        let mut product = result?;
        product.stats.reserved = bound;
        product.stats.paging = paging;
        Ok(product)
    }
}

impl Policy {
    fn schedule(self) -> Schedule {
        match self {
            Self::Funded => Schedule::Funded,
            Self::Credit => Schedule::Charge { sliced: false },
            Self::Sliced => Schedule::Charge { sliced: true },
            _ => Schedule::Fixed([self != Self::Reverse, self != Self::Forward]),
        }
    }
    /// Change physical discovery and trace storage independently of
    /// head traversal, meeting order or packed-read policy.
    pub fn plan(self, paged: bool) -> Plan {
        Plan {
            schedule: self.schedule(),
            layout: if paged { Layout::Paged } else { Layout::Flat },
        }
    }
    /// Reuse one active clock when its opposite bank never advances.
    pub fn serial(self) -> Option<Plan> {
        matches!(self, Self::Forward | Self::Reverse).then(|| Plan {
            schedule: self.schedule(),
            layout: Layout::Retire,
        })
    }

    pub fn product(
        self,
        db: &Relation,
        predicate: u64,
        left: &[Endpoint],
        right: &[Endpoint],
        limit: usize,
        w: &mut Work,
    ) -> Result<Product, Failure> {
        self.plan(false)
            .product(db, predicate, left, right, limit, w)
    }
    pub fn total(
        self,
        db: &Relation,
        predicate: u64,
        left: &[Endpoint],
        right: &[Endpoint],
        limit: usize,
        w: &mut Work,
    ) -> Result<(u128, Stats), Failure> {
        self.plan(false).total(db, predicate, left, right, limit, w)
    }
}

#[derive(Clone, Copy)]
pub struct Plan {
    schedule: Schedule,
    layout: Layout,
}

impl Plan {
    /// Compute the checked count and one shortest chain per positive
    /// rectangle. The limit charges requested capacities, including
    /// superseded arrays. In paged mode the occupied input slices and
    /// one exact longest-path output allocation are included.
    pub fn product(
        self,
        db: &Relation,
        predicate: u64,
        left: &[Endpoint],
        right: &[Endpoint],
        limit: usize,
        w: &mut Work,
    ) -> Result<Product, Failure> {
        Request {
            predicate,
            left,
            right,
            schedule: self.schedule,
            layout: self.layout,
            trace: true,
        }
        .run(db, limit, w)
    }

    /// The same search without parent links, witness storage or
    /// expanding the endpoint product into individual bindings.
    pub fn total(
        self,
        db: &Relation,
        predicate: u64,
        left: &[Endpoint],
        right: &[Endpoint],
        limit: usize,
        w: &mut Work,
    ) -> Result<(u128, Stats), Failure> {
        let result = Request {
            predicate,
            left,
            right,
            schedule: self.schedule,
            layout: self.layout,
            trace: false,
        }
        .run(db, limit, w)?;
        Ok((result.count, result.stats))
    }
}

#[cfg(test)]
mod tests;
