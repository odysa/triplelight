// Arithmetic filter on the original ordered u64 terms. Each byte holds one
// 7-bit representative. Reserve the top bit in each lane for a local borrow.
#[derive(Default, Clone, Copy)]
struct LaneCodes {
    offset: u64,
    shift: u32,
    lanes: u128,
}

const ONES: u128 = u128::MAX / 255;
const HIGH: u128 = 128 * ONES;

impl LaneCodes {
    fn code(&self, x: u64) -> u128 {
        u128::from((x.saturating_sub(self.offset) >> self.shift).min(127))
    }

    fn build(keys: &[usize], original: &[u64]) -> Self {
        if keys.is_empty() || keys.len() > 16 {
            return Self::default();
        }
        let bottom = original[keys[0]];
        let span = original[*keys.last().unwrap()] - bottom;
        let shift = (64 - span.leading_zeros()).saturating_sub(7);
        let shift = shift + u32::from((span >> shift) >= 126);
        let offset = bottom.saturating_sub(1 << shift);
        let mut table = Self {
            offset,
            shift,
            lanes: 0,
        };
        for i in 0..16 {
            let value = match keys.get(i) {
                Some(&key) => {
                    let value = table.code(original[key]);
                    assert!(value < 127);
                    value
                }
                None => 127,
            };
            table.lanes |= value << (8 * i);
        }
        table
    }

    // Separate saturation and its adjacent valid endpoint bins for diagnostics only.
    fn location(&self, x: u64) -> usize {
        if x < self.offset {
            return 1;
        }
        match (x - self.offset) >> self.shift {
            0 => 2,
            1..=126 => 3,
            127 => 4,
            _ => 5,
        }
    }

    fn bounds(&self, x: u64) -> (u32, u32) {
        let q = self.code(x) * ONES;
        let lt = 16 - (((self.lanes | HIGH) - q) & HIGH).count_ones();
        let le = (((q | HIGH) - self.lanes) & HIGH).count_ones();
        (lt, le)
    }
}

#[derive(Clone, Copy)]
struct Trial<'a> {
    active: u128,
    keys: &'a [usize],
    ids: &'a [u64],
    id: u64,
    expected: Option<usize>,
    cut: usize,
}

impl Trial<'_> {
    fn measure(self, table: LaneCodes) -> usize {
        let Self {
            active,
            keys,
            ids,
            id,
            expected,
            cut,
        } = self;
        if active == 0 {
            return 0;
        }
        if keys.len() > 16 {
            return 1;
        }
        let zone = table.location(id);
        let (lt, le) = table.bounds(id);
        assert!(lt <= le && le <= 16);
        let mask = active & ((1u128 << le) - (1u128 << lt));
        let (kind, found, next) = if mask == 0 {
            (2, None, (le as usize).min(keys.len()))
        } else if mask & (mask - 1) == 0 {
            let i = mask.trailing_zeros() as usize;
            let actual = ids[keys[i]];
            let boundary =
                i as u32 == active.trailing_zeros() || i as u32 == 127 - active.leading_zeros();
            let kind = 3 + usize::from(!boundary) * 2 + usize::from(id == actual);
            (
                kind,
                (id == actual).then_some(i),
                i + usize::from(id >= actual),
            )
        } else {
            return 7 + 8 * zone;
        };
        assert_eq!(found, expected);
        assert_eq!(active & (!0u128 << next), active & (!0u128 << cut));
        kind + 8 * zone
    }
}
