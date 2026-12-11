use clap::{Parser, Subcommand};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use packer_rs::solver::{self, SolveConfig};
use packer_rs::worker::{autostart, config, CoordinatorClient, WorkAssignment};

static RUNNING: AtomicBool = AtomicBool::new(true);
static CONSOLE_BROKEN: AtomicBool = AtomicBool::new(false);
static LOG_MUTEX: OnceLock<Mutex<()>> = OnceLock::new();
const MAX_LOG_BYTES: u64 = 2 * 1024 * 1024;

pub fn append_log_line_rotating(log_path: &Path, line: &str, max_bytes: u64) {
    let lock = LOG_MUTEX.get_or_init(|| Mutex::new(()));
    let _guard = lock.lock().ok();
    if let Ok(meta) = std::fs::metadata(log_path) {
        if meta.len() >= max_bytes {
            let mut backup_os = log_path.as_os_str().to_os_string();
            backup_os.push(".1");
            let backup_path = PathBuf::from(backup_os);
            let _ = std::fs::rename(log_path, &backup_path);
        }
    }
    if let Ok(mut file) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(log_path)
    {
        let secs = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let _ = writeln!(file, "[{}] {}", secs, line);
    }
}

fn log_worker_line(is_err: bool, msg: &str) {
    append_log_line_rotating(&config::default_log_path(), msg, MAX_LOG_BYTES);
    if CONSOLE_BROKEN.load(Ordering::Relaxed) {
        return;
    }
    let write_res = if is_err {
        let mut stderr = std::io::stderr().lock();
        writeln!(stderr, "{}", msg)
    } else {
        let mut stdout = std::io::stdout().lock();
        writeln!(stdout, "{}", msg)
    };
    if write_res.is_err() {
        CONSOLE_BROKEN.store(true, Ordering::Relaxed);
    }
}

pub fn is_auth_error(err: &str) -> bool {
    err.contains("HTTP 401") || err.contains("HTTP 403")
}

#[derive(Parser, Debug, Clone, PartialEq, Eq)]
#[command(
    name = "shape-packing-worker",
    version,
    about = "Volunteer crunch worker for distributed shape packing optimization",
    long_about = "A standalone, high-performance volunteer crunch node that leases packing problems from the central coordinator, searches for tighter packings, and submits verified solutions."
)]
pub struct Cli {
    /// Coordinator server URL (e.g. https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net or http://localhost:8000)
    #[arg(short = 's', long = "server")]
    pub server: Option<String>,

    /// Contributor username
    #[arg(short = 'u', long = "username")]
    pub username: Option<String>,

    /// Number of worker threads/cores to utilize
    #[arg(short = 'c', long = "cores")]
    pub cores: Option<usize>,

    /// Threading mode: 'per_problem' (all cores on one problem) or 'per_thread' (one problem per thread)
    #[arg(long = "thread-mode", value_parser = config::ThreadMode::parse_str)]
    pub thread_mode: Option<config::ThreadMode>,

    /// Optional problem tier filter ('all', 'benchmark', or 'frontier')
    #[arg(long = "tier")]
    pub tier: Option<String>,

    /// Optional shape family filter (e.g. '8_in_9', 'circle_in_semicircle')
    #[arg(long = "family")]
    pub family: Option<String>,

    /// Path to custom worker configuration file
    #[arg(long = "config")]
    pub config: Option<PathBuf>,

    /// Run non-interactively without prompting (use defaults or environment)
    #[arg(long = "no-interactive")]
    pub no_interactive: bool,

    #[command(subcommand)]
    pub command: Option<Commands>,
}

#[derive(Subcommand, Debug, Clone, PartialEq, Eq)]
pub enum Commands {
    /// Manage operating system autostart configuration
    Autostart {
        #[command(subcommand)]
        action: AutostartAction,
    },
    /// Open the worker configuration file in your default editor
    Edit,
    /// Reset configuration and re-run interactive setup wizard
    Reconfigure,
}

#[derive(Subcommand, Debug, Clone, PartialEq, Eq)]
pub enum AutostartAction {
    /// Enable worker autostart on system boot
    Enable,
    /// Disable worker autostart on system boot
    Disable,
    /// Show current worker autostart status
    Status,
}

/// Executes the requested autostart action and prints status messages.
pub fn handle_autostart_action(action: &AutostartAction) -> Result<(), String> {
    match action {
        AutostartAction::Enable => {
            autostart::enable_autostart()?;
            println!("[AUTOSTART] Successfully enabled worker autostart.");
            println!("[AUTOSTART] Runtime logs will be written to: {}", config::default_log_path().display());
            Ok(())
        }
        AutostartAction::Disable => {
            autostart::disable_autostart()?;
            println!("[AUTOSTART] Successfully disabled worker autostart.");
            Ok(())
        }
        AutostartAction::Status => {
            let status = autostart::autostart_status()?;
            println!(
                "[AUTOSTART] Status: {}",
                if status.enabled {
                    "ENABLED"
                } else {
                    "DISABLED"
                }
            );
            if let Some(target) = status.target_path {
                println!("[AUTOSTART] Target path: {}", target);
            }
            println!("[AUTOSTART] Log path: {}", config::default_log_path().display());
            Ok(())
        }
    }
}

/// Opens the worker configuration file in the user's text editor.
pub fn handle_edit_command(custom_config_path: Option<&Path>) -> Result<(), String> {
    let path = custom_config_path
        .map(|p| p.to_path_buf())
        .unwrap_or_else(config::default_config_path);

    if !path.exists() {
        let default_cfg = config::WorkerConfig::default();
        config::save(Some(&path), &default_cfg)?;
        println!(
            "[CONFIG] No configuration found. Initialized default configuration at {}",
            path.display()
        );
    }

    println!("[CONFIG] Opening configuration file: {}", path.display());
    open_in_editor(&path)
}

