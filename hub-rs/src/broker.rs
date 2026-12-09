//! Thread-safe Prism Node Broker state, packet builder, harness detection & event bus.
//!
//! Mirrors `prism/hub.py::NodeBroker` 1-to-1 while adding:
//!   - Native bidirectional PTY worker sessions (`pty_worker`)
//!   - Broadcast SSE event channel for live ASCII monitor / browser dashboards

use crate::envelope::round_py;
use crate::pty_worker::{spawn_pty_worker, PtySessionHandle, PtySessionInfo, PtySpawnCallbacks};
use crate::skeleton::{
    compress_skeleton, est_tokens, extract_markdown_skeleton, extract_python_skeleton,
    format_with_commas, hydrate_spans, render_skeleton, HydratedSpan, SkeletonEvent,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::{Arc, OnceLock, RwLock};
use std::time::{SystemTime, UNIX_EPOCH};
use tokio::io::AsyncWriteExt;
use tokio::sync::broadcast;

pub const DEFAULT_PORT: u16 = 8765;
pub const DEFAULT_MAX_TOKENS: usize = 350_000;

#[derive(Debug, Clone)]
#[allow(dead_code)]
pub struct AgentAdapter {
    pub name: &'static str,
    pub binary: &'static str,
    pub headless_argv: Vec<String>,
    pub pty_argv: Vec<String>,
    pub interactive_cmd_template: String,
    pub install_hint: &'static str,
}

pub fn default_adapters(python_bin: &str) -> BTreeMap<&'static str, AgentAdapter> {
    let mut map = BTreeMap::new();
    map.insert(
        "claude",
        AgentAdapter {
            name: "claude",
            binary: "claude",
            headless_argv: vec![
                "claude".into(),
                "-p".into(),
                "--output-format".into(),
                "text".into(),
            ],
            pty_argv: vec!["claude".into()],
            interactive_cmd_template: "claude -p < {prompt_file}".into(),
            install_hint: "Install Claude Code CLI (~/.local/bin/claude)",
        },
    );
    map.insert(
        "ag",
        AgentAdapter {
            name: "ag",
            binary: "agy",
            headless_argv: vec!["agy".into(), "--print".into()],
            pty_argv: vec!["agy".into()],
            interactive_cmd_template: "agy < {prompt_file}".into(),
            install_hint: "Install Antigravity CLI (`agy`) or use `--agent ag-sdk` (`pip install google-antigravity`)",
        },
    );
    map.insert(
        "ag-sdk",
        AgentAdapter {
            name: "ag-sdk",
            binary: "python3",
            headless_argv: vec![
                python_bin.into(),
                "-m".into(),
                "prism.hub".into(),
                "_run-ag-sdk".into(),
            ],
            pty_argv: vec![
                python_bin.into(),
                "-m".into(),
                "prism.hub".into(),
                "_run-ag-sdk".into(),
            ],
            interactive_cmd_template: format!(
                "{} -m prism.hub _run-ag-sdk < {{prompt_file}}",
                shell_quote(python_bin)
            ),
            install_hint: "pip install google-antigravity",
        },
    );
    map
}

#[derive(Debug, Clone, Serialize)]
pub struct AskItem {
    pub ask_id: String,
    pub node_id: String,
    pub question: String,
    pub answer: String,
    pub status: String, // "open" | "answered"
    pub created_at: f64,
    pub answered_at: Option<f64>,
}

#[derive(Debug, Clone)]
pub struct NodeSpec {
    pub node_id: String,
    pub title: String,
    pub agent: String,
    pub files: Vec<String>,
    pub links_to: Vec<String>,
    pub focus_ids: Vec<String>,
    pub sidechain_key_ids: Vec<String>,
    pub done_when: String,
    pub max_tokens: usize,
    pub status: String,
    pub raw_tokens: usize,
    pub packet_tokens: usize,
    pub compression_ratio: f64,
    pub found: String,
    pub output_tail: String,
    pub packet_text: String,
}

/// Public JSON view of `NodeSpec` (omits `packet_text`, matching `prism/hub.py`).
#[derive(Debug, Clone, Serialize)]
pub struct NodeSpecPublic {
    pub node_id: String,
    pub title: String,
    pub agent: String,
    pub files: Vec<String>,
    pub links_to: Vec<String>,
    pub focus_ids: Vec<String>,
    pub sidechain_key_ids: Vec<String>,
    pub done_when: String,
    pub max_tokens: usize,
    pub status: String,
    pub raw_tokens: usize,
    pub packet_tokens: usize,
    pub compression_ratio: f64,
    pub found: String,
    pub output_tail: String,
}

