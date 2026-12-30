#![forbid(unsafe_code)]
//! Three independent aliases of one RDF predicate, retaining bag multiplicity.
//! Counts use only the original PSO membership stream, never a Coarse image.
mod seg;

use seg::Frame;
use std::{
    env,
    io::{self, Write},
    path::Path,
};

const STRIPE: u64 = 24 << 20;

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}
fn check(condition: bool, reason: &'static str) -> io::Result<()> {
    if condition {
        Ok(())
    } else {
        Err(invalid(reason))
    }
}
fn add_product(dst: &mut u128, a: u64, b: u64) -> io::Result<()> {
    // A product of two u64 values fits u128. Check accumulator growth separately.
    *dst = dst
        .checked_add(u128::from(a) * u128::from(b))
        .ok_or_else(|| invalid("wide count overflow"))?;
    Ok(())
}

#[derive(Default)]
struct Degrees {
    distinct: u64,
    ones: u64,
    largest: u64,
    squares: u128,
}
impl Degrees {
    fn add(&mut self, degree: u64) -> io::Result<()> {
        check(degree > 0, "empty group")?;
        self.distinct += 1;
        self.ones += u64::from(degree == 1);
        self.largest = self.largest.max(degree);
        add_product(&mut self.squares, degree, degree)
    }
}

struct Receipt {
    predicate: u64,
    n: u64,
    g: u64,
    answer: u128,
    incoming: Degrees,
    outgoing: Degrees,
    stripes: u64,
}

// No endpoint axis is used to infer a degree. Count PSO labels again for
// each disjoint stripe. A counter cannot exceed the bounded frame length.
fn histogram(frame: &Frame<'_>, lo: u64, hi: u64) -> io::Result<Vec<u32>> {
    let size = (hi - lo) as usize;
    let mut counts = Vec::<u32>::new();
    counts.try_reserve_exact(size).map_err(io::Error::other)?;
    counts.resize(size, 0);
    let mut labels = frame.labels.cursor();
    let mut previous = 0;
    let mut nondecreasing = true;
    for _ in 0..frame.n {
        let label = labels.value()?;
        check(label < frame.g, "label outside object axis")?;
        nondecreasing &= label >= previous;
        previous = label;
        if (lo..hi).contains(&label) {
            counts[(label - lo) as usize] += 1
        }
    }
    labels.close()?;
    check(
        nondecreasing == frame.inverse.is_none(),
        "wrong inverse presence",
    )?;
    Ok(counts)
}

// The input must be a previously verified SEG. Check run boundaries and
// inverse structure independently, without relying on inverse values for
// the result. This does not re-prove the entire inverse permutation.
fn validate(
    frame: &Frame<'_>,
    counts: &[u32],
    ends: &mut seg::Cursor<'_>,
    inverse: &mut Option<seg::Cursor<'_>>,
    seen: &mut u64,
    incoming: &mut Degrees,
) -> io::Result<()> {
    for &count in counts {
        let degree = u64::from(count);
        incoming.add(degree)?;
        *seen += degree;
        check(
            *seen <= frame.n && ends.value()? == *seen,
            "PSO histogram disagrees with E",
        )?;
        if let Some(cursor) = inverse.as_mut() {
            let mut lower = 0;
            for _ in 0..count {
                let slot = cursor.value()?;
                check((lower..frame.n).contains(&slot), "inverse range or order")?;
                lower = slot + 1;
            }
        }
    }
    Ok(())
}

