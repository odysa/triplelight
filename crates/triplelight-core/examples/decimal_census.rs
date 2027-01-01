//! Independent i128 order and lexical round-trip check over decimal.tsv.
use std::io::BufRead;
use triplelight_core::value_id::signed;
use triplelight_rdf::{Term, vocab::xsd};

fn fixed(text: &str) -> i128 {
    let mut fields = text[1..].split('.');
    let whole = fields.next().unwrap().parse::<i128>().unwrap();
    let fraction = fields.next().unwrap_or("");
    assert!(fields.next().is_none() && fraction.len() <= 15);
    let units = if fraction.is_empty() {
        0
    } else {
        fraction.parse::<i128>().unwrap() * 10i128.pow(15 - fraction.len() as u32)
    };
    let magnitude = whole * 1_000_000_000_000_000 + units;
    if text.starts_with('-') {
        -magnitude
    } else {
        magnitude
    }
}

fn main() {
    let mut keys = Vec::with_capacity(16_654_393);
    let (mut distinct, mut rows, mut covered) = (0u64, 0u64, 0u64);
    for line in std::io::stdin().lock().lines() {
        let line = line.unwrap();
        let (count, text) = line.split_once('\t').unwrap();
        let n = count.parse::<u64>().unwrap();
        distinct += 1;
        rows += n;
        if let Some(id) = signed::encode(text) {
            let Some(Term::Literal(lit)) = signed::decode(id) else {
                panic!("invalid ID")
            };
            assert_eq!(lit.datatype(), xsd::DECIMAL);
            assert_eq!(lit.value(), text);
            let value = fixed(text);
            let whole = (value / 1_000_000_000_000_000) as i64;
            let base = i128::from(whole) * 1_000_000_000_000_000;
            assert_eq!(id < signed::cut(whole, false), value < base);
            assert_eq!(id < signed::cut(whole, true), value <= base);
            keys.push((id, value));
            covered += n;
        }
    }
    assert_eq!((distinct, rows), (16_654_393, 61_271_204));
    keys.sort_unstable_by_key(|x| x.0);
    for pair in keys.windows(2) {
        assert!(pair[0].0 < pair[1].0 && pair[0].1 <= pair[1].1);
    }
    println!(
        "distinct={distinct} encodable={} rows={rows} covered={covered}",
        keys.len()
    );
}
