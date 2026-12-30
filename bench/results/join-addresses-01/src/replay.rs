//! Independent query coordinates from wave848's raw SPO reference.
//! The solver sees no requested ranks or expected answers during build.
use crate::{Answer, PREDS, Solver};
use std::{
    collections::HashMap,
    io::{self, Write},
};

struct Case {
    rank: u64,
    expected: Option<(u64, u64, u32)>, // global PSO ordinal, inner ordinal, outer object ordinal
    status: &'static str,
}
#[derive(Default)]
pub struct Replay {
    items: Vec<Case>,
    cursor: usize,
}

impl Replay {
    pub fn load(p: usize, q: usize, ord: &HashMap<u64, u32>) -> Self {
        let mut items = Vec::new();
        for row in include_str!("../data/ranks.tsv").lines() {
            let columns = row.split_ascii_whitespace().collect::<Vec<_>>();
            assert!(columns[0] == "owner");
            let num = |i: usize| columns[i].parse::<u64>().unwrap();
            if num(1) == PREDS[p] && num(2) == PREDS[q] {
                let expected = if columns[4] == "end" {
                    None
                } else {
                    Some((num(4), num(7), ord[&num(6)]))
                };
                items.push(Case {
                    rank: num(3),
                    expected,
                    status: "unvisited",
                });
            }
        }
        assert!(items.windows(2).all(|w| w[0].rank < w[1].rank));
        assert!(items.len() >= 44);
        Self { items, cursor: 0 }
    }
    pub fn block(&mut self, solver: &Solver, d: usize, start: u64, slot: u64, whole: bool) {
        while let Some(c) = self.items.get_mut(self.cursor) {
            if c.rank >= start + solver.total[d] {
                break;
            }
            let (expected, j, key) = c.expected.unwrap();
            assert!(expected >= slot && expected < slot + solver.slots.len() as u64);
            c.status = match solver.locate(d, c.rank - start) {
                Answer::Fixed(i, inner, known) => {
                    assert_eq!((slot + i as u64, inner), (expected, j));
                    if let Some(g) = known {
                        assert_eq!(g, key);
                    }
                    match (whole, i == 0, solver.slots[i].head, known.is_some()) {
                        (true, _, _, true) => "whole-key",
                        (true, _, _, false) => "whole-pair",
                        (false, true, _, true) => "first-key",
                        (false, true, _, false) => "first-pair",
                        (false, false, true, true) => "head-key",
                        (false, false, true, false) => "head-pair",
                        (false, false, false, true) => "inside-key",
                        (false, false, false, false) => "inside-pair",
                    }
                }
                Answer::Ambiguous => {
                    assert!(!whole);
                    "ambiguous"
                }
                Answer::End => panic!("premature end"),
            };
            self.cursor += 1;
        }
    }
    pub fn write(
        &self,
        out: &mut impl Write,
        p: usize,
        t: usize,
        q: usize,
        total: u64,
    ) -> io::Result<()> {
        assert_eq!(self.cursor + 2, self.items.len());
        for e in &self.items {
            let status = if e.rank >= total {
                assert!(e.expected.is_none());
                "end"
            } else {
                assert_ne!(e.status, "unvisited");
                e.status
            };
            writeln!(out, "{}\t{t}\t{}\t{}\t{status}", PREDS[p], PREDS[q], e.rank)?;
        }
        Ok(())
    }
}
