impl Trial<'_> {
    fn classify(self, codes: LaneCodes, bits: u64) -> usize {
        let base = self.measure(codes, bits);
        let class = match base % 8 {
            0 | 2 => 0,
            1 | 7 => {
                let lo = self.active.trailing_zeros() as usize;
                let hi = 127 - self.active.leading_zeros() as usize;
                let low = self.ids[self.keys[lo]];
                let high = self.ids[self.keys[hi]];
                if self.id < low || self.id > high {
                    1
                } else if self.id == low || self.id == high {
                    2
                } else if self.active.count_ones() == 2 {
                    3
                } else {
                    4
                }
            }
            _ => {
                let q = codes.code(self.id) as u8;
                let mut ranks = codes
                    .lanes
                    .to_le_bytes()
                    .into_iter()
                    .enumerate()
                    .filter(|(i, code)| self.active & (1 << i) != 0 && *code == q);
                let i = ranks.next().unwrap().0;
                assert!(ranks.next().is_none());
                5 + usize::from(i <= 10)
            }
        };
        base + 256 * class
    }
}