/// Cross-platform helper to launch text editor for a configuration file.
pub fn open_in_editor(path: &Path) -> Result<(), String> {
    if let Some(editor) = std::env::var_os("VISUAL").or_else(|| std::env::var_os("EDITOR")) {
        let editor_str = editor.to_string_lossy().to_string();
        let parts: Vec<&str> = editor_str.split_whitespace().collect();
        if !parts.is_empty() {
            let mut cmd = std::process::Command::new(parts[0]);
            for arg in &parts[1..] {
                cmd.arg(arg);
            }
            cmd.arg(path);
            if let Ok(mut child) = cmd.spawn() {
                let _ = child.wait();
                return Ok(());
            }
        }
    }

    #[cfg(windows)]
    {
        if let Ok(mut child) = std::process::Command::new("notepad.exe").arg(path).spawn() {
            let _ = child.wait();
            return Ok(());
        }
        let _ = std::process::Command::new("rundll32.exe")
            .arg("url.dll,FileProtocolHandler")
            .arg(path)
            .status();
        Ok(())
    }

    #[cfg(target_os = "macos")]
    {
        if let Ok(mut child) = std::process::Command::new("open").arg(path).spawn() {
            let _ = child.wait();
            return Ok(());
        }
        Ok(())
    }

    #[cfg(not(any(windows, target_os = "macos")))]
    {
        for cmd in &["nano", "vi", "xdg-open"] {
            if let Ok(mut child) = std::process::Command::new(cmd).arg(path).spawn() {
                let _ = child.wait();
                return Ok(());
            }
        }
        println!("[CONFIG] Please edit the configuration file manually at: {}", path.display());
        Ok(())
    }
}

/// Internal helper for reconfigure command supporting mock reader and writer for testing.
pub fn handle_reconfigure_internal<R: std::io::BufRead, W: std::io::Write>(
    custom_config_path: Option<&Path>,
    cli_server: Option<String>,
    cli_username: Option<String>,
    cli_cores: Option<usize>,
    no_interactive: bool,
    reader: &mut R,
    writer: &mut W,
) -> Result<config::WorkerConfig, String> {
    let path = custom_config_path
        .map(|p| p.to_path_buf())
        .unwrap_or_else(config::default_config_path);

    if path.exists() {
        std::fs::remove_file(&path)
            .map_err(|e| format!("Failed to delete existing config file {}: {}", path.display(), e))?;
        writeln!(writer, "[CONFIG] Deleted existing configuration at {}", path.display())
            .map_err(|e| e.to_string())?;
    } else {
        writeln!(writer, "[CONFIG] No existing configuration file found at {}", path.display())
            .map_err(|e| e.to_string())?;
    }

    let new_cfg = config::resolve_interactive_internal(
        cli_server,
        cli_username,
        cli_cores,
        no_interactive,
        Some(&path),
        reader,
        writer,
    )?;

    if !path.exists() {
        config::save(Some(&path), &new_cfg)?;
    }

    writeln!(
        writer,
        "[CONFIG] Configuration successfully saved to {}:\n  Coordinator URL: {}\n  Username: {}\n  Cores: {}",
        path.display(),
        new_cfg.server_url,
        new_cfg.username,
        new_cfg.cores
    )
    .map_err(|e| e.to_string())?;

    Ok(new_cfg)
}

/// Deletes existing configuration file and runs the interactive setup wizard.
pub fn handle_reconfigure_command(
    custom_config_path: Option<&Path>,
    cli_server: Option<String>,
    cli_username: Option<String>,
    cli_cores: Option<usize>,
    no_interactive: bool,
) -> Result<(), String> {
    let stdin = std::io::stdin();
    let stdout = std::io::stdout();
    let mut reader = stdin.lock();
    let mut writer = stdout.lock();
    handle_reconfigure_internal(
        custom_config_path,
        cli_server,
        cli_username,
        cli_cores,
        no_interactive,
        &mut reader,
        &mut writer,
    )?;
    Ok(())
}

/// Computes the next exponential backoff interval, capped at 60 seconds.
pub fn next_backoff(current: Duration) -> Duration {
    (current * 2).min(Duration::from_secs(60))
}

/// Maps a coordinator `WorkAssignment` into a solver `SolveConfig`.
pub fn assignment_to_solve_config(assignment: &WorkAssignment) -> SolveConfig {
    let bounded_n = assignment.n.clamp(1, 200);
    let bounded_attempts = assignment.attempts.clamp(1, 100_000);
    let target_circumradius = assignment
        .target_s
        .filter(|ts| ts.is_finite() && *ts > 0.0)
        .map(|ts| solver::inverse_friedman_metric(ts, &assignment.shape, &assignment.container));
    SolveConfig {
        inner_polygons: bounded_n,
        inner_shape: assignment.shape.clone(),
        container_shape: assignment.container.clone(),
        attempts: bounded_attempts,
        tolerance: 1e-30,
        finalstep: 0.0001,
        time_limit: Some(assignment.lease_seconds.saturating_sub(15).max(10) as f64),
        initial_positions: assignment.initial_positions.clone(),
        target_s: target_circumradius,
        seed_offset: None,
    }
}

/// Spawns a background thread that periodically sends heartbeats to the coordinator
/// until `stop_flag` is signaled.
pub fn spawn_heartbeat_thread(
    client: CoordinatorClient,
    worker_id: String,
    work_id: String,
    stop_flag: Arc<AtomicBool>,
    interval: Duration,
) -> std::thread::JoinHandle<()> {
    std::thread::spawn(move || {
        let mut last_beat = Instant::now();
        while !stop_flag.load(Ordering::SeqCst) {
            std::thread::sleep(Duration::from_millis(100).min(interval));
            if stop_flag.load(Ordering::SeqCst) {
                break;
            }
            if last_beat.elapsed() >= interval {
                if let Err(e) = client.send_heartbeat(&worker_id, &work_id, 0, None) {
                    log_worker_line(true, &format!("[HEARTBEAT WARNING] Failed to ping coordinator: {}", e));
                }
                last_beat = Instant::now();
            }
        }
    })
}

