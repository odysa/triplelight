mod contract;
mod operations;
mod permutations;
mod verify;

#[test]
fn compare_independent_orders() {
    use permutations::Copies;
    assert_eq!(verify::verify::<Copies<1>>(), 262);
    assert_eq!(verify::verify::<Copies<3>>(), 262);
    assert_eq!(verify::verify::<Copies<6>>(), 262);
}

#[test]
fn malformed_controls() {
    use contract::Index;
    use permutations::Copies;
    let index = Copies::<6>::build(&[[0, 0, 0], [u64::MAX; 3]]);
    let mut data = Vec::new();
    index.write(&mut data).unwrap();
    assert!(Copies::<3>::open(&data).is_err());
    for i in 0..data.len() {
        assert!(Copies::<6>::open(&data[..i]).is_err());
    }
    data.push(0);
    assert!(Copies::<6>::open(&data).is_err());
}

#[test]
fn synthesized_seek_is_charged() {
    use contract::{Index, Work};
    use permutations::Copies;
    let rows: Vec<_> = (0..4096).map(|i| [i, i % 5, 7]).collect();
    let exercise = |one: bool| {
        let mut work = Work::default();
        let pos = [2, 1, 0];
        let answer = if one {
            Copies::<1>::build(&rows).seek(pos, &[7], 0, &mut work)
        } else {
            Copies::<6>::build(&rows).seek(pos, &[7], 0, &mut work)
        };
        assert_eq!(answer, Some([0, 0, 7]));
        work
    };
    let single = exercise(true);
    let six = exercise(false);
    const { assert!(Copies::<1>::METERED && Copies::<6>::METERED) };
    assert_eq!(single.buffered, 4096);
    assert_eq!(single.sorted, 4096);
    assert_eq!((six.sorted, six.buffered, six.decoded), (0, 0, 1));
    assert!(single.read_bytes > six.read_bytes);
}
