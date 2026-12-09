//! Prism Pre-LLM Token Skeleton — Native Rust Extractor, Multiband Compressor & Hydrator.
//!
//! Provides zero-Python-runtime parity with `prism/skeleton.py`:
//! - Python top-level function / async function / class extraction (string, triple-quote,
//!   and bracket-depth aware so multiline signatures & docstrings resolve cleanly)
//! - Markdown heading skeleton extraction
//! - Relative tier assignment, 12-band multiband compression & sidechain ducking
//! - Exact 100% lossless span hydration

use crate::envelope::{default_band_spec, multiband_compress_bands, round_py};
use regex::Regex;
use serde::Serialize;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::OnceLock;

#[derive(Debug, Clone)]
#[allow(dead_code)]
pub struct SkeletonEvent {
    pub event_id: String,
    pub path: String,
    pub start_line: usize, // 1-indexed inclusive
    pub end_line: usize,   // 1-indexed inclusive
    pub kind: String,      // "func" | "async_func" | "class" | "heading"
    pub band: String,
    pub signature: String,
    pub raw_tokens: usize,
    pub stub_tokens: usize,
    pub addr_tokens: usize,
    pub novelty_crest: f64,
    pub section_progress: f64,
    pub relative_tier: String, // "high" | "mid" | "low"
}

#[derive(Debug, Clone)]
#[allow(dead_code)]
pub struct CompressedEvent {
    pub event: SkeletonEvent,
    pub mode: String, // "full" | "stub" | "addr"
    pub tokens_used: usize,
    pub reason: String,
}

#[derive(Debug, Clone)]
#[allow(dead_code)]
pub struct CompressedSkeleton {
    pub events: Vec<CompressedEvent>,
    pub raw_total_tokens: usize,
    pub compressed_total_tokens: usize,
    pub compression_ratio: f64,
    pub per_band_raw: BTreeMap<String, usize>,
    pub per_band_compressed: BTreeMap<String, usize>,
    pub sidechain_active: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct HydratedSpan {
    pub event_id: String,
    pub path: String,
    pub start_line: usize,
    pub end_line: usize,
    pub source: String,
    pub tokens: usize,
}

/// Estimate tokens using UTF-8 byte length / 4 with Python banker's rounding.
pub fn est_tokens(text: &str) -> usize {
    let est = (text.len() as f64 / 4.0).round_ties_even() as usize;
    est.max(1)
}

fn md_heading_regex() -> &'static Regex {
    static RX: OnceLock<Regex> = OnceLock::new();
    RX.get_or_init(|| Regex::new(r"^#{1,3}\s+\S").unwrap())
}

fn slug_regex() -> &'static Regex {
    static RX: OnceLock<Regex> = OnceLock::new();
    RX.get_or_init(|| Regex::new(r"[^a-z0-9]+").unwrap())
}

fn is_common_stop(w: &str) -> bool {
    matches!(
        w,
        "the"
            | "and"
            | "for"
            | "with"
            | "that"
            | "this"
            | "from"
            | "return"
            | "self"
            | "none"
            | "true"
            | "false"
            | "def"
            | "class"
            | "import"
            | "else"
            | "elif"
            | "not"
            | "are"
            | "was"
    )
}

pub fn novelty_crest(text: &str) -> f64 {
    let bytes = text.as_bytes();
    let mut total: usize = 0;
    let mut long_count: usize = 0;
    let mut unique: HashSet<String> = HashSet::new();
    let mut i = 0;

    while i < bytes.len() {
        let b = bytes[i];
        if b.is_ascii_alphabetic() || b == b'_' {
            let start = i;
            i += 1;
            while i < bytes.len() && (bytes[i].is_ascii_alphanumeric() || bytes[i] == b'_') {
                i += 1;
            }
            let len = i - start;
            if len >= 3 {
                let low = text[start..i].to_ascii_lowercase();
                if !is_common_stop(&low) {
                    total += 1;
                    if len >= 8 {
                        long_count += 1;
                    }
                    unique.insert(low);
                }
            }
        } else {
            i += 1;
        }
    }

    if total == 0 {
        return 0.0;
    }
    let unique_ratio = unique.len() as f64 / total as f64;
    let long_ratio = long_count as f64 / total as f64;
    round_py((0.65 * unique_ratio + 0.35 * long_ratio).min(1.0), 4)
}

