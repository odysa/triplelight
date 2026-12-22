//! Price rectangular refinements by an exact sliding minimum.
//! Only SP labels enter the histogram. Edge fan-out is irrelevant.
use super::{width, Bits, Fold, SupportRanks};

fn price(n: usize, alphabet: usize, mode: &str) -> (u128, u128) {
    let ranks = SupportRanks::choose(n, alphabet, mode);
    let dense = Bits::stream_bytes(n);
    let gap = n.div_ceil(super::super::STEP) - n.div_ceil(super::super::sparse::STEP);
    let bytes = (width(alphabet) + 1) as u128 * dense
        - 8 * gap as u128 * u128::from(ranks.mask().count_ones());
    (bytes, 8 * u128::from(ranks.mask() != 0))
}

impl Fold {
    pub(in super::super::super) fn requested(
        mode: &str,
        m: usize,
        sigma: usize,
        labels: impl Iterator<Item = usize>,
    ) -> Option<Self> {
        let ranks = std::env::var("TL_SUCCINCT_RANK").unwrap_or_default();
        Self::choose(m, sigma, labels, mode, &ranks)
    }

    /// A level with no high digit could be dropped. Keep only plans
    /// where the greatest local digit word uses the declared depth.
    pub(super) fn dimensions(sigma: usize, low: usize, depth: usize) -> Option<Self> {
        if low == 0 || low >= width(sigma) || depth == 0 || depth > Self::limit(sigma) - low {
            return None;
        }
        let base = 1 << low;
        let extra = sigma - base;
        let lanes = extra.div_ceil((1 << depth) - 1);
        if lanes > base || extra.div_ceil(lanes) < 1 << (depth - 1) {
            return None;
        }
        Some(Self {
            first: 0,
            active: 0,
            pivot: 0,
            half: base as u16,
            extra: extra as u16,
            depth: depth as u8,
        })
    }

    fn limit(sigma: usize) -> usize {
        // The small routing kernel restores labels in byte-sized columns.
        if sigma <= 256 {
            8
        } else {
            15
        }
    }

    pub(super) fn choose(
        m: usize,
        sigma: usize,
        labels: impl Iterator<Item = usize>,
        mode: &str,
        ranks: &str,
    ) -> Option<Self> {
        if m > u32::MAX as usize || !(3..=super::super::super::P_LIMIT).contains(&sigma) {
            return None;
        }
        let b = width(sigma);
        let limit = match mode {
            "first" | "last" | "adaptive" if !sigma.is_power_of_two() => 1,
            "balanced" => b,
            "multi" => Self::limit(sigma),
            _ => return None,
        };
        let mut prefix = vec![0usize; sigma + 1];
        for p in labels {
            prefix[p + 1] += 1;
        }
        for i in 0..sigma {
            prefix[i + 1] += prefix[i];
        }
        let (old, header) = price(m, sigma, ranks);
        let mut best = old + header;
        let mut plan = None;
        for low in (1..b).rev() {
            let maximum = if limit == 1 { 1 } else { limit - low };
            let (support, _) = price(m, 1 << low, ranks);
            for depth in 1..=maximum {
                let Some(mut fold) = Self::dimensions(sigma, low, depth) else {
                    continue;
                };
                let window = fold.window();
                let range = match mode {
                    "first" => 0..=0,
                    "last" => sigma - window..=sigma - window,
                    _ => 0..=sigma - window,
                };
                let (h, t) = range
                    .map(|i| (prefix[i + window] - prefix[i], i))
                    .min()
                    .unwrap();
                let bytes = support + 16 + depth as u128 * Bits::stream_bytes(h);
                if bytes < best {
                    best = bytes;
                    fold.pivot = t as u16;
                    fold.first = prefix[t] as u32;
                    fold.active = h as u32;
                    plan = Some(fold);
                }
            }
        }
        plan
    }
}