/// Executes one cycle of the worker execution loop:
/// - Attempts to lease a work unit.
/// - If work received, solves it, heartbeats, and submits the verified solution.
/// - If no work available, sleeps for `idle_duration`.
/// - If network error occurs, logs warning, sleeps for `*backoff`, and updates `*backoff`.
pub fn run_worker_cycle_with_durations(
    client: &CoordinatorClient,
    worker_id: &str,
    cores: usize,
    running: &AtomicBool,
    backoff: &mut Duration,
    idle_duration: Duration,
    heartbeat_interval: Duration,
) -> Result<bool, String> {
    run_worker_cycle_with_options(
        client,
        worker_id,
        cores,
        running,
        backoff,
        idle_duration,
        heartbeat_interval,
        None,
        None,
        None,
    )
}

/// Unified lease-solve-submit cycle supporting optional Rayon pool and tier/family filters.
pub fn run_worker_cycle_with_options(
    client: &CoordinatorClient,
    worker_id: &str,
    cores: usize,
    running: &AtomicBool,
    backoff: &mut Duration,
    idle_duration: Duration,
    heartbeat_interval: Duration,
    pool: Option<&rayon::ThreadPool>,
    tier: Option<&str>,
    family: Option<&str>,
) -> Result<bool, String> {
    if !running.load(Ordering::SeqCst) {
        return Ok(false);
    }

    match client.lease_work_filtered(worker_id, cores, 300, tier, family) {
        Ok(Some(assignment)) => {
            *backoff = Duration::from_secs(2);
            log_worker_line(false, &format!(
                "[WORK] Leased {} (N={}, shape={}, attempts={})",
                assignment.problem, assignment.n, assignment.shape, assignment.attempts
            ));

            let hb_stop = Arc::new(AtomicBool::new(false));
            let hb_handle = spawn_heartbeat_thread(
                client.clone(),
                worker_id.to_string(),
                assignment.work_id.clone(),
                Arc::clone(&hb_stop),
                heartbeat_interval,
            );

            let solve_config = assignment_to_solve_config(&assignment);
            let result = solve_with_optional_pool(&solve_config, pool);

            hb_stop.store(true, Ordering::SeqCst);
            let _ = hb_handle.join();

            let has_valid_packing = !result.values.is_empty()
                && result.best_s.is_finite()
                && result.final_metric.is_finite()
                && result.best_s > 0.0;

            // Send completion heartbeat so worker compute attempts are credited and lease is released immediately
            let best_s_opt = if has_valid_packing {
                Some(result.final_metric)
            } else {
                None
            };
            if let Err(e) = client.send_completion_heartbeat(
                worker_id,
                &assignment.work_id,
                assignment.attempts,
                best_s_opt,
            ) {
                log_worker_line(true, &format!(
                    "[HEARTBEAT WARNING] Failed to report completed attempts to coordinator: {}",
                    e
                ));
            }

            let is_improvement = match assignment.target_s {
                Some(target) => has_valid_packing && result.final_metric < target,
                None => has_valid_packing,
            };

            if is_improvement {
                log_worker_line(false, &format!("[RECORD] Found improved metric s={:.8}!", result.final_metric));
                match client.submit_solution(
                    worker_id,
                    Some(&assignment.work_id),
                    &assignment.problem,
                    result.final_metric,
                    &result.values,
                ) {
                    Ok(resp) => {
                        if resp.record_broken {
                            log_worker_line(false, &format!(
                                "[RECORD ACCEPTED] Coordinator confirmed new record for {}! (status: {})",
                                assignment.problem, resp.status
                            ));
                        } else if resp.verified {
                            log_worker_line(false, &format!(
                                "[SOLUTION ACCEPTED] Coordinator verified solution for {}. (status: {})",
                                assignment.problem, resp.status
                            ));
                        } else {
                            log_worker_line(false, &format!(
                                "[SOLUTION REJECTED] Coordinator response: status={}, message={}",
                                resp.status,
                                resp.message.as_deref().unwrap_or("no details")
                            ));
                        }
                    }
                    Err(e) => {
                        log_worker_line(true, &format!(
                            "[SUBMIT ERROR] Failed to submit solution for {}: {}",
                            assignment.problem, e
                        ));
                    }
                }
            } else if has_valid_packing {
                log_worker_line(false, &format!(
                    "[WORK] Found packing with s={:.8}, but did not improve current target (target_s={:?}). Skipping submission.",
                    result.final_metric, assignment.target_s
                ));
            } else {
                log_worker_line(false, &format!(
                    "[WORK] No valid packing found for {} in {} attempts.",
                    assignment.problem, assignment.attempts
                ));
            }

            Ok(true)
        }
        Ok(None) => {
            *backoff = Duration::from_secs(2);
            log_worker_line(false, &format!(
                "[IDLE] No work available. Retrying in {}s...",
                idle_duration.as_secs()
            ));
            let sleep_end = Instant::now() + idle_duration;
            while Instant::now() < sleep_end && running.load(Ordering::SeqCst) {
                std::thread::sleep(Duration::from_millis(100).min(idle_duration));
            }
            Ok(false)
        }
        Err(e) => {
            log_worker_line(true, &format!(
                "[NETWORK WARNING] Error contacting coordinator: {}. Backing off for {}s...",
                e,
                backoff.as_secs()
            ));
            let sleep_end = Instant::now() + *backoff;
            while Instant::now() < sleep_end && running.load(Ordering::SeqCst) {
                std::thread::sleep(Duration::from_millis(100).min(*backoff));
            }
            *backoff = next_backoff(*backoff);
            Err(e)
        }
    }
}

