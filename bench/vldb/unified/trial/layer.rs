//! One factorized batch. Compare compressed rectangle counts and the
//! existence of a one-step path seen from each of its endpoints.
use crate::{
    adaptive::{Access, Expansion, Flow, Owners, Registry, Relation, Residency, Stored},
    contract::{Index, Work},
    invalid,
};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{collections::BTreeMap, fs, io, time::Instant};

type Ends = [BTreeMap<u64, u64>; 2];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Batch {
    predicate: u64,
    lanes: Vec<[Vec<u64>; 2]>,
    bounded: bool,
    access: String,
    expansion: String,
}

impl Batch {
    fn registry(&self) -> io::Result<Registry> {
        let access = match self.access.as_str() {
            "local" => Access::Local,
            "handles" => Access::Handles,
            "links" => Access::Links,
            "paid-80" => Access::Paid(80),
            _ => return Err(invalid("unknown strip access")),
        };
        let expansion = match self.expansion.as_str() {
            "neighbors" => Expansion::Neighbors,
            "split" => Expansion::Split,
            "density" => Expansion::Density,
            "exact" => Expansion::Exact,
            _ => return Err(invalid("unknown strip expansion")),
        };
        if access == Access::Handles
            && !matches!(expansion, Expansion::Exact | Expansion::Neighbors)
        {
            return Err(invalid("handles require exact or neighbor expansion"));
        }
        if matches!(access, Access::Links | Access::Paid(_)) && expansion != Expansion::Neighbors {
            return Err(invalid("incident links require neighbor expansion"));
        }
        if !(1..=64).contains(&self.lanes.len()) {
            return Err(invalid("expected one to 64 endpoint pairs"));
        }
        Ok(Registry::new(self.predicate, expansion, access))
    }

    fn masks(&self) -> Ends {
        let mut front = Ends::default();
        for (i, lane) in self.lanes.iter().enumerate() {
            for (terms, ids) in front.iter_mut().zip(lane) {
                for &id in ids {
                    *terms.entry(id).or_default() |= 1 << i;
                }
            }
        }
        front
    }

    fn counts(&self, db: &Relation, work: &mut Work) -> Vec<u64> {
        let mut totals = vec![0; self.lanes.len()];
        let Some(view) = db.rectangle(self.predicate, work) else {
            return totals;
        };
        let lanes = self
            .lanes
            .iter()
            .enumerate()
            .map(|(i, [left, right])| (i, left.as_slice(), right.as_slice()));
        let owners = Owners::new(lanes, work);
        let active = u64::MAX >> (64 - totals.len());
        let emit = |_, mut mask: u64, count| {
            while mask != 0 {
                totals[mask.trailing_zeros() as usize] += count;
                mask &= mask - 1;
            }
        };
        if self.bounded {
            owners.bounded(&view, active, [0, u64::MAX], None, work, emit);
        } else {
            owners.project(&view, true, view.can_sweep(), work, emit);
        }
        totals
    }
}

fn hits(found: &BTreeMap<u64, u64>, targets: &BTreeMap<u64, u64>) -> u64 {
    targets.iter().fold(0, |mask, (id, bits)| {
        mask | (bits & found.get(id).copied().unwrap_or_default())
    })
}

fn work(w: Work) -> Value {
    json!({"read_bytes":w.read_bytes,"decoded":w.decoded,"sorted":w.sorted,"buffered":w.buffered})
}

fn compare(db: Relation, batch: Batch) -> io::Result<Value> {
    let mut registry = batch.registry()?;
    let mut fold = Work::default();
    let now = Instant::now();
    let counts = batch.counts(&db, &mut fold);
    let fold_ns = now.elapsed().as_nanos();
    let yes = counts
        .iter()
        .enumerate()
        .fold(0u64, |m, (i, &n)| m | (u64::from(n > 0) << i));
    let mut prep = Work::default();
    let now = Instant::now();
    let front = batch.masks();
    let leaf: Stored = registry.store(db, &mut prep)?;
    let prepare_ns = now.elapsed().as_nanos();
    let mut step = Work::default();
    let mut flow = Flow::default();
    let mut out = Ends::default();
    let now = Instant::now();
    registry.expand(
        std::iter::once(&leaf),
        &front,
        &mut step,
        &mut flow,
        &mut out,
    )?;
    let masks = [hits(&out[0], &front[1]), hits(&out[1], &front[0])];
    let step_ns = now.elapsed().as_nanos();
    if masks != [yes; 2] {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "owner and frontier masks disagree",
        ));
    }
    let costs: Residency = registry.receipt();
    Ok(json!({
        "schema":"adaptive-layer-v1","counts":counts,"existence":masks,
        "fold":{"ns":fold_ns,"work":work(fold)},
        "prepare":{"ns":prepare_ns,"work":work(prep),"vertices":costs.vertices,
            "slots":costs.slots,"links":costs.links,"retained":costs.retained},
        "step":{"ns":step_ns,"work":work(step),"planes":flow.words,"emitted":costs.emitted,
            "out":[out[0].len(),out[1].len()]}
    }))
}

pub(super) fn run(args: &[String]) -> io::Result<()> {
    let batch = serde_json::from_slice(&fs::read(&args[3])?)?;
    let start = Instant::now();
    let db = Relation::open(&fs::read(&args[2])?)?;
    let open = start.elapsed().as_nanos();
    let mut receipt = compare(db, batch)?;
    receipt["open_ns"] = json!(open);
    println!("{receipt}");
    Ok(())
}
