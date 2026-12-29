//! Time admission, preparation, scheduling and traversal separately.
use super::{
    Result, ensure, integer, invalid, open,
    reduce::Cycle,
    ring::{Plan, Ring},
};
use std::{io::Write, time::Instant};

struct Expansion {
    labels: u128,
    reader_bytes: usize,
}

fn expand(
    output: &mut impl Write,
    raw: &Cycle,
    ring: &Ring,
    plan: &Plan,
    expected: u128,
) -> Result<Expansion> {
    let mut delivered = 0;
    let actual = ring.each(plan, |labels| {
        raw.expand(labels, |row| {
            ensure(delivered < expected, "enumerated too many rows")?;
            for t in row {
                output.write_all(&t.to_le_bytes())?
            }
            delivered += 1;
            Ok(())
        })
    })?;
    ensure(
        actual.answer == expected && delivered == expected,
        "enumerated count mismatch",
    )?;
    Ok(Expansion {
        labels: actual.emitted_terms,
        reader_bytes: actual.tracked_bytes,
    })
}

pub fn execute(limits: crate::Limits, img: &str, q: [u64; 3], args: &[String]) -> Result<()> {
    let [name, axis, n, tail @ ..] = args else {
        return Err(invalid("expected MODE AXIS CALLS [LIMIT PATH]"));
    };
    let pivot = match axis.as_str() {
        "auto" => None,
        "x" => Some(0),
        "y" => Some(1),
        "z" => Some(2),
        _ => return Err(invalid("unknown pivot")),
    };
    let calls = integer(n)?;
    ensure(calls > 0, "missing calls")?;
    let limit = match tail {
        [] => None,
        [cap, file] if calls == 1 => Some((integer(cap)?, file)),
        _ => return Err(invalid("a bounded emission takes one call")),
    };
    let graph = open(img, limits)?;
    for i in 0..calls {
        let start = Instant::now();
        let raw = Cycle::prepare(&graph, q, pivot, limit.is_some())?;
        let ring = Ring::new(&raw.edges);
        let align = start.elapsed().as_nanos();
        let plan = ring.plan(name)?;
        let scheduled = start.elapsed().as_nanos();
        let w = ring.count(&plan)?;
        let queried = start.elapsed().as_nanos();
        let mut reader_bytes = w.tracked_bytes;
        let expansion = if let Some((cap, file)) = limit {
            ensure(w.answer <= cap as u128, "export exceeds row cap")?;
            let actual = crate::publish::commit(file, |output| {
                expand(output, &raw, &ring, &plan, w.answer)
            })?;
            reader_bytes = reader_bytes.max(actual.reader_bytes);
            Some((actual, start.elapsed().as_nanos() - queried))
        } else {
            None
        };
        let (nv, ne) = ring.size();
        let s = &raw.stats;
        let (a, inc, prod, vol) = (s.kept, s.incidences, s.products, s.volume);
        let (tag, cost, charge, lower, rounds) = (
            plan.variant,
            plan.cost,
            plan.charge,
            plan.lower,
            plan.rounds,
        );
        drop((raw, ring, plan));
        let elapsed = start.elapsed().as_nanos();
        if let Some((actual, ns)) = expansion {
            println!(
                "expand\tlabels={}\trows={}\tns={ns}\treader_bytes={}\tcount_reader_bytes={}",
                actual.labels, w.answer, actual.reader_bytes, w.tracked_bytes,
            );
        }
        println!(
            concat!(
                "ring\tmode={}\ttrial={}\taxis={}\tanswer={}\tmembers={}\tproducts={},{},{}",
                "\tvolume={}\tvertices={}\tedges={}\tvariant={}\twedges={}\tcharge={}\tlower={}",
                "\trounds={}\tcorrection={}\treader_bytes={}\talign_ns={}\tplan_ns={}\tvisit_ns={}\ttotal_ns={}"
            ),
            name,
            i,
            a,
            w.answer,
            inc,
            prod[0],
            prod[1],
            prod[2],
            vol,
            nv,
            ne,
            tag,
            cost,
            charge,
            lower,
            rounds,
            w.correction,
            reader_bytes,
            align,
            scheduled - align,
            queried - scheduled,
            elapsed
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::index::{Facts, Image};
    use std::io::{Cursor, ErrorKind};

    #[test]
    fn checked_bag_expansion_rejects_short_writes_and_count_drift() {
        let facts = Facts::from([(1, vec![(1, 1), (1, 2), (2, 1), (2, 2)])]);
        let image = Image::build(&facts, "forward").unwrap();
        let raw = Cycle::prepare(&image, [1; 3], Some(0), true).unwrap();
        let ring = Ring::new(&raw.edges);
        let plan = ring.plan("local").unwrap();
        let w = ring.count(&plan).unwrap();
        assert_eq!(w.answer, 8);

        let mut payload = Vec::new();
        let report = expand(&mut payload, &raw, &ring, &plan, 8).unwrap();
        assert_eq!(report.labels, 2);
        assert!(report.reader_bytes > w.tracked_bytes);
        assert_eq!(payload.len(), 8 * 24);
        payload.clear();
        assert!(expand(&mut payload, &raw, &ring, &plan, 7).is_err());
        assert_eq!(payload.len(), 7 * 24);
        assert!(expand(&mut std::io::sink(), &raw, &ring, &plan, 9).is_err());

        let mut short = Cursor::new([0u8; 25]);
        assert!(matches!(
            expand(&mut short, &raw, &ring, &plan, 8),
            Err(e) if e.kind() == ErrorKind::WriteZero
        ));
    }
}
