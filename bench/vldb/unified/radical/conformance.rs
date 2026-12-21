//! Standalone conformance with the same independent fixture oracle as the controls.
#[path = "../contract.rs"]
pub mod contract;
#[path = "../operations.rs"]
pub mod operations;
#[path = "../verify.rs"]
pub mod verify;
#[path = "mod.rs"]
pub mod radical;

fn main() {
    assert_eq!(verify::verify::<radical::Relation>(), 262);
}
