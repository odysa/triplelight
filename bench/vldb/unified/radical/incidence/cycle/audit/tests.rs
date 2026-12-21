use super::*;
use crate::radical::packed::Image;

fn bytes(table: &Shortcuts) -> Vec<u8> {
    let mut bytes = Vec::new();
    for c in table.columns() {
        c.write(&mut bytes).unwrap();
    }
    bytes
}

fn same(image: &[u8], p: &Column, expected: bool) {
    let len = image.len() as u64;
    for check in [CycleCheck::Walk, CycleCheck::Rebuild] {
        let mut source = image;
        let mut input = Image::new(&mut source, len);
        let result = Shortcuts::read(&mut input, p, check).and_then(|_| input.finish());
        assert_eq!(result.is_ok(), expected, "{check:?}");
    }
}

fn cycles(sizes: &[usize]) -> Column {
    let n = sizes.iter().sum();
    // Deterministically interleave cycles, including their wraparound links.
    let mut order = (0..n).collect::<Vec<usize>>();
    for i in (1..n).rev() {
        order.swap(i, (157 * i + 71) % (i + 1));
    }
    let mut perm = vec![0; n];
    let mut at = 0;
    for &size in sizes {
        for i in 0..size {
            perm[order[at + i]] = order[at + (i + 1) % size] as u64;
        }
        at += size;
    }
    Column::new(&perm)
}

#[test]
fn short_cycles_and_non_bijections() {
    for n in 0..=5usize {
        let table = Shortcuts::build(&cycles(&vec![1; n])).unwrap();
        for mask in 0..(n + 1).pow(n as u32) {
            let mut value = mask;
            let values = (0..n)
                .map(|_| {
                    let slot = value % (n + 1);
                    value /= n + 1;
                    slot as u64
                })
                .collect::<Vec<_>>();
            let mut sorted = values.clone();
            sorted.sort_unstable();
            let expected = sorted.iter().copied().eq(0..n as u64);
            let perm = Column::new(&values);
            assert_eq!(Shortcuts::build(&perm).is_ok(), expected);
            assert_eq!(table.verify(&perm).is_ok(), expected);
        }
    }
    let perm = cycles(&[16, 16, 16]);
    let mut table = Shortcuts::build(&perm).unwrap();
    // A plausible but unnecessary link on a short cycle.
    table.marked = Column::new(&[1]);
    table.previous = Column::new(&[0]);
    same(&bytes(&table), &perm, false);
}

#[test]
fn every_single_bit_mutation_is_detected_even_in_padding_and_headers() {
    for lengths in [
        vec![],
        vec![17],
        vec![64],
        vec![16, 17, 32, 33, 63, 64, 65, 1],
    ] {
        let perm = cycles(&lengths);
        let table = Shortcuts::build(&perm).unwrap();
        let mut encoded = bytes(&table);
        same(&encoded, &perm, true);
        for i in 0..encoded.len() * 8 {
            encoded[i / 8] ^= 1 << (i % 8);
            same(&encoded, &perm, false);
            encoded[i / 8] ^= 1 << (i % 8);
        }
    }
}

#[test]
fn equal_values_in_a_wider_column_are_noncanonical() {
    let perm = cycles(&[17]);
    let mut table = Shortcuts::build(&perm).unwrap();
    let mask = table.marked.get(0, &mut Work::default());
    assert_eq!(table.marked.bytes(), 0);
    table.marked = Column::words(vec![mask]);
    assert_eq!(table.marked.get(0, &mut Work::default()), mask);
    same(&bytes(&table), &perm, false);
}

#[test]
fn all_cycles_across_two_word_boundaries_and_mixed_lengths() {
    for n in 1..=130 {
        let lengths = [1, 16, n, 17, 32, 33, n, 1];
        let perm = cycles(&lengths);
        let table = Shortcuts::build(&perm).unwrap();
        same(&bytes(&table), &perm, true);
        let info = table.receipt(CycleCheck::Walk);
        let wanted: usize = lengths
            .into_iter()
            .filter(|&k| k > STRIDE)
            .map(|k| k.div_ceil(STRIDE))
            .sum();
        assert_eq!(info.count, wanted);
        assert_eq!(info.workspace, 8 * perm.len().div_ceil(64) as u64);
        let base = table.receipt(CycleCheck::Rebuild);
        assert_eq!(
            base.workspace,
            2 * info.workspace + 8 * wanted as u64 + base.packed_bytes
        );
    }
}

#[cfg(feature = "footprint")]
#[test]
fn packed_accesses_are_one_per_slot_plus_directory_and_marked_links() {
    use crate::radical::diagnostics::count;
    for lengths in [
        vec![1; 100],
        vec![1, 17, 31, 32, 33, 16, 211, 7, 70],
        vec![4001],
    ] {
        let perm = cycles(&lengths);
        let table = Shortcuts::build(&perm).unwrap();
        let (ok, observed) = count(|| table.verify(&perm));
        ok.unwrap();
        let mut w = Work::default();
        for i in 0..perm.len() {
            perm.get(i, &mut w);
        }
        for i in 0..table.marked.len() {
            let mask = table.marked.get(i, &mut w);
            table.prefix.get(i, &mut w);
            for _ in 0..mask.count_ones() {
                table.marked.get(i, &mut w);
                table.prefix.get(i, &mut w);
            }
        }
        for i in 0..table.previous.len() {
            table.previous.get(i, &mut w);
        }
        assert_eq!(observed, w.read_bytes);
    }
}