impl From<&NodeSpec> for NodeSpecPublic {
    fn from(n: &NodeSpec) -> Self {
        Self {
            node_id: n.node_id.clone(),
            title: n.title.clone(),
            agent: n.agent.clone(),
            files: n.files.clone(),
            links_to: n.links_to.clone(),
            focus_ids: n.focus_ids.clone(),
            sidechain_key_ids: n.sidechain_key_ids.clone(),
            done_when: n.done_when.clone(),
            max_tokens: n.max_tokens,
            status: n.status.clone(),
            raw_tokens: n.raw_tokens,
            packet_tokens: n.packet_tokens,
            compression_ratio: n.compression_ratio,
            found: n.found.clone(),
            output_tail: n.output_tail.clone(),
        }
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct BrokerEvent {
    pub kind: String,
    pub node_id: Option<String>,
    pub timestamp: f64,
    pub payload: Value,
}

#[derive(Debug, Deserialize)]
pub struct AddNodeRequest {
    pub node_id: String,
    pub title: String,
    #[serde(default = "default_agent")]
    pub agent: String,
    #[serde(default)]
    pub files: Vec<String>,
    #[serde(default)]
    pub links_to: Vec<String>,
    #[serde(default)]
    pub focus_ids: Vec<String>,
    #[serde(default)]
    pub sidechain_key_ids: Vec<String>,
    #[serde(default)]
    pub done_when: String,
    #[serde(default = "default_max_tokens")]
    pub max_tokens: usize,
}

fn default_agent() -> String {
    "claude".to_string()
}

fn default_max_tokens() -> usize {
    DEFAULT_MAX_TOKENS
}

#[derive(Debug, Deserialize)]
pub struct DispatchRequest {
    pub node_id: String,
    #[serde(default)]
    pub dry_run: bool,
    #[serde(default)]
    pub cmd_override: Option<Vec<String>>,
    #[serde(default)]
    pub tmux_session: Option<String>,
    #[serde(default)]
    pub pty: bool,
    #[serde(default)]
    pub pty_send_packet: Option<bool>,
    #[serde(default)]
    pub pty_initial_input: Option<String>,
}

fn now_unix() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

/// POSIX single-quoting matching Python's `shlex.quote`.
pub fn shell_quote(s: &str) -> String {
    if s.is_empty() {
        return "''".to_string();
    }
    let safe = s
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || b"_@%+=:,./-".contains(&b));
    if safe {
        return s.to_string();
    }
    format!("'{}'", s.replace('\'', "'\"'\"'"))
}

fn find_in_path(bin: &str) -> Option<String> {
    if bin.contains('/') {
        let p = Path::new(bin);
        if p.is_file() {
            return Some(p.to_string_lossy().into_owned());
        }
        return None;
    }
    let path_var = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path_var) {
        let cand = dir.join(bin);
        if cand.is_file() {
            #[cfg(unix)]
            {
                use std::os::unix::fs::PermissionsExt;
                if let Ok(meta) = cand.metadata() {
                    if meta.permissions().mode() & 0o111 != 0 {
                        return Some(cand.to_string_lossy().into_owned());
                    }
                }
            }
            #[cfg(not(unix))]
            {
                return Some(cand.to_string_lossy().into_owned());
            }
        }
    }
    None
}

fn detect_python_bin() -> String {
    if let Ok(p) = std::env::var("PRISM_PYTHON_BIN") {
        if !p.is_empty() {
            return p;
        }
    }
    find_in_path("python3").unwrap_or_else(|| "python3".to_string())
}

fn probe_ag_sdk(python_bin: &str) -> (bool, Option<String>) {
    let out = Command::new(python_bin)
        .args([
            "-c",
            "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('google.antigravity') else 1)",
        ])
        .output();
    match out {
        Ok(o) if o.status.success() => (true, Some(python_bin.to_string())),
        _ => (false, None),
    }
}

fn resolve_tmux_pane(session: &str, agent: &str) -> String {
    let wanted = if agent == "claude" {
        "prism-claude"
    } else {
        "prism-ag"
    };
    let fallback = if agent == "claude" {
        format!("{session}:0.2")
    } else {
        format!("{session}:0.3")
    };
    if find_in_path("tmux").is_none() {
        return fallback;
    }
    if let Ok(out) = Command::new("tmux")
        .args(["list-panes", "-t", session, "-F", "#{pane_id}\t#{pane_title}"])
        .output()
    {
        if out.status.success() {
            let stdout = String::from_utf8_lossy(&out.stdout);
            for line in stdout.lines() {
                if let Some((pid, title)) = line.split_once('\t') {
                    if title.trim() == wanted {
                        return pid.trim().to_string();
                    }
                }
            }
        }
    }
    fallback
}

