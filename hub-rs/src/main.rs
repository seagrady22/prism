//! `prism-hub-rs` — Native Rust (`tokio` + `axum` + `portable-pty`) Node Broker for Prism Hub.
//!
//! Drop-in replacement for `python3 -m prism.hub serve`, exposing the exact same local
//! HTTP/JSON contract plus bidirectional PTY supervision and SSE event streaming.

mod broker;
mod envelope;
mod pty_worker;
mod server;
mod skeleton;

use broker::{NodeBroker, DEFAULT_PORT};
use clap::{Parser, Subcommand};
use serde_json::json;
use skeleton::{
    compress_skeleton, extract_markdown_skeleton, extract_python_skeleton, render_skeleton,
};
use std::collections::HashMap;
use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::time::Instant;

#[derive(Parser)]
#[command(
    name = "prism-hub-rs",
    version,
    about = "Rust (tokio + PTY) drop-in Node Broker for Prism Hub"
)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Run the local HTTP/JSON + SSE + PTY Node Broker.
    Serve {
        /// Repository root directory.
        #[arg(long, default_value = ".")]
        repo: PathBuf,
        /// TCP host to bind.
        #[arg(long, default_value = "127.0.0.1")]
        host: String,
        /// TCP port to bind (0 selects an ephemeral port and prints `LISTENING <addr>` to stdout).
        #[arg(long, default_value_t = DEFAULT_PORT)]
        port: u16,
        /// Optional state directory override (defaults to `<repo>/.prism_hub`).
        #[arg(long)]
        state_dir: Option<PathBuf>,
    },
    /// Benchmark pure Rust skeleton extraction + multiband/sidechain compression on a repository.
    Bench {
        /// Repository root directory.
        #[arg(long, default_value = ".")]
        repo: PathBuf,
        /// Number of timed iterations.
        #[arg(long, default_value_t = 20)]
        iterations: usize,
        /// Optional sidechain key event_id.
        #[arg(long)]
        sidechain_key: Option<String>,
    },
}

fn collect_repo_files(repo: &Path) -> Vec<String> {
    let mut out = Vec::new();
    let skip = [".git", ".venv", "target", ".pytest_cache", "__pycache__", ".prism_hub", ".wn_data"];
    fn walk(base: &Path, dir: &Path, skip: &[&str], out: &mut Vec<String>) {
        let Ok(entries) = std::fs::read_dir(dir) else {
            return;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            let name = entry.file_name();
            let name_s = name.to_string_lossy();
            if skip.iter().any(|&s| s == name_s) {
                continue;
            }
            if path.is_dir() {
                walk(base, &path, skip, out);
            } else if path.is_file() {
                if let Some(ext) = path.extension().and_then(|e| e.to_str()) {
                    if ext == "py" || ext == "md" {
                        if let Ok(rel) = path.strip_prefix(base) {
                            out.push(rel.to_string_lossy().replace('\\', "/"));
                        }
                    }
                }
            }
        }
    }
    walk(repo, repo, &skip, &mut out);
    out.sort();
    out
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let cli = Cli::parse();
    match cli.command {
        Commands::Serve {
            repo,
            host,
            port,
            state_dir,
        } => {
            let broker = NodeBroker::new(repo, state_dir)?;
            let app = server::build_router(broker);
            let addr: SocketAddr = format!("{host}:{port}").parse()?;
            let listener = tokio::net::TcpListener::bind(addr).await?;
            let local_addr = listener.local_addr()?;
            // Structured ready line consumed by test harnesses when binding port 0
            println!("LISTENING {local_addr}");
            axum::serve(listener, app)
                .with_graceful_shutdown(async {
                    let _ = tokio::signal::ctrl_c().await;
                })
                .await?;
        }
        Commands::Bench {
            repo,
            iterations,
            sidechain_key,
        } => {
            let repo = repo.canonicalize().unwrap_or(repo);
            let files = collect_repo_files(&repo);
            let mut sources = HashMap::new();
            for rel in &files {
                if let Ok(bytes) = std::fs::read(repo.join(rel)) {
                    sources.insert(rel.clone(), String::from_utf8_lossy(&bytes).into_owned());
                }
            }

            let keys: Vec<String> = sidechain_key.into_iter().collect();
            let mut last_raw = 0usize;
            let mut last_comp = 0usize;
            let mut last_ratio = 1.0f64;
            let mut last_events = 0usize;

            let iters = iterations.max(1);
            let t0 = Instant::now();
            for _ in 0..iters {
                let mut events = Vec::new();
                for rel in &files {
                    if let Some(txt) = sources.get(rel) {
                        if rel.ends_with(".py") {
                            events.extend(extract_python_skeleton(txt, rel, None));
                        } else if rel.ends_with(".md") {
                            events.extend(extract_markdown_skeleton(txt, rel, None));
                        }
                    }
                }
                let comp = compress_skeleton(&events, &keys, &[]);
                let _rendered = render_skeleton(&comp, &sources);
                last_events = events.len();
                last_raw = comp.raw_total_tokens;
                last_comp = comp.compressed_total_tokens;
                last_ratio = comp.compression_ratio;
            }
            let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
            let avg_ms = elapsed_ms / iters as f64;

            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "backend": "rust",
                    "files": files.len(),
                    "events": last_events,
                    "raw_tokens": last_raw,
                    "compressed_tokens": last_comp,
                    "compression_ratio": last_ratio,
                    "iterations": iters,
                    "avg_ms": (avg_ms * 1000.0).round() / 1000.0,
                }))?
            );
        }
    }
    Ok(())
}
