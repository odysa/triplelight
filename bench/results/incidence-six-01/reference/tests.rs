use super::*;

fn bytes(rows: &[Row]) -> Vec<u8> {
    rows.iter()
        .flatten()
        .flat_map(|v| v.to_le_bytes())
        .collect()
}

fn exact(rows: &[Row], order: Order, cap: usize) -> Report {
    let mut want = rows.to_vec();
    for r in &mut want {
        r.swap(1, 2);
    }
    want.sort();
    let mut got = Vec::new();
    let stats = reorder(
        bytes(rows).as_slice(),
        &mut got,
        order,
        rows.len() as u64,
        cap,
    )
    .unwrap();
    assert_eq!(bytes(&want), got);
    assert_eq!(stats.rows as usize, rows.len());
    assert!(stats.peak <= cap * 16);
    stats
}

#[test]
fn both_orders_and_bounded_spill_match_global_sort() {
    let rows = [
        [1, 1, 255],
        [1, 1, 256],
        [1, 1, u64::MAX],
        [9, 1, 22],
        [9, 3, 22],
        [9, 7, 20],
        [9, 7, 99],
        [10, 8, 7],
        [u64::MAX, u64::MAX, 1],
    ];
    for order in [Order::Spo, Order::Osp] {
        for cap in [1, 2, 3, 4, 16] {
            let r = exact(&rows, order, cap);
            assert_eq!((r.groups, r.largest, r.ordered), (4, 4, 3));
            assert_eq!(r.spilled, u64::from(cap < 3) + u64::from(cap < 4));
            assert_eq!(r.disk, if cap < 4 { 64 } else { 0 });
        }
    }
}

#[test]
fn compaction_and_key_boundary() {
    let mut rows: Vec<_> = (1..=139).map(|i| [3, i, 1 + (37 * i) % 131]).collect();
    rows.extend((1..=10).map(|i| [4, i, i]));
    let r = exact(&rows, Order::Osp, 2);
    assert_eq!((r.spilled, r.largest, r.ordered), (2, 139, 1));
    assert_eq!(r.writes, (149 + 128) * 16);
    assert_eq!(r.disk, 256 * 16);
}

struct Fragments<'a>(&'a [u8], usize);
impl Read for Fragments<'_> {
    fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
        self.1 += 1;
        if self.1.is_multiple_of(8) {
            return Err(io::ErrorKind::Interrupted.into());
        }
        let n = data.len().min(self.1 % 97 + 1);
        self.0.read(&mut data[..n])
    }
}

#[test]
fn fragmented_pipe_inversion_at_block_boundary() {
    let n = BLOCK as u64 / 24;
    let mut rows: Vec<_> = (1..=n).map(|i| [1, 5, i + 1]).collect();
    rows.extend([[1, 6, 1], [2, 1, 1]]);
    let data = bytes(&rows);
    let mut output = Vec::new();
    let report = reorder(
        Fragments(&data, 0),
        &mut output,
        Order::Spo,
        n + 2,
        MAX_PAIRS,
    )
    .unwrap();
    assert_eq!(report.ordered, 1);
    let mut want = vec![[1, 1, 6]];
    want.extend((1..=n).map(|i| [1, i + 1, 5]));
    want.push([2, 1, 1]);
    assert_eq!(bytes(&want), output);

    rows[n as usize] = rows[n as usize - 1];
    assert!(
        reorder(
            bytes(&rows).as_slice(),
            io::sink(),
            Order::Spo,
            n + 2,
            MAX_PAIRS
        )
        .is_err()
    );
}

#[test]
fn malformed_and_wrong_counts() {
    exact(&[], Order::Spo, 3);
    for rows in [
        [[2, 2, 3], [2, 2, 3]],
        [[2, 2, 3], [2, 2, 2]],
        [[2, 2, 3], [2, 1, 9]],
        [[2, 2, 3], [1, 8, 9]],
        [[0, 1, 1], [1, 1, 1]],
        [[1, 0, 2], [1, 2, 3]],
        [[1, 1, 1], [1, 2, 0]],
    ] {
        assert!(reorder(bytes(&rows).as_slice(), io::sink(), Order::Osp, 2, 3).is_err());
    }
    let data = bytes(&[[2, 2, 3], [3, 4, 5]]);
    for n in 0..data.len() {
        assert!(reorder(&data[..n], io::sink(), Order::Spo, 2, 3).is_err());
    }
    for n in [0, 1, 3, u64::MAX] {
        assert!(reorder(&data[..], io::sink(), Order::Spo, n, 3).is_err());
    }
}

struct Bad(bool);
impl Read for Bad {
    fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
        Err(io::Error::other("read failure"))
    }
}
impl Write for Bad {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        Ok(if self.0 { data.len().min(3) } else { 0 })
    }
    fn flush(&mut self) -> io::Result<()> {
        Err(io::Error::other("flush failure"))
    }
}

#[test]
fn io_errors_are_terminal() {
    assert!(reorder(Bad(false), io::sink(), Order::Spo, 0, 4).is_err());
    let data = bytes(&[[1, 1, 1]]);
    for (flush, kind) in [
        (false, io::ErrorKind::WriteZero),
        (true, io::ErrorKind::Other),
    ] {
        let err = reorder(&data[..], Bad(flush), Order::Spo, 1, 4)
            .err()
            .unwrap();
        assert_eq!(err.kind(), kind);
    }
}