/// Infer the 12-band SE channel from repo path & AST kind.
/// Matches `prism/skeleton.py::infer_se_band`.
pub fn infer_se_band(path: &str, _kind: &str, signature: &str) -> String {
    let low = path.replace('\\', "/").to_ascii_lowercase();
    let sig_low = signature.to_ascii_lowercase();

    if low.ends_with(".md") {
        if ["deploy", "infra", "ci", "devops"]
            .iter()
            .any(|k| low.contains(k))
        {
            return "DEVOPS".to_string();
        }
        if ["backlog", "process", "agreement", "agents", "skill"]
            .iter()
            .any(|k| low.contains(k))
        {
            return "PROCESS".to_string();
        }
        if ["frontend", "design", "ui"]
            .iter()
            .any(|k| low.contains(k))
        {
            return "INTERACTION".to_string();
        }
        return "ARCH".to_string();
    }
    if low.contains("test") {
        if ["e2e", "smoke", "integration"]
            .iter()
            .any(|k| low.contains(k))
        {
            return "INTEGRATION".to_string();
        }
        return "UNIT".to_string();
    }
    if ["schema", "types", "contract", "protocol"]
        .iter()
        .any(|k| low.contains(k))
        || sig_low.contains("dataclass")
    {
        return "TYPES".to_string();
    }
    if ["router", "route", "endpoint", "openapi"]
        .iter()
        .any(|k| low.contains(k))
        || sig_low.contains("@router.")
    {
        return "CONTRACT".to_string();
    }
    if low.starts_with("ui/")
        || low.starts_with("web/")
        || low.starts_with("frontend/")
        || low.ends_with(".tsx")
        || low.ends_with(".jsx")
    {
        return "VIEW".to_string();
    }
    if low.starts_with("api/") || low.starts_with("server/") || low.starts_with("bin/") {
        return "CONTROLLER".to_string();
    }
    "MODEL".to_string()
}

/// Format an integer with thousands commas (e.g. `12,651`), matching Python `{:,}`.
pub fn format_with_commas(n: usize) -> String {
    let s = n.to_string();
    let mut out = String::with_capacity(s.len() + s.len() / 3);
    for (idx, ch) in s.chars().enumerate() {
        if idx > 0 && (s.len() - idx) % 3 == 0 {
            out.push(',');
        }
        out.push(ch);
    }
    out
}

/// Lex-state metadata computed for each line in a Python source file so multiline
/// strings (`"""`/`'''`) and bracketed expressions never produce false top-level matches.
#[derive(Debug, Clone, Copy)]
struct PyLineState {
    /// True if this line begins inside an open triple-quoted string or open bracket pair.
    starts_in_continuation: bool,
    /// True if this line ends inside an open triple-quoted string.
    ends_in_triple: bool,
    /// Bracket nesting depth at end of line.
    end_bracket_depth: usize,
    /// Leading space/tab indent (tab = 4 spaces).
    indent: usize,
    /// True if line (outside triple-string) is empty or only a `#` comment.
    is_blank_or_comment: bool,
}

fn scan_python_lines(lines: &[&str]) -> Vec<PyLineState> {
    let mut states = Vec::with_capacity(lines.len());
    let mut in_triple: Option<&[u8; 3]> = None;
    let mut bracket_depth: usize = 0;

    for &line in lines {
        let starts_in_continuation = in_triple.is_some() || bracket_depth > 0;
        let indent = line
            .bytes()
            .take_while(|&b| b == b' ' || b == b'\t')
            .map(|b| if b == b'\t' { 4 } else { 1 })
            .sum();
        let trimmed = line.trim();
        let is_blank_or_comment =
            in_triple.is_none() && (trimmed.is_empty() || trimmed.starts_with('#'));

        let bytes = line.as_bytes();
        let mut i = 0;
        let mut in_single_quote: Option<u8> = None;

        while i < bytes.len() {
            if let Some(delim) = in_triple {
                if bytes[i] == b'\\' {
                    i += 2;
                    continue;
                }
                if i + 3 <= bytes.len() && &bytes[i..i + 3] == delim {
                    in_triple = None;
                    i += 3;
                    continue;
                }
                i += 1;
                continue;
            }
            if let Some(q) = in_single_quote {
                if bytes[i] == b'\\' {
                    i += 2;
                    continue;
                }
                if bytes[i] == q {
                    in_single_quote = None;
                }
                i += 1;
                continue;
            }

            match bytes[i] {
                b'#' => break, // rest of line is comment
                b'"' => {
                    if i + 3 <= bytes.len() && &bytes[i..i + 3] == b"\"\"\"" {
                        in_triple = Some(b"\"\"\"");
                        i += 3;
                        continue;
                    }
                    in_single_quote = Some(b'"');
                }
                b'\'' => {
                    if i + 3 <= bytes.len() && &bytes[i..i + 3] == b"'''" {
                        in_triple = Some(b"'''");
                        i += 3;
                        continue;
                    }
                    in_single_quote = Some(b'\'');
                }
                b'(' | b'[' | b'{' => bracket_depth += 1,
                b')' | b']' | b'}' => bracket_depth = bracket_depth.saturating_sub(1),
                _ => {}
            }
            i += 1;
        }

        states.push(PyLineState {
            starts_in_continuation,
            ends_in_triple: in_triple.is_some(),
            end_bracket_depth: bracket_depth,
            indent,
            is_blank_or_comment,
        });
    }

    states
}