// Each edge in a subject run contributes its object's full indegree to
// exactly one stripe. Multiply that partial sum by the *whole* run length.
// Even a subject with no in-stripe edge is consumed before resetting.
fn fold_runs(frame: &Frame<'_>, counts: &[u32], lo: u64, receipt: &mut Receipt) -> io::Result<()> {
    let hi = lo + counts.len() as u64;
    let mut subjects = frame.subjects.cursor();
    let mut labels = frame.labels.cursor();
    let mut previous = None;
    let (mut degree, mut weight) = (0, 0);
    let finish = |result: &mut Receipt, degree: u64, weight: u64| -> io::Result<()> {
        if lo == 0 {
            result.outgoing.add(degree)?
        }
        check(weight <= frame.n, "run weight exceeds frame")?;
        add_product(&mut result.answer, degree, weight)
    };
    for _ in 0..frame.n {
        let subject = subjects.value()?;
        let label = labels.value()?;
        if let Some((s, y)) = previous {
            check((s, y) < (subject, label), "non-strict PSO")?;
            if s != subject {
                finish(receipt, degree, weight)?;
                degree = 0;
                weight = 0;
            }
        }
        previous = Some((subject, label));
        degree += 1;
        if (lo..hi).contains(&label) {
            weight += u64::from(counts[(label - lo) as usize])
        }
    }
    finish(receipt, degree, weight)?;
    subjects.close()?;
    labels.close()
}

fn count(frame: Frame<'_>, stripe: u64) -> io::Result<Receipt> {
    let mut result = Receipt {
        predicate: frame.predicate,
        n: frame.n,
        g: frame.g,
        answer: 0,
        incoming: Degrees::default(),
        outgoing: Degrees::default(),
        stripes: frame.g.div_ceil(stripe),
    };
    let mut ends = frame.ends.cursor();
    let mut inverse = frame.inverse.map(seg::Column::cursor);
    let mut seen = 0;
    let mut lo = 0;
    while lo < frame.g {
        let hi = (lo + stripe).min(frame.g);
        let counts = histogram(&frame, lo, hi)?;
        validate(
            &frame,
            &counts,
            &mut ends,
            &mut inverse,
            &mut seen,
            &mut result.incoming,
        )?;
        fold_runs(&frame, &counts, lo, &mut result)?;
        lo = hi;
    }
    ends.close()?;
    if let Some(cursor) = inverse {
        cursor.close()?
    }
    check(
        seen == frame.n && result.incoming.distinct == frame.g,
        "group coverage",
    )?;
    let max = u128::from(frame.n).pow(2);
    let dense = result.outgoing.distinct * frame.g == frame.n;
    check(
        result.answer >= result.incoming.squares.max(result.outgoing.squares)
            && result.answer <= max
            && (result.answer == max) == dense,
        "bag bounds",
    )?;
    Ok(result)
}

fn write(receipts: &[Receipt]) -> io::Result<()> {
    let mut truth = io::BufWriter::new(io::stdout().lock());
    let mut audit = io::BufWriter::new(io::stderr().lock());
    writeln!(truth, "predicate\tn\tg\tanswer")?;
    writeln!(
        audit,
        "predicate\tsubjects\tsingle_in\tsingle_out\tmax_in\tmax_out\tsum_in_sq\tsum_out_sq\tstripes"
    )?;
    for r in receipts {
        let a = &r.incoming;
        let b = &r.outgoing;
        writeln!(truth, "{}\t{}\t{}\t{}", r.predicate, r.n, r.g, r.answer)?;
        writeln!(
            audit,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            r.predicate,
            b.distinct,
            a.ones,
            b.ones,
            a.largest,
            b.largest,
            a.squares,
            b.squares,
            r.stripes
        )?;
    }
    audit.flush()?;
    truth.flush()
}

fn main() -> io::Result<()> {
    let mut args = env::args_os().skip(1);
    let source = args
        .next()
        .ok_or_else(|| invalid("usage: oracle graph.seg [stripe_groups]"))?;
    let stripe = match args.next() {
        Some(arg) => arg
            .to_str()
            .and_then(|s| s.parse().ok())
            .ok_or_else(|| invalid("stripe size"))?,
        None => STRIPE,
    };
    check(
        (1..=STRIPE).contains(&stripe) && args.next().is_none(),
        "stripe range or trailing arguments",
    )?;
    let mut receipts = Vec::new();
    seg::inspect(Path::new(&source), |frame| {
        receipts.try_reserve(1).map_err(io::Error::other)?;
        receipts.push(count(frame, stripe)?);
        Ok(())
    })?;
    write(&receipts)
}
