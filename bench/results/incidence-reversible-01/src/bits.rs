const ONE: u64 = 0x0101010101010101;
const HIGH: u64 = ONE << 7;
const SMALL: [[u8; 8]; 256] = {
    let mut t = [[0; 8]; 256];
    let mut i = 1_u32;
    while i < 256 {
        let mut x = i;
        let mut j = 0;
        while x != 0 {
            t[i as usize][j] = x.trailing_zeros() as u8;
            x &= x - 1;
            j += 1;
        }
        i += 1;
    }
    t
};

#[inline(always)]
pub(super) fn in_word(mut x: u64, j: usize) -> usize {
    let word = x;
    x -= (x >> 1) & 0x5555555555555555;
    x = (x & 0x3333333333333333) + ((x >> 2) & 0x3333333333333333);
    x = (x + (x >> 4)) & 0x0f0f0f0f0f0f0f0f;
    let sums = x.wrapping_mul(ONE);
    let hit = (((sums | HIGH) - (j as u64 + 1) * ONE) & HIGH).trailing_zeros() as usize;
    let offset = hit - 7;
    let before = ((sums << 8) >> offset) as u8;
    offset + SMALL[((word >> offset) as u8) as usize][j - before as usize] as usize
}
