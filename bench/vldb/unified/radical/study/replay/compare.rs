//! Compare complete ordered streams. Check physical monotonicity and
//! decoded monotonicity independently before matching each distinct key.
use super::{
    contract::{Order, Triple, Work},
    invalid, Index, Relation, ScanMethod, ORDERS,
};
use std::io::{self, BufRead};

#[derive(Clone, Copy, Debug)]
pub(super) struct OrderCheck {
    order: Order,
    physical: bool,
}

impl OrderCheck {
    pub fn parse(mode: &str) -> io::Result<Self> {
        let order = match mode {
            "spo" => ORDERS[0],
            "pos" | "native-pos" => ORDERS[3],
            "ops" | "native-ops" => ORDERS[5],
            _ => return Err(invalid("expected spo, pos, ops, native-pos or native-ops")),
        };
        Ok(Self {
            order,
            physical: mode.starts_with("native-"),
        })
    }
    pub fn spo(self) -> bool {
        self.order == ORDERS[0]
    }
    fn key(self, row: Triple) -> Triple {
        self.order.map(|i| row[i])
    }

    pub fn verify(
        self,
        db: &Relation,
        source: impl BufRead,
        n: usize,
        budget: usize,
    ) -> io::Result<()> {
        let mut expected = Input {
            source,
            route: self,
            prior: None,
            rows: 0,
        };
        let mut prior = None;
        let mut matched = 0usize;
        let mut result = Ok(());
        let mut work = Work::default();
        let mut accept = |row| {
            let key = self.key(row);
            result = if prior.is_some_and(|v| v >= key) {
                Err(invalid("non-increasing decoded stream"))
            } else {
                match expected.distinct() {
                    Ok(Some(wanted)) if wanted == key => {
                        prior = Some(key);
                        matched += 1;
                        Ok(())
                    }
                    Err(e) => Err(e),
                    _ => Err(invalid("ordered key mismatch")),
                }
            };
            result.is_ok()
        };
        let stats = if self.spo() {
            let scan = db
                .try_scan_spo(ScanMethod::Smaller, budget, &mut work, &mut accept)
                .ok_or_else(|| invalid("sweep refused"))?;
            Some(scan)
        } else {
            db.visit(self.order, &[], 0, None, &mut work, &mut accept);
            None
        };
        result?;
        if expected.distinct()?.is_some() || matched != n || work.decoded != n as u64 {
            return Err(invalid("incomplete stream comparison"));
        }
        let scratch = if let Some(s) = stats {
            if !s.complete || s.reserved_bytes > budget {
                return Err(invalid("incomplete sweep"));
            }
            s.reserved_bytes
        } else {
            if work.buffered != 0 || work.sorted != 0 {
                return Err(invalid("unexpected posting work"));
            }
            0
        };
        println!(
            "verified=1 source_rows={} distinct={} scratch={} read_bytes={} sorted={} buffered={}",
            expected.rows, matched, scratch, work.read_bytes, work.sorted, work.buffered
        );
        Ok(())
    }
}

struct Input<T> {
    source: T,
    route: OrderCheck,
    prior: Option<Triple>,
    rows: u64,
}
impl<T: BufRead> Input<T> {
    fn distinct(&mut self) -> io::Result<Option<Triple>> {
        while !self.source.fill_buf()?.is_empty() {
            let mut bytes = [0u8; 24];
            self.source.read_exact(&mut bytes)?;
            let row = std::array::from_fn(|i| {
                u64::from_le_bytes(bytes[8 * i..8 * i + 8].try_into().unwrap())
            });
            let key = if self.route.physical {
                row
            } else {
                self.route.key(row)
            };
            self.rows = self
                .rows
                .checked_add(1)
                .ok_or_else(|| invalid("input length overflow"))?;
            if self.prior.is_some_and(|prev| prev > key) {
                return Err(invalid("decreasing raw stream"));
            }
            if self.prior != Some(key) {
                self.prior = Some(key);
                return Ok(Some(key));
            }
        }
        Ok(None)
    }
}