/// Convenience runner with standard idle (10s) and heartbeat (30s) intervals.
pub fn run_worker_cycle(
    client: &CoordinatorClient,
    worker_id: &str,
    cores: usize,
    running: &AtomicBool,
    backoff: &mut Duration,
) -> Result<bool, String> {
    run_worker_cycle_with_pool(client, worker_id, cores, running, backoff, None)
}

fn solve_with_optional_pool(
    solve_config: &SolveConfig,
    pool: Option<&rayon::ThreadPool>,
) -> solver::SolveResult {
    match pool {
        Some(p) => p.install(|| solver::solve(solve_config)),
        None => solver::solve(solve_config),
    }
}

/// Runs one lease-solve-submit cycle, optionally confining Rayon work to a dedicated pool.
pub fn run_worker_cycle_with_pool(
    client: &CoordinatorClient,
    worker_id: &str,
    cores: usize,
    running: &AtomicBool,
    backoff: &mut Duration,
    pool: Option<&rayon::ThreadPool>,
) -> Result<bool, String> {
    run_worker_cycle_with_options(
        client,
        worker_id,
        cores,
        running,
        backoff,
        Duration::from_secs(10),
        Duration::from_secs(30),
        pool,
        None,
        None,
    )
}

fn main() {
    let cli = Cli::parse();

    // 1. Handle subcommands if present
    match cli.command {
        Some(Commands::Autostart { action }) => {
            if let Err(e) = handle_autostart_action(&action) {
                eprintln!("[AUTOSTART ERROR] {}", e);
                std::process::exit(1);
            }
            return;
        }
        Some(Commands::Edit) => {
            if let Err(e) = handle_edit_command(cli.config.as_deref()) {
                eprintln!("[EDIT ERROR] {}", e);
                std::process::exit(1);
            }
            return;
        }
        Some(Commands::Reconfigure) => {
            if let Err(e) = handle_reconfigure_command(
                cli.config.as_deref(),
                cli.server,
                cli.username,
                cli.cores,
                cli.no_interactive,
            ) {
                eprintln!("[RECONFIGURE ERROR] {}", e);
                std::process::exit(1);
            }
            return;
        }
        None => {}
    }

    // 2. Register Ctrl-C signal handler
    if let Err(e) = ctrlc::set_handler(|| {
        RUNNING.store(false, Ordering::SeqCst);
    }) {
        eprintln!("[WARNING] Failed to set Ctrl-C handler: {}", e);
    }

    // 3. Resolve configuration
    let mut config = match config::resolve_interactive_custom(
        cli.server,
        cli.username,
        cli.cores,
        cli.no_interactive,
        cli.config.as_deref(),
    ) {
        Ok(cfg) => cfg,
        Err(e) => {
            eprintln!("[CONFIG ERROR] Failed to resolve worker configuration: {}", e);
            std::process::exit(1);
        }
    };

    if let Some(tm) = cli.thread_mode {
        config.thread_mode = tm;
    }
    if let Some(t) = cli.tier {
        let trimmed = t.trim().to_string();
        config.tier = if trimmed.is_empty() || trimmed.eq_ignore_ascii_case("all") {
            None
        } else {
            Some(trimmed)
        };
    }
    if let Some(f) = cli.family {
        let trimmed = f.trim().to_string();
        config.family = if trimmed.is_empty() || trimmed.eq_ignore_ascii_case("all") {
            None
        } else {
            Some(trimmed)
        };
    }

    // 4. Configure Rayon global thread pool when running all cores on one problem
    if config.thread_mode == config::ThreadMode::PerProblem || config.cores <= 1 {
        if let Err(e) = rayon::ThreadPoolBuilder::new()
            .num_threads(config.cores)
            .build_global()
        {
            eprintln!("[RAYON] Thread pool initialization note: {}", e);
        }
    }

    // 5. Connect and register with coordinator
    let client = CoordinatorClient::new(config.server_url.clone())
        .with_worker_secret(config.worker_secret.clone());
    log_worker_line(false, &format!(
        "[STARTUP] Registering worker with coordinator at {} (username: {}, cores: {}, mode: {}, log: {})...",
        config.server_url,
        config.username,
        config.cores,
        config.thread_mode.as_str(),
        config::default_log_path().display()
    ));

    let mut register_backoff = Duration::from_secs(2);
    let worker_id = loop {
        if !RUNNING.load(Ordering::SeqCst) {
            return;
        }
        match client.register(&config.username, config.worker_id.as_deref(), config.cores) {
            Ok(id) => {
                println!("[STARTUP] Registered successfully with worker_id: {}", id);
                break id;
            }
            Err(e) => {
                eprintln!(
                    "[STARTUP WARNING] Failed to register with coordinator: {}. Retrying in {}s...",
                    e,
                    register_backoff.as_secs()
                );
                let sleep_until = Instant::now() + register_backoff;
                while Instant::now() < sleep_until && RUNNING.load(Ordering::SeqCst) {
                    std::thread::sleep(Duration::from_millis(200));
                }
                register_backoff = next_backoff(register_backoff);
            }
        }
    };

    // Persist worker_id and worker_secret if changed or newly assigned
    let new_secret = client.worker_secret();
    if config.worker_id.as_deref() != Some(&worker_id)
        || (new_secret.is_some() && config.worker_secret != new_secret)
    {
        config.worker_id = Some(worker_id.clone());
        if new_secret.is_some() {
            config.worker_secret = new_secret;
        }
        if let Err(e) = config::save(cli.config.as_deref(), &config) {
            eprintln!(
                "[CONFIG WARNING] Failed to persist worker credentials to config: {}",
                e
            );
        } else {
            println!("[CONFIG] Persisted worker credentials to configuration file.");
        }
    }

    // 6. Enter execution loop
    if config.thread_mode == config::ThreadMode::PerThread && config.cores > 1 {
        println!(
            "[READY] Worker {} ready in per_thread mode. Spawning {} independent worker threads...",
            worker_id, config.cores
        );

        let mut thread_clients: Vec<(String, CoordinatorClient)> = Vec::with_capacity(config.cores);
        let mut creds_updated = false;
        for idx in 0..config.cores {
            let thread_id = format!("{}-t{}", worker_id, idx + 1);
            let existing_secret = config.thread_credentials.get(&thread_id).cloned();
            let t_client = CoordinatorClient::new(config.server_url.clone())
                .with_worker_secret(existing_secret.clone());
            match t_client.register(&config.username, Some(&thread_id), 1) {
                Ok(assigned_id) => {
                    if let Some(sec) = t_client.worker_secret() {
                        if existing_secret.as_deref() != Some(sec.as_str()) {
                            config.thread_credentials.insert(assigned_id.clone(), sec);
                            creds_updated = true;
                        }
                    }
                    thread_clients.push((assigned_id, t_client));
                }
                Err(e) => {
                    eprintln!(
                        "[STARTUP WARNING] Failed to register thread worker {}: {}",
                        thread_id, e
                    );
                }
            }
        }
        if creds_updated {
            if let Err(e) = config::save(cli.config.as_deref(), &config) {
                eprintln!("[CONFIG WARNING] Failed to persist thread credentials: {}", e);
            }
        }

        let tier_cfg = config.tier.clone();
        let family_cfg = config.family.clone();
        let uname_cfg = config.username.clone();
        let handles: Vec<_> = thread_clients
            .into_iter()
            .map(|(tid, t_client)| {
                let t_tier = tier_cfg.clone();
                let t_family = family_cfg.clone();
                let t_user = uname_cfg.clone();
                std::thread::spawn(move || {
                    let local_pool = rayon::ThreadPoolBuilder::new().num_threads(1).build().ok();
                    let mut t_backoff = Duration::from_secs(2);
                    while RUNNING.load(Ordering::SeqCst) {
                        if let Err(err) = run_worker_cycle_with_options(
                            &t_client,
                            &tid,
                            1,
                            &RUNNING,
                            &mut t_backoff,
                            Duration::from_secs(10),
                            Duration::from_secs(30),
                            local_pool.as_ref(),
                            t_tier.as_deref(),
                            t_family.as_deref(),
                        ) {
                            if is_auth_error(&err) {
                                log_worker_line(true, &format!("[AUTH RECOVERY] Re-registering thread worker {} after HTTP 401/403...", tid));
                                let _ = t_client.register(&t_user, Some(&tid), 1);
                            }
                        }
                    }
                    let _ = t_client.deregister(&tid);
                })
            })
            .collect();

        for h in handles {
            let _ = h.join();
        }
        let _ = client.deregister(&worker_id);
        log_worker_line(false, "[SHUTDOWN] All per-thread workers deregistered.");
    } else {
        log_worker_line(false, &format!(
            "[READY] Worker {} ready in per_problem mode. Entering lease-solve crunch loop...",
            worker_id
        ));

        let mut backoff = Duration::from_secs(2);
        while RUNNING.load(Ordering::SeqCst) {
            if let Err(err) = run_worker_cycle_with_options(
                &client,
                &worker_id,
                config.cores,
                &RUNNING,
                &mut backoff,
                Duration::from_secs(10),
                Duration::from_secs(30),
                None,
                config.tier.as_deref(),
                config.family.as_deref(),
            ) {
                if is_auth_error(&err) {
                    log_worker_line(true, "[AUTH RECOVERY] Attempting re-registration after HTTP 401/403...");
                    if let Ok(refreshed_id) = client.register(&config.username, Some(&worker_id), config.cores) {
                        log_worker_line(false, &format!("[AUTH RECOVERY] Re-registered worker_id: {}", refreshed_id));
                        config.worker_id = Some(refreshed_id);
                        config.worker_secret = client.worker_secret();
                        let _ = config::save(cli.config.as_deref(), &config);
                    }
                }
            }
        }

        // 7. Graceful shutdown
        println!("[SHUTDOWN] Signal received. Deregistering worker...");
        if let Err(e) = client.deregister(&worker_id) {
            eprintln!("[SHUTDOWN WARNING] Failed to deregister worker: {}", e);
        } else {
            println!("[SHUTDOWN] Worker successfully deregistered.");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mock_client<F>(handler: F) -> CoordinatorClient
    where
        F: Fn(&str, &str) -> (u16, &'static str, String) + Send + Sync + 'static,
    {
        let agent = ureq::AgentBuilder::new()
            .middleware(move |req: ureq::Request, _next: ureq::MiddlewareNext| {
                let (status, status_text, body) = handler(req.method(), req.url());
                ureq::Response::new(status, status_text, &body)
            })
            .build();
        CoordinatorClient::with_agent("http://coordinator.test".to_string(), agent)
    }

    #[test]
    fn test_cli_parse_flags_and_options() {
        let cli = Cli::parse_from([
            "shape-packing-worker",
            "-s",
            "http://192.168.1.50:8000",
            "-u",
            "test_user",
            "-c",
            "8",
            "--config",
            "custom_worker.json",
            "--no-interactive",
        ]);

        assert_eq!(cli.server.as_deref(), Some("http://192.168.1.50:8000"));
        assert_eq!(cli.username.as_deref(), Some("test_user"));
        assert_eq!(cli.cores, Some(8));
        assert_eq!(cli.config, Some(PathBuf::from("custom_worker.json")));
        assert!(cli.no_interactive);
        assert!(cli.command.is_none());
    }

    #[test]
    fn test_cli_parse_subcommand_autostart_enable() {
        let cli = Cli::parse_from(["shape-packing-worker", "autostart", "enable"]);
        assert_eq!(
            cli.command,
            Some(Commands::Autostart {
                action: AutostartAction::Enable
            })
        );
    }

    #[test]
    fn test_cli_parse_subcommand_autostart_disable() {
        let cli = Cli::parse_from(["shape-packing-worker", "autostart", "disable"]);
        assert_eq!(
            cli.command,
            Some(Commands::Autostart {
                action: AutostartAction::Disable
            })
        );
    }

    #[test]
    fn test_cli_parse_subcommand_autostart_status() {
        let cli = Cli::parse_from(["shape-packing-worker", "autostart", "status"]);
        assert_eq!(
            cli.command,
            Some(Commands::Autostart {
                action: AutostartAction::Status
            })
        );
    }

    #[test]
    fn test_cli_parse_subcommand_edit() {
        let cli = Cli::parse_from(["shape-packing-worker", "edit"]);
        assert_eq!(cli.command, Some(Commands::Edit));
    }

    #[test]
    fn test_cli_parse_subcommand_reconfigure() {
        let cli = Cli::parse_from(["shape-packing-worker", "reconfigure"]);
        assert_eq!(cli.command, Some(Commands::Reconfigure));
    }

    #[test]
    fn test_handle_reconfigure_internal_resets_and_creates_new() {
        let temp_dir = std::env::temp_dir().join(format!("sp_reconfig_{}", std::process::id()));
        let _ = std::fs::create_dir_all(&temp_dir);
        let config_file = temp_dir.join("worker_reconfig.json");

        // Write initial old config
        let old_cfg = config::WorkerConfig {
            server_url: "http://old-server:8000".to_string(),
            username: "old_user".to_string(),
            worker_id: None,
            worker_secret: None,
            cores: 1,
            ..Default::default()
        };
        config::save(Some(&config_file), &old_cfg).expect("Failed to write initial config");
        assert!(config_file.exists());

        // Provide mock inputs:
        // Line 1: http://new-coordinator:9000
        // Line 2: reconfigured_contributor
        // Line 3: 4
        let mock_input = b"http://new-coordinator:9000\nreconfigured_contributor\n4\n";
        let mut reader = std::io::Cursor::new(mock_input);
        let mut writer = Vec::new();

        let result = handle_reconfigure_internal(
            Some(&config_file),
            None,
            None,
            None,
            false,
            &mut reader,
            &mut writer,
        );

        assert!(result.is_ok(), "Reconfigure should succeed: {:?}", result.err());
        let new_cfg = result.unwrap();
        assert_eq!(new_cfg.server_url, "http://new-coordinator:9000");
        assert_eq!(new_cfg.username, "reconfigured_contributor");
        assert_eq!(new_cfg.cores, 4);

        // Verify loaded from disk
        let disk_cfg = config::load(Some(&config_file)).expect("Must load newly saved config");
        assert_eq!(disk_cfg.server_url, "http://new-coordinator:9000");
        assert_eq!(disk_cfg.username, "reconfigured_contributor");
        assert_eq!(disk_cfg.cores, 4);

        let _ = std::fs::remove_dir_all(&temp_dir);
    }

    #[test]
    fn test_assignment_to_solve_config_mapping() {
        let assignment = WorkAssignment {
            work_id: "work-123".to_string(),
            problem: "squincir_5_3_in_CIRCLE".to_string(),
            shape: "3".to_string(),
            n: 5,
            container: "CIRCLE".to_string(),
            attempts: 500,
            target_s: Some(0.85),
            lease_seconds: 300,
            initial_positions: Some(vec![0.1, 0.2, 0.3]),
        };

        let solve_cfg = assignment_to_solve_config(&assignment);
        assert_eq!(solve_cfg.inner_polygons, 5);
        assert_eq!(solve_cfg.inner_shape, "3");
        assert_eq!(solve_cfg.container_shape, "CIRCLE");
        assert_eq!(solve_cfg.attempts, 500);
        let expected_target_circumradius = 0.85 * (std::f64::consts::PI / 3.0).sin() * 2.0;
        assert!(
            (solve_cfg.target_s.unwrap() - expected_target_circumradius).abs() < 1e-9,
            "target_s should be converted to circumradius S"
        );
        assert_eq!(solve_cfg.initial_positions, Some(vec![0.1, 0.2, 0.3]));
        assert_eq!(solve_cfg.tolerance, 1e-30);
        assert_eq!(solve_cfg.finalstep, 0.0001);
        assert_eq!(solve_cfg.time_limit, Some(285.0));

        // Hexagon in triangle conversion test (e.g. 14_hexintri)
        let hexintri = WorkAssignment {
            work_id: "work-hex".to_string(),
            problem: "14_hexintri".to_string(),
            shape: "6".to_string(),
            n: 14,
            container: "3".to_string(),
            attempts: 4000,
            target_s: Some(10.3923),
            lease_seconds: 300,
            initial_positions: None,
        };
        let hex_cfg = assignment_to_solve_config(&hexintri);
        // For 6 in 3: s = S * sqrt(3), so target S = 10.3923 / sqrt(3) ~= 6.0000
        let expected_s = 10.3923 / 3.0f64.sqrt();
        assert!(
            (hex_cfg.target_s.unwrap() - expected_s).abs() < 1e-4,
            "14_hexintri target Friedman s must be inverted to container circumradius S"
        );
    }

    #[test]
    fn test_next_backoff_exponential() {
        let b1 = Duration::from_secs(2);
        let b2 = next_backoff(b1);
        assert_eq!(b2, Duration::from_secs(4));

        let b3 = next_backoff(b2);
        assert_eq!(b3, Duration::from_secs(8));

        let b4 = next_backoff(Duration::from_secs(32));
        assert_eq!(b4, Duration::from_secs(60));

        let b5 = next_backoff(Duration::from_secs(60));
        assert_eq!(b5, Duration::from_secs(60));
    }

    #[test]
    fn test_spawn_heartbeat_thread_lifecycle() {
        let heartbeats_received = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let hb_counter = Arc::clone(&heartbeats_received);

        let client = mock_client(move |method, url| {
            assert_eq!(method, "POST");
            assert!(url.contains("/heartbeat"));
            hb_counter.fetch_add(1, Ordering::SeqCst);
            (200, "OK", r#"{"status":"heartbeat_ack"}"#.to_string())
        });

        let stop_flag = Arc::new(AtomicBool::new(false));
        let handle = spawn_heartbeat_thread(
            client,
            "worker-hb-test".to_string(),
            "work-hb-test".to_string(),
            Arc::clone(&stop_flag),
            Duration::from_millis(50),
        );

        // Sleep to let at least one heartbeat tick fire
        std::thread::sleep(Duration::from_millis(150));
        stop_flag.store(true, Ordering::SeqCst);
        let _ = handle.join();

        assert!(
            heartbeats_received.load(Ordering::SeqCst) >= 1,
            "Heartbeat thread should have executed at least one ping"
        );
    }

    #[test]
    fn test_run_worker_cycle_idle_204() {
        let client = mock_client(|method, url| {
            assert_eq!(method, "GET");
            assert!(url.starts_with("http://coordinator.test/api/v1/work"));
            (204, "No Content", String::new())
        });

        let running = AtomicBool::new(true);
        let mut backoff = Duration::from_secs(16);

        let result = run_worker_cycle_with_durations(
            &client,
            "wid-1",
            2,
            &running,
            &mut backoff,
            Duration::from_millis(20),
            Duration::from_secs(30),
        );

        assert_eq!(result, Ok(false));
        // Backoff resets on successful 204
        assert_eq!(backoff, Duration::from_secs(2));
    }

    #[test]
    fn test_run_worker_cycle_network_error_backoff() {
        let client = mock_client(|_, _| {
            (500, "Internal Server Error", r#"{"error":"DB offline"}"#.to_string())
        });

        let running = AtomicBool::new(true);
        let mut backoff = Duration::from_secs(4);

        let result = run_worker_cycle_with_durations(
            &client,
            "wid-err",
            2,
            &running,
            &mut backoff,
            Duration::from_millis(20),
            Duration::from_secs(30),
        );

        assert!(result.is_err());
        // Backoff doubles on network error
        assert_eq!(backoff, Duration::from_secs(8));
    }

    #[test]
    fn test_run_worker_cycle_lease_solve_and_submit() {
        let submit_called = Arc::new(AtomicBool::new(false));
        let submit_called_clone = Arc::clone(&submit_called);
        let completion_heartbeat_called = Arc::new(AtomicBool::new(false));
        let completion_heartbeat_clone = Arc::clone(&completion_heartbeat_called);

        let client = mock_client(move |method, url| {
            if method == "GET" && url.contains("/api/v1/work") {
                (
                    200,
                    "OK",
                    r#"{
                        "work_id": "test-work-99",
                        "problem": "squincir_1_4_in_CIRCLE",
                        "inner_token": "4",
                        "container_token": "CIRCLE",
                        "n": 1,
                        "target_s": 5.0,
                        "recommended_attempts": 2,
                        "timeout_seconds": 300
                    }"#
                    .to_string(),
                )
            } else if method == "POST" && url.contains("/api/v1/solutions") {
                submit_called_clone.store(true, Ordering::SeqCst);
                (
                    200,
                    "OK",
                    r#"{
                        "status": "accepted",
                        "verified": true,
                        "is_new_record": true,
                        "message": "New record registered"
                    }"#
                    .to_string(),
                )
            } else if method == "POST" && url.contains("/heartbeat") {
                completion_heartbeat_clone.store(true, Ordering::SeqCst);
                (200, "OK", r#"{"status":"ack"}"#.to_string())
            } else {
                (404, "Not Found", String::new())
            }
        });

        let running = AtomicBool::new(true);
        let mut backoff = Duration::from_secs(8);

        let result = run_worker_cycle_with_durations(
            &client,
            "wid-solve-test",
            1,
            &running,
            &mut backoff,
            Duration::from_millis(10),
            Duration::from_secs(30),
        );

        assert_eq!(result, Ok(true));
        assert_eq!(backoff, Duration::from_secs(2));
        assert!(
            completion_heartbeat_called.load(Ordering::SeqCst),
            "Expected completion heartbeat to credit compute attempts"
        );
        assert!(
            submit_called.load(Ordering::SeqCst),
            "Expected solution submission to coordinator for improving result"
        );
    }

    #[test]
    fn test_run_worker_cycle_non_improving_solution_not_submitted() {
        let submit_called = Arc::new(AtomicBool::new(false));
        let submit_called_clone = Arc::clone(&submit_called);
        let completion_heartbeat_called = Arc::new(AtomicBool::new(false));
        let completion_heartbeat_clone = Arc::clone(&completion_heartbeat_called);

        let client = mock_client(move |method, url| {
            if method == "GET" && url.contains("/api/v1/work") {
                (
                    200,
                    "OK",
                    r#"{
                        "work_id": "test-work-100",
                        "problem": "squincir_1_4_in_CIRCLE",
                        "inner_token": "4",
                        "container_token": "CIRCLE",
                        "n": 1,
                        "target_s": 0.00001,
                        "recommended_attempts": 2,
                        "timeout_seconds": 300
                    }"#
                    .to_string(),
                )
            } else if method == "POST" && url.contains("/api/v1/solutions") {
                submit_called_clone.store(true, Ordering::SeqCst);
                (200, "OK", r#"{"status":"accepted"}"#.to_string())
            } else if method == "POST" && url.contains("/heartbeat") {
                completion_heartbeat_clone.store(true, Ordering::SeqCst);
                (200, "OK", r#"{"status":"ack"}"#.to_string())
            } else {
                (404, "Not Found", String::new())
            }
        });

        let running = AtomicBool::new(true);
        let mut backoff = Duration::from_secs(2);

        let result = run_worker_cycle_with_durations(
            &client,
            "wid-solve-non-improving",
            1,
            &running,
            &mut backoff,
            Duration::from_millis(10),
            Duration::from_secs(30),
        );

        assert_eq!(result, Ok(true));
        assert!(
            completion_heartbeat_called.load(Ordering::SeqCst),
            "Expected completion heartbeat to credit attempts even when not improving"
        );
        assert!(
            !submit_called.load(Ordering::SeqCst),
            "Non-improving solution must NOT be submitted for SAT verification"
        );
    }

    #[test]
    fn test_run_worker_cycle_null_target_submits_large_s() {
        let submit_called = Arc::new(AtomicBool::new(false));
        let submit_called_clone = Arc::clone(&submit_called);

        let client = mock_client(move |method, url| {
            if method == "GET" && url.contains("/api/v1/work") {
                (
                    200,
                    "OK",
                    r#"{
                        "work_id": "test-work-null-target",
                        "problem": "25_3_in_CIRCLE",
                        "inner_token": "3",
                        "container_token": "CIRCLE",
                        "n": 25,
                        "target_s": null,
                        "recommended_attempts": 1,
                        "timeout_seconds": 300
                    }"#
                    .to_string(),
                )
            } else if method == "POST" && url.contains("/api/v1/solutions") {
                submit_called_clone.store(true, Ordering::SeqCst);
                (200, "OK", r#"{"status":"accepted","verified":true,"record_broken":true}"#.to_string())
            } else if method == "POST" && url.contains("/heartbeat") {
                (200, "OK", r#"{"status":"ack"}"#.to_string())
            } else {
                (404, "Not Found", String::new())
            }
        });

        let running = AtomicBool::new(true);
        let mut backoff = Duration::from_secs(2);
        let result = run_worker_cycle_with_durations(
            &client,
            "wid-null-target",
            1,
            &running,
            &mut backoff,
            Duration::from_millis(10),
            Duration::from_secs(30),
        );

        assert_eq!(result, Ok(true));
        assert!(
            submit_called.load(Ordering::SeqCst),
            "Solution with null target_s must be submitted even if s > 10"
        );
    }

    #[test]
    fn test_worker_graceful_shutdown_on_stop_flag() {
        let client = mock_client(|_, _| (200, "OK", String::new()));

        let running = AtomicBool::new(false);
        let mut backoff = Duration::from_secs(2);

        let result = run_worker_cycle_with_durations(
            &client,
            "wid-stopped",
            1,
            &running,
            &mut backoff,
            Duration::from_millis(10),
            Duration::from_secs(30),
        );

        assert_eq!(result, Ok(false));
    }

    #[test]
    fn test_cli_parse_thread_mode_flag() {
        let cli = Cli::parse_from(["shape-packing-worker", "--thread-mode", "per-thread"]);
        assert_eq!(cli.thread_mode, Some(config::ThreadMode::PerThread));

        let cli2 = Cli::parse_from(["shape-packing-worker", "--thread-mode", "per-problem"]);
        assert_eq!(cli2.thread_mode, Some(config::ThreadMode::PerProblem));

        let cli3 = Cli::parse_from([
            "shape-packing-worker",
            "--tier",
            "frontier",
            "--family",
            "8_in_9",
        ]);
        assert_eq!(cli3.tier.as_deref(), Some("frontier"));
        assert_eq!(cli3.family.as_deref(), Some("8_in_9"));
    }

    #[test]
    fn test_solve_with_one_thread_local_pool() {
        let pool = rayon::ThreadPoolBuilder::new().num_threads(1).build().unwrap();
        let assignment = WorkAssignment {
            work_id: "w-local-pool".to_string(),
            problem: "3_3_in_circle".to_string(),
            shape: "3".to_string(),
            container: "CIRCLE".to_string(),
            n: 3,
            attempts: 2,
            target_s: None,
            lease_seconds: 300,
            initial_positions: None,
        };
        let cfg = assignment_to_solve_config(&assignment);
        let res = solve_with_optional_pool(&cfg, Some(&pool));
        assert!(res.best_s.is_finite());
        assert_eq!(res.values.len(), 9);
    }

    #[test]
    fn test_append_log_line_rotating_creates_and_rotates() {
        let dir = std::env::temp_dir().join(format!(
            "sp_log_rotate_test_{}",
            SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let log_path = dir.join("worker.log");
        let backup_path = dir.join("worker.log.1");

        append_log_line_rotating(&log_path, "first log entry payload", 10);
        append_log_line_rotating(&log_path, "second log entry payload", 10);

        assert!(backup_path.exists(), "Rotated .1 backup file must exist");
        let current = std::fs::read_to_string(&log_path).unwrap();
        assert!(current.contains("second log entry payload"));

        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn test_is_auth_error_detects_401_and_403() {
        assert!(is_auth_error("Coordinator lease failed (HTTP 401): Invalid token"));
        assert!(is_auth_error("Coordinator lease failed (HTTP 403): Forbidden"));
        assert!(!is_auth_error("Network error leasing work: timed out"));
    }
}
