//! Axum HTTP/JSON + SSE Server implementing the exact 1-to-1 Prism Hub API contract.

use crate::broker::{AddNodeRequest, DispatchRequest, NodeBroker};
use axum::extract::{Path as AxumPath, State};
use axum::http::StatusCode;
use axum::response::sse::{Event, KeepAlive, Sse};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use futures_util::stream::Stream;
use serde::Deserialize;
use serde_json::{json, Value};
use std::convert::Infallible;
use std::sync::Arc;
use std::time::Duration;
use tokio_stream::wrappers::BroadcastStream;
use tokio_stream::StreamExt;

#[derive(Deserialize)]
struct DuckRequest {
    node_id: String,
    #[serde(default)]
    key_ids: Vec<String>,
}

#[derive(Deserialize)]
struct AskRequest {
    node_id: String,
    question: String,
}

#[derive(Deserialize)]
struct AnswerRequest {
    target: String,
    answer: String,
}

#[derive(Deserialize)]
struct HydrateRequest {
    node_id: String,
    #[serde(default)]
    event_ids: Vec<String>,
}

#[derive(Deserialize)]
struct CompleteRequest {
    node_id: String,
    #[serde(default)]
    found: String,
    #[serde(default = "default_done_status")]
    status: String,
}

fn default_done_status() -> String {
    "done".to_string()
}

#[derive(Deserialize)]
struct PtyInputRequest {
    text: String,
    #[serde(default = "default_true")]
    newline: bool,
}

fn default_true() -> bool {
    true
}

fn json_err(status: StatusCode, msg: impl Into<String>) -> Response {
    (status, Json(json!({ "error": msg.into() }))).into_response()
}

pub fn build_router(broker: Arc<NodeBroker>) -> Router {
    Router::new()
        .route("/health", get(handle_health))
        .route("/status", get(handle_status))
        .route("/events", get(handle_events))
        .route("/packet/:node_id", get(handle_packet))
        .route("/nodes", post(handle_add_node))
        .route("/dispatch", post(handle_dispatch))
        .route("/duck", post(handle_duck))
        .route("/asks", post(handle_post_ask))
        .route("/answer", post(handle_answer))
        .route("/hydrate", post(handle_hydrate))
        .route("/complete", post(handle_complete))
        .route("/pty/:node_id/input", post(handle_pty_input))
        .route("/pty/:node_id/output", get(handle_pty_output))
        .fallback(handle_not_found)
        .with_state(broker)
}

async fn handle_health() -> impl IntoResponse {
    (
        StatusCode::OK,
        Json(json!({
            "ok": true,
            "backend": "rust",
            "capabilities": ["http", "subprocess", "tmux", "pty", "sse"],
        })),
    )
}

async fn handle_status(State(broker): State<Arc<NodeBroker>>) -> impl IntoResponse {
    (StatusCode::OK, Json(broker.snapshot()))
}

async fn handle_events(
    State(broker): State<Arc<NodeBroker>>,
) -> Sse<impl Stream<Item = Result<Event, Infallible>>> {
    let rx = broker.subscribe_events();
    let stream = BroadcastStream::new(rx).filter_map(|msg| match msg {
        Ok(ev) => {
            let data = serde_json::to_string(&ev).unwrap_or_else(|_| "{}".to_string());
            Some(Ok(Event::default().event(ev.kind).data(data)))
        }
        Err(_) => None,
    });
    Sse::new(stream).keep_alive(
        KeepAlive::new()
            .interval(Duration::from_secs(15))
            .text("keep-alive"),
    )
}

async fn handle_packet(
    State(broker): State<Arc<NodeBroker>>,
    AxumPath(node_id): AxumPath<String>,
) -> Response {
    match broker.get_packet(&node_id) {
        Some((packet, tokens)) => (
            StatusCode::OK,
            Json(json!({
                "node_id": node_id,
                "packet": packet,
                "tokens": tokens,
            })),
        )
            .into_response(),
        None => json_err(StatusCode::NOT_FOUND, format!("Unknown node '{node_id}'")),
    }
}

async fn handle_add_node(
    State(broker): State<Arc<NodeBroker>>,
    payload: Result<Json<AddNodeRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    match broker.add_node(req) {
        Ok(node) => (StatusCode::CREATED, Json(node)).into_response(),
        Err(e) => json_err(StatusCode::BAD_REQUEST, e),
    }
}

async fn handle_dispatch(
    State(broker): State<Arc<NodeBroker>>,
    payload: Result<Json<DispatchRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    match broker.dispatch_node(req).await {
        Ok(res) => (StatusCode::OK, Json(res)).into_response(),
        Err(e) => json_err(StatusCode::BAD_REQUEST, e),
    }
}

async fn handle_duck(
    State(broker): State<Arc<NodeBroker>>,
    payload: Result<Json<DuckRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    match broker.sidechain_duck(&req.node_id, req.key_ids) {
        Ok(node) => (StatusCode::OK, Json(node)).into_response(),
        Err(e) => json_err(StatusCode::BAD_REQUEST, e),
    }
}

async fn handle_post_ask(
    State(broker): State<Arc<NodeBroker>>,
    payload: Result<Json<AskRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    let item = broker.post_ask(&req.node_id, &req.question);
    (StatusCode::CREATED, Json(item)).into_response()
}

async fn handle_answer(
    State(broker): State<Arc<NodeBroker>>,
    payload: Result<Json<AnswerRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    match broker.answer_ask(&req.target, &req.answer) {
        Ok(item) => (StatusCode::OK, Json(item)).into_response(),
        Err(e) => json_err(StatusCode::BAD_REQUEST, e),
    }
}

async fn handle_hydrate(
    State(broker): State<Arc<NodeBroker>>,
    payload: Result<Json<HydrateRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    match broker.hydrate_node_spans(&req.node_id, &req.event_ids) {
        Ok(spans) => (
            StatusCode::OK,
            Json(json!({ "node_id": req.node_id, "spans": spans })),
        )
            .into_response(),
        Err(e) => json_err(StatusCode::BAD_REQUEST, e),
    }
}

async fn handle_complete(
    State(broker): State<Arc<NodeBroker>>,
    payload: Result<Json<CompleteRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    match broker.complete_node(&req.node_id, req.found, req.status) {
        Ok(node) => (StatusCode::OK, Json(node)).into_response(),
        Err(e) => json_err(StatusCode::BAD_REQUEST, e),
    }
}

async fn handle_pty_input(
    State(broker): State<Arc<NodeBroker>>,
    AxumPath(node_id): AxumPath<String>,
    payload: Result<Json<PtyInputRequest>, axum::extract::rejection::JsonRejection>,
) -> Response {
    let Json(req) = match payload {
        Ok(p) => p,
        Err(e) => return json_err(StatusCode::BAD_REQUEST, e.body_text()),
    };
    match broker.send_pty_input(&node_id, &req.text, req.newline) {
        Ok(res) => (StatusCode::OK, Json(res)).into_response(),
        Err(e) => json_err(StatusCode::BAD_REQUEST, e),
    }
}

async fn handle_pty_output(
    State(broker): State<Arc<NodeBroker>>,
    AxumPath(node_id): AxumPath<String>,
) -> Response {
    match broker.get_pty_output(&node_id) {
        Ok(info) => (StatusCode::OK, Json(info)).into_response(),
        Err(e) => json_err(StatusCode::NOT_FOUND, e),
    }
}

async fn handle_not_found(uri: axum::http::Uri) -> (StatusCode, Json<Value>) {
    (
        StatusCode::NOT_FOUND,
        Json(json!({ "error": format!("Unknown route {}", uri.path()) })),
    )
}
