//! One loser per internal node. The previous winner's leaf is the only
//! source that changes between records. Predicate ordinals break key ties.
use crate::{Pair, Result, ensure, image::Source};

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Head {
    key: u64,
    index: usize,
}

impl Head {
    const EMPTY: Self = Self {
        key: u64::MAX,
        index: usize::MAX,
    };

    fn get(input: &[Source<'_>], index: usize) -> Self {
        input
            .get(index)
            .and_then(Source::head)
            .map_or(Self::EMPTY, |key| Self { key, index })
    }
}

fn build(input: &[Source<'_>], tree: &mut [Head], i: usize) -> Head {
    if i >= tree.len() {
        return Head::get(input, i - tree.len());
    }
    let a = build(input, tree, 2 * i);
    let b = build(input, tree, 2 * i + 1);
    let (win, lose) = if a < b { (a, b) } else { (b, a) };
    tree[i] = lose;
    win
}

pub(crate) fn walk(
    mut input: Vec<Source<'_>>,
    mut emit: impl FnMut(u64, &[Pair]) -> Result<()>,
) -> Result<()> {
    let count = input.len();
    let n = count.next_power_of_two();
    let mut tree = Vec::new();
    tree.try_reserve_exact(n)?;
    tree.resize(n, Head::EMPTY);
    let mut block = Vec::new();
    block.try_reserve_exact(count)?;
    let mut top = build(&input, &mut tree, 1);
    while top != Head::EMPTY {
        let key = top.key;
        block.clear();
        loop {
            let index = top.index;
            let (s, o) = input[index].pop(key)?;
            block.push(Pair {
                ordinal: index as u32,
                s,
                o,
            });
            top = Head::get(&input, index);
            let mut node = (n + index) / 2;
            while node != 0 {
                let rival = &mut tree[node];
                if *rival < top {
                    std::mem::swap(&mut top, rival);
                }
                node /= 2;
            }
            if top == Head::EMPTY || top.key != key {
                ensure(top.key >= key, "unsorted merge")?;
                break;
            }
            ensure(top.index > index, "duplicate pair")?;
        }
        emit(key, &block)?;
    }
    Ok(())
}