/// Pre-compress `node.files` using Prism's Multiband + Sidechain Token Skeleton.
/// Matches `prism/hub.py::build_minimal_node_packet`.
pub fn build_minimal_node_packet(
    node: &NodeSpec,
    repo_root: &Path,
    neighbor_found: &[(String, String)],
) -> (String, usize, usize, f64) {
    let mut sources: HashMap<String, String> = HashMap::new();
    let mut events: Vec<SkeletonEvent> = Vec::new();

    for rel in &node.files {
        let norm = rel.replace('\\', "/");
        let norm = norm.trim_start_matches("./").to_string();
        let p = repo_root.join(&norm);
        if !p.is_file() {
            continue;
        }
        let Ok(bytes) = std::fs::read(&p) else {
            continue;
        };
        let txt = String::from_utf8_lossy(&bytes).into_owned();
        if norm.ends_with(".py") {
            events.extend(extract_python_skeleton(&txt, &norm, None));
        } else if norm.ends_with(".md") {
            events.extend(extract_markdown_skeleton(&txt, &norm, None));
        }
        sources.insert(norm, txt);
    }

    let (raw_tok, skel_body) = if !events.is_empty() {
        let comp = compress_skeleton(&events, &node.sidechain_key_ids, &node.focus_ids);
        let body = render_skeleton(&comp, &sources);
        (comp.raw_total_tokens, body)
    } else {
        let raw: usize = sources.values().map(|t| est_tokens(t)).sum();
        (
            raw,
            "(No Python/Markdown skeleton files attached yet; operate on the stated intent.)\n"
                .to_string(),
        )
    };

    let outcome = if node.done_when.is_empty() {
        &node.title
    } else {
        &node.done_when
    };
    let mut header_lines = vec![
        format!("# NODE {} [{}] — {}", node.node_id, node.agent, node.title),
        format!("Outcome: {outcome}"),
        format!(
            "Lifetime: fresh context, <= {} tokens. Exit cleanly once complete.",
            format_with_commas(node.max_tokens)
        ),
    ];

    if !neighbor_found.is_empty() {
        header_lines.push(String::new());
        header_lines.push("## 1-Hop Linked Neighbors (`found`)".to_string());
        for (nid, note) in neighbor_found {
            header_lines.push(format!("- {nid}: {note}"));
        }
    }
    header_lines.push(String::new());
    header_lines.push(skel_body);
    header_lines.push(
        "If you need full raw lines for a stubbed symbol, request hydration by event_id. \
         If blocked on a human decision, output `ASK: <one crisp question>` and stop."
            .to_string(),
    );

    let mut packet = header_lines.join("\n").trim().to_string();
    packet.push('\n');
    let pkt_tok = est_tokens(&packet);
    let ratio = if raw_tok > 0 {
        round_py(raw_tok.max(pkt_tok) as f64 / pkt_tok as f64, 2)
    } else {
        1.0
    };
    (packet, raw_tok, pkt_tok, ratio)
}

struct BrokerInner {
    nodes: HashMap<String, NodeSpec>,
    node_order: Vec<String>,
    asks: HashMap<String, AskItem>,
    ask_order: Vec<String>,
    ask_seq: usize,
    pty_sessions: HashMap<String, Arc<PtySessionHandle>>,
}

pub struct NodeBroker {
    pub repo_root: PathBuf,
    pub state_dir: PathBuf,
    python_bin: String,
    ag_sdk_cached: OnceLock<(bool, Option<String>)>,
    inner: RwLock<BrokerInner>,
    events_tx: broadcast::Sender<BrokerEvent>,
}

