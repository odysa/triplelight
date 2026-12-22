//! Factor the active rank by lane relation into a small set of stars.
//! A chosen row contributes one whole mask. An unchosen row distributes
//! its positions only to its incident, necessarily selected, columns.
use super::{matching, FactorCost, Mask, Partition, Work};

#[derive(Clone, Copy)]
enum Destination {
    Row(usize),
    Columns(u64),
}

struct Term {
    labels: u64,
    positions: Mask,
}

impl Term {
    fn new(labels: u64) -> Self {
        Self {
            labels,
            positions: Mask::default(),
        }
    }
}

#[derive(Default)]
pub(super) struct Basis {
    routes: Vec<(u64, Destination)>,
    terms: Vec<Term>,
}

/// Equal columns stay together exactly while no row distinguishes them.
fn signatures(rows: &[u64], cost: &mut FactorCost) -> Vec<u64> {
    let all = rows.iter().fold(0, |a, b| a | b);
    let mut groups = vec![all];
    for &label in rows {
        let n = groups.len();
        for i in 0..n {
            let old = groups[i];
            let partial = label & old;
            if partial != 0 && partial != old {
                groups[i] = partial;
                groups.push(old ^ partial);
            }
        }
        cost.planning += n as u64;
    }
    groups
}

fn retained<T>(items: &Vec<T>) -> usize {
    items.capacity() * size_of::<T>()
}

impl Basis {
    pub(super) fn memory(&self) -> usize {
        retained(&self.terms) + retained(&self.routes)
    }

    pub(super) fn build(
        input: &[u64],
        policy: Partition,
        held: usize,
        w: &mut Work,
        cost: &mut FactorCost,
    ) -> Self {
        let mut rows: Vec<_> = input.iter().copied().filter(|&m| m != 0).collect();
        cost.active += rows.len() as u64;
        cost.writes += 8 * rows.len() as u64;
        cost.planning += input.len() as u64;
        if rows.is_empty() {
            return Self::default();
        }
        w.sorted += rows.len() as u64;
        w.buffered += rows.len() as u64;
        rows.sort_unstable_by(|a, b| {
            cost.planning += 2;
            a.cmp(b)
        });
        cost.planning += rows.len() as u64;
        rows.dedup();
        let columns = signatures(&rows, cost);
        let mut graph = Vec::with_capacity(rows.len());
        for &x in &rows {
            let mut edges = 0u64;
            for (i, &mask) in columns.iter().enumerate() {
                edges |= u64::from(mask & x != 0) << i;
            }
            graph.push(edges);
            cost.planning += columns.len() as u64 + 1;
        }
        let matching::Selection {
            rows: selected,
            columns: mut used,
        } = matching::select(&graph, policy, cost);
        let mut route = Vec::with_capacity(rows.len());
        let row_count = selected.iter().filter(|&&x| x).count();
        let total = row_count + used.count_ones() as usize;
        cost.classes += rows.len() as u64;
        cost.columns += columns.len() as u64;
        cost.chosen += total as u64;
        cost.row_terms += row_count as u64;
        cost.hybrid += u64::from(row_count > 0 && used != 0);
        cost.strict += u64::from(total < rows.len().min(columns.len()));
        let mut terms = Vec::with_capacity(total);
        let mut index = [0; 64];
        while used != 0 {
            let i = used.trailing_zeros() as usize;
            index[i] = terms.len();
            terms.push(Term::new(columns[i]));
            used &= used - 1;
        }
        for (i, &x) in rows.iter().enumerate() {
            let kind = if selected[i] {
                terms.push(Term::new(x));
                Destination::Row(terms.len() - 1)
            } else {
                let mut recipients = 0;
                let mut adjacent = graph[i];
                while adjacent != 0 {
                    let j = adjacent.trailing_zeros() as usize;
                    recipients |= 1u64 << index[j];
                    adjacent &= adjacent - 1;
                    cost.planning += 1;
                }
                Destination::Columns(recipients)
            };
            route.push((x, kind));
        }
        let result = Self {
            routes: route,
            terms,
        };
        let transient =
            retained(&rows) + retained(&columns) + retained(&graph) + retained(&selected);
        cost.peak = cost.peak.max(held + transient + result.memory());
        cost.writes += (result.routes.len() * size_of::<(u64, Destination)>()
            + result.terms.len() * size_of::<Term>()
            + 8 * (columns.len() + graph.len())
            + selected.len()) as u64;
        w.buffered += (rows.len() * 3 + columns.len() + total) as u64;
        cost.planning += (rows.len() * 3 + columns.len() + total) as u64;
        result
    }

    pub(super) fn deposit(&mut self, active: u64, positions: Mask, cost: &mut FactorCost) {
        if active == 0 {
            return;
        }
        let i = self
            .routes
            .binary_search_by(|(label, _)| {
                cost.planning += 1;
                label.cmp(&active)
            })
            .unwrap();
        cost.planning += 2;
        let before = cost.deposits;
        match self.routes[i].1 {
            Destination::Row(index) => {
                self.terms[index].positions.join(positions);
                cost.deposits += 1;
            }
            Destination::Columns(mut mask) => {
                while mask != 0 {
                    self.terms[mask.trailing_zeros() as usize]
                        .positions
                        .join(positions);
                    cost.deposits += 1;
                    mask &= mask - 1;
                }
            }
        }
        cost.writes += 32 * (cost.deposits - before);
    }

    pub(super) fn apply(&self, positions: Mask, cost: &mut FactorCost) -> u64 {
        cost.tests += self.terms.len() as u64;
        self.terms.iter().fold(0, |m, t| {
            if t.positions.hits(positions) {
                m | t.labels
            } else {
                m
            }
        })
    }
}
