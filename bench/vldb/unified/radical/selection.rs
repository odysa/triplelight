//! Layout names shared by the standalone executable and comparison driver.
use crate::contract::Triple;
use crate::radical::{Cover, Relation, Routing, Shape};

enum Layout {
    Rules(Shape),
    Tiles(Cover),
}

pub fn parse(name: &str) -> Option<impl FnOnce(&[Triple]) -> Relation> {
    let (shape, mode) = name.split_once('-').unwrap_or((name, "mirrored"));
    let layout = match shape {
        "balanced" | "build" => Layout::Rules(Shape::Balanced),
        "local" => Layout::Rules(Shape::Local),
        "flat" => Layout::Rules(Shape::Flat),
        "runs" => Layout::Rules(Shape::Runs),
        "classes" => Layout::Tiles(Cover::Classes),
        "vertical" => Layout::Tiles(Cover::Vertical),
        "horizontal" => Layout::Tiles(Cover::Horizontal),
        "best" => Layout::Tiles(Cover::Best),
        "minimum" => Layout::Tiles(Cover::Minimum),
        _ => return None,
    };
    let mode = match mode {
        "mirrored" => Routing::Mirrored,
        "forward" => Routing::Forward,
        "reverse" => Routing::Reverse,
        _ => return None,
    };
    Some(move |rows: &[Triple]| match layout {
        Layout::Rules(shape) => Relation::routed(rows, shape, mode),
        Layout::Tiles(cover) => Relation::rectangles(rows, cover, mode),
    })
}
