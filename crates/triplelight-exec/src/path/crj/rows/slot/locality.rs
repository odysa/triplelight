//! Manual experiment on a single borrowed allocation per placement. Only
//! equivalence classes of cache-line membership leave this process.
use super::*;
use std::collections::BTreeMap;
use std::hint::black_box;
use std::ptr::from_ref;

const N: usize = 4096;
const LINE: usize = 128;
const ARMS: [(&str, SlotMode); 7] = [
    ("linked", SlotMode::Linked),
    ("minority", SlotMode::Minority),
    ("list", SlotMode::List { early: false }),
    ("bitmap", SlotMode::Bitmap { early: false }),
    ("exact", SlotMode::Prefix(SignRule::Exact)),
    ("list-exact", SlotMode::List { early: true }),
    ("bitmap-exact", SlotMode::Bitmap { early: true }),
];

fn pair(shape: &str, i: usize) -> usize {
    if shape == "spread" {
        if i % 4 == 3 { i / 4 + 1 } else { 0 }
    } else {
        i
    }
}

fn yes(shape: &str, id: usize) -> bool {
    match shape {
        "alternating" => id.is_multiple_of(2),
        "clustered" => id < N / 2,
        "spread" => id == 0,
        _ => unreachable!(),
    }
}

fn placement(rows: &[Row], table: &Table<Verdict>, shape: &str, width: usize) {
    let mut classes = BTreeMap::new();
    let mut rank = |addr: usize| {
        let next = classes.len();
        *classes.entry(addr / LINE).or_insert(next)
    };
    let layout: Vec<_> = rows
        .iter()
        .map(|row| {
            let start = from_ref(row).addr();
            [
                rank(start),
                rank(start + size_of::<Row>() - 1),
                rank(from_ref(&row[0]).addr()),
                rank(from_ref(&row[row.len() - 1]).addr()),
            ]
        })
        .collect();
    let answers: Vec<_> = (0..table.len() as u32)
        .map(|id| rank(from_ref(&table.get(id).yes).addr()))
        .collect();
    println!("LINE_MAP [\"{shape}\",{width},{LINE},{layout:?},{answers:?}]");
}

fn condition(rows: &[Row], table: &Table<Verdict>, disturbance: &[u64]) {
    // Both treatments touch the same objects first. Reading an unrelated
    // array afterwards perturbs locality without promising a cold cache.
    for row in rows {
        black_box((row[0], row[row.len() - 1]));
    }
    for id in 0..table.len() {
        black_box(table.answer(id as u32));
    }
    let mut sum = 0u64;
    for &sample in disturbance.iter().step_by(LINE / size_of::<u64>()) {
        sum = sum.rotate_left(1) ^ sample;
    }
    black_box(sum);
}

fn experiment(shape: &str, width: usize, disturbance: &[u64]) {
    let mut rows: Vec<_> = (0..N)
        .map(|i| {
            let id = pair(shape, i) as u64;
            let mut row = vec![TermId(i as u64); width];
            row[0] = TermId(id + 1);
            row[width - 1] = TermId(u64::MAX - 1 - id);
            row
        })
        .collect();
    let mut space = Space::new(None, 0, None).unwrap();
    let mut table = Table::new();
    let mut loan = Loan::group(
        &mut rows,
        (0, width - 1),
        &mut table,
        &mut space,
        &mut Meter::default(),
        SlotMode::Minority,
    )
    .unwrap();
    loan.seed(|id| Some(yes(shape, id)));
    let mut trials = Vec::new();
    for block in 0..2 * ARMS.len() {
        for p in 0..ARMS.len() {
            let position = if block.is_multiple_of(2) {
                p
            } else {
                ARMS.len() - 1 - p
            };
            let (name, mode) = ARMS[(position + block / 2) % ARMS.len()];
            for attempt in 0..2 {
                let stream = !(attempt + block).is_multiple_of(2);
                trials.push((mode, (block, name, stream)));
            }
        }
    }
    let mut first = true;
    loan.rehearse(
        &space,
        trials,
        |i| yes(shape, pair(shape, i)),
        |(_, _, stream), rows, table| {
            if first {
                placement(rows, table, shape, width);
                first = false;
            }
            condition(rows, table, if stream { disturbance } else { &[] });
        },
        |(block, name, stream), summary, ns| {
            println!("LINE_SAMPLE [{block},\"{name}\",{stream},{summary:?},{ns}]");
        },
    );
    drop(loan);
    for (i, row) in rows.into_iter().enumerate() {
        let id = pair(shape, i) as u64;
        assert_eq!(row[0], TermId(id + 1));
        assert_eq!(row[width - 1], TermId(u64::MAX - 1 - id));
    }
}

#[test]
#[ignore = "manual release-only locality diagnostics"]
fn compare_sign_indexes_on_the_same_allocations() {
    let disturbance: Vec<u64> = (0..(16 << 20) / size_of::<u64>())
        .map(|i| (i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15))
        .collect();
    for shape in ["alternating", "clustered", "spread"] {
        for width in [4, 64] {
            experiment(shape, width, &disturbance);
        }
    }
}