fn parse_py_ident(s: &str) -> Option<&str> {
    let end = s
        .bytes()
        .take_while(|b| b.is_ascii_alphanumeric() || *b == b'_')
        .count();
    if end == 0 {
        None
    } else {
        Some(&s[..end])
    }
}

/// Extract the first line of a Python docstring right after the `def`/`class` header line.
fn extract_first_docstring_line(lines: &[&str], body_start_idx: usize, end_idx: usize) -> String {
    let mut idx = body_start_idx;
    while idx <= end_idx && idx < lines.len() {
        let t = lines[idx].trim();
        if t.is_empty() || t.starts_with('#') {
            idx += 1;
            continue;
        }
        // Strip optional string prefixes like r, u, f, b
        let after_prefix = t.trim_start_matches(|c: char| matches!(c, 'r' | 'R' | 'u' | 'U' | 'b' | 'B' | 'f' | 'F'));
        let quote = if after_prefix.starts_with("\"\"\"") {
            Some("\"\"\"")
        } else if after_prefix.starts_with("'''") {
            Some("'''")
        } else if after_prefix.starts_with('"') {
            Some("\"")
        } else if after_prefix.starts_with('\'') {
            Some("'")
        } else {
            None
        };
        let Some(q) = quote else {
            return String::new();
        };

        let rest = &after_prefix[q.len()..];
        let mut raw_doc = String::new();
        if let Some(pos) = rest.find(q) {
            raw_doc.push_str(&rest[..pos]);
        } else {
            raw_doc.push_str(rest);
            let mut j = idx + 1;
            while j <= end_idx && j < lines.len() {
                raw_doc.push('\n');
                if let Some(pos) = lines[j].find(q) {
                    raw_doc.push_str(&lines[j][..pos]);
                    break;
                }
                raw_doc.push_str(lines[j]);
                j += 1;
            }
        }
        let first = raw_doc
            .trim()
            .lines()
            .next()
            .unwrap_or("")
            .trim();
        if first.len() > 96 {
            let truncated: String = first.chars().take(96).collect();
            return format!("{truncated}...");
        }
        return first.to_string();
    }
    String::new()
}

/// Collapse a possibly multi-line Python `def` header into a crisp single-line signature.
fn format_def_signature(
    lines: &[&str],
    header_start: usize,
    header_end: usize,
    decorators: &[String],
    doc: &str,
) -> String {
    let mut joined = String::new();
    for &ln in &lines[header_start..=header_end] {
        // Strip inline comments only if outside quotes (simple heuristic: keep up to '#' when safe)
        let part = strip_trailing_comment(ln).trim();
        if part.is_empty() {
            continue;
        }
        if !joined.is_empty() {
            joined.push(' ');
        }
        joined.push_str(part);
    }
    // Trim trailing ':' and any single-line body after ':'
    let sig_core = if let Some(colon_idx) = find_header_colon(&joined) {
        joined[..colon_idx].trim()
    } else {
        joined.trim().trim_end_matches(':')
    };
    // Normalize whitespace around commas/parens lightly
    let compact = sig_core
        .replace("( ", "(")
        .replace(" )", ")")
        .replace(", )", ")");

    let mut sig = if decorators.is_empty() {
        compact
    } else {
        format!("{} {}", decorators.join(" "), compact)
    };
    if !doc.is_empty() {
        sig.push_str("  # ");
        sig.push_str(doc);
    }
    sig
}

fn strip_trailing_comment(line: &str) -> &str {
    let bytes = line.as_bytes();
    let mut quote: Option<u8> = None;
    let mut i = 0;
    while i < bytes.len() {
        if let Some(q) = quote {
            if bytes[i] == b'\\' {
                i += 2;
                continue;
            }
            if bytes[i] == q {
                quote = None;
            }
        } else {
            match bytes[i] {
                b'#' => return &line[..i],
                b'"' | b'\'' => quote = Some(bytes[i]),
                _ => {}
            }
        }
        i += 1;
    }
    line
}

