//! Bit i-1 reuses the preceding displacement at slot i. The literal
//! index travels in the existing head. No rank directory is needed.
use super::{guard, Input};
use std::io;

#[derive(Default)]
pub(super) struct Links {
    bytes: Box<[u8]>,
    count: u16,
}

impl Links {
    pub(super) fn encode(ranks: &[u8], coalesced: bool) -> Self {
        if !coalesced {
            return Self::default();
        }
        let mut bits = vec![0u8; (ranks.len() - 1).div_ceil(8)];
        for (i, pair) in ranks.windows(2).enumerate() {
            if pair[0] == pair[1] {
                bits[i / 8] |= 1 << (i % 8);
            }
        }
        assert!(bits.iter().any(|&b| b != 0));
        let count = bits.iter().map(|b| b.count_ones() as u16).sum();
        Self {
            bytes: bits.into_boxed_slice(),
            count,
        }
    }

    pub(super) fn read(src: &mut Input, n: usize, enabled: bool) -> io::Result<Self> {
        if !enabled {
            return Ok(Self::default());
        }
        guard(n > 1)?;
        let bits = src.take((n - 1).div_ceil(8))?;
        let tail = (n - 1) % 8;
        let (mut count, mut last) = (0u16, 0u8);
        for &byte in bits {
            count += byte.count_ones() as u16;
            last = byte;
        }
        guard(count > 0 && (tail == 0 || last >> tail == 0))?;
        Ok(Self {
            bytes: bits.into(),
            count,
        })
    }

    pub(super) fn bytes(&self) -> &[u8] {
        &self.bytes
    }

    pub(super) fn copies(&self) -> usize {
        usize::from(self.count)
    }

    pub(super) fn copied(&self, i: usize) -> bool {
        i != 0 && !self.bytes.is_empty() && self.bytes[(i - 1) / 8] & (1 << ((i - 1) % 8)) != 0
    }

    /// Scatter backwards. The next unread literal cannot be past the
    /// output position. Requiring different adjacent literals makes
    /// every representation with the repeat flag canonical.
    pub(super) fn expand(&self, ranks: &mut [u8], mut literals: usize) -> io::Result<()> {
        if self.bytes.is_empty() {
            return Ok(());
        }
        let mut previous = None;
        let mut byte = 0;
        for i in (0..ranks.len()).rev() {
            if i + 1 < ranks.len() && (i + 2 == ranks.len() || i % 8 == 7) {
                byte = self.bytes[i / 8];
            }
            if i + 1 == ranks.len() || byte & (1 << (i % 8)) == 0 {
                literals -= 1;
                let rank = ranks[literals];
                guard(previous != Some(rank))?;
                previous = Some(rank);
            }
            ranks[i] = previous.unwrap();
        }
        debug_assert_eq!(literals, 0);
        Ok(())
    }
}
