//! Native bidirectional PTY supervisor for live interactive agent workers.
//!
//! Keeps an interactive worker process (`claude`, `agy`, or custom command) alive
//! inside a real pseudo-terminal while:
//!   - streaming output chunks to disk logs, an in-memory buffer, and SSE subscribers
//!   - detecting `ASK: <question>` lines in real time without terminating the process
//!   - injecting human answers directly into the live PTY stdin mid-turn

use portable_pty::{native_pty_system, CommandBuilder, MasterPty, PtySize};
use serde::Serialize;
use std::io::{Read, Write};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

const MAX_BUFFER_BYTES: usize = 64 * 1024;

#[derive(Debug, Clone, Serialize)]
pub struct PtySessionInfo {
    pub node_id: String,
    pub running: bool,
    pub exit_code: Option<u32>,
    pub bytes_captured: usize,
    pub output_tail: String,
}

pub struct PtySessionHandle {
    pub node_id: String,
    writer: Mutex<Box<dyn Write + Send>>,
    /// Hold the master handle alive for the lifetime of the PTY session so the slave doesn't get SIGHUP prematurely.
    _master: Mutex<Box<dyn MasterPty + Send>>,
    state: Arc<Mutex<PtyLiveState>>,
}

struct PtyLiveState {
    running: bool,
    exit_code: Option<u32>,
    bytes_captured: usize,
    buffer: String,
}

impl PtySessionHandle {
    pub fn write_input(&self, text: &str, append_newline: bool) -> Result<usize, String> {
        let mut w = self
            .writer
            .lock()
            .map_err(|_| "PTY writer lock poisoned".to_string())?;
        let mut payload = text.as_bytes().to_vec();
        if append_newline && !text.ends_with('\n') {
            payload.push(b'\n');
        }
        w.write_all(&payload)
            .map_err(|e| format!("Failed writing to PTY stdin: {e}"))?;
        w.flush()
            .map_err(|e| format!("Failed flushing PTY stdin: {e}"))?;
        Ok(payload.len())
    }

    pub fn info(&self) -> PtySessionInfo {
        let st = self.state.lock().unwrap();
        let tail_start = st.buffer.len().saturating_sub(1200);
        let tail_start = floor_char_boundary(&st.buffer, tail_start);
        PtySessionInfo {
            node_id: self.node_id.clone(),
            running: st.running,
            exit_code: st.exit_code,
            bytes_captured: st.bytes_captured,
            output_tail: st.buffer[tail_start..].to_string(),
        }
    }

    pub fn is_running(&self) -> bool {
        self.state.lock().unwrap().running
    }
}

fn floor_char_boundary(s: &str, mut idx: usize) -> usize {
    if idx >= s.len() {
        return s.len();
    }
    while idx > 0 && !s.is_char_boundary(idx) {
        idx -= 1;
    }
    idx
}

/// Strip basic ANSI CSI escape sequences so `ASK:` detection works cleanly on colored PTY output.
pub fn strip_ansi_simple(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut chars = input.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '\x1b' {
            if chars.peek() == Some(&'[') {
                chars.next();
                for ch in chars.by_ref() {
                    if ch.is_ascii_alphabetic() {
                        break;
                    }
                }
            }
            continue;
        }
        out.push(c);
    }
    out
}

pub struct PtySpawnCallbacks {
    pub on_chunk: Box<dyn Fn(&str) + Send + Sync>,
    pub on_ask: Box<dyn Fn(String) + Send + Sync>,
    pub on_exit: Box<dyn Fn(u32, String) + Send + Sync>,
}