fn find_header_colon(s: &str) -> Option<usize> {
    let bytes = s.as_bytes();
    let mut depth: usize = 0;
    let mut quote: Option<u8> = None;
    let mut i = 0;
    while i < bytes.len() {
        if let Some(q) = quote {
            if bytes[i] == b'\\' {
                i += 2;
                continue;
            }
            if bytes[i] == q {
                quote = None;
            }
        } else {
            match bytes[i] {
                b'"' | b'\'' => quote = Some(bytes[i]),
                b'(' | b'[' | b'{' => depth += 1,
                b')' | b']' | b'}' => depth = depth.saturating_sub(1),
                b':' if depth == 0 => return Some(i),
                _ => {}
            }
        }
        i += 1;
    }
    None
}

/// Extract address-tagged `SkeletonEvent`s from a Python source file (zero Python runtime).
/// Mirrors `prism/skeleton.py::extract_python_skeleton`.
pub fn extract_python_skeleton(source: &str, path: &str, band_override: Option<&str>) -> Vec<SkeletonEvent> {
    let lines: Vec<&str> = source.lines().collect();
    let total_lines = lines.len().max(1);
    if lines.is_empty() {
        return Vec::new();
    }

    let states = scan_python_lines(&lines);
    let mut events = Vec::new();
    let mut pending_decorators: Vec<String> = Vec::new();

    let mut i = 0;
    while i < lines.len() {
        let st = states[i];
        if st.starts_in_continuation || st.is_blank_or_comment {
            i += 1;
            continue;
        }
        if st.indent != 0 {
            pending_decorators.clear();
            i += 1;
            continue;
        }

        let trimmed = lines[i].trim_start();
        if trimmed.starts_with('@') {
            // Collect multiline decorator if bracketed
            let mut dec = strip_trailing_comment(trimmed).trim().to_string();
            let mut d_end = i;
            while d_end + 1 < lines.len()
                && (states[d_end].end_bracket_depth > 0 || states[d_end].ends_in_triple)
            {
                d_end += 1;
                let next_part = strip_trailing_comment(lines[d_end]).trim();
                if !next_part.is_empty() {
                    dec.push(' ');
                    dec.push_str(next_part);
                }
            }
            pending_decorators.push(dec);
            i = d_end + 1;
            continue;
        }

        let (kind, name_opt) = if let Some(rest) = trimmed.strip_prefix("def ") {
            ("func", parse_py_ident(rest.trim_start()))
        } else if let Some(rest) = trimmed.strip_prefix("async def ") {
            ("async_func", parse_py_ident(rest.trim_start()))
        } else if let Some(rest) = trimmed.strip_prefix("class ") {
            ("class", parse_py_ident(rest.trim_start()))
        } else {
            pending_decorators.clear();
            i += 1;
            continue;
        };

        let Some(name) = name_opt else {
            pending_decorators.clear();
            i += 1;
            continue;
        };

        // Find end of def/class header (until bracket_depth == 0 and header colon found)
        let header_start = i;
        let mut header_end = i;
        while header_end + 1 < lines.len()
            && (states[header_end].end_bracket_depth > 0 || states[header_end].ends_in_triple)
        {
            header_end += 1;
        }
        // Also advance if header didn't reach ':' yet on this line (e.g. `-> Ret:\n` on next line)
        while header_end + 1 < lines.len() && find_header_colon(lines[header_end]).is_none() {
            let next_st = states[header_end + 1];
            if !next_st.starts_in_continuation && next_st.indent == 0 && !next_st.is_blank_or_comment
            {
                break;
            }
            header_end += 1;
            if find_header_colon(lines[header_end]).is_some()
                && states[header_end].end_bracket_depth == 0
            {
                break;
            }
        }

        // Check if single-line body (`def foo(): return 1`)
        let is_single_line = if let Some(colon_pos) = find_header_colon(lines[header_end]) {
            let after_colon = strip_trailing_comment(&lines[header_end][colon_pos + 1..]).trim();
            !after_colon.is_empty()
        } else {
            false
        };

        // Find end of top-level block: scan until next non-blank, non-comment, non-continuation indent==0 line
        let mut end_idx = header_end;
        if !is_single_line {
            let mut j = header_end + 1;
            let mut last_content_line = header_end;
            while j < lines.len() {
                let sj = states[j];
                if !sj.starts_in_continuation && !sj.is_blank_or_comment && sj.indent == 0 {
                    break;
                }
                if !sj.is_blank_or_comment || sj.starts_in_continuation || sj.ends_in_triple {
                    last_content_line = j;
                }
                j += 1;
            }
            end_idx = last_content_line;
        }

        let start_line = header_start + 1; // 1-indexed, matching Python AST `node.lineno`
        let end_line = end_idx + 1;
        let raw_chunk = lines[header_start..=end_idx].join("\n");
        let progress = round_py((start_line - 1) as f64 / total_lines as f64, 3);
        let doc = if is_single_line {
            String::new()
        } else {
            extract_first_docstring_line(&lines, header_end + 1, end_idx)
        };

        let eid = format!("{path}::{name}");
        let sig = if kind == "class" {
            // Collect up to 6 direct method names inside the class body
            let mut methods: Vec<String> = Vec::new();
            let mut class_body_indent: Option<usize> = None;
            for k in (header_end + 1)..=end_idx {
                let sk = states[k];
                if sk.starts_in_continuation || sk.is_blank_or_comment {
                    continue;
                }
                let body_indent = *class_body_indent.get_or_insert(sk.indent);
                if sk.indent == body_indent {
                    let lt = lines[k].trim_start();
                    let m_opt = if let Some(r) = lt.strip_prefix("def ") {
                        parse_py_ident(r.trim_start())
                    } else if let Some(r) = lt.strip_prefix("async def ") {
                        parse_py_ident(r.trim_start())
                    } else {
                        None
                    };
                    if let Some(m) = m_opt {
                        methods.push(m.to_string());
                        if methods.len() >= 6 {
                            break;
                        }
                    }
                }
            }
            let mut s = if methods.is_empty() {
                format!("class {name}")
            } else {
                format!("class {name} [{}]", methods.join(", "))
            };
            if !doc.is_empty() {
                s.push_str("  # ");
                s.push_str(&doc);
            }
            s
        } else {
            format_def_signature(&lines, header_start, header_end, &pending_decorators, &doc)
        };

        let ev_band = band_override
            .map(|b| b.to_string())
            .unwrap_or_else(|| infer_se_band(path, kind, &sig));
        let addr_str = format!("{eid} (L{start_line}-L{end_line})");
        let stub_str = format!("{addr_str}: {sig}");

        events.push(SkeletonEvent {
            event_id: eid,
            path: path.to_string(),
            start_line,
            end_line,
            kind: kind.to_string(),
            band: ev_band,
            signature: sig,
            raw_tokens: est_tokens(&raw_chunk),
            stub_tokens: est_tokens(&stub_str),
            addr_tokens: est_tokens(&addr_str),
            novelty_crest: novelty_crest(&raw_chunk),
            section_progress: progress,
            relative_tier: "mid".to_string(),
        });

        pending_decorators.clear();
        i = end_idx + 1;
    }

    events
}