impl NodeBroker {
    pub fn new(repo_root: PathBuf, state_dir: Option<PathBuf>) -> Result<Arc<Self>, String> {
        let repo_root = repo_root
            .canonicalize()
            .unwrap_or_else(|_| repo_root.clone());
        let state_dir = state_dir.unwrap_or_else(|| repo_root.join(".prism_hub"));
        std::fs::create_dir_all(state_dir.join("packets"))
            .map_err(|e| format!("Failed creating packets dir: {e}"))?;
        std::fs::create_dir_all(state_dir.join("logs"))
            .map_err(|e| format!("Failed creating logs dir: {e}"))?;

        let python_bin = detect_python_bin();
        let (events_tx, _) = broadcast::channel(256);

        Ok(Arc::new(Self {
            repo_root,
            state_dir,
            python_bin,
            ag_sdk_cached: OnceLock::new(),
            inner: RwLock::new(BrokerInner {
                nodes: HashMap::new(),
                node_order: Vec::new(),
                asks: HashMap::new(),
                ask_order: Vec::new(),
                ask_seq: 0,
                pty_sessions: HashMap::new(),
            }),
            events_tx,
        }))
    }

    pub fn subscribe_events(&self) -> broadcast::Receiver<BrokerEvent> {
        self.events_tx.subscribe()
    }

    fn emit(&self, kind: &str, node_id: Option<&str>, payload: Value) {
        let _ = self.events_tx.send(BrokerEvent {
            kind: kind.to_string(),
            node_id: node_id.map(|s| s.to_string()),
            timestamp: now_unix(),
            payload,
        });
    }

    pub fn detect_installed_adapters(&self) -> Value {
        let adapters = default_adapters(&self.python_bin);
        let mut map = serde_json::Map::new();
        for (key, ad) in adapters {
            if key == "ag-sdk" {
                let (ok, path) = self
                    .ag_sdk_cached
                    .get_or_init(|| probe_ag_sdk(&self.python_bin));
                map.insert(
                    key.to_string(),
                    json!({
                        "available": ok,
                        "path": path,
                        "install_hint": ad.install_hint,
                    }),
                );
            } else {
                let path = find_in_path(ad.binary);
                map.insert(
                    key.to_string(),
                    json!({
                        "available": path.is_some(),
                        "path": path,
                        "install_hint": ad.install_hint,
                    }),
                );
            }
        }
        let tmux_path = find_in_path("tmux");
        map.insert(
            "tmux".to_string(),
            json!({ "available": tmux_path.is_some(), "path": tmux_path }),
        );
        let hyper_exists = Path::new("/Applications/Hyper.app").exists();
        map.insert(
            "hyper_app".to_string(),
            json!({ "available": hyper_exists, "path": "/Applications/Hyper.app" }),
        );
        Value::Object(map)
    }

    pub fn add_node(&self, req: AddNodeRequest) -> Result<NodeSpecPublic, String> {
        let mut inner = self.inner.write().unwrap();
        let neighbors: Vec<(String, String)> = req
            .links_to
            .iter()
            .filter_map(|nid| {
                inner.nodes.get(nid).and_then(|n| {
                    if n.found.is_empty() {
                        None
                    } else {
                        Some((nid.clone(), n.found.clone()))
                    }
                })
            })
            .collect();

        let mut node = NodeSpec {
            node_id: req.node_id.clone(),
            title: req.title,
            agent: req.agent,
            files: req.files,
            links_to: req.links_to,
            focus_ids: req.focus_ids,
            sidechain_key_ids: req.sidechain_key_ids,
            done_when: req.done_when,
            max_tokens: req.max_tokens,
            status: "ready".to_string(),
            raw_tokens: 0,
            packet_tokens: 0,
            compression_ratio: 1.0,
            found: String::new(),
            output_tail: String::new(),
            packet_text: String::new(),
        };

        let (packet, raw_tok, pkt_tok, ratio) =
            build_minimal_node_packet(&node, &self.repo_root, &neighbors);
        node.packet_text = packet.clone();
        node.raw_tokens = raw_tok;
        node.packet_tokens = pkt_tok;
        node.compression_ratio = ratio;

        let pkt_path = self.state_dir.join("packets").join(format!("{}.md", node.node_id));
        std::fs::write(&pkt_path, &packet)
            .map_err(|e| format!("Failed writing packet file: {e}"))?;

        if !inner.nodes.contains_key(&node.node_id) {
            inner.node_order.push(node.node_id.clone());
        }
        let pub_view = NodeSpecPublic::from(&node);
        inner.nodes.insert(node.node_id.clone(), node);
        drop(inner);

        self.emit(
            "node_added",
            Some(&pub_view.node_id),
            serde_json::to_value(&pub_view).unwrap_or(Value::Null),
        );
        Ok(pub_view)
    }

    pub fn get_packet(&self, node_id: &str) -> Option<(String, usize)> {
        let inner = self.inner.read().unwrap();
        inner
            .nodes
            .get(node_id)
            .map(|n| (n.packet_text.clone(), n.packet_tokens))
    }

