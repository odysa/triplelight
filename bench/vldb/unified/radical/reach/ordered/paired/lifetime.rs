//! Execute equal local partner orders with different clock lifetimes.
//! Each clock pays its full allocation history until the last partner.
//! A retained trace then keeps its own live capacity and allocator margin.
mod online;
mod optimize;
use super::{
    Budget, Cursor, Demand, Endpoint, Failure, Graph, Layout, Meeting, Policy, Product, Relation,
    Request, Schedule, Search, Stats, Trace, Work,
};
pub use optimize::Planning;
use std::mem::size_of_val;

#[derive(Clone, Copy)]
pub enum Order<'a> {
    Rows,
    Columns,
    Online,
    External,
    Strips(&'a str),
}

impl Order<'_> {
    fn valid(self, m: usize, n: usize) -> bool {
        match self {
            Self::Strips(word) => {
                word.len() == m + n - 2
                    && word.bytes().filter(|&b| b == b'R').count() == m - 1
                    && word.bytes().filter(|&b| b == b'C').count() == n - 1
            }
            _ => true,
        }
    }
    fn row(self, i: usize, j: usize, m: usize, n: usize) -> bool {
        match self {
            Self::Rows => i + 1 < m,
            Self::Columns => j + 1 == n,
            Self::Online | Self::External => unreachable!(),
            Self::Strips(word) => word.as_bytes()[i + j] == b'R',
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Cell {
    cost: [usize; 2],
    released: [usize; 2],
    hit: Option<Meeting>,
}

pub struct Replay {
    product: Product,
    cells: Vec<Cell>,
    fixed: usize,
    current: usize,
    history: u128,
    largest: usize,
    path_ids: usize,
}

impl Replay {
    pub fn increment(&self) -> usize {
        self.largest
    }
    pub fn product(&self) -> &Product {
        &self.product
    }
    pub fn path_ids(&self) -> usize {
        self.path_ids
    }
    /// Fixed part of the peak, total after the last release and
    /// cumulative requests if retirement were disabled.
    pub fn charges(&self) -> (usize, usize, u128) {
        (self.fixed, self.current, self.history)
    }
    pub fn entries(&self) -> impl Iterator<Item = ([usize; 2], [usize; 2])> + '_ {
        self.cells.iter().map(|c| (c.cost, c.released))
    }
}

struct Bank<'db> {
    demand: Demand,
    cursors: Vec<Option<Cursor<'db>>>,
}

impl<'db> Bank<'db> {
    fn new(demand: Demand, fixed: &mut Budget) -> Result<Self, Failure> {
        let mut cursors = fixed.preallocate(demand.len())?;
        cursors.resize_with(demand.len(), || None);
        fixed.overwrite(demand.len());
        Ok(Self { demand, cursors })
    }

    // Hand the grouped signatures back for ordered output only
    // after every active clock has paid its last partner.
    fn finish(self) -> Demand {
        debug_assert!(self.cursors.iter().all(Option::is_none));
        self.demand
    }

    fn enter(
        &mut self,
        rank: usize,
        side: usize,
        trace: bool,
        stats: &mut Stats,
        budget: &mut Budget,
    ) -> Result<&mut Cursor<'db>, Failure> {
        let place = &mut self.cursors[rank];
        if place.is_none() {
            let actor = Cursor::seed(self.demand.heads(rank), side == 1, trace, budget)?;
            stats.seeded[side] += actor.visits();
            *place = Some(actor);
            budget.overwrite(1);
        }
        Ok(place.as_mut().unwrap())
    }

    fn close(&mut self, rank: usize, side: usize, store: &mut [Trace], stats: &mut Stats) -> usize {
        let actor = self.cursors[rank].take().unwrap();
        stats.reached[side] += actor.visits();
        actor.account(side, stats);
        let total = actor.issued();
        if store.is_empty() {
            return total;
        }
        store[rank] = actor.trace();
        total - store[rank].retained()
    }
}

struct Sweep<'db> {
    forward: Bank<'db>,
    reverse: Bank<'db>,
    graph: Graph<'db>,
    trace: bool,
    schedule: Schedule,
    record: Replay,
    limit: usize,
}