/// Slice a Markdown document by headings (`#`..`###`) into address-tagged `SkeletonEvent`s.
/// Mirrors `prism/skeleton.py::extract_markdown_skeleton`.
pub fn extract_markdown_skeleton(
    source: &str,
    path: &str,
    band_override: Option<&str>,
) -> Vec<SkeletonEvent> {
    let lines: Vec<&str> = source.lines().collect();
    let total_lines = lines.len().max(1);
    let rx = md_heading_regex();

    let mut headings: Vec<(usize, String)> = Vec::new();
    for (idx, &ln) in lines.iter().enumerate() {
        if rx.is_match(ln) {
            headings.push((idx + 1, ln.trim().to_string()));
        }
    }
    if headings.is_empty() {
        headings.push((1, format!("# {path}")));
    }

    let slug_rx = slug_regex();
    let mut events = Vec::with_capacity(headings.len());

    for (idx, (start, hdr)) in headings.iter().enumerate() {
        let start = *start;
        let end = if idx + 1 < headings.len() {
            headings[idx + 1].0 - 1
        } else {
            total_lines
        };
        let slice_end = end.min(lines.len());
        let raw_chunk = if start - 1 < slice_end {
            lines[start - 1..slice_end].join("\n")
        } else {
            String::new()
        };

        // First non-empty prose line after heading as compact contour
        let mut contour = String::new();
        if start < slice_end {
            for &ln in &lines[start..slice_end] {
                let t = ln.trim();
                if !t.is_empty()
                    && !t.starts_with('#')
                    && !t.starts_with('|')
                    && !t.starts_with("```")
                {
                    if t.chars().count() > 100 {
                        let pref: String = t.chars().take(100).collect();
                        contour = format!("{pref}...");
                    } else {
                        contour = t.to_string();
                    }
                    break;
                }
            }
        }

        let stripped_hdr = hdr.trim_start_matches(|c: char| c == '#' || c == ' ').to_ascii_lowercase();
        let slug_raw = slug_rx.replace_all(&stripped_hdr, "-");
        let slug_trimmed = slug_raw.trim_matches('-');
        let slug = if slug_trimmed.is_empty() {
            format!("s{}", idx + 1)
        } else {
            slug_trimmed.to_string()
        };

        let eid = format!("{path}#{slug}");
        let sig = if contour.is_empty() {
            hdr.clone()
        } else {
            format!("{hdr} — {contour}")
        };
        let ev_band = band_override
            .map(|b| b.to_string())
            .unwrap_or_else(|| infer_se_band(path, "heading", &sig));
        let addr_str = format!("{eid} (L{start}-L{end})");
        let stub_str = format!("{addr_str}: {sig}");

        events.push(SkeletonEvent {
            event_id: eid,
            path: path.to_string(),
            start_line: start,
            end_line: end,
            kind: "heading".to_string(),
            band: ev_band,
            signature: sig,
            raw_tokens: est_tokens(&raw_chunk),
            stub_tokens: est_tokens(&stub_str),
            addr_tokens: est_tokens(&addr_str),
            novelty_crest: novelty_crest(&raw_chunk),
            section_progress: round_py((start - 1) as f64 / total_lines as f64, 3),
            relative_tier: "mid".to_string(),
        });
    }

    events
}