/// Spawn a command inside a native bidirectional PTY and monitor its output asynchronously.
pub fn spawn_pty_worker(
    node_id: String,
    argv: &[String],
    cwd: PathBuf,
    packet_file: PathBuf,
    log_file: PathBuf,
    initial_input: Option<String>,
    callbacks: PtySpawnCallbacks,
) -> Result<Arc<PtySessionHandle>, String> {
    if argv.is_empty() {
        return Err("Cannot spawn PTY with empty argv".to_string());
    }

    let pty_system = native_pty_system();
    let pair = pty_system
        .openpty(PtySize {
            rows: 40,
            cols: 120,
            pixel_width: 0,
            pixel_height: 0,
        })
        .map_err(|e| format!("openpty failed: {e}"))?;

    let mut cmd = CommandBuilder::new(&argv[0]);
    for arg in &argv[1..] {
        cmd.arg(arg);
    }
    cmd.cwd(&cwd);
    cmd.env("PRISM_NODE_ID", &node_id);
    cmd.env("PRISM_PACKET_FILE", packet_file.to_string_lossy().as_ref());
    cmd.env("TERM", "xterm-256color");

    let mut child = pair
        .slave
        .spawn_command(cmd)
        .map_err(|e| format!("Failed to spawn '{}' in PTY: {e}", argv[0]))?;
    // Drop slave in parent so EOF is delivered cleanly when child exits.
    drop(pair.slave);

    let mut reader = pair
        .master
        .try_clone_reader()
        .map_err(|e| format!("Failed to clone PTY reader: {e}"))?;
    let writer = pair
        .master
        .take_writer()
        .map_err(|e| format!("Failed to acquire PTY writer: {e}"))?;

    let live_state = Arc::new(Mutex::new(PtyLiveState {
        running: true,
        exit_code: None,
        bytes_captured: 0,
        buffer: String::new(),
    }));

    let handle = Arc::new(PtySessionHandle {
        node_id: node_id.clone(),
        writer: Mutex::new(writer),
        _master: Mutex::new(pair.master),
        state: Arc::clone(&live_state),
    });

    if let Some(init) = initial_input {
        if !init.is_empty() {
            let _ = handle.write_input(&init, true);
        }
    }

    let state_for_thread = Arc::clone(&live_state);
    std::thread::Builder::new()
        .name(format!("prism-pty-{node_id}"))
        .spawn(move || {
            let mut log_handle = std::fs::OpenOptions::new()
                .create(true)
                .truncate(true)
                .write(true)
                .open(&log_file)
                .ok();

            let mut buf = [0u8; 4096];
            let mut partial_line = String::new();
            let mut last_non_empty_line = String::new();

            loop {
                match reader.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => {
                        let chunk = String::from_utf8_lossy(&buf[..n]).into_owned();
                        if let Some(ref mut f) = log_handle {
                            let _ = f.write_all(chunk.as_bytes());
                            let _ = f.flush();
                        }
                        {
                            let mut st = state_for_thread.lock().unwrap();
                            st.bytes_captured += n;
                            st.buffer.push_str(&chunk);
                            if st.buffer.len() > MAX_BUFFER_BYTES {
                                let cut = floor_char_boundary(
                                    &st.buffer,
                                    st.buffer.len() - MAX_BUFFER_BYTES,
                                );
                                st.buffer.drain(..cut);
                            }
                        }
                        (callbacks.on_chunk)(&chunk);

                        partial_line.push_str(&chunk);
                        while let Some(nl_pos) = partial_line.find('\n') {
                            let raw_line = partial_line[..nl_pos].to_string();
                            partial_line.drain(..=nl_pos);
                            let clean = strip_ansi_simple(&raw_line)
                                .trim_end_matches('\r')
                                .trim()
                                .to_string();
                            if !clean.is_empty() {
                                last_non_empty_line = clean.clone();
                            }
                            if let Some(q) = clean.strip_prefix("ASK:") {
                                let q_trimmed = q.trim();
                                if !q_trimmed.is_empty() {
                                    (callbacks.on_ask)(q_trimmed.to_string());
                                }
                            }
                        }
                    }
                    Err(_) => break,
                }
            }

            // Flush any trailing unterminated line
            let trailing = strip_ansi_simple(&partial_line)
                .trim_end_matches('\r')
                .trim()
                .to_string();
            if !trailing.is_empty() {
                last_non_empty_line = trailing.clone();
                if let Some(q) = trailing.strip_prefix("ASK:") {
                    let q_trimmed = q.trim();
                    if !q_trimmed.is_empty() {
                        (callbacks.on_ask)(q_trimmed.to_string());
                    }
                }
            }

            let exit_code = match child.wait() {
                Ok(status) => status.exit_code(),
                Err(_) => 1,
            };

            let tail = {
                let mut st = state_for_thread.lock().unwrap();
                st.running = false;
                st.exit_code = Some(exit_code);
                let tail_start = floor_char_boundary(&st.buffer, st.buffer.len().saturating_sub(1200));
                st.buffer[tail_start..].to_string()
            };

            let summary = if !last_non_empty_line.is_empty() {
                last_non_empty_line
            } else {
                tail
            };
            (callbacks.on_exit)(exit_code, summary);
        })
        .map_err(|e| format!("Failed spawning PTY reader thread: {e}"))?;

    Ok(handle)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc;
    use std::time::Duration;

    #[test]
    fn bidirectional_pty_detects_ask_and_injects_answer_mid_turn() {
        let (ask_tx, ask_rx) = mpsc::channel::<String>();
        let (exit_tx, exit_rx) = mpsc::channel::<(u32, String)>();

        let tmp = std::env::temp_dir().join("prism-pty-test.log");
        let argv = vec![
            "/bin/sh".to_string(),
            "-c".to_string(),
            "printf 'ASK: Confirm floor 0.12?\\n'; read ans; printf 'APPLIED:%s\\n' \"$ans\""
                .to_string(),
        ];

        let handle = spawn_pty_worker(
            "N-PTY".to_string(),
            &argv,
            std::env::temp_dir(),
            tmp.clone(),
            tmp.clone(),
            None,
            PtySpawnCallbacks {
                on_chunk: Box::new(|_| {}),
                on_ask: Box::new(move |q| {
                    let _ = ask_tx.send(q);
                }),
                on_exit: Box::new(move |code, summary| {
                    let _ = exit_tx.send((code, summary));
                }),
            },
        )
        .expect("spawn pty");

        let question = ask_rx
            .recv_timeout(Duration::from_secs(5))
            .expect("should receive ASK from live PTY");
        assert_eq!(question, "Confirm floor 0.12?");
        assert!(handle.is_running());

        handle
            .write_input("YES_FLOOR_012", true)
            .expect("inject answer into live PTY");

        let (exit_code, summary) = exit_rx
            .recv_timeout(Duration::from_secs(5))
            .expect("child should exit after receiving answer");
        assert_eq!(exit_code, 0);
        assert!(
            summary.contains("APPLIED:YES_FLOOR_012")
                || handle.info().output_tail.contains("APPLIED:YES_FLOOR_012"),
            "unexpected summary/tail: {summary:?} / {:?}",
            handle.info().output_tail
        );
        let _ = std::fs::remove_file(tmp);
    }
}
