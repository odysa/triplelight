//! Every boundary between adjacent unequal codes in one PS row is
//! exactly one binary fork, at their first different bit. Thus one
//! histogram prices all prefix depths, including byte-aligned metadata.
use super::super::{plan, terminal::Book, Code, Orientation, StreamKind, Terminal};
mod paths;
use super::{ternary, width, Bands, Bits, Level, Ternary, Tree, Work};

fn planes(active: usize, next: usize, raw: bool) -> u8 {
    if raw {
        2
    } else if next == active {
        1
    } else if next == 2 * active {
        0
    } else {
        2
    }
}

fn quote(sizes: &[usize], rights: &[usize]) -> (u128, usize) {
    let d = sizes.len() - 1;
    let component = Bits::stream_bytes(sizes[0]);
    let mut best = (component * (d + 1) as u128, 0);
    let mut prefix = 16;
    for level in 1..=d {
        let rem = d - level;
        let active = sizes[rem + 1];
        let code = planes(active, sizes[rem], false);
        prefix += 8 + if code == 2 && !rights.is_empty() {
            Ternary::bytes(active, sizes[rem], rights[rem])
        } else {
            Bits::stream_bytes(active) * u128::from(code)
        };
        let suffix = if rem == 0 {
            0
        } else {
            component * (rem + 1) as u128
        };
        best = best.min((prefix + suffix, level));
    }
    best
}

fn finish(active: usize, [l, r]: [Vec<u64>; 2], nested: bool) -> Level {
    if r.is_empty() {
        return Level::Both(active);
    }
    let right = Bits::from_words(active, r);
    if l.is_empty() {
        return Level::Choice(right);
    }
    let left = Bits::from_words(active, l);
    if nested {
        Ternary::pack(left, right)
    } else {
        Level::Branch(left, right)
    }
}

struct Split<C> {
    values: Vec<C>,
    starts: Bits,
}

impl<C: Code> Split<C> {
    fn partition(
        &mut self,
        remaining: usize,
        code: u8,
        scratch: &mut Vec<C>,
        nested: bool,
    ) -> Level {
        let n = self.values.len();
        let active = self.starts.ones();
        let mut branch = [Vec::new(), Vec::new()];
        if code > 0 {
            branch[1].resize(active.div_ceil(64), 0);
        }
        if code > 1 {
            branch[0].resize(active.div_ceil(64), 0);
        }
        let bit = |x: C| (x.value() >> remaining) & 1;
        let zeros = self.values.iter().filter(|&&x| bit(x) == 0).count();
        let mut children = vec![0; n.div_ceil(64)];
        let mut cursor = [0, zeros];
        let mut previous = 0;
        let mut row = 0;
        for (i, &value) in self.values.iter().enumerate() {
            let side = bit(value);
            let target = &mut cursor[side];
            let first = self.starts.test(i, &mut Work::default());
            row += usize::from(first);
            if first || side != previous {
                children[*target / 64] |= 1 << (*target % 64);
                if !branch[side].is_empty() {
                    branch[side][(row - 1) / 64] |= 1 << ((row - 1) % 64);
                }
            }
            scratch[*target] = value;
            *target += 1;
            previous = side;
        }
        std::mem::swap(&mut self.values, scratch);
        self.starts = Bits::from_words(n, children);
        finish(active, branch, nested)
    }
}

impl Bands {
    pub(in super::super) fn projected_price<C: Code>(
        input: &[C],
        positions: &[usize],
        objects: usize,
    ) -> (usize, usize) {
        let starts = Bits::starts(input.len(), positions.iter().copied());
        let (sizes, rights) = ternary::profile(input, &starts, width(objects));
        let (bytes, h) = quote(&sizes, &rights);
        (bytes as usize, h)
    }

    pub(in super::super) fn forks<C: Code>(
        input: Vec<C>,
        positions: Vec<usize>,
        objects: usize,
        policy: Orientation,
    ) -> Self {
        let starts = Bits::starts(input.len(), positions.into_iter());
        Self::prepare(input, starts, objects, policy, true).1()
    }

    /// Decide the root type before the first header. Keep the priced
    /// PSO stream intact while emitting the alphabets and SP hierarchy.
    pub(in super::super::super) fn plan_marked(
        input: Vec<u32>,
        starts: Bits,
        objects: usize,
        terminal: Option<Terminal>,
    ) -> (StreamKind, impl FnOnce() -> Self) {
        Self::prepare(
            input,
            starts,
            objects,
            terminal.map_or(Orientation::Ternary(None), Orientation::Terminal),
            false,
        )
    }

    fn prepare<C: Code>(
        input: Vec<C>,
        starts: Bits,
        objects: usize,
        policy: Orientation,
        allow_paths: bool,
    ) -> (StreamKind, impl FnOnce() -> Self) {
        let n = input.len();
        let bits = width(objects);
        let rows = starts.ones();
        let nested = matches!(policy, Orientation::Ternary(_) | Orientation::Terminal(_));
        let (sizes, rights) = if nested {
            ternary::profile(&input, &starts, bits)
        } else {
            (plan::sizes(&input, &starts, bits), Vec::new())
        };
        let (alternative, depth) = match policy {
            Orientation::BranchPrice | Orientation::Ternary(None) | Orientation::Terminal(_) => {
                quote(&sizes, &rights)
            }
            Orientation::BranchDepth(d) | Orientation::Ternary(Some(d)) => (0, d.min(bits)),
            _ => (0, bits),
        };
        let clip = match policy {
            Orientation::Terminal(mode) => Book::select(&input, objects, alternative, mode),
            _ => None,
        };
        let shape = if clip.is_some() {
            StreamKind::Clipped
        } else if depth == 0 {
            StreamKind::Flat
        } else {
            StreamKind::Projected
        };
        (shape, move || {
            if let Some(book) = clip {
                return Self::assemble_clip(input, starts, objects, book);
            }
            if depth == 0 {
                return Self::assemble(input, starts, bits, 0, true);
            }
            let raw = matches!(policy, Orientation::Binary);
            let suffix = bits - depth;
            let mut split = Split {
                values: input,
                starts,
            };
            let levels = if allow_paths && paths::requested(depth, n) {
                paths::build(&mut split, &sizes, suffix, raw, nested)
            } else {
                let mut scratch = vec![C::default(); n];
                let mut levels = Vec::with_capacity(depth);
                for rem in (suffix..bits).rev() {
                    let code = planes(sizes[rem + 1], sizes[rem], raw);
                    levels.push(split.partition(rem, code, &mut scratch, nested));
                    assert_eq!(split.starts.ones(), sizes[rem]);
                }
                if suffix != 0 {
                    let mask = (1 << suffix) - 1;
                    for x in &mut split.values {
                        *x = C::ordinal(x.value() & mask);
                    }
                }
                levels
            };
            let tree = Tree {
                rows,
                edges: n,
                suffix,
                levels,
            };
            if suffix == 0 {
                return Self::forked(
                    tree,
                    Bits::starts(0, std::iter::empty()),
                    C::finish(vec![], 1, false),
                );
            }
            Self::forked(
                tree,
                split.starts,
                C::finish(split.values, 1 << suffix, false),
            )
        })
    }
}
