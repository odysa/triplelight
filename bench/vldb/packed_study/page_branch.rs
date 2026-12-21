//! Bounded offline search on six control journals. All capacities are in bytes.
#[path = "page_branch/dual.rs"]
mod dual;
#[path = "page_branch/search.rs"]
mod search;
#[cfg(test)]
#[path = "page_branch/tests.rs"]
mod tests;

use std::io::{self, Read};

const MAX_CHAINS: usize = 64;
const MAX_FRAMES: usize = 8192;
const UNIT: i128 = 1 << 46;
const CAP: usize = 496 * 512;
const TABLE: usize = 3_000_000;
type Starts = [u16; MAX_CHAINS];

struct Graph {
    at: Vec<usize>,
    order: Vec<usize>,
    body: Vec<usize>,
    clock: Vec<Starts>,
    ends: Vec<usize>,
    chain: Vec<usize>,
    last: Vec<usize>,
    staged: bool,
    budget: usize,
}

impl Graph {
    fn new(at: Vec<usize>, widths: Vec<usize>, staged: bool, budget: usize) -> Self {
        let n = at.len();
        assert!((1..=MAX_FRAMES).contains(&n) && n == widths.len());
        let mut body = vec![0usize];
        let mut order = vec![n; n];
        let mut ends = Vec::new();
        let mut next = [0u16; MAX_CHAINS];
        let mut chain = Vec::with_capacity(n);
        for i in 0..n {
            assert_eq!(order[at[i]], n);
            order[at[i]] = i;
            body.push(body[i] + widths[i]);
            if i > 0 && at[i - 1] > at[i] {
                ends.push(i);
                assert!(ends.len() < MAX_CHAINS);
                next[ends.len()] = i as u16;
            }
            chain.push(ends.len());
        }
        ends.push(n);
        // clock[t][c] is the next rank of chain c just before event t.
        let mut clock = vec![next];
        for &rank in &order {
            let c = chain[rank];
            assert_eq!(next[c] as usize, rank);
            next[c] += 1;
            clock.push(next);
        }
        let mut g = Self {
            at,
            order,
            body,
            clock,
            ends,
            chain,
            last: Vec::with_capacity(n),
            staged,
            budget,
        };
        let mut end = 0;
        for i in 0..n {
            end = end.max(i);
            while end + 1 < g.ends[g.chain[i]]
                && g.bytes(i, end + 1 + usize::from(staged)) <= budget
            {
                end += 1;
            }
            g.last.push(end);
        }
        g
    }

    fn n(&self) -> usize {
        self.at.len()
    }

    fn bytes(&self, s: usize, exclusive: usize) -> usize {
        512 * ((self.body[exclusive] - self.body[s]).div_ceil(512)
            + (36 * (exclusive - s)).div_ceil(512))
    }

    fn issue(&self, start: usize, rank: usize) -> usize {
        let terminal = rank + 1 == self.ends[self.chain[rank]];
        if terminal && (!self.staged || start == rank) {
            0
        } else {
            self.bytes(start, rank + 1)
        }
    }
}

fn main() {
    let args: Vec<i128> = std::env::args()
        .skip(1)
        .map(|s| s.parse().unwrap())
        .collect();
    assert!(args.len() == 5 && (1..=MAX_FRAMES as i128).contains(&args[0]));
    let n = args[0] as usize;
    assert!((0..=1).contains(&args[1]) && (1..=n as i128).contains(&args[2]));
    assert!((1..=args[2]).contains(&args[3]));
    let mut at = Vec::with_capacity(n);
    let mut widths = Vec::with_capacity(n);
    let mut rates = vec![0i128; n];
    let mut stdin = io::stdin().lock();
    for _ in 0..n {
        let mut data = [0u8; 14];
        stdin.read_exact(&mut data).unwrap();
        let t = u32::from_le_bytes(data[..4].try_into().unwrap()) as usize;
        let w = u16::from_le_bytes(data[4..6].try_into().unwrap()) as usize;
        let p = i128::from(u64::from_le_bytes(data[6..].try_into().unwrap()));
        assert!((22..=6171).contains(&w) && p <= UNIT);
        at.push(t);
        widths.push(w);
        rates[t] = p;
    }
    assert_eq!(stdin.read(&mut [0]).unwrap(), 0);
    let g = Graph::new(at, widths, args[1] == 1, CAP);
    let price = dual::Bound::new(&g, &rates);
    let (capacity, root) = price.evaluate(&g, &g.clock[0], 0, 0);
    assert_eq!(root, args[4], "different root support");
    assert_eq!(
        args[3],
        (capacity as i128).max((root + UNIT - 1).div_euclid(UNIT))
    );
    println!(
        "root {} {} {} {capacity} {root}",
        g.ends.len(),
        price.arcs(),
        price.bytes()
    );
    for mode in search::Mode::ALL {
        let result = search::solve(&g, &price, mode, args[2] as usize, args[3] as usize);
        result.report(mode);
    }
}