    pub fn sidechain_duck(
        &self,
        node_id: &str,
        key_ids: Vec<String>,
    ) -> Result<NodeSpecPublic, String> {
        let mut inner = self.inner.write().unwrap();
        let links_to = inner
            .nodes
            .get(node_id)
            .ok_or_else(|| format!("Unknown node '{node_id}'"))?
            .links_to
            .clone();

        let neighbors: Vec<(String, String)> = links_to
            .iter()
            .filter_map(|nid| {
                inner.nodes.get(nid).and_then(|n| {
                    if n.found.is_empty() {
                        None
                    } else {
                        Some((nid.clone(), n.found.clone()))
                    }
                })
            })
            .collect();

        let node = inner.nodes.get_mut(node_id).unwrap();
        node.sidechain_key_ids = key_ids;
        let (packet, raw_tok, pkt_tok, ratio) =
            build_minimal_node_packet(node, &self.repo_root, &neighbors);
        node.packet_text = packet.clone();
        node.raw_tokens = raw_tok;
        node.packet_tokens = pkt_tok;
        node.compression_ratio = ratio;

        let pkt_path = self.state_dir.join("packets").join(format!("{node_id}.md"));
        std::fs::write(&pkt_path, &packet)
            .map_err(|e| format!("Failed writing ducked packet file: {e}"))?;

        let pub_view = NodeSpecPublic::from(&*node);
        drop(inner);

        self.emit(
            "node_ducked",
            Some(node_id),
            serde_json::to_value(&pub_view).unwrap_or(Value::Null),
        );
        Ok(pub_view)
    }

    pub fn post_ask(&self, node_id: &str, question: &str) -> AskItem {
        let mut inner = self.inner.write().unwrap();
        inner.ask_seq += 1;
        let ask_id = format!("ASK-{:03}", inner.ask_seq);
        let item = AskItem {
            ask_id: ask_id.clone(),
            node_id: node_id.to_string(),
            question: question.to_string(),
            answer: String::new(),
            status: "open".to_string(),
            created_at: now_unix(),
            answered_at: None,
        };
        inner.ask_order.push(ask_id.clone());
        inner.asks.insert(ask_id, item.clone());
        if let Some(node) = inner.nodes.get_mut(node_id) {
            node.status = "waiting_input".to_string();
        }
        drop(inner);

        self.emit(
            "ask_opened",
            Some(node_id),
            serde_json::to_value(&item).unwrap_or(Value::Null),
        );
        item
    }

    pub fn answer_ask(&self, ask_id_or_node: &str, answer: &str) -> Result<AskItem, String> {
        let (item, live_pty) = {
            let mut inner = self.inner.write().unwrap();
            let resolved_id = if inner.asks.contains_key(ask_id_or_node) {
                ask_id_or_node.to_string()
            } else {
                inner
                    .ask_order
                    .iter()
                    .rev()
                    .find(|aid| {
                        inner
                            .asks
                            .get(*aid)
                            .map(|a| a.node_id == ask_id_or_node && a.status == "open")
                            .unwrap_or(false)
                    })
                    .cloned()
                    .ok_or_else(|| format!("No open ask matching '{ask_id_or_node}'"))?
            };

            let item = {
                let target = inner.asks.get_mut(&resolved_id).unwrap();
                target.answer = answer.to_string();
                target.status = "answered".to_string();
                target.answered_at = Some(now_unix());
                target.clone()
            };

            let live_pty = inner
                .pty_sessions
                .get(&item.node_id)
                .filter(|h| h.is_running())
                .cloned();

            if let Some(node) = inner.nodes.get_mut(&item.node_id) {
                // If a live PTY worker is running, keep status "running" while injecting answer mid-turn;
                // otherwise mark "ready" for re-dispatch (1-to-1 with Python broker).
                node.status = if live_pty.is_some() {
                    "running".to_string()
                } else {
                    "ready".to_string()
                };
                node.packet_text = format!(
                    "{}\n\n## User Answer ({} — Sidechain Priority)\n- Q: {}\n- A: {}\n",
                    node.packet_text.trim_end(),
                    item.ask_id,
                    item.question,
                    answer
                );
                node.packet_tokens = est_tokens(&node.packet_text);
                let pkt_path = self
                    .state_dir
                    .join("packets")
                    .join(format!("{}.md", node.node_id));
                let _ = std::fs::write(&pkt_path, &node.packet_text);
            }

            (item, live_pty)
        };

        // Bidirectional PTY mid-turn injection!
        if let Some(pty) = live_pty {
            pty.write_input(answer, true)?;
            self.emit(
                "pty_input_injected",
                Some(&item.node_id),
                json!({ "ask_id": item.ask_id, "answer": answer }),
            );
        }

        self.emit(
            "ask_answered",
            Some(&item.node_id),
            serde_json::to_value(&item).unwrap_or(Value::Null),
        );
        Ok(item)
    }

