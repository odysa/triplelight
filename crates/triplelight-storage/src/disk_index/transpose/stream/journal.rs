//! The six-scenario, read-only audit can optionally stream anonymous
//! frame geometry to stdout. Logical ranks arrive in completion order.
//! A real writer always has a single arm and never enters this path.
use super::{BORROW, CONTINUES, MIXED, Slot, invalid};
use std::io::{self, BufWriter, Stdout, Write};

const LIMIT: usize = 1 << 23;

pub(super) struct Journal(BufWriter<Stdout>);

pub(super) fn capture<const N: usize>(blocks: usize) -> io::Result<Option<Journal>> {
    if N == 1 {
        return Ok(None);
    }
    match std::env::var("TL_POS_AUDIT_FRAMES") {
        Err(std::env::VarError::NotPresent) => Ok(None),
        Ok(s) if s == "1" && N == 6 && blocks <= LIMIT => Ok(Some(Journal(
            BufWriter::with_capacity(64 << 10, io::stdout()),
        ))),
        _ => Err(invalid("unsupported POS audit frame capture")),
    }
}

fn word(id: u32, slot: Slot, keys: u16, donor: u16) -> io::Result<u64> {
    let choices = slot.packed >> 16;
    let continues = slot.packed & CONTINUES != 0;
    if id as usize >= LIMIT
        || !(27..=6171).contains(&slot.local())
        || !(1..=256).contains(&keys)
        || (donor != 0 && !(27..=12342).contains(&donor))
        || (id == 0 && continues)
        || (slot.packed & MIXED != 0) != (keys > 1)
        || (slot.packed & BORROW != 0) != (donor != 0)
        || (donor == 0 && choices != 0)
        || choices >= 32
    {
        return Err(invalid("POS audit frame cannot be represented"));
    }
    Ok(u64::from(id)
        | (u64::from(slot.local()) << 23)
        | (u64::from(keys - 1) << 36)
        | (u64::from(continues) << 44)
        | (u64::from(donor) << 45)
        | (choices << 59))
}

impl Journal {
    pub(super) fn append(&mut self, id: u32, slot: Slot, keys: u16, donor: u16) -> io::Result<()> {
        self.0
            .write_all(&word(id, slot, keys, donor)?.to_le_bytes())
    }

    pub(super) fn finish(mut self) -> io::Result<()> {
        self.0.flush()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_truncation_and_invalid_price_masks() {
        let local = Slot {
            packed: 27,
            ..Slot::default()
        };
        assert_eq!(word(0, local, 1, 0).unwrap(), 27 << 23);
        assert!(word(0, local, 0, 0).is_err());
        assert!(word(0, local, 1, 42).is_err());
        let id = LIMIT as u32 - 1;
        let mut slot = Slot {
            packed: 6171 | BORROW | MIXED | CONTINUES | (31 << 16),
            ..Slot::default()
        };
        let top = word(id, slot, 256, 12342).unwrap();
        assert_eq!(top as u32 & id, id);
        assert_eq!((top >> 23) & 8191, 6171);
        assert_eq!((top >> 36) & 511, 511);
        assert_eq!((top >> 45) & 16383, 12342);
        assert_eq!(top >> 59, 31);
        for bad in [
            (0, 256, 12342),
            (id + 1, 256, 12342),
            (id, 257, 12342),
            (id, 256, 12343),
            (id, 256, 26),
            (id, 256, 0),
        ] {
            assert!(word(bad.0, slot, bad.1, bad.2).is_err());
        }
        slot.packed += 1;
        assert!(word(id, slot, 256, 12342).is_err());
        slot.packed += (1 << 16) - 1;
        assert!(word(id, slot, 256, 12342).is_err());
    }
}
