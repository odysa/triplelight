use super::*;

fn reopen(mut bytes: &[u8], direct: &Column) -> io::Result<Grid> {
    let len = bytes.len() as u64;
    let mut input = Image::new(&mut bytes, len);
    let grid = Grid::read(&mut input, direct)?;
    input.finish()?;
    Ok(grid)
}

fn check(order: &[usize]) {
    let mut builder = Builder::new(order.len());
    for &i in order {
        builder.push(i);
    }
    let (source, grid) = builder.finish().unwrap();
    let mut body = Body::default();
    grid.register(&mut body);
    let mut bytes = vec![];
    body.write(&mut bytes).unwrap();
    let read = reopen(&bytes, &source).unwrap();
    let mut w = Work::default();
    for (j, &i) in order.iter().enumerate() {
        assert_eq!(grid.local(&source, j, &mut w), i);
        assert_eq!(grid.post(&source, i, &mut w), j);
        assert_eq!(read.local(&source, j, &mut w), i);
        assert_eq!(read.post(&source, i, &mut w), j);
    }
    assert_eq!(w.decoded, 0);
}

fn permute(first: usize, items: &mut [usize]) {
    if first == items.len() {
        check(items);
        return;
    }
    for i in first..items.len() {
        items.swap(i, first);
        permute(first + 1, items);
        items.swap(i, first);
    }
}

#[test]
fn every_permutation_through_seven() {
    for n in 0..=7 {
        permute(0, &mut (0..n).collect::<Vec<_>>());
    }
}

#[test]
fn row_and_column_residuals_cover_short_blocks_and_ragged_superblocks() {
    let mut seed = 0x172abc993a451eefu64;
    for n in [
        16, 17, 63, 64, 65, 127, 128, 129, 255, 256, 257, 509, 511, 512, 513, 1023, 1024, 1025,
        4095, 4096, 4097, 65535, 65536, 65537,
    ] {
        let mut order = (0..n).collect::<Vec<_>>();
        check(&order);
        order.reverse();
        check(&order);
        for i in (1..n).rev() {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            order.swap(i, (seed as usize) % (i + 1));
        }
        check(&order);
    }
}

#[test]
fn malformed_placements_decline_and_reopened_columns_are_verified() {
    for bad in [vec![0, 0, 2], vec![1, 1, 2], vec![0, 1, 99], vec![0; 65]] {
        let mut builder = Builder::new(bad.len());
        for v in bad {
            builder.push(v);
        }
        assert!(builder.finish().is_err());
    }
    let mut b = Builder::new(65);
    b.push(0);
    assert!(b.finish().is_err());

    let mut b = Builder::new(133);
    for j in 0..133 {
        b.push((11 * j) % 133);
    }
    let (direct, g) = b.finish().unwrap();
    let mut body = Body::default();
    g.register(&mut body);
    let mut bytes = Vec::new();
    body.write(&mut bytes).unwrap();
    for i in 0..bytes.len() {
        assert!(reopen(&bytes[..i], &direct).is_err());
    }
    // Change one destination residual without adjusting the other
    // occurrences in its local permutation.
    bytes[17] ^= 1;
    assert!(reopen(&bytes, &direct).is_err());
}
