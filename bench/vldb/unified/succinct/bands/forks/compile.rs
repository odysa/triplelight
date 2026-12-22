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
    prefix_price(sizes, rights, None, false)
}

fn prefix_price(
    sizes: &[usize],
    rights: &[usize],
    limit: Option<usize>,
    singletons: bool,
) -> (u128, usize) {
    let d = sizes.len() - 1;
    let component = Bits::stream_bytes(sizes[0]);
    let mut best = if limit.is_some() {
        (u128::MAX, 0)
    } else {
        (component * (d + 1) as u128, 0)
    };
    let mut prefix = 16;
    for level in 1..=limit.unwrap_or(d) {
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
            let markers = usize::from(!singletons || sizes[rem] != sizes[0]);
            component * (rem + markers) as u128
        };
        best = best.min((prefix + suffix, level));
    }
    best
}

/// All allowed projected depths stop before the low residue bits.
/// Consecutive blocks remain intact. Thus their projection prices
/// are independent of the interval choice and its final-plane charge.
fn compose<C: Code>(
    input: &[C],
    starts: &Bits,
    objects: usize,
    previous: (u128, usize),
    sizes: Vec<usize>,
    mode: Terminal,
) -> (usize, Option<Book>, Vec<usize>) {
    let Some((book, h)) = Book::candidate(input, objects) else {
        return (previous.1, None, sizes);
    };
    let bits = width(objects);
    let max_depth = bits.saturating_sub(7);
    let v = Bits::stream_bytes;
    let force = matches!(mode, Terminal::Project);
    let singletons = matches!(mode, Terminal::Singleton);
    let mut flat = v(input.len()) * (bits as u128) + v(h) + 16;
    if singletons && starts.ones() == input.len() {
        // A zero-level projection replaces all n packet starts by
        // one extra word for its (empty) high projection.
        flat = flat - v(input.len()) + 8;
    }
    if max_depth > 0 {
        let (nodes, right) = ternary::profile_by(input, starts, bits, |x| book.encode(x));
        let (cost, d) = prefix_price(&nodes, &right, Some(max_depth), singletons);
        // The mixed image has its own magic in place of the projection
        // magic. One extra word records the chosen residue interval.
        let mixed = cost - v(input.len()) + v(h) + 8;
        if force || mixed < previous.0.min(flat) {
            return (d, Some(book), nodes);
        }
    }
    if !force && flat < previous.0 {
        (0, Some(book), sizes)
    } else {
        (previous.1, None, sizes)
    }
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
        let (depth, clip, sizes) = match policy {
            Orientation::Terminal(
                mode @ (Terminal::Compose | Terminal::Project | Terminal::Singleton),
            ) => compose(&input, &starts, objects, (alternative, depth), sizes, mode),
            Orientation::Terminal(mode) => match Book::select(&input, objects, alternative, mode) {
                Some(book) => (0, Some(book), sizes),
                None => (depth, None, sizes),
            },
            _ => (depth, None, sizes),
        };
        let singleton = matches!(policy, Orientation::Terminal(Terminal::Singleton))
            && clip.is_some()
            && sizes[bits - depth] == n;
        let shape = match (clip.is_some(), depth != 0) {
            (true, _) if singleton => StreamKind::Singleton,
            (true, true) => StreamKind::Composed,
            (true, false) => StreamKind::Clipped,
            (false, true) => StreamKind::Projected,
            (false, false) => StreamKind::Flat,
        };
        (shape, move || {
            if depth == 0 {
                return if singleton {
                    let implicit = Bits::starts(0, std::iter::empty());
                    let body = Self::assemble_clip(input, implicit, objects, clip.unwrap());
                    Self::compose(
                        Tree {
                            rows,
                            edges: n,
                            suffix: bits,
                            levels: vec![],
                            clip: None,
                        },
                        body,
                    )
                } else if let Some(book) = clip {
                    Self::assemble_clip(input, starts, objects, book)
                } else {
                    Self::assemble(input, starts, bits, 0, true)
                };
            }
            let raw = matches!(policy, Orientation::Binary);
            let suffix = bits - depth;
            let mut split = Split {
                values: input,
                starts,
            };
            if let Some(book) = clip {
                for x in &mut split.values {
                    *x = C::ordinal(book.encode(x.value()));
                }
            }
            let levels = if allow_paths && clip.is_none() && paths::requested(depth, n) {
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
                clip: None,
            };
            if let Some(book) = clip {
                let local = book.local(suffix).unwrap();
                if singleton {
                    assert_eq!(split.starts.ones(), n);
                    split.starts = Bits::starts(0, std::iter::empty());
                }
                let body =
                    Self::assembled_digits(split.values, split.starts, local.capacity(), local);
                return Self::compose(tree, body);
            }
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
