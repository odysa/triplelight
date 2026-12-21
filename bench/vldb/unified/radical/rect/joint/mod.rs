//! Directional query prices on a common fixed-order partition.
//! Independent occupied components can use different transfer axes.
mod fringe;
mod lower;
mod sparse;
mod transfer;
use super::{geometry::Tile, Probe};
use crate::contract::Triple;
use std::collections::BTreeMap;

pub struct Goal<'a> {
    pub coefficient: u32,
    pub subjects: &'a [Probe<u64, [u64; 2]>],
    pub labels: &'a [Probe<[u64; 2], u64>],
    /// Upper bound on the sum of row-pair lengths times candidate
    /// transition counts. A refused component keeps a feasible tiling.
    pub transfer_limit: u64,
    /// Occupied cells held in translated exact-component cache keys.
    /// A value of zero disables reuse.
    pub reuse_limit: usize,
    /// Try exact tree extensions on components with an open gap after refusal.
    pub peel: bool,
}

#[derive(Debug, Default)]
pub struct Report {
    pub components: usize,
    pub irregular: usize,
    pub solid_edges: usize,
    pub expanded: usize,
    pub reused: usize,
    pub cached_cells: usize,
    pub reverse: usize,
    pub deferred: usize,
    pub peeled: usize,
    pub improved: usize,
    pub resolved: usize,
    pub max_width: usize,
    pub transitions: u64,
    pub work: u64,
    pub tiles: usize,
    pub fixed: u128,
    pub certificate: u128,
    pub lower: u128,
    pub objective: u128,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Cell {
    point: [usize; 2],
    price: [Option<u128>; 2],
}

fn extent(input: &[Cell], region: &[(usize, usize)]) -> Tile {
    let [y, x] = input[region[0].1].point;
    let mut tile = [y..y + 1, x..x + 1];
    for &(_, i) in &region[1..] {
        let [s, t] = input[i].point;
        tile[0].end = s + 1;
        tile[1].start = tile[1].start.min(t);
        tile[1].end = tile[1].end.max(t + 1);
    }
    tile
}

struct Patch {
    tiles: Vec<Tile>,
    cost: u128,
    bound: u128,
}

impl Patch {
    fn emit(&self, offset: [usize; 2], out: &mut Vec<Tile>) {
        out.extend(self.tiles.iter().map(|tile| {
            std::array::from_fn(|i| tile[i].start + offset[i]..tile[i].end + offset[i])
        }));
    }
}

struct Plan {
    patches: BTreeMap<Vec<Cell>, Patch>,
    reuse_limit: usize,
    peel: bool,
    tiles: Vec<Tile>,
    remaining: u64,
    alpha: u128,
    report: Report,
}

impl Plan {
    fn region(&mut self, input: &[Cell], region: &[(usize, usize)]) {
        self.report.components += 1;
        let block = extent(input, region);
        if block[0].len().checked_mul(block[1].len()) == Some(region.len()) {
            self.report.solid_edges += region.len();
            self.report.lower += self.alpha;
            self.report.certificate += self.alpha;
            self.report.objective += self.alpha;
            self.tiles.push(block);
            return;
        }
        self.report.irregular += 1;
        let mut cells = region.iter().map(|&(_, id)| input[id]).collect::<Vec<_>>();
        let offset = [block[0].start, block[1].start];
        for cell in &mut cells {
            for (x, delta) in cell.point.iter_mut().zip(offset) {
                *x -= delta;
            }
        }
        if let Some(hit) = self.patches.get(&cells) {
            hit.emit(offset, &mut self.tiles);
            self.report.reused += 1;
            self.report.certificate += hit.bound;
            self.report.lower += hit.cost;
            self.report.objective += hit.cost;
            return;
        }
        let bound = lower::bound(&cells, self.alpha);
        self.report.certificate += bound;
        let normal = transfer::estimate(&cells);
        transfer::transpose(&mut cells);
        let other = transfer::estimate(&cells);
        let reverse = other.work < normal.work;
        if !reverse {
            transfer::transpose(&mut cells);
        }
        let estimate = if reverse { other } else { normal };
        self.report.max_width = self.report.max_width.max(estimate.width);
        let exact =
            estimate.width < usize::BITS as usize && estimate.work <= u128::from(self.remaining);
        let (mut tiles, mut cost) = transfer::tile(&cells, self.alpha, exact);
        let mut rotate = reverse;
        if exact {
            self.remaining -= estimate.work as u64;
            self.report.expanded += 1;
            self.report.work += estimate.work as u64;
            self.report.transitions += estimate.transitions as u64;
            self.report.reverse += usize::from(reverse);
            self.report.lower += cost;
        } else {
            transfer::transpose(&mut cells);
            let (candidate, value) = transfer::tile(&cells, self.alpha, false);
            if value < cost {
                tiles = candidate;
                cost = value;
                rotate = !rotate;
            }
            let mut floor = bound;
            if self.peel && cost > bound {
                if let Some((other, n)) = fringe::solve(&cells, self.alpha) {
                    self.report.peeled += n;
                    floor = floor.max(other.bound);
                    if other.cost < cost {
                        self.report.improved += 1;
                        tiles = other.tiles;
                        cost = other.cost;
                        rotate = !reverse;
                    }
                    assert!(floor <= cost);
                    self.report.resolved += usize::from(floor == cost);
                }
            }
            self.report.lower += floor;
            self.report.deferred += 1;
        }
        if rotate {
            for tile in &mut tiles {
                tile.swap(0, 1);
            }
        }
        assert!(bound <= cost);
        self.report.objective += cost;
        let patch = Patch { tiles, cost, bound };
        patch.emit(offset, &mut self.tiles);
        if exact && cells.len() <= self.reuse_limit - self.report.cached_cells {
            if reverse {
                transfer::transpose(&mut cells);
            }
            self.report.cached_cells += cells.len();
            self.patches.insert(cells, patch);
        }
    }
}

pub(super) type Solution = (Vec<u64>, Vec<[u64; 2]>, Vec<Tile>, Report);

pub(super) fn solve(rows: &[Triple], goal: Goal<'_>) -> Option<Solution> {
    let alpha = u128::from(goal.coefficient);
    // Reject an unrepresentable objective before constructing the
    // component or residual graph. Factor eight covers intermediate
    // corner charges and both full chord families.
    let mass = goal
        .subjects
        .iter()
        .map(|q| u128::from(q.weight))
        .sum::<u128>()
        + goal
            .labels
            .iter()
            .map(|q| u128::from(q.weight))
            .sum::<u128>();
    8u128
        .checked_mul(rows.len() as u128 + 1)?
        .checked_mul(mass + alpha + 1)?;
    let sparse::Input {
        subjects,
        labels,
        cells,
        regions,
        base,
    } = sparse::prepare(rows, &goal);
    let report = Report {
        fixed: base,
        certificate: base,
        lower: base,
        objective: base,
        ..Report::default()
    };
    let mut plan = Plan {
        tiles: Vec::new(),
        remaining: goal.transfer_limit,
        patches: BTreeMap::new(),
        reuse_limit: goal.reuse_limit,
        peel: goal.peel,
        alpha,
        report,
    };
    for region in regions.chunk_by(|a, b| a.0 == b.0) {
        plan.region(&cells, region);
    }
    plan.report.tiles = plan.tiles.len();
    Some((subjects, labels, plan.tiles, plan.report))
}

#[cfg(test)]
mod tests;
