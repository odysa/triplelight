//! Logical paired rounds and exact lifted decisions. No timing claims.
mod graphs;
mod staircases;
mod tapes;

fn main() {
    println!("{:?}", staircases::check());
    println!("{:?}", graphs::check());
    println!("{:?}", tapes::shared::check());
    tapes::shared::interleaved();
    graphs::previous_hit();
    for h in 0..=31 {
        graphs::distraction(h);
    }
    for h in 2..=256 {
        staircases::one_way(h);
    }
    println!("initial deletions, prior direct hit, shortest detours and early answers checked");
}

#[cfg(test)]
mod tests {
    #[test]
    fn shared_visible_rows_and_contiguous_twins() {
        super::tapes::shared::check();
        super::tapes::shared::interleaved();
    }

    #[test]
    fn through_four_paid_events_per_side() {
        super::staircases::check();
    }

    #[test]
    fn all_three_id_graphs_and_demand_subsets() {
        super::graphs::check();
    }

    #[test]
    fn delayed_demand_and_unbounded_failures() {
        super::graphs::previous_hit();
        for h in 0..=31 {
            super::graphs::distraction(h);
        }
        for h in 2..=256 {
            super::staircases::one_way(h);
        }
    }
}
