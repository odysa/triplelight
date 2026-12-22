//! Static predecessor search for an axis of 1 through 16 distinct IDs.
//! Only the final selected rank dereferences an original ID during lookup.

const ONES: u128 = u128::MAX / 65535;
const HIGH: u128 = 32768 * ONES;

#[repr(C)]
struct Node {
    packed: [u8; 32],
    mask: u64,
}

fn sketch(id: u64, mut mask: u64) -> u16 {
    let (mut key, mut out) = (0u16, 1u16);
    while mask != 0 {
        let next = mask & mask.wrapping_neg();
        key |= u16::from(id & next != 0) * out;
        out <<= 1;
        mask &= mask - 1;
    }
    key
}

impl Node {
    fn build(ordered: &[u64]) -> Self {
        assert!((1..=16).contains(&ordered.len()));
        let mut mask = 0;
        for pair in ordered.windows(2) {
            assert!(pair[0] < pair[1]);
            mask |= 1u64 << (63 - (pair[0] ^ pair[1]).leading_zeros());
        }
        let mut packed = [0; 32];
        for (i, slot) in packed.chunks_exact_mut(2).enumerate() {
            let s = ordered.get(i).map_or(32767, |&k| sketch(k, mask));
            slot.copy_from_slice(&s.to_le_bytes());
        }
        Self { mask, packed }
    }

    fn at(&self, i: usize) -> u16 {
        u16::from_le_bytes(self.packed[2 * i..2 * i + 2].try_into().unwrap())
    }

    fn count_le(&self, z: u16, n: usize) -> usize {
        let q = HIGH | (u128::from(z) * ONES);
        self.packed
            .chunks_exact(16)
            .map(|part| {
                let values = u128::from_le_bytes(part.try_into().unwrap());
                ((q - values) & HIGH).count_ones() as usize
            })
            .sum::<usize>()
            .min(n)
    }

    fn find(&self, id: u64, n: usize, read: impl FnOnce(usize) -> u64) -> (Option<usize>, usize) {
        let z = sketch(id, self.mask);
        let p = self.count_le(z, n);
        let a = p.saturating_sub(1);
        let b = p.min(n - 1);
        let i = if (z ^ self.at(a)) <= (z ^ self.at(b)) {
            a
        } else {
            b
        };
        let x = read(i);
        if id == x {
            return (Some(i), i + 1);
        }
        let low = u64::MAX >> (x ^ id).leading_zeros();
        let suffix = (1u16 << (low & self.mask).count_ones()) - 1;
        let key = self.at(i);
        let cut = if id < x {
            let bottom = key & !suffix;
            if bottom == 0 {
                0
            } else {
                self.count_le(bottom - 1, n)
            }
        } else {
            self.count_le(key | suffix, n)
        };
        (None, cut)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check(node: &Node, keys: &[u64], x: u64) {
        let mut touches = 0;
        let n = keys.len();
        let got = node.find(x, n, |i| {
            touches += 1;
            keys[i]
        });
        assert_eq!(touches, 1);
        let cut = keys.partition_point(|&k| k <= x);
        let hit = keys.binary_search(&x).ok();
        assert_eq!(got, (hit, cut), "{keys:?} x={x}");
        let all = (1u32 << n) - 1;
        let equal = hit.map_or(0, |i| 1u32 << i);
        for live in [0, all, all & !equal, all & (x as u32)] {
            let next = live & (u32::MAX << got.1);
            let active_hit = got.0.filter(|i| live >> i & 1 == 1);
            for (i, &k) in keys.iter().enumerate() {
                let active = live >> i & 1 == 1;
                assert_eq!(active_hit == Some(i), active && k == x);
                assert_eq!(next >> i & 1 == 1, active && k > x);
            }
        }
    }

    #[test]
    fn small_universe() {
        assert_eq!(std::mem::size_of::<Node>(), 40);
        let mut calls = 0;
        for subset in 1..(1 << 13) {
            let keys: Vec<u64> = (0..13)
                .filter(|i| (1 << i) & subset != 0)
                .map(|i| i * 2 + 1)
                .collect();
            let node = Node::build(&keys);
            for x in 0..27 {
                check(&node, &keys, x);
                calls += 1;
            }
        }
        assert_eq!(calls, 221_157);
    }

    #[test]
    fn boundary() {
        for top in [14, 60, 63] {
            // A chain exercises all 15 branch positions and a maximal sketch.
            let mut keys = vec![0];
            for bit in (top - 14..=top).rev() {
                keys.push(keys.last().unwrap() | (1u64 << bit));
            }
            let node = Node::build(&keys);
            assert_eq!(node.mask.count_ones(), 15);
            assert_eq!(node.at(15), 32767);
            for &k in &keys {
                check(&node, &keys, k);
                for bit in 0..64 {
                    check(&node, &keys, k ^ (1 << bit));
                }
            }
        }
    }

    #[test]
    fn random_and_clusters() {
        let mut seed = 30_755_197u64;
        let mut sample = || {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            seed
        };
        for i in 0..8192 {
            let n = i % 16 + 1;
            let lo = sample() & !65535;
            let mask = if (i / 16) % 2 == 0 { 65535 } else { u64::MAX };
            let mut keys: Vec<_> = (0..n).map(|_| lo ^ (sample() & mask)).collect();
            if n >= 3 && i % 3 == 0 {
                keys[1] = u64::MAX;
                keys[0] = 0;
            }
            keys.sort_unstable();
            keys.dedup();
            let node = Node::build(&keys);
            for &k in &keys {
                for x in [
                    k,
                    k.saturating_add(1),
                    k.saturating_sub(1),
                    sample(),
                    lo ^ (sample() & mask),
                ] {
                    check(&node, &keys, x);
                }
            }
        }
    }
}