/// Rank events relatively into `low` / `mid` / `high` tiers based on `novelty_crest`.
pub fn assign_relative_tiers(events: &[SkeletonEvent]) -> Vec<SkeletonEvent> {
    if events.is_empty() {
        return Vec::new();
    }
    let n = events.len();
    let mut order: Vec<usize> = (0..n).collect();
    order.sort_by(|&a, &b| {
        events[a]
            .novelty_crest
            .total_cmp(&events[b].novelty_crest)
            .then_with(|| a.cmp(&b))
    });

    let mut tiers = vec!["mid"; n];
    for (rank, &idx) in order.iter().enumerate() {
        let frac = (rank + 1) as f64 / n as f64;
        tiers[idx] = if frac <= 1.0 / 3.0 {
            "low"
        } else if frac <= 2.0 / 3.0 {
            "mid"
        } else {
            "high"
        };
    }

    events
        .iter()
        .enumerate()
        .map(|(i, e)| {
            let mut cloned = e.clone();
            cloned.relative_tier = tiers[i].to_string();
            cloned
        })
        .collect()
}

/// Run Multiband Compression + Sidechain Ducking over a Token Skeleton.
/// Mirrors `prism/skeleton.py::compress_skeleton`.
pub fn compress_skeleton(
    events: &[SkeletonEvent],
    sidechain_key_ids: &[String],
    focus_ids: &[String],
) -> CompressedSkeleton {
    let ranked = assign_relative_tiers(events);
    let keys: HashSet<&str> = sidechain_key_ids.iter().map(|s| s.as_str()).collect();
    let focus: HashSet<&str> = focus_ids.iter().map(|s| s.as_str()).collect();
    let sidechain_active = !keys.is_empty();

    let mut raw_by_band: BTreeMap<String, usize> = BTreeMap::new();
    for e in &ranked {
        *raw_by_band.entry(e.band.clone()).or_insert(0) += e.raw_tokens;
    }
    let mb = multiband_compress_bands(&raw_by_band);
    let mut remaining = mb.per_band_compressed.clone();

    let tier_pri = |t: &str| match t {
        "high" => 0u8,
        "mid" => 1u8,
        "low" => 2u8,
        _ => 1u8,
    };

    let mut order: Vec<usize> = (0..ranked.len()).collect();
    order.sort_by(|&a, &b| {
        let pa = if keys.contains(ranked[a].event_id.as_str()) {
            0u8
        } else if focus.contains(ranked[a].event_id.as_str()) {
            1u8
        } else {
            2u8
        };
        let pb = if keys.contains(ranked[b].event_id.as_str()) {
            0u8
        } else if focus.contains(ranked[b].event_id.as_str()) {
            1u8
        } else {
            2u8
        };
        pa.cmp(&pb)
            .then_with(|| tier_pri(&ranked[a].relative_tier).cmp(&tier_pri(&ranked[b].relative_tier)))
            .then_with(|| ranked[b].novelty_crest.total_cmp(&ranked[a].novelty_crest))
            .then_with(|| a.cmp(&b))
    });

    let mut chosen: Vec<Option<CompressedEvent>> = vec![None; ranked.len()];
    for i in order {
        let ev = &ranked[i];
        if keys.contains(ev.event_id.as_str()) {
            chosen[i] = Some(CompressedEvent {
                event: ev.clone(),
                mode: "full".to_string(),
                tokens_used: ev.raw_tokens,
                reason: "sidechain_key".to_string(),
            });
            let rem = remaining.entry(ev.band.clone()).or_insert(0);
            *rem = rem.saturating_sub(ev.raw_tokens);
            continue;
        }
        if focus.contains(ev.event_id.as_str()) {
            chosen[i] = Some(CompressedEvent {
                event: ev.clone(),
                mode: "full".to_string(),
                tokens_used: ev.raw_tokens,
                reason: "focus".to_string(),
            });
            let rem = remaining.entry(ev.band.clone()).or_insert(0);
            *rem = rem.saturating_sub(ev.raw_tokens);
            continue;
        }

        if sidechain_active {
            let rem_val = *remaining.get(&ev.band).unwrap_or(&0);
            if ev.relative_tier == "high" && rem_val >= ev.stub_tokens {
                chosen[i] = Some(CompressedEvent {
                    event: ev.clone(),
                    mode: "stub".to_string(),
                    tokens_used: ev.stub_tokens,
                    reason: "sidechain_ducked".to_string(),
                });
                *remaining.entry(ev.band.clone()).or_insert(0) -= ev.stub_tokens;
            } else {
                chosen[i] = Some(CompressedEvent {
                    event: ev.clone(),
                    mode: "addr".to_string(),
                    tokens_used: ev.addr_tokens,
                    reason: "sidechain_ducked".to_string(),
                });
                let rem = remaining.entry(ev.band.clone()).or_insert(0);
                *rem = rem.saturating_sub(ev.addr_tokens);
            }
            continue;
        }

        let rem_val = *remaining.get(&ev.band).unwrap_or(&0);
        let spec = default_band_spec(&ev.band);
        if spec.ratio < 8.0 && ev.relative_tier == "high" && rem_val >= ev.raw_tokens {
            chosen[i] = Some(CompressedEvent {
                event: ev.clone(),
                mode: "full".to_string(),
                tokens_used: ev.raw_tokens,
                reason: "multiband_fit".to_string(),
            });
            *remaining.entry(ev.band.clone()).or_insert(0) -= ev.raw_tokens;
        } else if rem_val >= ev.stub_tokens {
            chosen[i] = Some(CompressedEvent {
                event: ev.clone(),
                mode: "stub".to_string(),
                tokens_used: ev.stub_tokens,
                reason: "multiband_limit".to_string(),
            });
            *remaining.entry(ev.band.clone()).or_insert(0) -= ev.stub_tokens;
        } else {
            chosen[i] = Some(CompressedEvent {
                event: ev.clone(),
                mode: "addr".to_string(),
                tokens_used: ev.addr_tokens,
                reason: "multiband_limit".to_string(),
            });
            let rem = remaining.entry(ev.band.clone()).or_insert(0);
            *rem = rem.saturating_sub(ev.addr_tokens);
        }
    }

    let ordered_events: Vec<CompressedEvent> = chosen.into_iter().map(|c| c.unwrap()).collect();
    let mut comp_by_band: BTreeMap<String, usize> = BTreeMap::new();
    for ce in &ordered_events {
        *comp_by_band.entry(ce.event.band.clone()).or_insert(0) += ce.tokens_used;
    }

    let raw_total: usize = raw_by_band.values().sum();
    let comp_total: usize = comp_by_band.values().sum();
    CompressedSkeleton {
        events: ordered_events,
        raw_total_tokens: raw_total,
        compressed_total_tokens: comp_total,
        compression_ratio: round_py(raw_total as f64 / comp_total.max(1) as f64, 2),
        per_band_raw: raw_by_band,
        per_band_compressed: comp_by_band,
        sidechain_active,
    }
}

