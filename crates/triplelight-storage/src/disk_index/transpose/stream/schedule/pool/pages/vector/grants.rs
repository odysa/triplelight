//! The vector writer never exchanges pages. Reuse the gather histogram
//! for 31 occupancy masks and a 31-bit unavailable-word mask per width.
use super::super::{NONE, PAGES, invalid};
use super::{Emitter, Mode};
use std::io;

const WORDS: usize = PAGES / 16;
const _: () = assert!(PAGES == 496 && WORDS == 31);
const LEVELS: usize = 4;
const USED: usize = WORDS + 2 * LEVELS;
const VALID: u32 = (1 << WORDS) - 1;

/// For each width return one bit per aligned start whose entire interval is free.
fn starts(occupied: u16) -> [u16; LEVELS] {
    let single = !occupied;
    let pair = single & (single >> 1);
    let quad = pair & (pair >> 2);
    let octet = quad & (quad >> 4);
    [single, pair & 0x5555, quad & 0x1111, octet & 0x0101]
}

fn refresh(state: &mut [u16; PAGES], word: usize) {
    let bit = 1 << (word % 16);
    for (level, open) in starts(state[word]).into_iter().enumerate() {
        let busy = &mut state[WORDS + 2 * level + word / 16];
        if open == 0 {
            *busy |= bit;
        } else {
            *busy &= !bit;
        }
    }
}

fn first(state: &[u16; PAGES], level: usize) -> io::Result<usize> {
    for width in (0..=level).rev() {
        let i = WORDS + 2 * width;
        let full = u32::from(state[i]) | u32::from(state[i + 1]) << 16;
        let eligible = VALID & !full;
        if eligible != 0 {
            let word = eligible.trailing_zeros() as usize;
            let candidates = starts(state[word])[width];
            if candidates == 0 {
                return Err(invalid("stale POS extent summary"));
            }
            return Ok(16 * word + candidates.trailing_zeros() as usize);
        }
    }
    Err(invalid("exhausted POS extent map"))
}

impl Emitter {
    pub(in super::super) fn mapped(&self) -> bool {
        matches!(self.mode, Mode::First | Mode::Dyadic | Mode::Deferred)
    }

    pub(in super::super) fn claim(&self, state: &mut [u16; PAGES], last: u16) -> io::Result<u16> {
        let next = usize::from(last) + 1;
        let page = if next < PAGES && state[next / 16] & (1 << (next % 16)) == 0 {
            next
        } else {
            // Protect the beginning of a span against interleaved, one-page
            // prefixes by delaying the dyadic preference until its first miss.
            let narrow = self.mode == Mode::First || self.mode == Mode::Deferred && last == NONE;
            first(state, if narrow { 0 } else { LEVELS - 1 })?
        };
        state[page / 16] |= 1 << (page % 16);
        refresh(state, page / 16);
        Ok(page as u16)
    }

    pub(in super::super) fn release(state: &mut [u16; PAGES], page: u16) -> io::Result<()> {
        let p = usize::from(page);
        let bit = 1 << (p % 16);
        if p >= PAGES || state[p / 16] & bit == 0 {
            return Err(invalid("unexpected POS extent release"));
        }
        state[p / 16] &= !bit;
        refresh(state, p / 16);
        Ok(())
    }

    pub(in super::super) fn check(state: &[u16; PAGES]) -> io::Result<()> {
        if state[..USED].iter().any(|&word| word != 0) {
            return Err(invalid("unfinished POS extent map"));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_mask_agrees_with_aligned_free_ranges() {
        for mask in 0..=u16::MAX {
            for (i, actual) in starts(mask).into_iter().enumerate() {
                let width = 1 << i;
                let expected = (0..16)
                    .step_by(width)
                    .filter(|&p| (p..p + width).all(|j| mask & (1 << j) == 0))
                    .fold(0, |m, p| m | (1 << p));
                assert_eq!(actual, expected);
            }
        }
    }

    #[test]
    fn every_page_available_and_no_double_grant_or_double_return() {
        for mode in [Mode::First, Mode::Dyadic, Mode::Deferred] {
            let writer = Emitter {
                mode,
                stats: Default::default(),
            };
            let mut state = [0; PAGES];
            let mut allocated = [false; PAGES];
            for _ in 0..PAGES {
                let p = writer.claim(&mut state, NONE).unwrap();
                assert!(!std::mem::replace(&mut allocated[usize::from(p)], true));
            }
            assert!(writer.claim(&mut state, NONE).is_err());
            assert!(Emitter::check(&state).is_err());
            for j in 0..PAGES {
                let p = (j * 149 % PAGES) as u16;
                Emitter::release(&mut state, p).unwrap();
                assert!(Emitter::release(&mut state, p).is_err());
                assert_eq!(writer.claim(&mut state, NONE).unwrap(), p);
            }
            for p in 0..PAGES {
                Emitter::release(&mut state, p as u16).unwrap();
            }
            Emitter::check(&state).unwrap();
        }
    }
}
