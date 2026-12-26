#![allow(non_snake_case)]

use clap::Parser;
use std::fs;
use std::io::Write;
use packer_rs::solver::{solve, SolveConfig, SolveStrategy};

#[derive(Parser, Debug)]
#[command(name = "packer_rs", about = "Fast polygon packing solver")]
struct Args {
    inner_polygons: usize,
    inner_shape: String,
    container_shape: String,

    #[arg(long, default_value_t = 1000)]
    attempts: usize,

    #[arg(long, default_value_t = 1e-30)]
    tolerance: f64,

    #[arg(long, default_value_t = 0.0001)]
    finalstep: f64,

    #[arg(long)]
    time_limit: Option<f64>,

    #[arg(long)]
    solution_file: Option<String>,

    #[arg(long)]
    initial_positions: Option<String>,

    #[arg(long)]
    target_s: Option<f64>,

    #[arg(long, default_value = "hybrid", value_parser = SolveStrategy::parse_str)]
    strategy: SolveStrategy,
}

fn main() {
    let args = Args::parse();

    let initial_positions = if let Some(path) = &args.initial_positions {
        let contents = fs::read_to_string(path).expect("Failed to read initial positions file");
        let positions: Vec<f64> = serde_json::from_str(&contents).expect("Invalid JSON in initial positions");
        Some(positions)
    } else {
        None
    };

    let config = SolveConfig {
        inner_polygons: args.inner_polygons,
        inner_shape: args.inner_shape.clone(),
        container_shape: args.container_shape.clone(),
        attempts: args.attempts,
        tolerance: args.tolerance,
        finalstep: args.finalstep,
        time_limit: args.time_limit,
        initial_positions,
        target_s: args.target_s,
        seed_offset: None,
        strategy: args.strategy,
    };

    let result = solve(&config);

    if result.success {
        println!("Final side length: {}", result.final_metric);

        if let Some(path) = &args.solution_file {
            let payload = serde_json::json!({
                "S": result.best_s,
                "inner_token": result.inner_token,
                "container_token": result.container_token,
                "final_metric": result.final_metric,
                "N": result.values.len() / 3,
                "values": result.values,
            });
            match serde_json::to_string_pretty(&payload) {
                Ok(formatted) => match fs::File::create(path) {
                    Ok(mut f) => {
                        if let Err(err) = f.write_all(formatted.as_bytes()).and_then(|_| f.write_all(b"\n")) {
                            eprintln!("Failed to write solution file '{}': {}", path, err);
                            std::process::exit(1);
                        }
                    }
                    Err(err) => {
                        eprintln!("Failed to create solution file '{}': {}", path, err);
                        std::process::exit(1);
                    }
                },
                Err(err) => {
                    eprintln!("Failed to serialize solution JSON: {}", err);
                    std::process::exit(1);
                }
            }
        }
    } else {
        println!("No valid packing found.");
    }
}