impl Sweep<'_> {
    fn search(
        &mut self,
        i: usize,
        j: usize,
        event: &mut Budget,
        w: &mut Work,
    ) -> Result<Cell, Failure> {
        let stats = &mut self.record.product.stats;
        let x = self.forward.enter(i, 0, self.trace, stats, event)?;
        let y = self.reverse.enter(j, 1, self.trace, stats, event)?;
        let mut search = Search::new(&self.graph, self.schedule, stats, event, w);
        let hit = search.meet(x, y)?;
        Ok(Cell {
            cost: [x.issued(), y.issued()],
            released: [0, 0],
            hit,
        })
    }

    fn visit(&mut self, i: usize, j: usize, w: &mut Work) -> Result<(), Failure> {
        let before = self.record.current;
        let mut event = Budget::event(self.limit - before);
        let result = self.search(i, j, &mut event, w);
        let delta = event.finish(w);
        let mut cell = result.map_err(|e| match e {
            Failure::Budget { bound, .. } => Failure::Budget {
                bound: before as u128 + bound,
                limit: self.limit,
            },
            other => other,
        })?;
        let record = &mut self.record;
        let product = &mut record.product;
        let stats = &mut product.stats;
        record.largest = record.largest.max(delta);
        record.current += delta;
        record.history += delta as u128;
        stats.reserved = stats.reserved.max(record.current);
        let [m, n] = stats.classes;
        if j + 1 == n {
            cell.released[0] = self.forward.close(i, 0, &mut product.forward, stats);
            w.buffered += 1 + u64::from(self.trace);
        }
        if i + 1 == m {
            cell.released[1] = self.reverse.close(j, 1, &mut product.reverse, stats);
            w.buffered += 1 + u64::from(self.trace);
        }
        record.current -= cell.released.iter().sum::<usize>();
        record.cells[i * n + j] = cell;
        w.buffered += 1;
        Ok(())
    }

    fn execute(
        mut self,
        order: Order<'_>,
        fixed: &mut Budget,
        w: &mut Work,
    ) -> Result<Replay, Failure> {
        let [m, n] = self.record.product.stats.classes;
        if matches!(order, Order::Online | Order::External) {
            self.online(matches!(order, Order::External), w)?;
        } else {
            let (mut i, mut j) = (0, 0);
            while i + 1 < m || j + 1 < n {
                if order.row(i, j, m, n) {
                    for c in j..n {
                        self.visit(i, c, w)?;
                    }
                    i += 1;
                } else {
                    for r in i..m {
                        self.visit(r, j, w)?;
                    }
                    j += 1;
                }
            }
            self.visit(i, j, w)?;
        }
        let left = self.forward.finish();
        let right = self.reverse.finish();
        let product = &mut self.record.product;
        for (rank, cell) in self.record.cells.iter().enumerate() {
            if let Some(meeting) = cell.hit {
                product.hit(
                    [(&left, rank / n), (&right, rank % n)],
                    meeting,
                    self.trace,
                    fixed,
                )?;
            }
        }
        if self.trace {
            product.left = left.take();
            product.right = right.take();
        }
        debug_assert_eq!(fixed.used(), self.record.fixed);
        Ok(self.record)
    }
}

impl Request<'_> {
    fn play(
        &self,
        db: &Relation,
        order: Order<'_>,
        limit: usize,
        fixed: &mut Budget,
        w: &mut Work,
    ) -> Result<Option<Replay>, Failure> {
        fixed.inputs(size_of_val(self.left), size_of_val(self.right))?;
        let mut product = Product::default();
        let initial = w.read_bytes;
        let terms = db.predicate_terms(self.predicate, w);
        product.stats.setup_bytes[0] = w.read_bytes - initial;
        let (left, right) = self.signatures(db, &terms, &mut product.stats, fixed, w)?;
        let (m, n) = (left.len(), right.len());
        if m == 0
            || n == 0
            || !order.valid(m, n)
            || (0..m).all(|i| left.heads(i).is_empty())
            || (0..n).all(|j| right.heads(j).is_empty())
        {
            return Ok(None);
        }
        let pairs = m.checked_mul(n).ok_or(Failure::Overflow)?;
        // Use the same worst-case strip-word reserve for all orderings.
        fixed.reserve(m + n - 2)?;
        let path_ids = if self.trace {
            db.heads().checked_add(1).ok_or(Failure::Overflow)?
        } else {
            0
        };
        fixed.output(path_ids)?;
        if self.trace {
            product.hits = fixed.preallocate(pairs)?;
            for (to, length) in [(&mut product.forward, m), (&mut product.reverse, n)] {
                *to = fixed.preallocate(length)?;
                to.resize_with(length, Trace::empty);
                fixed.overwrite(length);
            }
        }
        let cells = fixed.blank(pairs, Cell::default())?;
        let forward = Bank::new(left, fixed)?;
        let reverse = Bank::new(right, fixed)?;
        let graph = Graph::new(db, terms);
        let schedule = self.activate(&graph, &mut product.stats);
        product.stats.classes = [m, n];
        let base = fixed.used();
        product.stats.reserved = base;
        let record = Replay {
            product,
            cells,
            fixed: base,
            current: base,
            history: base as u128,
            largest: 0,
            path_ids,
        };
        let sweep = Sweep {
            forward,
            reverse,
            graph,
            trace: self.trace,
            schedule,
            record,
            limit,
        };
        sweep.execute(order, fixed, w).map(Some)
    }
}

/// Freeze the endpoint bags and proof mode once for every strip order.
pub struct Strip<'a>(Request<'a>);

impl Policy {
    pub fn strip<'a>(
        self,
        predicate: u64,
        left: &'a [Endpoint],
        right: &'a [Endpoint],
        trace: bool,
    ) -> Strip<'a> {
        Strip(Request {
            predicate,
            left,
            right,
            trace,
            schedule: self.schedule(),
            layout: Layout::Paged,
        })
    }
}

impl Strip<'_> {
    /// Replay an ordered strip plan. None denotes an empty live side
    /// or an invalid strip word. Proof mode charges a full hits array
    /// and a reusable (H+1)-ID output vector independent of execution order.
    pub fn replay(
        &self,
        db: &Relation,
        order: Order<'_>,
        limit: usize,
        w: &mut Work,
    ) -> Result<Option<Replay>, Failure> {
        if db.heads() > u32::MAX as usize {
            return Err(Failure::Overflow);
        }
        let mut fixed = Budget::paged(limit)?;
        let result = self.0.play(db, order, limit, &mut fixed, w);
        fixed.finish(w);
        result
    }
}
