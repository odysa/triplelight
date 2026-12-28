// A single, deterministic scheduling pass for the balanced roster.
// Modes are indices into the caller's fixed algorithm list.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Job {
    pub case: usize,
    pub mode: usize,
    pub policy: usize,
    pub flip: usize,
    pub layout: usize,
}

// SplitMix64 finalizer. Sorting distinct input ranks gives distinct order
// keys without depending on a random library or platform word size.
fn mix(x: u64) -> u64 {
    let y = (x ^ (x >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    let z = (y ^ (y >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    z ^ (z >> 31)
}

fn permutation(n: usize, seed: u64, stream: u8, ordinal: usize) -> Vec<usize> {
    let salt = mix(mix(seed) ^ ((stream as u64) << 56) ^ ordinal as u64);
    let mut ranks: Vec<_> = (0..n).collect();
    ranks.sort_unstable_by_key(|&i| mix(salt ^ i as u64));
    ranks
}

struct Design {
    mode: Vec<usize>,
    phase: Vec<usize>,
    policy: Vec<usize>,
    flip: Vec<usize>,
    layout: Vec<usize>,
    cells: Vec<usize>,
}

impl Design {
    fn new(case: usize, continuation: bool, modes: usize, seed: u64) -> Self {
        let p = if continuation { 4 } else { 2 };
        let perm = |n, stream| permutation(n, seed, stream, case);
        Self {
            mode: perm(modes, 1),
            phase: perm(modes, 2),
            policy: perm(p, 3),
            flip: perm(2, 4),
            layout: perm(3, 5),
            cells: perm(6 * p, 6),
        }
    }

    fn job(&self, case: usize, position: usize) -> Job {
        let m = self.mode.len();
        let p = self.policy.len();
        let (row, col) = (position / m, position % m);
        // Alternating offsets 0,+1,-1,+2,-2,... followed by a cyclic shift.
        let delta = if col % 2 == 0 {
            m - col / 2
        } else {
            col.div_ceil(2)
        };
        let mode = self.mode[(row + delta) % m];
        let j = self.phase[mode];
        let z = self.cells[row];
        // A fixed translation of the complete cell grid per algorithm.
        let policy = self.policy[(z % p + j) % p];
        let flip = self.flip[((z / p) & 1) ^ ((j ^ (j / p)) & 1)];
        let layout = self.layout[(z / (2 * p) + j) % 3];
        Job {
            case,
            mode,
            policy,
            flip,
            layout,
        }
    }
}

/// Return one pass. Slot numbers are in the first-appearance order of the
/// frozen roster. A true entry additionally admits policies CS and CO.
/// No warm-up, measured repetition or inter-pass correction happens here.
pub fn schedule(eligible: &[bool], modes: usize, seed: u64) -> Vec<Job> {
    assert_eq!(eligible.len(), 384);
    assert!(modes > 0);
    let (extra, base): (Vec<_>, Vec<_>) = (0..eligible.len()).partition(|&i| eligible[i]);
    assert_eq!(extra.len(), 28);
    let count = 1648_usize
        .checked_mul(3)
        .and_then(|n| n.checked_mul(modes))
        .expect("job count overflow");
    let designs: Vec<_> = eligible
        .iter()
        .enumerate()
        .map(|(i, &flag)| Design::new(i, flag, modes, seed))
        .collect();
    let mut decks = [extra.clone(), extra];
    for (i, j) in permutation(base.len(), seed, 7, 0).into_iter().enumerate() {
        decks[i % 2].push(base[j]);
    }
    let mut out: Vec<Job> = Vec::with_capacity(count);
    for wave in 0..24 * modes {
        let deck = &decks[wave % 2];
        let mut order = permutation(deck.len(), seed, 8, wave);
        if out.last().is_some_and(|job| job.case == deck[order[0]]) {
            order.swap(0, 1);
        }
        for index in order {
            let case = deck[index];
            let position = if eligible[case] { wave } else { wave / 2 };
            out.push(designs[case].job(case, position));
        }
    }
    assert_eq!(out.len(), count);
    out
}
