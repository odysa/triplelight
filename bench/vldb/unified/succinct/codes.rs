//! Temporary direct lookups during construction. Only IDs already known
//! to belong to the supplied alphabet may be requested. The ordered map
//! remains the sole persisted representation.
use super::Alphabet;

pub(super) const MAX_SLOTS: usize = 1 << 20;

pub(super) enum Direct {
    Contiguous(u64),
    Slots { base: u64, positions: Vec<u32> },
}

impl Direct {
    pub(super) fn enabled(phase: &str) -> bool {
        std::env::var("TL_SUCCINCT_ASSEMBLY").is_ok_and(|p| p == "both" || p == phase)
    }

    pub(super) fn prepare(ids: &[u64]) -> Option<Self> {
        let base = *ids.first()?;
        let end = usize::try_from(ids.last()? - base).ok()?;
        if end == ids.len() - 1 {
            return Some(Self::Contiguous(base));
        }
        if end >= MAX_SLOTS || end >= 4 * ids.len() {
            return None;
        }
        let mut positions = vec![u32::MAX; end + 1];
        for (i, &id) in ids.iter().enumerate() {
            positions[(id - base) as usize] = i as u32;
        }
        Some(Self::Slots { base, positions })
    }

    pub(super) fn index(map: &Alphabet) -> Option<Self> {
        if let Alphabet::List(ids) = map {
            Self::prepare(ids)
        } else {
            None
        }
    }

    pub(super) fn get(&self, id: u64) -> usize {
        match self {
            Self::Contiguous(base) => (id - base) as usize,
            Self::Slots { base, positions } => {
                let value = positions[(id - base) as usize];
                debug_assert_ne!(value, u32::MAX);
                value as usize
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bounded_slots_with_high_base_and_gaps() {
        for base in [0, u64::MAX - 999] {
            for step in 1..=5 {
                let ids: Vec<_> = (0..200u64).map(|i| base + step * i).collect();
                if let Some(map) = Direct::prepare(&ids) {
                    assert!(step <= 4);
                    for (i, &id) in ids.iter().enumerate() {
                        assert_eq!(map.get(id), i);
                    }
                } else {
                    assert_eq!(step, 5);
                }
            }
        }
        assert!(Direct::prepare(&[]).is_none());
        assert!(Direct::prepare(&[0, u64::MAX]).is_none());
    }
}
