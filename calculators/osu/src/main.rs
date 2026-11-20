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
    let calculator = ManiaPerformance::new(&map).lazer(true).clock_rate(rate);
    let calculator = if let Some(judgements) = args.next() {
        let counts: Vec<u32> = judgements.split(',').map(str::parse).collect::<Result<_, _>>()?;
        let [n320, n300, n200, n100, n50, misses] = counts.as_slice() else {
            return Err("Expected six mania judgement counts.".into());
        };
        calculator.n320(*n320).n300(*n300).n200(*n200).n100(*n100).n50(*n50).misses(*misses)
    } else {
        return Err("Expected recorded mania judgement counts.".into());
    };
    let performance = calculator
        .checked_calculate()
        .map_err(|_| "Unsupported mania chart.")?;
    println!("{}", performance.pp);
    Ok(())
}
