//! One checkpoint for a private ordered prefix. Record offsets are
//! measured before decoding. Count only compatible partners, since a
//! fresh ring may have different hash collisions on the next pass.
use super::{changed, price::Observer};
use crate::MemoryBudget;
use std::{cell::Cell, io};

#[derive(Clone, Copy)]
enum Phase {
    Off,
    Search {
        left: usize,
        record: u64,
        offset: u64,
        prior: u64,
    },
    Found {
        record: u64,
        offset: u64,
        prior: u64,
        pair: (u64, u64),
    },
    Resume {
        left: u64,
        pair: (u64, u64),
    },
}

pub(super) struct Checkpoint {
    kept: Cell<usize>,
    phase: Cell<Phase>,
    observer: Option<Observer>,
    best: Cell<Option<Phase>>,
}

impl Checkpoint {
    pub(super) fn new(keep: Option<usize>, observer: Option<Observer>) -> Self {
        let initial = match keep {
            None => Phase::Off,
            Some(left) => Phase::Search {
                left,
                record: 0,
                offset: 0,
                prior: 0,
            },
        };
        Self {
            kept: Cell::new(keep.unwrap_or(0)),
            observer,
            best: Cell::new(None),
            phase: Cell::new(initial),
        }
    }

    pub(super) fn report(&self, budget: &MemoryBudget) {
        if let Some(observer) = &self.observer {
            observer.report(budget);
        }
    }

    pub(super) fn covered(&self) -> io::Result<usize> {
        self.position()?;
        Ok(self.kept.get())
    }

    pub(super) fn reset(&mut self) {
        self.kept.set(0);
        self.phase.set(Phase::Off);
    }

    /// The probe advances independently of the build. Missing the
    /// expected partner in the first resumed record is a storage error.
    pub(super) fn record(&self, record: u64, offset: u64) -> io::Result<()> {
        match self.phase.get() {
            Phase::Search { left, .. } => self.phase.set(Phase::Search {
                left,
                record,
                offset,
                prior: 0,
            }),
            Phase::Resume { .. } if record != 0 => return Err(changed()),
            _ => {}
        }
        Ok(())
    }

    /// A search delivers every row. A resume skips exactly the rows
    /// already kept from its first record and validates the next pair.
    pub(super) fn deliver(&self, pair: (u64, u64)) -> io::Result<bool> {
        let next = match self.phase.get() {
            Phase::Search {
                left: 0,
                record,
                offset,
                prior,
            } => {
                let point = Phase::Found {
                    record,
                    offset,
                    prior,
                    pair,
                };
                if let Some(observer) = &self.observer {
                    let (accepted, done) = observer.consider(offset, prior);
                    if let Some(covered) = accepted {
                        self.kept.set(covered);
                        self.best.set(Some(point));
                    }
                    if done {
                        self.best.get().ok_or_else(changed)?
                    } else {
                        Phase::Search {
                            left: 0,
                            record,
                            offset,
                            prior: prior + 1,
                        }
                    }
                } else {
                    point
                }
            }
            Phase::Search {
                left,
                record,
                offset,
                prior,
            } => Phase::Search {
                left: left - 1,
                record,
                offset,
                prior: prior + 1,
            },
            Phase::Resume {
                left: 0,
                pair: expected,
            } => {
                if pair != expected {
                    return Err(changed());
                }
                Phase::Off
            }
            Phase::Resume { left, pair } => {
                self.phase.set(Phase::Resume {
                    left: left - 1,
                    pair,
                });
                return Ok(false);
            }
            _ => return Ok(true),
        };
        self.phase.set(next);
        Ok(true)
    }

    pub(super) fn position(&self) -> io::Result<(u64, u64)> {
        match self.phase.get() {
            Phase::Off => Ok((0, 0)),
            Phase::Found { record, offset, .. } => Ok((record, offset)),
            _ => Err(changed()),
        }
    }

    /// Attribute only a successfully opened probe cursor.
    pub(super) fn opened(&self, budget: &MemoryBudget) {
        if let Phase::Found {
            record,
            offset,
            prior,
            pair,
        } = self.phase.get()
        {
            budget.use_checkpoint(self.kept.get(), record, offset, prior);
            self.phase.set(Phase::Resume { left: prior, pair });
        }
    }

    pub(super) fn complete(&self) -> io::Result<()> {
        match self.phase.get() {
            Phase::Off => Ok(()),
            _ => Err(changed()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pending() -> Checkpoint {
        let start = Checkpoint::new(Some(2), None);
        start.record(3, 81).unwrap();
        assert!(start.deliver((41, 9)).unwrap());
        start.record(4, 96).unwrap();
        assert!(start.deliver((44, 7)).unwrap());
        assert!(start.deliver((44, 19)).unwrap());
        start.record(5, 128).unwrap();
        assert_eq!(start.position().unwrap(), (4, 96));
        let budget = MemoryBudget::new(10).with_accounting();
        start.opened(&budget);
        assert_eq!(budget.report().unwrap().spill_checkpoint_matches, 1);
        assert!(!start.deliver((44, 7)).unwrap());
        start
    }

    #[test]
    fn verifies_the_missing_partner_in_the_first_restarted_record() {
        let ok = pending();
        assert!(ok.deliver((44, 19)).unwrap());
        ok.complete().unwrap();
        for mismatch in [(41, 19), (44, 7), (19, 44), (44, 20)] {
            assert!(pending().deliver(mismatch).is_err());
        }
        assert!(pending().record(1, 128).is_err());
        assert!(pending().complete().is_err());
        assert!(Checkpoint::new(Some(2), None).position().is_err());
    }
}
