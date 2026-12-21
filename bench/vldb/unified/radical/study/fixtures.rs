//! Ordered matrix controls shared by the storage and positive-path studies.
use crate::contract::Triple;

pub enum Pattern {
    Flip,
    Comb,
    Singleton,
    Skew,
    Grid,
    Steps,
}

impl Pattern {
    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "flip" => Some(Self::Flip),
            "comb" => Some(Self::Comb),
            "singleton" => Some(Self::Singleton),
            "skew" => Some(Self::Skew),
            "grid" => Some(Self::Grid),
            "steps" => Some(Self::Steps),
            _ => None,
        }
    }

    pub fn rows(self, n: u64) -> Vec<Triple> {
        assert!(n >= 16);
        let shape = self;
        if matches!(shape, Pattern::Grid) {
            let width = n.isqrt();
            assert!(width * width == n && width % 2 == 0);
            let mut rows = Vec::with_capacity(n as usize);
            for s in 0..width {
                for t in 0..width {
                    let outer_s = s == 0 || s == width - 1;
                    let outer_t = t == 0 || t == width - 1;
                    let present = match (outer_s, outer_t) {
                        (false, false) => true,
                        (true, false) => t % 2 == 1,
                        (false, true) => s % 2 == 1,
                        (true, true) => false,
                    };
                    if present {
                        rows.push([s, 1, t]);
                    }
                }
            }
            for i in 0..n - rows.len() as u64 {
                rows.push([width + i, 2, i]);
            }
            return rows;
        }
        if matches!(shape, Pattern::Steps) {
            assert_eq!(n % 10, 0);
            let mut rows = Vec::with_capacity(n as usize);
            for i in 0..n / 10 {
                for s in 0..4 {
                    for t in 0..4 {
                        let bit = if i % 2 == 0 { 4 * t + s } else { 4 * s + t };
                        if 15996u16 >> bit & 1 == 1 {
                            rows.push([i * 4 + s, 1, i * 4 + t]);
                        }
                    }
                }
            }
            assert_eq!(rows.len() as u64, n);
            return rows;
        }
        if matches!(shape, Pattern::Flip) {
            let width = n.isqrt() - 1;
            let extra = n - width * width - width - width.div_ceil(2);
            assert!(extra <= width);
            let mut rows = Vec::with_capacity(n as usize);
            for s in 0..=2 * width {
                if s % 2 == 1 {
                    rows.push([s, 2, 0]);
                    if s / 2 < extra {
                        rows.push([s, 3, 0]);
                    }
                } else {
                    for col in 0..width {
                        if s < 2 * width || col % 2 == 0 {
                            rows.push([s, 1, col]);
                        }
                    }
                }
            }
            assert_eq!(rows.len() as u64, n);
            return rows;
        }
        if matches!(shape, Pattern::Comb) {
            // Two bars with isolated bridges, followed by their transpose.
            let m = (n - 4) / 10;
            let w = 2 * m + 1;
            let mut rows = Vec::with_capacity(n as usize);
            for s in 0..3 {
                for x in 0..w {
                    if s != 1 || x % 2 == 1 {
                        rows.push([s, 1, x]);
                    }
                }
            }
            for s in 0..w {
                for x in 0..3 {
                    if x != 1 || s % 2 == 1 {
                        rows.push([s + 3, 1, w + x]);
                    }
                }
            }
            for i in 0..n - rows.len() as u64 {
                rows.push([3 + w + i, 2, i]);
            }
            assert_eq!(rows.len() as u64, n);
            return rows;
        }
        if matches!(shape, Pattern::Singleton) {
            return (0..n).map(|i| [i, 1, n - i]).collect();
        }
        (0..n)
            .map(|i| [i.saturating_sub(n / 2 - 1), 1, i])
            .collect()
    }
}
