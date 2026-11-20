use rosu_pp::{mania::ManiaPerformance, Beatmap};
use std::{env, error::Error};

fn main() -> Result<(), Box<dyn Error>> {
    let mut args = env::args().skip(1);
    let path = args.next().ok_or("Expected an osu! chart path.")?;
    let rate: f64 = args.next().ok_or("Expected a clock rate.")?.parse()?;
    if !rate.is_finite() || !(0.5..=2.0).contains(&rate) {
        return Err("Expected a clock rate from 0.5 to 2.0.".into());
    }
    let map = Beatmap::from_path(path)?;
    let performance = ManiaPerformance::new(&map)
        .lazer(true)
        .clock_rate(rate)
        .accuracy(98.0)
        .checked_calculate()
        .map_err(|_| "Unsupported mania chart.")?;
    println!("{}", performance.pp);
    Ok(())
}
