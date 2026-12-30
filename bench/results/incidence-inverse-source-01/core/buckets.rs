//! One representative per long cycle. Each right vertex covers fifteen slot IDs.
use std::collections::VecDeque;

pub(crate) const WIDTH: usize = 15;
pub(crate) const NONE: usize = usize::MAX;
pub(crate) type Choices = [usize; WIDTH];

// Hopcroft-Karp on a left-regular multigraph. Left entries retain the actual
// labels, even when several of them induce the same edge. No recursion.
pub(crate) fn assign(options: &[Choices], n: usize) -> Vec<usize> {
    let count = options.len();
    let mut mate = vec![NONE; count];
    let mut owner = vec![NONE; n.div_ceil(WIDTH)];
    let mut depth = vec![NONE; count];
    let mut next = vec![0; count];
    let mut via = vec![NONE; count];
    let mut stack = Vec::new();
    let mut queue = VecDeque::new();
    let mut need = count;
    while need > 0 {
        depth.fill(NONE);
        for (i, key) in mate.iter().enumerate() {
            if *key == NONE {
                depth[i] = 0;
                queue.push_back(i);
            }
        }
        let mut shortest = NONE;
        while let Some(i) = queue.pop_front() {
            let d = depth[i] + 1;
            if d > shortest {
                continue;
            }
            for &key in &options[i] {
                let other = owner[key / WIDTH];
                if other == NONE {
                    shortest = d;
                } else if depth[other] == NONE {
                    depth[other] = d;
                    queue.push_back(other);
                }
            }
        }
        assert_ne!(shortest, NONE, "missing representative");
        next.fill(0);
        let before = need;
        for root in 0..count {
            if mate[root] != NONE {
                continue;
            }
            stack.push(root);
            while let Some(&i) = stack.last() {
                if next[i] == WIDTH {
                    depth[i] = NONE;
                    stack.pop();
                    continue;
                }
                let key = options[i][next[i]];
                next[i] += 1;
                let v = owner[key / WIDTH];
                let d = depth[i] + 1;
                if v == NONE && d == shortest {
                    via[i] = key;
                    for &j in &stack {
                        let val = via[j];
                        owner[val / WIDTH] = j;
                        mate[j] = val;
                        depth[j] = NONE;
                    }
                    need -= 1;
                    stack.clear();
                } else if v != NONE && d < shortest && depth[v] == d {
                    via[i] = key;
                    stack.push(v);
                }
            }
        }
        assert!(need < before);
    }
    mate
}