/// Render a multiband-compressed skeleton ready for pre-LLM prompt injection.
/// Mirrors `prism/skeleton.py::render_skeleton`.
pub fn render_skeleton(
    compressed: &CompressedSkeleton,
    sources_by_path: &HashMap<String, String>,
) -> String {
    let mut lines = vec![format!(
        "# PRISM TOKEN SKELETON ({} -> {} tok, {:.2}x | sidechain={})",
        format_with_commas(compressed.raw_total_tokens),
        format_with_commas(compressed.compressed_total_tokens),
        compressed.compression_ratio,
        if compressed.sidechain_active {
            "ON"
        } else {
            "OFF"
        }
    )];

    for ce in &compressed.events {
        let ev = &ce.event;
        let tag = format!("[{}:{}]", ev.band, ce.mode);
        if ce.mode == "full" {
            if let Some(src) = sources_by_path.get(&ev.path) {
                let src_lines: Vec<&str> = src.lines().collect();
                let s = ev.start_line.saturating_sub(1).min(src_lines.len());
                let e = ev.end_line.min(src_lines.len());
                let body = src_lines[s..e].join("\n");
                lines.push(format!(
                    "\n{tag} {} (L{}-L{})\n{body}",
                    ev.event_id, ev.start_line, ev.end_line
                ));
                continue;
            }
        }
        if ce.mode == "stub" {
            lines.push(format!(
                "{tag} {} (L{}-L{}): {}",
                ev.event_id, ev.start_line, ev.end_line, ev.signature
            ));
        } else {
            lines.push(format!(
                "{tag} {} (L{}-L{})",
                ev.event_id, ev.start_line, ev.end_line
            ));
        }
    }

    let mut out = lines.join("\n");
    out.push('\n');
    out
}