    pub fn complete_node(
        &self,
        node_id: &str,
        found: String,
        status: String,
    ) -> Result<NodeSpecPublic, String> {
        let mut inner = self.inner.write().unwrap();
        let node = inner
            .nodes
            .get_mut(node_id)
            .ok_or_else(|| format!("Unknown node '{node_id}'"))?;
        node.found = found;
        node.status = status;
        let pub_view = NodeSpecPublic::from(&*node);
        drop(inner);

        self.emit(
            "node_completed",
            Some(node_id),
            serde_json::to_value(&pub_view).unwrap_or(Value::Null),
        );
        Ok(pub_view)
    }

    pub fn hydrate_node_spans(
        &self,
        node_id: &str,
        event_ids: &[String],
    ) -> Result<Vec<HydratedSpan>, String> {
        let files = {
            let inner = self.inner.read().unwrap();
            inner
                .nodes
                .get(node_id)
                .ok_or_else(|| format!("Unknown node '{node_id}'"))?
                .files
                .clone()
        };

        let mut sources: HashMap<String, String> = HashMap::new();
        let mut events: Vec<SkeletonEvent> = Vec::new();
        for rel in &files {
            let norm = rel.replace('\\', "/");
            let norm = norm.trim_start_matches("./").to_string();
            let p = self.repo_root.join(&norm);
            if !p.is_file() {
                continue;
            }
            let Ok(bytes) = std::fs::read(&p) else {
                continue;
            };
            let txt = String::from_utf8_lossy(&bytes).into_owned();
            if norm.ends_with(".py") {
                events.extend(extract_python_skeleton(&txt, &norm, None));
            } else if norm.ends_with(".md") {
                events.extend(extract_markdown_skeleton(&txt, &norm, None));
            }
            sources.insert(norm, txt);
        }

        Ok(hydrate_spans(&events, &sources, event_ids))
    }

