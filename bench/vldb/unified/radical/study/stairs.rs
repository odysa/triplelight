//! Self-contained checks and structural studies for the staircase arm.
#[path = "../../contract.rs"]
pub mod contract;
#[path = "stairs/frontier.rs"]
mod frontier;
#[path = "../../operations.rs"]
pub mod operations;
#[path = "../mod.rs"]
pub mod radical;
#[path = "../../verify.rs"]
pub mod verify;
use radical::stair::Staircase;

fn main() {
    match std::env::args().nth(1).as_deref() {
        Some("verify") => println!("common={}", verify::verify::<Staircase>()),
        Some("frontier") => frontier::run(false),
        Some("frontier-buffer") => frontier::run(true),
        _ => panic!("expected verify or frontier"),
    }
}
