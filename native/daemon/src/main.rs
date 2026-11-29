// The daemon has no console window of its own. Task Scheduler then does not open a window, and no window can stop the daemon when a user closes it.
#![cfg_attr(windows, windows_subsystem = "windows")]

use std::io::IsTerminal;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use anyhow::{Context, Result};
use clap::Parser;
use tokio::net::TcpListener;
use tokio::sync::Notify;

use seltund::config::{Cli, Settings};
use seltund::control;
use seltund::daemon::Daemon;
use seltund::logfile::{self, LogFile};

fn init_logging(cli: &Cli) -> Result<()> {
    // ipstack writes a warning each time a flow times out or closes. These warnings are normal, and they fill the log. Thus only its errors go to the log. `RUST_LOG` replaces this filter.
    let filter = tracing_subscriber::EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| "seltund=info,ipstack=error,warn".into());
    let builder = tracing_subscriber::fmt().with_env_filter(filter);
    match &cli.log_file {
        Some(path) => {
            let file = LogFile::open(path, logfile::LIMIT)
                .with_context(|| format!("Cannot open {}", path.display()))?;
            builder
                .with_ansi(false)
                .with_writer(Mutex::new(file))
                .init();
        },
        // Use colors only in a terminal. Otherwise stderr is a pipe or a file.
        None => builder
            .with_writer(std::io::stderr)
            .with_ansi(std::io::stderr().is_terminal())
            .init(),
    }
    Ok(())
}

/// The maximum time to remove the adapter and the routes after a stop request.
const STOP_LIMIT: Duration = Duration::from_secs(10);
/// The maximum time for the tasks that continue after the stop, for example a blocking lookup.
const SHUTDOWN_LIMIT: Duration = Duration::from_secs(2);

fn main() -> Result<()> {
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()?;
    let result = runtime.block_on(serve());
    // Do not wait for all tasks without a limit. A blocking task that does not stop keeps the process alive after the stop. Then the scheduled task cannot start the daemon again, because the old instance continues to run.
    runtime.shutdown_timeout(SHUTDOWN_LIMIT);
    result
}

async fn serve() -> Result<()> {
    // A foreground run writes to the terminal of the parent. A run with a log file does not use a terminal.
    if !std::env::args().any(|a| a == "--log-file" || a.starts_with("--log-file=")) {
        seltund::platform::attach_parent_console();
    }
    let cli = Cli::parse();
    init_logging(&cli)?;
    if let Some(limit) = seltund::platform::raise_open_file_limit() {
        tracing::info!(limit, "The limit of open files.");
    }

    let settings = Settings::load(&cli.config)?;
    let listener = TcpListener::bind(settings.control).await.with_context(|| {
        format!(
            "Cannot bind the control port {}. Is seltund already running?",
            settings.control
        )
    })?;
    tracing::info!(control = %settings.control, "seltund started.");

    let daemon = Arc::new(Daemon::new(cli));
    let quit = Arc::new(Notify::new());
    // Start in the state that the user selected: the saved on/off switch.
    daemon.reload().await;

    tokio::select! {
        _ = control::serve(listener, daemon.clone(), quit.clone()) => {},
        _ = quit.notified() => tracing::info!("The CLI requested a shutdown."),
        _ = tokio::signal::ctrl_c() => tracing::info!("interrupted"),
    }
    if tokio::time::timeout(STOP_LIMIT, daemon.stop())
        .await
        .is_err()
    {
        tracing::warn!("The data path did not stop in time. The process stops now.");
    }
    tracing::info!("seltund stopped.");
    Ok(())
}