    pub async fn dispatch_node(
        self: &Arc<Self>,
        req: DispatchRequest,
    ) -> Result<Value, String> {
        let adapters = default_adapters(&self.python_bin);
        let (node_snapshot, adapter) = {
            let inner = self.inner.read().unwrap();
            let node = inner
                .nodes
                .get(&req.node_id)
                .ok_or_else(|| format!("Unknown node '{}'", req.node_id))?
                .clone();
            let ad = adapters
                .get(node.agent.as_str())
                .cloned()
                .unwrap_or_else(|| adapters["claude"].clone());
            (node, ad)
        };

        let argv = req
            .cmd_override
            .clone()
            .unwrap_or_else(|| {
                if req.pty {
                    adapter.pty_argv.clone()
                } else {
                    adapter.headless_argv.clone()
                }
            });

        let pkt_file = self
            .state_dir
            .join("packets")
            .join(format!("{}.md", node_snapshot.node_id));
        let log_file = self
            .state_dir
            .join("logs")
            .join(format!("{}.log", node_snapshot.node_id));
        let pkt_file_str = pkt_file.to_string_lossy().into_owned();
        let log_file_str = log_file.to_string_lossy().into_owned();

        let pane_target = req.tmux_session.as_ref().map(|sess| {
            if node_snapshot.agent == "claude" {
                format!("{sess}:0.2")
            } else {
                format!("{sess}:0.3")
            }
        });
        let pane_cmd = format!(
            "{} | tee {}",
            adapter
                .interactive_cmd_template
                .replace("{prompt_file}", &shell_quote(&pkt_file_str)),
            shell_quote(&log_file_str)
        );

        if req.dry_run {
            return Ok(json!({
                "node_id": req.node_id,
                "agent": node_snapshot.agent,
                "dry_run": true,
                "argv": argv,
                "tmux_target": pane_target,
                "tmux_cmd": req.tmux_session.as_ref().map(|_| pane_cmd),
                "packet_file": pkt_file_str,
                "raw_tokens": node_snapshot.raw_tokens,
                "packet_tokens": node_snapshot.packet_tokens,
                "compression_ratio": node_snapshot.compression_ratio,
            }));
        }

        // Mode 1: tmux pane dispatch
        if let Some(sess) = req.tmux_session {
            let live_target = resolve_tmux_pane(&sess, &node_snapshot.agent);
            {
                let mut inner = self.inner.write().unwrap();
                if let Some(n) = inner.nodes.get_mut(&req.node_id) {
                    n.status = "running".to_string();
                }
            }
            let status = Command::new("tmux")
                .args(["send-keys", "-t", &live_target, &pane_cmd, "C-m"])
                .current_dir(&self.repo_root)
                .status()
                .map_err(|e| format!("Failed invoking tmux: {e}"))?;
            if !status.success() {
                return Err(format!("tmux send-keys exited with status {status}"));
            }
            return Ok(json!({
                "node_id": req.node_id,
                "status": "running",
                "mode": "tmux_pane",
                "tmux_target": live_target,
                "packet_file": pkt_file_str,
                "log_file": log_file_str,
            }));
        }

        // Mode 2: Native Bidirectional PTY Supervision (Rust-only superpower!)
        if req.pty {
            {
                let mut inner = self.inner.write().unwrap();
                if let Some(n) = inner.nodes.get_mut(&req.node_id) {
                    n.status = "running".to_string();
                }
            }

            let initial_input = if let Some(init) = req.pty_initial_input {
                Some(init)
            } else if req.pty_send_packet.unwrap_or(req.cmd_override.is_none()) {
                Some(node_snapshot.packet_text.clone())
            } else {
                None
            };

            let broker_chunk = Arc::clone(self);
            let nid_chunk = req.node_id.clone();

            let broker_ask = Arc::clone(self);
            let nid_ask = req.node_id.clone();

            let broker_exit = Arc::clone(self);
            let nid_exit = req.node_id.clone();

            let callbacks = PtySpawnCallbacks {
                on_chunk: Box::new(move |chunk: &str| {
                    broker_chunk.emit(
                        "pty_output",
                        Some(&nid_chunk),
                        json!({ "chunk": chunk }),
                    );
                }),
                on_ask: Box::new(move |question: String| {
                    broker_ask.post_ask(&nid_ask, &question);
                }),
                on_exit: Box::new(move |exit_code: u32, summary: String| {
                    let mut inner = broker_exit.inner.write().unwrap();
                    let tail = inner
                        .pty_sessions
                        .get(&nid_exit)
                        .map(|h| h.info().output_tail)
                        .unwrap_or_default();
                    if let Some(n) = inner.nodes.get_mut(&nid_exit) {
                        n.output_tail = tail;
                        if exit_code != 0 {
                            n.status = "error".to_string();
                            n.found = summary.chars().take(240).collect();
                        } else if n.status != "waiting_input" {
                            n.status = "done".to_string();
                            n.found = if summary.is_empty() {
                                "completed".to_string()
                            } else {
                                summary.chars().take(240).collect()
                            };
                        }
                    }
                    drop(inner);
                    broker_exit.emit(
                        "pty_exited",
                        Some(&nid_exit),
                        json!({ "exit_code": exit_code }),
                    );
                }),
            };

            let handle = spawn_pty_worker(
                req.node_id.clone(),
                &argv,
                self.repo_root.clone(),
                pkt_file,
                log_file,
                initial_input,
                callbacks,
            )?;

            {
                let mut inner = self.inner.write().unwrap();
                inner.pty_sessions.insert(req.node_id.clone(), handle);
            }

            return Ok(json!({
                "node_id": req.node_id,
                "status": "running",
                "mode": "pty",
                "argv": argv,
                "packet_file": pkt_file_str,
                "log_file": log_file_str,
            }));
        }

        // Mode 3: Headless subprocess (1-to-1 parity with Python `NodeBroker.dispatch_node`)
        if argv.is_empty() {
            return Err("Empty dispatch command".to_string());
        }
        {
            let mut inner = self.inner.write().unwrap();
            if let Some(n) = inner.nodes.get_mut(&req.node_id) {
                n.status = "running".to_string();
            }
        }

        let mut child = tokio::process::Command::new(&argv[0])
            .args(&argv[1..])
            .current_dir(&self.repo_root)
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::piped())
            .spawn()
            .map_err(|e| format!("Failed spawning '{}': {e}", argv[0]))?;

        if let Some(mut stdin) = child.stdin.take() {
            let _ = stdin.write_all(node_snapshot.packet_text.as_bytes()).await;
            let _ = stdin.shutdown().await;
        }

        let output = child
            .wait_with_output()
            .await
            .map_err(|e| format!("Failed waiting for worker: {e}"))?;

