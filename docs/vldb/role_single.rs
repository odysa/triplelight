//! Isolate one completed root. These modes have no temporary role-mark set.
//! The last eligible ID of each owner suffices to price heap exposure.
use super::{Graph, DEAD};
use std::collections::{HashMap, HashSet, VecDeque};

pub(super) fn forecast(g: &Graph, name: &str, dir: usize, base: usize, limits: &[u64]) {
    let raw = name == "Raw";
    let global = name == "Cells";
    let eligible = |x| match name {
        "Raw" | "Group" => true,
        "Coalesced" => g.minima[x],
        "Cells" => g.owners[1 - dir][x] == x || (g.owners[dir][x] != DEAD && g.minima[x]),
        _ => panic!("unrecognized projection"),
    };
    print!("{name} {dir}");
    let (roots, tail) = limits.as_chunks::<2>();
    assert!(tail.is_empty());
    for &[term, mut remaining] in roots {
        let endpoint = g.codes[&term];
        let start = if raw {
            endpoint
        } else {
            g.owners[dir][endpoint]
        };
        let mut queued = HashSet::from([start]);
        let mut reached = HashSet::new();
        let mut todo = VecDeque::from([start]);
        let mut used = base + 3;
        let mut peak = used;
        let mut last = HashMap::new();
        while remaining > 0 {
            let current = todo.pop_front().unwrap();
            if current != DEAD {
                let row = &g.lists[dir][current];
                last.clear();
                for &x in row {
                    if eligible(x) {
                        last.insert(g.owners[1 - dir][x], x);
                    }
                }
                for &x in row {
                    if !eligible(x) {
                        continue;
                    }
                    let owner = g.owners[1 - dir][x];
                    used -= usize::from(x != owner);
                    let goal = if raw { x } else { owner };
                    used += usize::from(reached.insert(goal));
                    let next = if raw { x } else { g.owners[dir][x] };
                    if (!global || next != DEAD) && queued.insert(next) {
                        todo.push_back(next);
                        used += 2;
                    }
                    peak = peak.max(used);
                    remaining -= 1;
                    if remaining == 0 {
                        break;
                    }
                    // Charge only the resume after this event. The owner has
                    // another candidate exactly if its last ID is still ahead.
                    used += usize::from(x < last[&owner]);
                    peak = peak.max(used);
                }
            }
            if remaining > 0 {
                remaining -= 1;
                used -= 1;
            }
        }
        print!(" {peak}");
    }
    println!();
}
