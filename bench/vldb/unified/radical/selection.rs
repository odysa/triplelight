//! Layout names shared by the standalone executable and comparison driver.
use crate::radical::{Routing, Shape};

pub fn parse(name: &str) -> Option<(Shape, Routing)> {
    let (shape, mode) = name.split_once('-').unwrap_or((name, "mirrored"));
    let shape = match shape {
        "balanced" | "build" => Shape::Balanced,
        "local" => Shape::Local,
        "flat" => Shape::Flat,
        "runs" => Shape::Runs,
        _ => return None,
    };
    let mode = match mode {
        "mirrored" => Routing::Mirrored,
        "forward" => Routing::Forward,
        "reverse" => Routing::Reverse,
        _ => return None,
    };
    Some((shape, mode))
}
