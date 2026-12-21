//! Price all dyadic widths from consecutive equal-target source ranks.
//! A boundary at the highest differing bit disappears exactly once
//! as the groups coarsen. No candidate image or reverse sort is needed.
use super::super::{Policy, Prices, Strategy};
use super::inverse;

pub(super) const MAX_BITS: usize = 10;

fn width(x: usize) -> usize {
    usize::BITS as usize - x.leading_zeros() as usize
}

fn packed(n: usize, max: usize) -> usize {
    5 + 8 * (n * width(max)).div_ceil(64)
}

pub(super) fn price(
    bits: usize,
    dims: [usize; 2],
    edges: usize,
    distinct: usize,
    fast: bool,
) -> usize {
    let [rows, cols] = dims;
    let groups = rows.div_ceil(1 << bits);
    let blocks = edges.div_ceil(64);
    let tags = if fast {
        let k = inverse::best(groups, cols, edges, distinct);
        inverse::bytes(k, groups, cols, edges, distinct)
    } else {
        packed(distinct, groups - 1)
    };
    2 + packed(groups, edges - groups)
        + packed(groups, distinct - groups)
        + packed(cols, distinct - cols)
        + packed(distinct, cols - 1)
        + tags
        + packed(blocks, distinct)
        + 8 * blocks * (bits + 1)
}

#[derive(Default, Clone, Copy)]
struct Weight {
    count: usize,
    visits: u64,
}

struct Profile {
    bands: [Weight; MAX_BITS + 1],
    ends: Vec<(usize, u64)>,
}

impl Profile {
    fn build(dims: [usize; 2], edges: &[[u32; 2]], demand: impl Fn(usize, usize) -> u16) -> Self {
        let [rows, cols] = dims;
        let mut last = vec![u32::MAX; cols];
        let mut bands = [Weight::default(); MAX_BITS + 1];
        let mut ends = Vec::with_capacity(rows + 1);
        let mut total = 0;
        let reverse: Vec<_> = (0..cols).map(|i| u64::from(demand(1, i))).collect();
        for (k, &[i, j]) in edges.iter().enumerate() {
            if i as usize == ends.len() {
                ends.push((k, total));
                total += u64::from(demand(0, i as usize));
            }
            let prior = std::mem::replace(&mut last[j as usize], i);
            let high = if prior == u32::MAX {
                MAX_BITS
            } else {
                ((prior ^ i).ilog2() as usize).min(MAX_BITS)
            };
            bands[high].count += 1;
            bands[high].visits += reverse[j as usize];
        }
        ends.push((edges.len(), total));
        for i in (0..MAX_BITS).rev() {
            bands[i].count += bands[i + 1].count;
            bands[i].visits += bands[i + 1].visits;
        }
        Self { bands, ends }
    }

    fn cost(&self, bits: usize, dims: [usize; 2], prices: Option<Prices>, fast: bool) -> u128 {
        let (edges, _) = self.ends[dims[0]];
        let Weight { count, visits } = self.bands[bits];
        let image = price(bits, dims, edges, count, fast) as u128;
        let Some(prices) = prices else { return image };
        let group = 1usize << bits;
        let mut scans = 0u128;
        for i in (0..dims[0]).step_by(group) {
            let (a, u) = self.ends[i];
            let (b, v) = self.ends[(i + group).min(dims[0])];
            scans += u128::from(v - u) * (b.div_ceil(64) - a / 64) as u128;
        }
        let word = 8 * u128::from(prices.read_byte) + u128::from(prices.decode_word);
        let miss = u128::from(prices.cache_line) + u128::from(prices.page_io);
        let mean = count.div_ceil(dims[0].div_ceil(group));
        let probe_words = 4 + width(mean) + 2 * width(edges.div_ceil(64));
        image * u128::from(prices.stored_byte)
            + count as u128 * u128::from(prices.build_record)
            + scans * ((bits + 1) as u128 * word + miss)
            + u128::from(visits) * probe_words as u128 * (word + miss)
    }
}

pub(super) fn choose(
    dims: [usize; 2],
    edges: &[[u32; 2]],
    policy: Policy,
    demand: impl Fn(usize, usize) -> u16,
) -> usize {
    if let Some(bits) = policy.band_bits {
        assert!(usize::from(bits) <= MAX_BITS);
        return usize::from(bits);
    }
    let balanced = policy.strategy == Strategy::Balanced;
    let profile = Profile::build(
        dims,
        edges,
        |side, id| if balanced { demand(side, id) } else { 0 },
    );
    let options = 0..=MAX_BITS.min(width(dims[0] - 1));
    options
        .min_by_key(|&bits| {
            profile.cost(
                bits,
                dims,
                balanced.then_some(policy.prices),
                policy.strategy == Strategy::Anchors,
            )
        })
        .unwrap()
}
