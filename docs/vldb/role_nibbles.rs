// One extra bit fits in the old byte’s guard. Four optional
// bits per rank fit into two u32 halves of one u64.
#[derive(Clone, Copy, Default)]
#[repr(C)]
struct Leading {
    bytes: [u8; 16],
    origin: u64,
}

#[derive(Clone, Copy, Default)]
#[repr(C)]
struct Precision {
    first: Leading,
    extra: [u32; 2],
}

fn twelve(id: u64, origin: u64, shift: u32) -> u64 {
    let high = id.saturating_sub(origin) >> shift.saturating_sub(5);
    (high.min(4095) << 5u32.saturating_sub(shift)).min(4095)
}

// If high bits tie, restore lane barriers to compare lower bits.
fn lt_count(a: u128, b: u128, top: u128) -> u32 {
    let low = (a | top) - (b & !top);
    let less = (!a & b) | (!(a ^ b) & !low);
    (less & top).count_ones()
}

impl Leading {
    fn shift(self) -> u32 {
        u32::from(self.bytes[0] >> 2)
    }

    fn bounds(self, z: u64) -> (usize, usize) {
        const UNIT: u128 = u128::MAX / 255;
        let query = UNIT * u128::from(z >> 4);
        let lanes = u128::from_le_bytes(self.bytes) & !252u128;
        let left = lt_count(lanes, query, UNIT << 7);
        let right = 16 - lt_count(query, lanes, UNIT << 7);
        (left as usize, right as usize)
    }
}

fn interval(start: usize, end: usize) -> u128 {
    (1u128 << end) - (1u128 << start)
}

impl Precision {
    fn build(keys: &[usize], ids: &[u64]) -> Self {
        if keys.is_empty() || keys.len() > 16 {
            return Self::default();
        }
        let a = ids[keys[0]];
        let spread = ids[keys[keys.len() - 1]] - a;
        let mut shift = 0;
        while spread >> shift >= 126 {
            shift += 1;
        }
        let origin = a.saturating_sub(1u64 << shift);
        let mut bytes = [255; 16];
        let mut extra = [0u32; 2];
        for (i, &key) in keys.iter().enumerate() {
            let z = twelve(ids[key], origin, shift);
            bytes[i] = (z >> 4) as u8;
            assert!(bytes[i] <= 253);
            extra[i / 8] |= (z as u32 & 15) << (4 * (i % 8));
        }
        assert!(bytes[0] <= 2 && shift <= 58);
        bytes[0] |= (shift << 2) as u8;
        Self {
            first: Leading { bytes, origin },
            extra,
        }
    }

    fn narrow(&self, z: u64, left: usize, right: usize) -> (usize, usize, usize) {
        assert!(left < right && right <= 16);
        let mut low = 0u128;
        let mut reads = 0;
        for i in left / 8..=(right - 1) / 8 {
            low |= u128::from(self.extra[i]) << (32 * i);
            reads += 1;
        }
        const UNIT: u128 = 0x1111_1111_1111_1111;
        let query = UNIT * u128::from(z & 15);
        let kept = interval(left * 4, right * 4);
        let lt = lt_count(low & kept, query & kept, UNIT << 3) as usize;
        let gt = lt_count(query & kept, low & kept, UNIT << 3) as usize;
        (left + lt, right - gt, reads)
    }
}

impl Trial<'_> {
    // Classify after checking credit and the entire surviving live suffix.
    fn verdict(self, begin: usize, end: usize, injective: bool) -> usize {
        let possible = self.active & interval(begin, end);
        let (kind, found, next) = match possible.count_ones() {
            0 => (2, None, end.min(self.keys.len())),
            1 => {
                let i = possible.trailing_zeros() as usize;
                let value = self.ids[self.keys[i]];
                assert!(!injective || self.id == value);
                let boundary = possible.trailing_zeros() == self.active.trailing_zeros()
                    || possible.leading_zeros() == self.active.leading_zeros();
                (
                    3 + 2 * usize::from(!boundary) + usize::from(value == self.id),
                    (value == self.id).then_some(i),
                    i + usize::from(value <= self.id),
                )
            }
            _ => {
                assert!(!injective);
                return 7;
            }
        };
        assert_eq!(found, self.expected);
        assert_eq!(
            self.active & (!0u128 << next),
            self.active & (!0u128 << self.cut)
        );
        kind
    }

    fn both(self, table: &Precision, old: usize) -> usize {
        if self.active == 0 || self.keys.len() > 16 {
            return old;
        }
        let shift = table.first.shift();
        let z = twelve(self.id, table.first.origin, shift);
        let (lo, hi) = table.first.bounds(z);
        let byte = self.verdict(lo, hi, shift <= 1);
        let (fine, reads) = if byte == 2 || shift <= 1 {
            (byte, 0)
        } else {
            let (l, h, reads) = table.narrow(z, lo, hi);
            (self.verdict(l, h, shift <= 5), reads)
        };
        assert!(old < 2048 && byte >= 2 && fine >= 2);
        old | (byte << 11) | (fine << 14) | (reads << 17) | ((shift as usize) << 19)
    }
}
