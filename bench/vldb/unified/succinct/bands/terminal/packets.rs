//! Compare scalar ordinals with packet decoding at aligned and
//! unaligned source windows and across partial codebook periods.
use super::super::forks::Walk;
use super::*;

#[test]
fn final_prefix_addresses_and_word_reuse_preserve_the_admission_bound() {
    let mut extra = 0;
    let mut sweep = 0;
    for k in [3usize, 7, 33, 69, 129, 257, 1025] {
        let mut values = vec![];
        let mut offsets = vec![];
        for i in 0..127 {
            offsets.push(values.len());
            let row = (0..k).filter(|&x| i % 31 == 0 || x == i % k || (x * 13 + i) % 109 < 3);
            values.extend(row.map(|x| x as u32));
        }
        offsets.push(values.len());
        for mode in [Terminal::First, Terminal::Last, Terminal::Force] {
            let book = Book::select(&values, k, 0, mode).unwrap();
            let marks = Bits::starts(values.len(), offsets[..127].iter().copied());
            let mut rel = Bands::assemble_clip(values.clone(), marks, k, book);
            for first in [0, 1, 15, 30, 31, 32, 60, 126] {
                for cap in [1, 7, 8, 9, 63, 64, 65, 511, 1024, 4096] {
                    let mut previous = None;
                    for (gather, walk) in [
                        (Gather::Direct, Walk::Recursive),
                        (Gather::Carry, Walk::Recursive),
                        (Gather::Carry, Walk::Held),
                        (Gather::Carry, Walk::Sweep),
                        (Gather::Carry, Walk::Priced),
                    ] {
                        let Head::Clipped(ref mut tail) = rel.head else {
                            unreachable!()
                        };
                        tail.gather = gather;
                        let mut w = Work::default();
                        let Some((rows, n, upper)) =
                            rel.fit_packet::<true>(first..127, cap, u64::MAX, walk, &mut w)
                        else {
                            assert!(offsets[first + 1] - offsets[first] > cap);
                            continue;
                        };
                        assert_eq!(offsets[rows.end] - offsets[first], n);
                        let before = w.read_bytes;
                        let mut packet = rel.load_packet(rows.clone(), n, walk, &mut w);
                        let charge = w.read_bytes - before;
                        assert!(charge <= upper);
                        if let Some(direct) = previous {
                            assert!(charge <= direct);
                            match walk {
                                Walk::Recursive => extra += direct - charge,
                                Walk::Sweep => sweep += direct - charge,
                                _ => assert_eq!(charge, direct),
                            }
                        }
                        previous = Some(charge);
                        for i in rows {
                            assert_eq!(
                                packet.group().map(|x| x as u32).collect::<Vec<_>>(),
                                values[offsets[i]..offsets[i + 1]]
                            );
                        }
                        assert!(packet.empty());
                    }
                }
            }
        }
    }
    assert!(extra > 0);
    assert!(sweep > 0);
}

#[test]
fn composed_high_forks_restore_the_clipped_packets_within_the_quoted_read_bill() {
    for k in [129usize, 143, 257, 313, 1025] {
        let mut values = vec![];
        let mut offsets = vec![];
        for i in 0..127 {
            offsets.push(values.len());
            let row = (0..k).filter(|&x| i % 31 == 0 || x == i % k || (x * 13 + i) % 109 < 3);
            values.extend(row.map(|x| x as u32));
        }
        offsets.push(values.len());
        let marks = Bits::starts(values.len(), offsets[..127].iter().copied());
        let rel = Bands::plan_marked(values.clone(), marks, k, Some(Terminal::Project)).1();
        assert!(rel.tree().unwrap().composed());
        for first in [0, 1, 15, 30, 31, 32, 60, 126] {
            for cap in [1, 7, 8, 9, 63, 64, 65, 511, 1024, 4096] {
                let mut w = Work::default();
                let Some((rows, n, upper)) =
                    rel.fit_packet::<true>(first..127, cap, u64::MAX, Walk::requested(), &mut w)
                else {
                    assert!(
                        Gather::requested() == Gather::Off
                            || offsets[first + 1] - offsets[first] > cap
                    );
                    continue;
                };
                assert!(Gather::requested() != Gather::Off);
                assert_eq!(offsets[rows.end] - offsets[first], n);
                let before = w.read_bytes;
                let mut packet = rel.load_packet(rows.clone(), n, Walk::requested(), &mut w);
                assert!(w.read_bytes - before <= upper);
                for i in rows {
                    assert_eq!(
                        packet.group().map(|x| x as u32).collect::<Vec<_>>(),
                        values[offsets[i]..offsets[i + 1]]
                    );
                }
                assert!(packet.empty());
            }
        }
    }
}
