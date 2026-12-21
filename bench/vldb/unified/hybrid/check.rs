//! Compile with the fiber feature flag and no dependencies.
#[path = "../contract.rs"]
pub mod contract;
#[path = "../operations.rs"]
pub mod operations;
#[path = "../succinct/mod.rs"]
pub mod succinct;
#[path = "../verify.rs"]
pub mod verify;
use succinct::hybrid::Fibers;

fn main() {
    assert_eq!(verify::verify::<Fibers<true>>(), 262);
    assert_eq!(verify::verify::<Fibers<false>>(), 262);
}
