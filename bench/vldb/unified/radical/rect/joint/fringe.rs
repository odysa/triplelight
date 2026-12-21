//! Every rectangle of height and width at least two survives the
//! degree-two core. Removed cells belong only to one-dimensional strips.
//! Conditional on the core tiles, strip extension on the fringe is exact.
use super::{lower, transfer, Cell, Patch, Tile};

const NONE: usize = usize::MAX;
const REMOVED: u8 = u8::MAX;

struct Forest<'a> {
    cells: &'a [Cell],
    order: Vec<usize>,
    // Core cells have no parent. A completely removed tree has one
    // root that names itself. All other parents occur later or survive.
    parent: Vec<usize>,
}

impl<'a> Forest<'a> {
    fn peel(cells: &'a [Cell]) -> Self {
        let mut adjacency = vec![[NONE; 4]; cells.len()];
        for (i, c) in cells.iter().enumerate() {
            if c.price[0].is_some() {
                adjacency[i][0] = i - 1;
                adjacency[i - 1][2] = i;
            }
            if c.price[1].is_some() {
                let [y, x] = c.point;
                let j = cells[..i]
                    .binary_search_by_key(&[y - 1, x], |c| c.point)
                    .unwrap();
                adjacency[i][1] = j;
                adjacency[j][3] = i;
            }
        }
        let mut degree: Vec<_> = adjacency
            .iter()
            .map(|a| a.iter().filter(|&&v| v != NONE).count() as u8)
            .collect();
        let mut order: Vec<_> = (0..cells.len()).filter(|&i| degree[i] < 2).collect();
        let mut parent = vec![NONE; cells.len()];
        let mut cursor = 0;
        while cursor < order.len() {
            let i = order[cursor];
            cursor += 1;
            degree[i] = REMOVED;
            parent[i] = i;
            for j in adjacency[i] {
                if j != NONE && degree[j] != REMOVED {
                    debug_assert_eq!(parent[i], i);
                    parent[i] = j;
                    degree[j] -= 1;
                    if degree[j] == 1 {
                        order.push(j);
                    }
                }
            }
        }
        Self {
            cells,
            order,
            parent,
        }
    }

    fn link(&self, i: usize) -> (usize, u128) {
        let p = self.parent[i];
        let axis = usize::from(self.cells[i].point[0] != self.cells[p].point[0]);
        (axis, self.cells[p.max(i)].price[axis].unwrap())
    }

    fn core(&self) -> Vec<Cell> {
        let mut inside = Vec::with_capacity(self.cells.len() - self.order.len());
        for (i, &source) in self.cells.iter().enumerate() {
            if self.parent[i] != NONE {
                continue;
            }
            let mut cell = source;
            for axis in 0..2 {
                if cell.price[axis].is_some() {
                    let mut pos = cell.point;
                    pos[1 - axis] -= 1;
                    let j = self.cells[..i]
                        .binary_search_by_key(&pos, |c| c.point)
                        .unwrap();
                    if self.parent[j] != NONE {
                        cell.price[axis] = None;
                    }
                }
            }
            inside.push(cell);
        }
        inside
    }
}

#[derive(Clone, Copy)]
struct Message {
    // With the current cell in a row or column strip. Each includes
    // alpha once. Blocked is the children-only cost for a 2D core tile.
    strip: [u128; 2],
    blocked: u128,
}

impl Message {
    fn best(self) -> (u128, usize) {
        let axis = usize::from(self.strip[1] < self.strip[0]);
        (self.strip[axis], axis)
    }
}

struct Extension<'a> {
    forest: Forest<'a>,
    messages: Vec<Message>,
    alpha: u128,
}

impl<'a> Extension<'a> {
    fn solve(forest: Forest<'a>, alpha: u128) -> Self {
        let mut messages = vec![
            Message {
                strip: [alpha; 2],
                blocked: 0
            };
            forest.cells.len()
        ];
        for &i in &forest.order {
            let p = forest.parent[i];
            if p != i {
                let (axis, price) = forest.link(i);
                let split = messages[i].best().0 + price;
                let join = messages[i].strip[axis] - alpha;
                messages[p].blocked += split;
                messages[p].strip[axis] += split.min(join);
                messages[p].strip[1 - axis] += split;
            }
        }
        Self {
            forest,
            messages,
            alpha,
        }
    }

    fn lower(&self) -> u128 {
        let mut floor = 0;
        for (i, &p) in self.forest.parent.iter().enumerate() {
            if p == NONE {
                floor += self.messages[i].best().0 - self.alpha;
            } else if i == p {
                floor += self.messages[i].best().0;
            }
        }
        floor
    }

    fn extend(&self, mut tiles: Vec<Tile>, mut cost: u128) -> (Vec<Tile>, u128) {
        let cells = self.forest.cells;
        let mut owner = vec![NONE; cells.len()];
        let mut axes = Vec::with_capacity(tiles.len());
        for (id, [rows, cols]) in tiles.iter().enumerate() {
            // A one-cell core tile may extend along either axis, never
            // both. The two-dimensional case cannot accept a leaf.
            let mut axis = if rows.len() == 1 {
                0
            } else if cols.len() == 1 {
                1
            } else {
                NONE
            };
            for y in rows.clone() {
                let i = cells
                    .binary_search_by_key(&[y, cols.start], |c| c.point)
                    .unwrap();
                if rows.len() == 1 && cols.len() == 1 {
                    axis = self.messages[i].best().1;
                }
                for (at, slot) in owner[i..i + cols.len()].iter_mut().enumerate() {
                    *slot = id;
                    let msg = self.messages[i + at];
                    cost += if axis == NONE {
                        msg.blocked
                    } else {
                        msg.strip[axis] - self.alpha
                    };
                }
            }
            axes.push(axis);
        }
        for &i in self.forest.order.iter().rev() {
            let p = self.forest.parent[i];
            let msg = self.messages[i];
            let (best, chosen) = msg.best();
            let point = cells[i].point;
            if p == i {
                cost += best;
            } else {
                let (axis, price) = self.forest.link(i);
                if axes[owner[p]] == axis && msg.strip[axis] - self.alpha <= best + price {
                    owner[i] = owner[p];
                    let span = &mut tiles[owner[p]][1 - axis];
                    let pos = point[1 - axis];
                    debug_assert!(pos + 1 == span.start || pos == span.end);
                    span.start = span.start.min(pos);
                    span.end = span.end.max(pos + 1);
                    continue;
                }
            }
            owner[i] = tiles.len();
            axes.push(chosen);
            tiles.push(point.map(|p| p..p + 1));
        }
        (tiles, cost)
    }
}

pub(super) fn solve(cells: &[Cell], alpha: u128) -> Option<(Patch, usize)> {
    let forest = Forest::peel(cells);
    let count = forest.order.len();
    if count == 0 {
        return None;
    }
    let mut core = forest.core();
    let extension = Extension::solve(forest, alpha);
    let bound = lower::bound(&core, alpha) + extension.lower();
    let (tiles, cost) = transfer::tile(&core, alpha, false);
    let (mut tiles, mut cost) = extension.extend(tiles, cost);
    if cost > bound && !core.is_empty() {
        transfer::transpose(&mut core);
        let (mut other, price) = transfer::tile(&core, alpha, false);
        for tile in &mut other {
            tile.swap(0, 1);
        }
        let (alternative, value) = extension.extend(other, price);
        if value < cost {
            (tiles, cost) = (alternative, value);
        }
    }
    assert!(bound <= cost);
    Some((Patch { tiles, cost, bound }, count))
}