        let returncode = output.status.code().unwrap_or(1);
        let out_text = String::from_utf8_lossy(&output.stdout).trim().to_string();
        let err_text = String::from_utf8_lossy(&output.stderr).trim().to_string();

        let ask_lines: Vec<String> = out_text
            .lines()
            .filter_map(|ln| ln.trim().strip_prefix("ASK:").map(|q| q.trim().to_string()))
            .collect();

        let tail_start = out_text.len().saturating_sub(1200);
        let mut tail_start_valid = tail_start;
        while tail_start_valid < out_text.len() && !out_text.is_char_boundary(tail_start_valid) {
            tail_start_valid += 1;
        }
        let output_tail = out_text[tail_start_valid..].to_string();

        if returncode != 0 {
            let found_msg: String = if !err_text.is_empty() {
                err_text
            } else if !out_text.is_empty() {
                out_text
            } else {
                format!("exit {returncode}")
            }
            .chars()
            .take(240)
            .collect();

            let mut inner = self.inner.write().unwrap();
            if let Some(n) = inner.nodes.get_mut(&req.node_id) {
                n.output_tail = output_tail.clone();
                n.status = "error".to_string();
                n.found = found_msg.clone();
            }
            return Ok(json!({
                "node_id": req.node_id,
                "status": "error",
                "returncode": returncode,
                "found": found_msg,
                "output_tail": output_tail,
            }));
        }

        if let Some(question) = ask_lines.last() {
            {
                let mut inner = self.inner.write().unwrap();
                if let Some(n) = inner.nodes.get_mut(&req.node_id) {
                    n.output_tail = output_tail;
                }
            }
            let ask_item = self.post_ask(&req.node_id, question);
            return Ok(json!({
                "node_id": req.node_id,
                "status": "waiting_input",
                "ask": ask_item,
                "returncode": returncode,
            }));
        }

        let found_msg: String = out_text
            .lines()
            .last()
            .map(|l| l.chars().take(240).collect())
            .filter(|s: &String| !s.is_empty())
            .unwrap_or_else(|| "completed".to_string());

        {
            let mut inner = self.inner.write().unwrap();
            if let Some(n) = inner.nodes.get_mut(&req.node_id) {
                n.output_tail = output_tail.clone();
                n.status = "done".to_string();
                n.found = found_msg.clone();
            }
        }

        Ok(json!({
            "node_id": req.node_id,
            "status": "done",
            "returncode": returncode,
            "found": found_msg,
            "output_tail": output_tail,
        }))
    }

    pub fn send_pty_input(
        &self,
        node_id: &str,
        text: &str,
        newline: bool,
    ) -> Result<Value, String> {
        let handle = {
            let inner = self.inner.read().unwrap();
            inner
                .pty_sessions
                .get(node_id)
                .cloned()
                .ok_or_else(|| format!("No active PTY session for node '{node_id}'"))?
        };
        let bytes = handle.write_input(text, newline)?;
        Ok(json!({
            "node_id": node_id,
            "bytes_written": bytes,
            "running": handle.is_running(),
        }))
    }

    pub fn get_pty_output(&self, node_id: &str) -> Result<PtySessionInfo, String> {
        let handle = {
            let inner = self.inner.read().unwrap();
            inner
                .pty_sessions
                .get(node_id)
                .cloned()
                .ok_or_else(|| format!("No PTY session for node '{node_id}'"))?
        };
        Ok(handle.info())
    }

    pub fn snapshot(&self) -> Value {
        let inner = self.inner.read().unwrap();
        let nodes: Vec<NodeSpecPublic> = inner
            .node_order
            .iter()
            .filter_map(|id| inner.nodes.get(id).map(NodeSpecPublic::from))
            .collect();
        let open_asks: Vec<AskItem> = inner
            .ask_order
            .iter()
            .filter_map(|id| inner.asks.get(id))
            .filter(|a| a.status == "open")
            .cloned()
            .collect();
        let pty_sessions: Vec<PtySessionInfo> = inner
            .pty_sessions
            .values()
            .map(|h| h.info())
            .collect();
        drop(inner);

        json!({
            "backend": "rust",
            "capabilities": ["http", "subprocess", "tmux", "pty", "sse"],
            "repo_root": self.repo_root.to_string_lossy(),
            "adapters": self.detect_installed_adapters(),
            "nodes": nodes,
            "open_asks": open_asks,
            "pty_sessions": pty_sessions,
        })
    }
}