/// Hydrate ONLY the exact requested skeleton addresses back to 100% lossless raw source.
pub fn hydrate_spans(
    events: &[SkeletonEvent],
    sources_by_path: &HashMap<String, String>,
    requested_ids: &[String],
) -> Vec<HydratedSpan> {
    let by_id: HashMap<&str, &SkeletonEvent> =
        events.iter().map(|e| (e.event_id.as_str(), e)).collect();
    let mut out = Vec::new();
    for eid in requested_ids {
        let Some(&ev) = by_id.get(eid.as_str()) else {
            continue;
        };
        let Some(src) = sources_by_path.get(&ev.path) else {
            continue;
        };
        let src_lines: Vec<&str> = src.lines().collect();
        let s = ev.start_line.saturating_sub(1).min(src_lines.len());
        let e = ev.end_line.min(src_lines.len());
        let raw = src_lines[s..e].join("\n");
        let tokens = est_tokens(&raw);
        out.push(HydratedSpan {
            event_id: ev.event_id.clone(),
            path: ev.path.clone(),
            start_line: ev.start_line,
            end_line: ev.end_line,
            source: raw,
            tokens,
        });
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extracts_python_and_markdown_and_hydrates() {
        let py_src = r#""""Example module."""
@dataclass(frozen=True)
class Sample:
    """A sample dataclass."""
    x: int = 1

    def helper(self) -> int:
        return self.x

def parse_record(
    raw: str,
) -> dict:
    """Parse a raw record string into normalized fields."""
    parts = [p.strip() for p in raw.split("|")]
    return {"id": parts[0]}
"#;
        let md_src = "# Arch Notes\n\n## Runbook\nLine one.\nLine two.\n";
        let py_evs = extract_python_skeleton(py_src, "core/records.py", None);
        assert_eq!(py_evs.len(), 2);
        assert_eq!(py_evs[0].event_id, "core/records.py::Sample");
        assert_eq!(py_evs[0].start_line, 3);
        assert_eq!(py_evs[0].kind, "class");
        assert!(py_evs[0].signature.contains("[helper]"));
        assert_eq!(py_evs[1].event_id, "core/records.py::parse_record");
        assert_eq!(py_evs[1].start_line, 10);

        let md_evs = extract_markdown_skeleton(md_src, "docs/infra_deploy.md", None);
        assert_eq!(md_evs.len(), 2);
        assert_eq!(md_evs[1].band, "DEVOPS");
        assert_eq!(md_evs[1].event_id, "docs/infra_deploy.md#runbook");

        let mut all = py_evs;
        all.extend(md_evs);
        let comp = compress_skeleton(&all, &["core/records.py::parse_record".to_string()], &[]);
        assert!(comp.sidechain_active);
        let mut sources = HashMap::new();
        sources.insert("core/records.py".to_string(), py_src.to_string());
        sources.insert("docs/infra_deploy.md".to_string(), md_src.to_string());

        let rendered = render_skeleton(&comp, &sources);
        assert!(rendered.contains("[MODEL:full] core/records.py::parse_record"));

        let spans = hydrate_spans(&all, &sources, &["core/records.py::Sample".to_string()]);
        assert_eq!(spans.len(), 1);
        assert!(spans[0].source.contains("def helper"));
    }

    #[test]
    fn ignores_def_inside_triple_quoted_strings() {
        let py_src = r#"DOC = """
def fake_inside_string():
    pass
"""

def real_fn(x: int) -> int:
    """Doc with:
def also_fake():
    return 0
    """
    return x + 1
"#;
        let evs = extract_python_skeleton(py_src, "mod.py", None);
        assert_eq!(evs.len(), 1);
        assert_eq!(evs[0].event_id, "mod.py::real_fn");
        assert_eq!(evs[0].start_line, 6);
        assert_eq!(evs[0].end_line, 11);
    }
}
