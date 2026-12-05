//! Bit-unpacking shared by every block layout's full decode (#192 scan bandwidth): a column of fixed-width values
//! unpacked at a time into a stack array.
use std::io::{self, ErrorKind};

/// Rows in a block at most.
pub(super) const MAX_ROWS: usize = 256;

fn invalid(message: &'static str) -> io::Error { io::Error::new(ErrorKind::InvalidData, message) }

/// The first `n` values of the `width`-bit column packed at byte `at`, each plus `base`, into `out[..n]`: column at a
/// time (#192 scan bandwidth). Each value is one unaligned load, a shift and a mask, in a loop the compiler can unroll.
/// Loads read up to 16 bytes past a value, so a column with that much of the block after it is read in place; the
/// block's last column is copied into a zero-padded stack buffer first. Fails if the column runs past the block or a
/// value overflows `base`. Shared by every layout's full decode.
#[inline]
pub(super) fn unpack_bits(bytes: &[u8], at: usize, width: u8, base: u64, n: usize, out: &mut [u64; MAX_ROWS]) -> io::Result<()> {
    let w = width as usize;
    if w == 0 {
        out[..n].fill(base);
        return Ok(());
    }
    let len = (n * w).div_ceil(8);
    if at + len > bytes.len() { return Err(invalid("block: column past the block")) }
    let over = match bytes.get(at..at + len + 16) {
        Some(src) => unpack_from(src, w, base, n, out),
        None => {
            let mut buf = [0u8; MAX_ROWS * 8 + 16];
            buf[..len].copy_from_slice(&bytes[at..at + len]);
            unpack_from(&buf[..len + 16], w, base, n, out)
        }
    };
    if over { return Err(invalid("block: ID overflow")) }
    Ok(())
}

/// `unpack_bits` over `src`, which holds the packed values plus at least 16 bytes; returns whether any value overflowed.
/// Dispatches on the width to a copy of the loop specialized for it, so shifts and masks are constants and eight
/// values unroll into straight-line code.
#[inline(always)]
fn unpack_from(src: &[u8], w: usize, base: u64, n: usize, out: &mut [u64; MAX_ROWS]) -> bool {
    macro_rules! widths {
        ($($w:literal)*) => { match w { $($w => unpack_w::<$w>(src, base, n, out),)* _ => unreachable!("width 1-64") } };
    }
    widths!(1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32
            33 34 35 36 37 38 39 40 41 42 43 44 45 46 47 48 49 50 51 52 53 54 55 56 57 58 59 60 61 62 63 64)
}

/// `unpack_from` for width `W`: groups of eight values (`W` bytes) with constant shifts, then the tail.
#[inline(always)]
fn unpack_w<const W: usize>(src: &[u8], base: u64, n: usize, out: &mut [u64; MAX_ROWS]) -> bool {
    let mask = u64::MAX >> (64 - W);
    let get = |bit: usize| -> u64 {
        if W <= 56 {
            (u64::from_le_bytes(src[bit / 8..bit / 8 + 8].try_into().unwrap()) >> (bit % 8)) & mask
        } else {
            ((u128::from_le_bytes(src[bit / 8..bit / 8 + 16].try_into().unwrap()) >> (bit % 8)) as u64) & mask
        }
    };
    let mut over = false;
    let full = n / 8 * 8;
    for (g, chunk) in out[..full].as_chunks_mut::<8>().0.iter_mut().enumerate() {
        let at = g * W * 8;
        for (j, v) in chunk.iter_mut().enumerate() {
            let (s, o) = base.overflowing_add(get(at + j * W));
            over |= o;
            *v = s;
        }
    }
    for (i, v) in out[full..n].iter_mut().enumerate() {
        let (s, o) = base.overflowing_add(get((full + i) * W));
        over |= o;
        *v = s;
    }
    over
}

