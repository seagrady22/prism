#!/usr/bin/env python3
"""Prism v3 Open-Source Corpus Crawler & Token-Parser Pipeline (zero external dependencies).

Continuously sparse-clones iconic open-source repositories (`--depth 1 --filter=blob:none --sparse`),
parses every architectural source file through Prism v3 (`extract_skeleton`, `prism_packet` with
7-Zip BCJ `position_independent=True`, `prism_spectrum` 12-pole signature, SQL-Ledger zero-sum
token accounting, Audacity `FrameStats`, and `SummaryBlockCache`), detects parser/compression
anomalies automatically, and persists resumable results into SQLite + live Markdown Atlas.

Usage:
    python3 scripts/oss_corpus_crawler.py \
        --workdir /path/to/oss_crawl \
        --ingest-existing /path/to/scratch \
        --limit 30 \
        --workers 2
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

# Ensure repo root is importable
_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from prism.mcp_server import PrismMCPServer
from prism.skeleton import estimate_tokens, extract_skeleton


@dataclass(frozen=True)
class RepoSpec:
    slug: str
    domain: str
    repo_url: str
    task: str
    sparse_paths: tuple[str, ...]
    priority: int = 10
    wave: str = "wave6"


# Curated high-signal Wave 6+ architectural corpus (28 iconic OSS systems across 6 domains).
# Sparse paths target ONLY dense core runtime/compiler/storage/DSP/scheduler files (zero test/asset bloat).
DEFAULT_MANIFEST: tuple[RepoSpec, ...] = (
    # --- Databases & Storage Engines ---
    RepoSpec(
        slug="sqlite",
        domain="database",
        repo_url="https://github.com/sqlite/sqlite.git",
        task="btree pager vdbe bytecode query planner where optimizer wal",
        sparse_paths=("src/btree.c", "src/pager.c", "src/vdbe.c", "src/where.c", "src/wal.c"),
        priority=1,
    ),
    RepoSpec(
        slug="duckdb",
        domain="database",
        repo_url="https://github.com/duckdb/duckdb.git",
        task="vectorized pipeline executor physical plan buffer manager morsel parallelism",
        sparse_paths=(
            "src/parallel/pipeline_executor.cpp",
            "src/parallel/executor.cpp",
            "src/storage/buffer_manager.cpp",
            "src/execution/physical_plan_generator.cpp",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="rocksdb",
        domain="database",
        repo_url="https://github.com/facebook/rocksdb.git",
        task="LSM compaction picker memtable lru block cache table reader bloom filter",
        sparse_paths=(
            "db/compaction/compaction_picker.cc",
            "db/memtable.cc",
            "cache/lru_cache.cc",
            "table/block_based/block_based_table_reader.cc",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="redis",
        domain="database",
        repo_url="https://github.com/redis/redis.git",
        task="event loop ae eviction pool lru lfu expire radix tree rax dict",
        sparse_paths=("src/ae.c", "src/evict.c", "src/expire.c", "src/rax.c", "src/dict.c"),
        priority=1,
    ),
    RepoSpec(
        slug="clickhouse",
        domain="database",
        repo_url="https://github.com/ClickHouse/ClickHouse.git",
        task="PipelineExecutor pull push processors MergeTree primary index granule pruning",
        sparse_paths=(
            "src/Processors/Executors/PipelineExecutor.cpp",
            "src/Processors/Executors/ExecutingGraph.cpp",
            "src/Storages/MergeTree/MergeTreeDataSelectExecutor.cpp",
        ),
        priority=2,
    ),
    RepoSpec(
        slug="arrow",
        domain="database",
        repo_url="https://github.com/apache/arrow.git",
        task="columnar compute exec acero exec_plan memory_pool zero copy buffer",
        sparse_paths=(
            "cpp/src/arrow/compute/exec.cc",
            "cpp/src/arrow/acero/exec_plan.cc",
            "cpp/src/arrow/memory_pool.cc",
            "cpp/src/arrow/buffer.cc",
        ),
        priority=2,
    ),
    # --- Compilers, Parsers & Language Runtimes ---
    RepoSpec(
        slug="cpython",
        domain="runtime",
        repo_url="https://github.com/python/cpython.git",
        task="bytecode eval ceval specializing adaptive interpreter dictobject gc optimizer",
        sparse_paths=(
            "Python/ceval.c",
            "Objects/dictobject.c",
            "Python/gc.c",
            "Python/specialize.c",
            "Python/optimizer.c",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="luajit",
        domain="runtime",
        repo_url="https://github.com/LuaJIT/LuaJIT.git",
        task="trace compiler lj_record IR fold CSE garbage collector machine code mcode",
        sparse_paths=("src/lj_record.c", "src/lj_opt_fold.c", "src/lj_gc.c", "src/lj_mcode.c", "src/lj_asm.c"),
        priority=1,
    ),
    RepoSpec(
        slug="tree_sitter",
        domain="compiler",
        repo_url="https://github.com/tree-sitter/tree-sitter.git",
        task="incremental GLR parser subtree reuse stack error recovery external scanner",
        sparse_paths=("lib/src/parser.c", "lib/src/subtree.c", "lib/src/stack.c", "lib/src/query.c"),
        priority=1,
    ),
    RepoSpec(
        slug="v8",
        domain="runtime",
        repo_url="https://github.com/v8/v8.git",
        task="inline cache hidden class turbofan graph mark compact GC maglev",
        sparse_paths=(
            "src/ic/ic.cc",
            "src/heap/mark-compact.cc",
            "src/compiler/pipeline.cc",
        ),
        priority=2,
    ),
    RepoSpec(
        slug="rustc_query",
        domain="compiler",
        repo_url="https://github.com/rust-lang/rust.git",
        task="incremental red-green dependency graph query system execution job cycle error",
        sparse_paths=(
            "compiler/rustc_query_impl/src/execution.rs",
            "compiler/rustc_query_impl/src/job.rs",
            "compiler/rustc_query_impl/src/handle_cycle_error.rs",
            "compiler/rustc_middle/src/dep_graph/graph.rs",
            "compiler/rustc_middle/src/dep_graph/serialized.rs",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="zig",
        domain="compiler",
        repo_url="https://github.com/ziglang/zig.git",
        task="InternPool incremental compilation Sema Zcu comptime caching",
        sparse_paths=("src/InternPool.zig", "src/Zcu.zig"),
        priority=3,
    ),
    # --- OS, Networking & Virtualization ---
    RepoSpec(
        slug="nginx",
        domain="networking",
        repo_url="https://github.com/nginx/nginx.git",
        task="pool allocator ngx_palloc event timer rbtree upstream keepalive zero copy chain",
        sparse_paths=(
            "src/core/ngx_palloc.c",
            "src/core/ngx_rbtree.c",
            "src/event/ngx_event.c",
            "src/http/ngx_http_upstream.c",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="envoy",
        domain="networking",
        repo_url="https://github.com/envoyproxy/envoy.git",
        task="HTTP router retry circuit breaker event dispatcher conn_manager filter chain",
        sparse_paths=(
            "source/common/router/router.cc",
            "source/common/event/dispatcher_impl.cc",
            "source/common/http/conn_manager_impl.cc",
        ),
        priority=2,
    ),
    RepoSpec(
        slug="musl",
        domain="os",
        repo_url="https://github.com/ifduyue/musl.git",
        task="mallocng slab group allocator futex pthread_mutex_lock two-way memmem string search",
        sparse_paths=(
            "src/malloc/mallocng/malloc.c",
            "src/malloc/mallocng/free.c",
            "src/malloc/mallocng/meta.h",
            "src/thread/pthread_mutex_lock.c",
            "src/string/memmem.c",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="qemu",
        domain="virtualization",
        repo_url="https://github.com/qemu/qemu.git",
        task="TCG translation block cache cpu-exec tb_lookup chaining physmem softmmu",
        sparse_paths=(
            "accel/tcg/cpu-exec.c",
            "accel/tcg/tb-maint.c",
            "accel/tcg/translate-all.c",
        ),
        priority=2,
    ),
    RepoSpec(
        slug="systemd",
        domain="os",
        repo_url="https://github.com/systemd/systemd.git",
        task="dependency transaction cycle breaking unit state machine manager event loop",
        sparse_paths=("src/core/transaction.c", "src/core/unit.c", "src/core/manager.c"),
        priority=2,
    ),
    # --- Media, Audio DSP & Graphics ---
    RepoSpec(
        slug="ffmpeg",
        domain="media_dsp",
        repo_url="https://github.com/FFmpeg/FFmpeg.git",
        task="frame threading pthread_frame avfiltergraph buffer pool muxing packet refcount",
        sparse_paths=(
            "libavcodec/pthread_frame.c",
            "libavfilter/avfiltergraph.c",
            "libavformat/mux.c",
            "libavutil/frame.c",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="faust",
        domain="media_dsp",
        repo_url="https://github.com/grame-cncm/faust.git",
        task="functional DSP signal propagation interval algebra DAG instructions compiler",
        sparse_paths=(
            "compiler/signals/signals.cpp",
            "compiler/propagate/propagate.cpp",
            "compiler/generator/dag_instructions_compiler.cpp",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="supercollider",
        domain="media_dsp",
        repo_url="https://github.com/supercollider/supercollider.git",
        task="real-time synth graph SC_Graph SC_World lock-free RT allocator supernova parallel DSP",
        sparse_paths=(
            "server/scsynth/SC_Graph.cpp",
            "server/scsynth/SC_World.cpp",
            "server/scsynth/SC_Node.cpp",
            "server/supernova/sc/sc_synth_definition.cpp",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="skia",
        domain="graphics",
        repo_url="https://github.com/google/skia.git",
        task="GPU drawing manager DAG render pass reorder resource cache purgeable key",
        sparse_paths=(
            "src/gpu/ganesh/GrDrawingManager.cpp",
            "src/core/SkResourceCache.cpp",
            "src/core/SkPath.cpp",
        ),
        priority=2,
    ),
    # --- Build Systems, Search & Distributed ---
    RepoSpec(
        slug="ninja",
        domain="build",
        repo_url="https://github.com/ninja-build/ninja.git",
        task="incremental build graph dirty propagation deps_log restat edge scheduling",
        sparse_paths=("src/build.cc", "src/graph.cc", "src/deps_log.cc", "src/state.cc"),
        priority=1,
    ),
    RepoSpec(
        slug="ripgrep",
        domain="search",
        repo_url="https://github.com/BurntSushi/ripgrep.git",
        task="SIMD line searcher core regex fast literal prefilter parallel directory walk",
        sparse_paths=(
            "crates/searcher/src/searcher/core.rs",
            "crates/regex/src/matcher.rs",
            "crates/ignore/src/walk.rs",
        ),
        priority=1,
    ),
    RepoSpec(
        slug="etcd_raft",
        domain="distributed",
        repo_url="https://github.com/etcd-io/raft.git",
        task="raft consensus state machine Ready batching log compaction progress tracker",
        sparse_paths=("raft.go", "log.go", "node.go"),
        priority=3,
    ),
    RepoSpec(
        slug="nats_server",
        domain="distributed",
        repo_url="https://github.com/nats-io/nats-server.git",
        task="sublist trie wildcard cache route propagation jetstream fanout",
        sparse_paths=("server/sublist.go", "server/route.go"),
        priority=3,
    ),
    RepoSpec(
        slug="foundationdb",
        domain="distributed",
        repo_url="https://github.com/apple/foundationdb.git",
        task="deterministic simulation flow actor transaction resolver conflict detection",
        sparse_paths=("fdbserver/Resolver.actor.cpp", "flow/flow.cpp"),
        priority=2,
    ),
    RepoSpec(
        slug="pebble",
        domain="database",
        repo_url="https://github.com/cockroachdb/pebble.git",
        task="LSM compaction read amplification clock-pro cache",
        sparse_paths=("compaction.go", "cache/cache.go"),
        priority=3,
    ),
    RepoSpec(
        slug="gamenetworkingsockets",
        domain="networking",
        repo_url="https://github.com/ValveSoftware/GameNetworkingSockets.git",
        task="SNP reliable UDP congestion control pacing ack bitmask retransmit",
        sparse_paths=("src/steamnetworkingsockets/clientlib/steamnetworkingsockets_snp.cpp",),
        priority=2,
    ),
    # --- Wave 7: Apache, unixODBC, ODBC Drivers, JUCE C++ Audio Plugins, Go/Rust/C Systems ---
    RepoSpec(
        slug="apache_httpd",
        domain="web_server",
        repo_url="https://github.com/apache/httpd.git",
        task="event MPM connection state machine bucket brigades core_filters scoreboard request hooks",
        sparse_paths=(
            "server/mpm/event/event.c",
            "server/core.c",
            "server/core_filters.c",
            "server/protocol.c",
            "server/request.c",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="apache_apr",
        domain="os",
        repo_url="https://github.com/apache/apr.git",
        task="hierarchical memory pool allocator apr_pools cleanup chain hash table poll",
        sparse_paths=("memory/unix/apr_pools.c", "tables/apr_hash.c"),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="unixodbc",
        domain="odbc",
        repo_url="https://github.com/lurcher/unixODBC.git",
        task="ODBC DriverManager handle state machine connection pooling SQLAllocHandle SQLConnect SQLExecDirect",
        sparse_paths=(
            "DriverManager/SQLAllocHandle.c",
            "DriverManager/SQLConnect.c",
            "DriverManager/SQLExecDirect.c",
            "DriverManager/SQLGetData.c",
            "DriverManager/__handles.c",
            "DriverManager/__connection.c",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="psqlodbc",
        domain="odbc",
        repo_url="https://github.com/postgresql-interfaces/psqlodbc.git",
        task="PostgreSQL ODBC driver connection statement execute cursor bind result conversion",
        sparse_paths=("connection.c", "statement.c", "execute.c", "results.c", "bind.c"),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="freetds_odbc",
        domain="odbc",
        repo_url="https://github.com/FreeTDS/freetds.git",
        task="TDS ODBC driver descriptor error diag sql2tds parameter binding connectparams",
        sparse_paths=(
            "src/odbc/odbc.c",
            "src/odbc/descriptor.c",
            "src/odbc/error.c",
            "src/odbc/connectparams.c",
            "src/odbc/convert_tds2sql.c",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="juce_vital",
        domain="juce_dsp",
        repo_url="https://github.com/mtytel/vital.git",
        task="JUCE wavetable synth SIMD processor_router modulation matrix circular_queue feedback compressor",
        sparse_paths=(
            "src/synthesis/framework/processor.cpp",
            "src/synthesis/framework/processor_router.cpp",
            "src/synthesis/framework/circular_queue.h",
            "src/synthesis/framework/feedback.cpp",
            "src/synthesis/framework/operators.cpp",
            "src/synthesis/modules/compressor_module.cpp",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="juce_surge_xt",
        domain="juce_dsp",
        repo_url="https://github.com/surge-synthesizer/surge.git",
        task="JUCE SurgeSynthesizer lock-free memory pool modulation source patch DB query processor",
        sparse_paths=(
            "src/common/SurgeSynthesizer.cpp",
            "src/common/ModulationSource.cpp",
            "src/common/MemoryPool.h",
            "src/common/PatchDBQueryParser.cpp",
            "src/surge-xt/SurgeSynthProcessor.cpp",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="juce_dexed",
        domain="juce_dsp",
        repo_url="https://github.com/asb2m10/dexed.git",
        task="JUCE DX7 FM synthesizer PluginProcessor PluginFx PluginData sysex tuning",
        sparse_paths=(
            "source/PluginProcessor.cpp",
            "source/PluginProcessor.h",
            "source/PluginFx.cpp",
            "source/PluginData.cpp",
            "source/Tuning.cpp",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="juce_chow_tape",
        domain="juce_dsp",
        repo_url="https://github.com/jatinchowdhury18/AnalogTapeModel.git",
        task="JUCE analog tape hysteresis state-space solver oversampling PluginProcessor DCBlocker",
        sparse_paths=(
            "Plugin/Source/PluginProcessor.cpp",
            "Plugin/Source/Processors/Hysteresis/HysteresisProcessing.cpp",
            "Plugin/Source/Processors/Hysteresis/HysteresisProcessor.cpp",
            "Plugin/Source/Processors/Hysteresis/HysteresisOps.h",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="juce_odin2",
        domain="juce_dsp",
        repo_url="https://github.com/TheWaveWarden/odin2.git",
        task="JUCE polyphonic synth PluginProcessor audio value tree ADSR impulse response creator",
        sparse_paths=(
            "Source/PluginProcessor.cpp",
            "Source/PluginProcessorMidi.cpp",
            "Source/audio/ADSR.cpp",
            "Source/audio/ImpulseResponseCreator.cpp",
        ),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="zstd",
        domain="compression",
        repo_url="https://github.com/facebook/zstd.git",
        task="zstd finite state entropy FSE Huffman sequence compression superblock dictionary",
        sparse_paths=(
            "lib/compress/zstd_compress.c",
            "lib/compress/zstd_compress_sequences.c",
            "lib/compress/fse_compress.c",
            "lib/compress/huf_compress.c",
        ),
        priority=2,
        wave="wave7",
    ),
    RepoSpec(
        slug="curl",
        domain="networking",
        repo_url="https://github.com/curl/curl.git",
        task="libcurl multi state machine connection pool cache transfer altsvc",
        sparse_paths=("lib/multi.c", "lib/url.c", "lib/transfer.c", "lib/altsvc.c"),
        priority=2,
        wave="wave7",
    ),
    RepoSpec(
        slug="libuv",
        domain="os",
        repo_url="https://github.com/libuv/libuv.git",
        task="libuv event loop kqueue async threadpool timer heap",
        sparse_paths=("src/unix/core.c", "src/unix/kqueue.c", "src/unix/async.c", "src/threadpool.c"),
        priority=2,
        wave="wave7",
    ),
    RepoSpec(
        slug="haproxy",
        domain="networking",
        repo_url="https://github.com/haproxy/haproxy.git",
        task="HAProxy zero-copy splice ACL rule evaluation scheduler pool",
        sparse_paths=("src/acl.c", "src/task.c", "src/pool.c"),
        priority=2,
        wave="wave7",
    ),
    RepoSpec(
        slug="esbuild",
        domain="compiler",
        repo_url="https://github.com/evanw/esbuild.git",
        task="Go parallel bundler linker AST symbol merging tree shaking",
        sparse_paths=("internal/linker/linker.go", "internal/linker/debug.go"),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="prometheus",
        domain="database",
        repo_url="https://github.com/prometheus/prometheus.git",
        task="Go TSDB time-series block compaction head WAL chunk encoding",
        sparse_paths=("tsdb/block.go", "tsdb/compact.go", "tsdb/blockwriter.go"),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="caddy",
        domain="web_server",
        repo_url="https://github.com/caddyserver/caddy.git",
        task="Go modular server lifecycle config reload admin API context",
        sparse_paths=("caddy.go", "admin.go"),
        priority=1,
        wave="wave7",
    ),
    RepoSpec(
        slug="wasmtime",
        domain="runtime",
        repo_url="https://github.com/bytecodealliance/wasmtime.git",
        task="Rust WebAssembly runtime code memory trap handling JIT compilation",
        sparse_paths=(
            "crates/wasmtime/src/runtime/code.rs",
            "crates/wasmtime/src/runtime/code_memory.rs",
            "crates/wasmtime/src/runtime/debug.rs",
        ),
        priority=2,
        wave="wave7",
    ),
    # --- Wave 8: Universal Polyglot 10-Language Flagships + Python<->C++ Hybrid & Prime Promotion Targets ---
    RepoSpec(
        slug="kafka_java",
        domain="java_distributed",
        repo_url="https://github.com/apache/kafka.git",
        task="Java producer BufferPool RecordAccumulator Sender TransactionManager batching backpressure",
        sparse_paths=(
            "clients/src/main/java/org/apache/kafka/clients/producer/internals/BufferPool.java",
            "clients/src/main/java/org/apache/kafka/clients/producer/internals/RecordAccumulator.java",
            "clients/src/main/java/org/apache/kafka/clients/producer/internals/Sender.java",
            "clients/src/main/java/org/apache/kafka/clients/producer/internals/TransactionManager.java",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="netty_java",
        domain="java_networking",
        repo_url="https://github.com/netty/netty.git",
        task="Java Netty ChannelHandlerContext coalescing buffer queue event loop pipeline",
        sparse_paths=(
            "transport/src/main/java/io/netty/channel/AbstractChannel.java",
            "transport/src/main/java/io/netty/channel/AbstractChannelHandlerContext.java",
            "transport/src/main/java/io/netty/channel/AbstractCoalescingBufferQueue.java",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="dotnet_csharp",
        domain="csharp_runtime",
        repo_url="https://github.com/dotnet/runtime.git",
        task="C# .NET Lock contention ThreadPoolWorkItem AsyncLocal threading",
        sparse_paths=(
            "src/libraries/System.Private.CoreLib/src/System/Threading/Lock.cs",
            "src/libraries/System.Private.CoreLib/src/System/Threading/Lock.MultiThreading.cs",
            "src/libraries/System.Private.CoreLib/src/System/Threading/AsyncLocal.cs",
            "src/libraries/System.Private.CoreLib/src/System/Threading/IThreadPoolWorkItem.cs",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="ktor_kotlin",
        domain="kotlin_web",
        repo_url="https://github.com/ktorio/ktor.git",
        task="Kotlin Ktor server routing regex host builder coroutine pipeline",
        sparse_paths=(
            "ktor-server/ktor-server-core/common/src/io/ktor/server/routing/HostsRoutingBuilder.kt",
            "ktor-server/ktor-server-core/common/src/io/ktor/server/routing/RegexRouting.kt",
            "ktor-server/ktor-server-core/common/src/io/ktor/server/routing/IgnoreTrailingSlash.kt",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="vapor_swift",
        domain="swift_web",
        repo_url="https://github.com/vapor/vapor.git",
        task="Swift Vapor Route WebSocket parameters request async actor",
        sparse_paths=(
            "Sources/Vapor/Routing/Route.swift",
            "Sources/Vapor/Routing/Parameters+Require.swift",
            "Sources/Vapor/Routing/Request+WebSocket.swift",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="laravel_php",
        domain="php_web",
        repo_url="https://github.com/laravel/framework.git",
        task="PHP Laravel CompiledRouteCollection AbstractRouteCollection CallableDispatcher",
        sparse_paths=(
            "src/Illuminate/Routing/AbstractRouteCollection.php",
            "src/Illuminate/Routing/CompiledRouteCollection.php",
            "src/Illuminate/Routing/CallableDispatcher.php",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="rails_ruby",
        domain="ruby_web",
        repo_url="https://github.com/rails/rails.git",
        task="Ruby ActiveRecord associations relation query aggregations",
        sparse_paths=(
            "activerecord/lib/active_record/associations.rb",
            "activerecord/lib/active_record/association_relation.rb",
            "activerecord/lib/active_record/aggregations.rb",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="nvm_shell",
        domain="shell_infra",
        repo_url="https://github.com/nvm-sh/nvm.git",
        task="POSIX shell version resolver nvm.sh install alias cache",
        sparse_paths=("nvm.sh",),
        priority=1,
        wave="wave8",
    ),
    # --- Python <-> C++ Hybrids & Pure-Python Prime Promotion Targets ---
    RepoSpec(
        slug="numpy_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/numpy/numpy.git",
        task="NumPy multiarray nditer C iterator stride broadcasting mapping ctors shape",
        sparse_paths=(
            "numpy/_core/src/multiarray/nditer_api.c",
            "numpy/_core/src/multiarray/mapping.c",
            "numpy/_core/src/multiarray/shape.c",
            "numpy/_core/src/multiarray/ctors.c",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="nanobind_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/wjakob/nanobind.git",
        task="nanobind C++ Python binding nb_func dispatch nb_type overload buffer protocol",
        sparse_paths=("src/nb_func.cpp", "src/nb_type.cpp", "src/nb_internals.cpp", "src/common.cpp"),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="pybind11_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/pybind/pybind11.git",
        task="pybind11 type caster buffer_info attr Python C++ GIL handoff",
        sparse_paths=("include/pybind11/cast.h", "include/pybind11/buffer_info.h", "include/pybind11/attr.h"),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="xgboost_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/dmlc/xgboost.git",
        task="XGBoost quantile histogram tree builder split_evaluator Python ctypes C API bridge",
        sparse_paths=(
            "src/tree/updater_quantile_hist.cc",
            "src/tree/split_evaluator.h",
            "python-package/xgboost/core.py",
            "python-package/xgboost/training.py",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="vllm_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/vllm-project/vllm.git",
        task="vLLM v1 block_pool kv_cache_manager prefix caching scheduler Python hot loop",
        sparse_paths=(
            "vllm/v1/core/block_pool.py",
            "vllm/v1/core/kv_cache_manager.py",
            "vllm/v1/core/kv_cache_coordinator.py",
            "vllm/v1/core/sched/scheduler.py",
            "vllm/v1/core/sched/prefix_lm_scheduler.py",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="scipy_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/scipy/scipy.git",
        task="SciPy optimize differential evolution interior point linprog basinhopping Python kernels",
        sparse_paths=(
            "scipy/optimize/_differentialevolution.py",
            "scipy/optimize/_linprog_ip.py",
            "scipy/optimize/_basinhopping.py",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="numba_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/numba/numba.git",
        task="Numba JIT compiler analysis IR boxing lowering Python to native LLVM",
        sparse_paths=("numba/core/analysis.py", "numba/core/boxing.py", "numba/core/base.py"),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="networkx_py",
        domain="python_prime",
        repo_url="https://github.com/networkx/networkx.git",
        task="NetworkX pure Python graph algorithms shortest path dijkstra floyd louvain modularity",
        sparse_paths=(
            "networkx/algorithms/shortest_paths/weighted.py",
            "networkx/algorithms/shortest_paths/dense.py",
            "networkx/algorithms/shortest_paths/astar.py",
            "networkx/algorithms/community/louvain.py",
            "networkx/algorithms/community/modularity_max.py",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="sympy_py",
        domain="python_prime",
        repo_url="https://github.com/sympy/sympy.git",
        task="SymPy pure Python polynomial densearith euclidtools factortools groebnertools",
        sparse_paths=(
            "sympy/polys/densearith.py",
            "sympy/polys/euclidtools.py",
            "sympy/polys/factortools.py",
            "sympy/polys/groebnertools.py",
        ),
        priority=1,
        wave="wave8",
    ),
    RepoSpec(
        slug="sqlalchemy_py",
        domain="python_prime",
        repo_url="https://github.com/sqlalchemy/sqlalchemy.git",
        task="SQLAlchemy SQL compiler cache_key selectable statement builder",
        sparse_paths=(
            "lib/sqlalchemy/sql/compiler.py",
            "lib/sqlalchemy/sql/selectable.py",
            "lib/sqlalchemy/sql/_cache_key_cy.py",
        ),
        priority=2,
        wave="wave8",
    ),
    RepoSpec(
        slug="fastapi_py",
        domain="python_prime",
        repo_url="https://github.com/fastapi/fastapi.git",
        task="FastAPI routing dependency injection solver OpenAPI request validation",
        sparse_paths=("fastapi/routing.py", "fastapi/dependencies/utils.py", "fastapi/applications.py"),
        priority=2,
        wave="wave8",
    ),
    RepoSpec(
        slug="rich_py",
        domain="python_prime",
        repo_url="https://github.com/Textualize/rich.git",
        task="Rich terminal text layout wrapping syntax highlighting table renderer",
        sparse_paths=("rich/console.py", "rich/text.py", "rich/table.py", "rich/syntax.py"),
        priority=2,
        wave="wave8",
    ),
    RepoSpec(
        slug="httpx_py",
        domain="python_prime",
        repo_url="https://github.com/encode/httpx.git",
        task="HTTPX async sync HTTP client models transport connection pooling",
        sparse_paths=("httpx/_client.py", "httpx/_models.py", "httpx/_transports/default.py"),
        priority=2,
        wave="wave8",
    ),
    # --- Wave 9: Tier-6 Languages (Lua, Elixir, Julia, Scala, Dart, R) + Deepened Thin Langs + Py<->C++/Rust + Eidophone Graphs ---
    RepoSpec(
        slug="neovim_lua",
        domain="lua_editor",
        repo_url="https://github.com/neovim/neovim.git",
        task="Neovim Lua LSP client treesitter query iterator filesystem async RPC dispatch",
        sparse_paths=(
            "runtime/lua/vim/lsp/client.lua",
            "runtime/lua/vim/treesitter/query.lua",
            "runtime/lua/vim/iter.lua",
            "runtime/lua/vim/fs.lua",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="kong_lua",
        domain="lua_networking",
        repo_url="https://github.com/Kong/kong.git",
        task="Kong OpenResty Lua ATC router balancer upstream healthcheck request handler",
        sparse_paths=(
            "kong/router/atc.lua",
            "kong/runloop/balancer/init.lua",
            "kong/runloop/handler.lua",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="phoenix_elixir",
        domain="elixir_web",
        repo_url="https://github.com/phoenixframework/phoenix.git",
        task="Elixir Phoenix router macro compiler channel server socket websocket transport",
        sparse_paths=(
            "lib/phoenix/router.ex",
            "lib/phoenix/channel/server.ex",
            "lib/phoenix/socket.ex",
            "lib/phoenix/transports/websocket.ex",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="elixir_stdlib",
        domain="elixir_runtime",
        repo_url="https://github.com/elixir-lang/elixir.git",
        task="Elixir DynamicSupervisor restart strategy Application lifecycle Code parallel compiler",
        sparse_paths=(
            "lib/elixir/lib/dynamic_supervisor.ex",
            "lib/elixir/lib/application.ex",
            "lib/elixir/lib/code.ex",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="jump_julia",
        domain="julia_sci",
        repo_url="https://github.com/jump-dev/JuMP.jl.git",
        task="Julia JuMP affine quadratic expressions optimizer interface DenseAxisArray SparseAxisArray",
        sparse_paths=(
            "src/aff_expr.jl",
            "src/quad_expr.jl",
            "src/optimizer_interface.jl",
            "src/Containers/DenseAxisArray.jl",
            "src/Containers/SparseAxisArray.jl",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="julia_compiler",
        domain="julia_compiler",
        repo_url="https://github.com/JuliaLang/julia.git",
        task="Julia compiler abstract interpretation type lattice effects binding invalidations inference",
        sparse_paths=(
            "Compiler/src/abstractinterpretation.jl",
            "Compiler/src/effects.jl",
            "Compiler/src/bindinginvalidations.jl",
            "Compiler/src/abstractlattice.jl",
            "Compiler/src/inferenceresult.jl",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="spark_scala",
        domain="scala_distributed",
        repo_url="https://github.com/apache/spark.git",
        task="Apache Spark DAGScheduler stage dependency TaskSetManager Catalyst Optimizer rules",
        sparse_paths=(
            "core/src/main/scala/org/apache/spark/scheduler/DAGScheduler.scala",
            "core/src/main/scala/org/apache/spark/scheduler/TaskSetManager.scala",
            "sql/catalyst/src/main/scala/org/apache/spark/sql/catalyst/optimizer/Optimizer.scala",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="pekko_scala",
        domain="scala_actor",
        repo_url="https://github.com/apache/pekko.git",
        task="Apache Pekko actor Dispatcher throughput Mailbox bounded queue ActorCell supervision",
        sparse_paths=(
            "actor/src/main/scala/org/apache/pekko/dispatch/Dispatcher.scala",
            "actor/src/main/scala/org/apache/pekko/dispatch/Mailbox.scala",
            "actor/src/main/scala/org/apache/pekko/actor/ActorCell.scala",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="flutter_dart",
        domain="dart_ui",
        repo_url="https://github.com/flutter/flutter.git",
        task="Flutter Dart RenderObject PipelineOwner dirty layout relayout boundary RenderBox RenderSliver",
        sparse_paths=(
            "packages/flutter/lib/src/rendering/object.dart",
            "packages/flutter/lib/src/rendering/box.dart",
            "packages/flutter/lib/src/rendering/sliver.dart",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="datatable_r",
        domain="r_c_hybrid",
        repo_url="https://github.com/Rdatatable/data.table.git",
        task="R data.table C radix sort forder parallel fread CSV parser rolling froll",
        sparse_paths=(
            "R/data.table.R",
            "R/froll.R",
            "src/forder.c",
            "src/fread.c",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="cython_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/cython/cython.git",
        task="Cython compiler AST Optimize passes Buffer protocol TypeInference Python to C codegen",
        sparse_paths=(
            "Cython/Compiler/Optimize.py",
            "Cython/Compiler/Buffer.py",
            "Cython/Compiler/TypeInference.py",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="polars_pyrs",
        domain="py_rust_hybrid",
        repo_url="https://github.com/pola-rs/polars.git",
        task="Polars Rust predicate pushdown optimizer columnar sort Python LazyFrame PyO3 bridge",
        sparse_paths=(
            "crates/polars-plan/src/plans/optimizer/predicate_pushdown/mod.rs",
            "crates/polars-core/src/chunked_array/ops/sort/mod.rs",
            "py-polars/src/polars/lazyframe/frame.py",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="lightgbm_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/microsoft/LightGBM.git",
        task="LightGBM C++ histogram subtraction leaf-wise serial_tree_learner Python ctypes Dataset bridge",
        sparse_paths=(
            "src/treelearner/serial_tree_learner.cpp",
            "src/treelearner/feature_histogram.hpp",
            "python-package/lightgbm/basic.py",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="lark_py",
        domain="python_prime",
        repo_url="https://github.com/lark-parser/lark.git",
        task="Lark pure Python Earley SPPF forest CYK LALR(1) table analysis lexer grammar loader",
        sparse_paths=(
            "lark/parsers/earley.py",
            "lark/parsers/earley_forest.py",
            "lark/parsers/cyk.py",
            "lark/parsers/lalr_analysis.py",
            "lark/parsers/grammar_analysis.py",
            "lark/parsers/lalr_parser_state.py",
            "lark/lexer.py",
            "lark/load_grammar.py",
            "lark/grammar.py",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="mypy_py",
        domain="python_prime",
        repo_url="https://github.com/python/mypy.git",
        task="Mypy pure Python type inference constraint solver subtyping meet join lattice",
        sparse_paths=(
            "mypy/constraints.py",
            "mypy/subtypes.py",
            "mypy/solve.py",
            "mypy/meet.py",
            "mypy/join.py",
            "mypy/types.py",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="statsmodels_py",
        domain="python_prime",
        repo_url="https://github.com/statsmodels/statsmodels.git",
        task="Statsmodels pure Python Kalman filter state-space GLM IRLS ARIMA innovations solver",
        sparse_paths=(
            "statsmodels/tsa/statespace/kalman_filter.py",
            "statsmodels/genmod/generalized_linear_model.py",
            "statsmodels/tsa/arima/estimators/innovations.py",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="optuna_py",
        domain="python_prime",
        repo_url="https://github.com/optuna/optuna.git",
        task="Optuna pure Python TPE Parzen estimator truncated normal NSGA-II non-dominated sorting",
        sparse_paths=(
            "optuna/samplers/_tpe/sampler.py",
            "optuna/samplers/_tpe/parzen_estimator.py",
            "optuna/samplers/_tpe/_truncnorm.py",
            "optuna/samplers/_tpe/probability_distributions.py",
            "optuna/samplers/nsgaii/_sampler.py",
            "optuna/samplers/nsgaii/_elite_population_selection_strategy.py",
            "optuna/samplers/nsgaii/_crossover.py",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="swift_nio",
        domain="swift_networking",
        repo_url="https://github.com/apple/swift-nio.git",
        task="SwiftNIO SelectableEventLoop ByteBuffer CoW storage ChannelPipeline EventLoopFuture",
        sparse_paths=(
            "Sources/NIOPosix/SelectableEventLoop.swift",
            "Sources/NIOCore/ByteBuffer-core.swift",
            "Sources/NIOCore/ChannelPipeline.swift",
            "Sources/NIOCore/EventLoopFuture.swift",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="kotlinx_coroutines",
        domain="kotlin_async",
        repo_url="https://github.com/Kotlin/kotlinx.coroutines.git",
        task="Kotlin Coroutines JobSupport lock-free state machine BufferedChannel segment pool CoroutineScheduler",
        sparse_paths=(
            "kotlinx-coroutines-core/common/src/JobSupport.kt",
            "kotlinx-coroutines-core/common/src/channels/BufferedChannel.kt",
            "kotlinx-coroutines-core/jvm/src/scheduling/CoroutineScheduler.kt",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="symfony_php",
        domain="php_web",
        repo_url="https://github.com/symfony/symfony.git",
        task="PHP Symfony DI ContainerBuilder graph compiler UrlMatcher HttpKernel request pipeline",
        sparse_paths=(
            "src/Symfony/Component/DependencyInjection/ContainerBuilder.php",
            "src/Symfony/Component/Routing/Matcher/UrlMatcher.php",
            "src/Symfony/Component/HttpKernel/HttpKernel.php",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="orleans_csharp",
        domain="csharp_distributed",
        repo_url="https://github.com/dotnet/orleans.git",
        task="C# Orleans virtual actor ActivationData turn-based WorkItemGroup MessageCenter Gateway",
        sparse_paths=(
            "src/Orleans.Runtime/Catalog/ActivationData.cs",
            "src/Orleans.Runtime/Scheduler/WorkItemGroup.cs",
            "src/Orleans.Runtime/Messaging/MessageCenter.cs",
            "src/Orleans.Runtime/Messaging/Gateway.cs",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="tokio_rust",
        domain="rust_async",
        repo_url="https://github.com/tokio-rs/tokio.git",
        task="Rust Tokio multi-thread work-stealing LIFO queue hierarchical timer wheel mpsc channel park",
        sparse_paths=(
            "tokio/src/runtime/scheduler/multi_thread/worker.rs",
            "tokio/src/runtime/scheduler/multi_thread/queue.rs",
            "tokio/src/runtime/time/wheel/mod.rs",
            "tokio/src/sync/mpsc/chan.rs",
            "tokio/src/runtime/scheduler/multi_thread/mod.rs",
            "tokio/src/runtime/scheduler/multi_thread/park.rs",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="vuejs_ts",
        domain="ts_reactive",
        repo_url="https://github.com/vuejs/core.git",
        task="Vue 3 TypeScript reactivity dependency tracking computed dirty cache scheduler renderer LIS diff",
        sparse_paths=(
            "packages/reactivity/src/effect.ts",
            "packages/reactivity/src/computed.ts",
            "packages/reactivity/src/dep.ts",
            "packages/reactivity/src/reactive.ts",
            "packages/runtime-core/src/scheduler.ts",
            "packages/runtime-core/src/renderer.ts",
        ),
        priority=1,
        wave="wave9",
    ),
    RepoSpec(
        slug="timescaledb_sql",
        domain="c_sql_database",
        repo_url="https://github.com/timescale/timescaledb.git",
        task="TimescaleDB C chunk partitioning hypertable metadata SQL DDL continuous aggregates",
        sparse_paths=(
            "src/chunk.c",
            "src/hypertable.c",
            "sql/hypertable.sql",
            "sql/chunk.sql",
            "sql/bookend.sql",
            "sql/cagg_utils.sql",
        ),
        priority=1,
        wave="wave9",
    ),
)


def init_db(db_path: pathlib.Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS repos (
            slug TEXT PRIMARY KEY,
            wave TEXT NOT NULL,
            domain TEXT NOT NULL,
            repo_url TEXT,
            commit_sha TEXT,
            status TEXT NOT NULL,
            files_count INTEGER DEFAULT 0,
            raw_tok INTEGER DEFAULT 0,
            parsed_tok INTEGER DEFAULT 0,
            unparsed_tok INTEGER DEFAULT 0,
            cov_pct REAL DEFAULT 0.0,
            max_const INTEGER DEFAULT 0,
            preset TEXT,
            pkt_tok INTEGER DEFAULT 0,
            eff_ratio REAL DEFAULT 0.0,
            full_kept INTEGER DEFAULT 0,
            stub_kept INTEGER DEFAULT 0,
            addr_kept INTEGER DEFAULT 0,
            ledger_balanced INTEGER DEFAULT 1,
            gut_bang INTEGER DEFAULT 0,
            bcj_stable INTEGER DEFAULT 1,
            bnd_pct REAL DEFAULT 0.0,
            h_lex REAL DEFAULT 0.0,
            risk_r REAL DEFAULT 0.0,
            cold_ms REAL DEFAULT 0.0,
            warm_ms REAL DEFAULT 0.0,
            error TEXT,
            updated_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS file_metrics (
            slug TEXT NOT NULL,
            rel_path TEXT NOT NULL,
            ext TEXT NOT NULL,
            raw_lines INTEGER NOT NULL,
            raw_tok INTEGER NOT NULL,
            events_count INTEGER NOT NULL,
            cov_pct REAL NOT NULL,
            max_const INTEGER NOT NULL,
            anomaly TEXT,
            PRIMARY KEY (slug, rel_path)
        );
        """
    )
    conn.commit()
    return conn


def _run_git(args: list[str], cwd: pathlib.Path | None = None, timeout: int = 90) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def sparse_clone_repo(spec: RepoSpec, dest: pathlib.Path, timeout: int = 90) -> tuple[bool, str, list[str]]:
    if dest.exists() and (dest / ".git").exists():
        rc, sha = _run_git(["rev-parse", "--short", "HEAD"], cwd=dest, timeout=15)
        existing = [p for p in spec.sparse_paths if (dest / p).is_file()]
        if rc == 0 and existing:
            return True, sha.strip(), existing
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    rc, out = _run_git(
        ["clone", "--depth", "1", "--filter=blob:none", "--sparse", "--no-checkout", spec.repo_url, str(dest)],
        timeout=timeout,
    )
    if rc != 0:
        return False, f"clone failed: {out[:240]}", []
    patterns = [f"/{p.lstrip('/')}" for p in spec.sparse_paths]
    rc, out = _run_git(["sparse-checkout", "set", "--no-cone", *patterns], cwd=dest, timeout=30)
    if rc != 0:
        return False, f"sparse-checkout failed: {out[:240]}", []
    rc, out = _run_git(["checkout"], cwd=dest, timeout=timeout)
    if rc != 0:
        return False, f"checkout failed: {out[:240]}", []
    _, sha = _run_git(["rev-parse", "--short", "HEAD"], cwd=dest, timeout=15)
    found = [p for p in spec.sparse_paths if (dest / p).is_file()]
    if not found:
        # Fallback: pick any checked-out source files
        found = sorted(
            str(p.relative_to(dest))
            for p in dest.rglob("*")
            if p.is_file() and ".git" not in p.parts
        )[:8]
    if not found:
        return False, "no sparse files matched in repository HEAD", []
    return True, sha.strip(), found


def parse_repo_with_prism_v3(
    slug: str,
    wave: str,
    domain: str,
    repo_url: str,
    sha: str,
    root: pathlib.Path,
    files: list[str],
    task: str,
    cache_db: pathlib.Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    file_rows: list[dict[str, Any]] = []
    tot_cov_lines = 0
    tot_raw_lines = 0
    max_const_repo = 0

    for rel in files:
        fp = root / rel
        txt = fp.read_text(errors="replace")
        raw_lines = len(txt.splitlines())
        raw_tok = estimate_tokens(txt)
        evs = extract_skeleton(txt, rel)
        covered: set[int] = set()
        mc = 0
        prev_end = 0
        inv_err = False
        for ev in evs:
            if not (1 <= ev.start_line <= ev.end_line <= raw_lines) or ev.start_line <= prev_end or not ev.signature.strip():
                inv_err = True
            prev_end = ev.end_line
            covered.update(range(ev.start_line, ev.end_line + 1))
            if ev.kind == "const":
                mc = max(mc, ev.end_line - ev.start_line + 1)
        cov_pct = round(100.0 * len(covered) / max(1, raw_lines), 1)
        tot_cov_lines += len(covered)
        tot_raw_lines += raw_lines
        max_const_repo = max(max_const_repo, mc)
        anomalies: list[str] = []
        if inv_err:
            anomalies.append("DISJOINT_INVARIANT_ERR")
        if not evs and raw_tok > 200:
            anomalies.append("UNPARSED_LANG")
        elif cov_pct < 75.0 and raw_lines >= 50:
            anomalies.append(f"LOW_COV:{cov_pct}%")
        if mc > 200:
            anomalies.append(f"GIANT_CONST:{mc}L")
        file_rows.append(
            {
                "slug": slug,
                "rel_path": rel,
                "ext": fp.suffix.lower() or "(none)",
                "raw_lines": raw_lines,
                "raw_tok": raw_tok,
                "events_count": len(evs),
                "cov_pct": cov_pct,
                "max_const": mc,
                "anomaly": ",".join(anomalies) if anomalies else None,
            }
        )

    repo_cov = round(100.0 * tot_cov_lines / max(1, tot_raw_lines), 1)

    srv_cold = PrismMCPServer([str(root)], env={"PRISM_SUMMARY_CACHE_DB": str(cache_db)})
    t0 = time.perf_counter()
    p1 = srv_cold.tool_prism_packet(
        {"paths": files, "task": task, "budget_tokens": 2000, "position_independent": True}
    )
    cold_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    srv_warm = PrismMCPServer([str(root)], env={"PRISM_SUMMARY_CACHE_DB": str(cache_db)})
    t1 = time.perf_counter()
    p2 = srv_warm.tool_prism_packet(
        {"paths": files, "task": task, "budget_tokens": 2000, "position_independent": True}
    )
    warm_ms = round((time.perf_counter() - t1) * 1000.0, 1)

    # Check BCJ position-independent stub cleanliness (no (L<digits>...) line-number tags on stub/addr lines)
    stub_addr_lines = [ln for ln in p1.get("packet", "").splitlines() if ":stub]" in ln or ":addr]" in ln]
    bcj_stable = 1 if all(not re.search(r"\(L\d+", ln) for ln in stub_addr_lines) else 0

    # 12-pole spectral telemetry on first up-to-3 files (fast bounded sample)
    spec_res = srv_warm.tool_prism_spectrum({"paths": files[:3]})
    sfiles = spec_res.get("files", [])
    if sfiles:
        tot_t = sum(max(1, int(f.get("est_tokens", 1))) for f in sfiles)
        bnd_pct = sum(float(f.get("bnd_pct", 0.0)) * max(1, int(f.get("est_tokens", 1))) for f in sfiles) / tot_t
        h_lex = sum(float(f.get("shannon_entropy_h", 0.0)) * max(1, int(f.get("est_tokens", 1))) for f in sfiles) / tot_t
        risk_r = sum(float(f.get("rework_risk_r", 0.0)) * max(1, int(f.get("est_tokens", 1))) for f in sfiles) / tot_t
    else:
        bnd_pct = h_lex = risk_r = 0.0

    fs = p1.get("frame_stats", {})
    ledg = p1.get("token_ledger", {})
    gut = p1.get("gut_feeling", {})
    raw_tok_tot = int(p1.get("raw_tokens", 0))
    unparsed_tok = int(fs.get("unparsed_raw_tokens", 0))
    parsed_tok = max(0, raw_tok_tot - unparsed_tok)

    row = {
        "slug": slug,
        "wave": wave,
        "domain": domain,
        "repo_url": repo_url,
        "commit_sha": sha,
        "status": "done",
        "files_count": len(files),
        "raw_tok": raw_tok_tot,
        "parsed_tok": parsed_tok,
        "unparsed_tok": unparsed_tok,
        "cov_pct": repo_cov,
        "max_const": max_const_repo,
        "preset": p1.get("preset", "-"),
        "pkt_tok": int(p1.get("packet_tokens", 0)),
        "eff_ratio": float(fs.get("effective_compression_ratio", 0.0)),
        "full_kept": int(fs.get("full_kept", 0)),
        "stub_kept": int(fs.get("stub_kept", 0)),
        "addr_kept": int(fs.get("addr_kept", 0)),
        "ledger_balanced": 1 if ledg.get("balanced", False) else 0,
        "gut_bang": 1 if gut.get("bang_fired", False) else 0,
        "bcj_stable": bcj_stable,
        "bnd_pct": round(bnd_pct, 2),
        "h_lex": round(h_lex, 3),
        "risk_r": round(risk_r, 3),
        "cold_ms": cold_ms,
        "warm_ms": warm_ms,
        "error": None,
        "updated_at": time.time(),
    }
    return row, file_rows


def save_repo_result(conn: sqlite3.Connection, row: dict[str, Any], file_rows: list[dict[str, Any]]) -> None:
    cols = list(row.keys())
    placeholders = ",".join("?" for _ in cols)
    conn.execute(
        f"INSERT OR REPLACE INTO repos ({','.join(cols)}) VALUES ({placeholders})",
        [row[c] for c in cols],
    )
    conn.execute("DELETE FROM file_metrics WHERE slug = ?", (row["slug"],))
    for fr in file_rows:
        conn.execute(
            """INSERT OR REPLACE INTO file_metrics
               (slug, rel_path, ext, raw_lines, raw_tok, events_count, cov_pct, max_const, anomaly)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                fr["slug"], fr["rel_path"], fr["ext"], fr["raw_lines"], fr["raw_tok"],
                fr["events_count"], fr["cov_pct"], fr["max_const"], fr["anomaly"],
            ),
        )
    conn.commit()


def write_atlas(conn: sqlite3.Connection, out_dir: pathlib.Path) -> dict[str, Any]:
    conn.row_factory = sqlite3.Row
    repos = [dict(r) for r in conn.execute("SELECT * FROM repos ORDER BY wave, domain, slug").fetchall()]
    anoms = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM file_metrics WHERE anomaly IS NOT NULL ORDER BY raw_tok DESC LIMIT 60"
        ).fetchall()
    ]
    done = [r for r in repos if r["status"] == "done"]
    tot_raw = sum(r["raw_tok"] for r in done)
    tot_parsed = sum(r["parsed_tok"] for r in done)
    tot_unp = sum(r["unparsed_tok"] for r in done)
    tot_pkt = sum(r["pkt_tok"] for r in done)
    tot_cold = sum(r["cold_ms"] for r in done)
    tot_warm = sum(r["warm_ms"] for r in done)
    agg_eff = round(tot_parsed / max(1, tot_pkt), 1)
    warm_speedup = round(tot_cold / max(1.0, tot_warm), 2)
    unbalanced = sum(1 for r in done if not r["ledger_balanced"])

    lines = [
        "# Prism v5.1 Open-Source Corpus Token Atlas",
        "",
        f"- **Repos parsed:** `{len(done)}` done / `{len(repos)}` tracked (`{sum(1 for r in repos if r['status'] == 'error')}` errors)",
        f"- **Aggregate tokens:** `{tot_raw:,}` raw (`{tot_parsed:,}` parsed, `{tot_unp:,}` unparsed) → `{tot_pkt:,}` packet tokens (**`{agg_eff}x`** effective compression)",
        f"- **SQLite cache speedup:** `{tot_cold/1000:.1f}s` cold → `{tot_warm/1000:.1f}s` warm (**`{warm_speedup}x`**)",
        f"- **SQL-Ledger zero-sum failures:** `{unbalanced}` | **BCJ stub cleanliness:** `{sum(r['bcj_stable'] for r in done)}/{len(done)}`",
        "",
        "| Wave | Domain | Repo | RawTok | Cov% | MaxCst | PktTok | EffX | Full | UnpTok | BND% | H_lex | Cold->Warm ms |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in done:
        lines.append(
            f"| {r['wave']} | {r['domain']} | `{r['slug']}` | {r['raw_tok']:,} | {r['cov_pct']:.1f}% | "
            f"{r['max_const']} | {r['pkt_tok']:,} | {r['eff_ratio']:.1f}x | {r['full_kept']} | "
            f"{r['unparsed_tok']:,} | {r['bnd_pct']:.1f}% | {r['h_lex']:.2f} | {r['cold_ms']:.0f}->{r['warm_ms']:.0f} |"
        )
    if anoms:
        lines += [
            "",
            "## Auto-Detected Parser & Grammar Stress Anomalies",
            "",
            "| Repo | File | Ext | RawTok | Cov% | MaxCst | Anomaly |",
            "|---|---|---|---:|---:|---:|---|",
        ]
        for a in anoms[:30]:
            lines.append(
                f"| `{a['slug']}` | `{a['rel_path']}` | `{a['ext']}` | {a['raw_tok']:,} | "
                f"{a['cov_pct']:.1f}% | {a['max_const']} | `{a['anomaly']}` |"
            )

    (out_dir / "ATLAS.md").write_text("\n".join(lines) + "\n")
    summary = {
        "done_repos": len(done),
        "total_repos": len(repos),
        "errors": sum(1 for r in repos if r["status"] == "error"),
        "tot_raw_tok": tot_raw,
        "tot_parsed_tok": tot_parsed,
        "tot_unparsed_tok": tot_unp,
        "tot_pkt_tok": tot_pkt,
        "agg_eff_ratio": agg_eff,
        "warm_speedup": warm_speedup,
        "unbalanced_ledgers": unbalanced,
        "anomalies_count": len(anoms),
        "repos": repos,
        "top_anomalies": anoms[:30],
    }
    (out_dir / "atlas.json").write_text(json.dumps(summary, indent=2))
    return summary


def ingest_prior_waves(scratch_dir: pathlib.Path, conn: sqlite3.Connection, cache_db: pathlib.Path) -> int:
    """Ingest existing Wave 2–5 cloned repos into the unified Prism v3 corpus ledger."""
    sources = [
        ("wave2", scratch_dir / "mega_study", scratch_dir / "mega_study/mega10_bench.json"),
        ("wave3", scratch_dir / "wave3_study", scratch_dir / "wave3_study/wave3_bench.json"),
        ("wave4", scratch_dir / "wave4_study", scratch_dir / "wave4_study/wave4_bench.json"),
        ("wave5", scratch_dir / "wave5_study", scratch_dir / "wave5_study/v3_and_wave5_bench.json"),
    ]
    ingested = 0
    existing_done = {r[0] for r in conn.execute("SELECT slug FROM repos WHERE status='done'").fetchall()}
    for wave, base, bench_json in sources:
        if not bench_json.exists():
            continue
        raw_j = json.loads(bench_json.read_text())
        entries = raw_j.get("wave5_v3", []) if isinstance(raw_j, dict) else raw_j
        for ent in entries:
            slug = ent["system"]
            if slug in existing_done:
                continue
            repo_dir = base / ("compiler_explorer" if slug == "compiler_exp" else slug)
            if not repo_dir.exists():
                continue
            files = [f for f in ent.get("files", []) if (repo_dir / f).is_file()]
            if not files:
                continue
            _, sha = _run_git(["rev-parse", "--short", "HEAD"], cwd=repo_dir, timeout=10) if (repo_dir / ".git").exists() else (1, "local")
            row, frows = parse_repo_with_prism_v3(
                slug=slug,
                wave=wave,
                domain=wave,
                repo_url="local-prior-wave",
                sha=sha.strip() or "local",
                root=repo_dir,
                files=files,
                task=f"{slug} architecture core engine scheduler cache",
                cache_db=cache_db,
            )
            save_repo_result(conn, row, frows)
            existing_done.add(slug)
            ingested += 1
            print(f"[ingest {wave}] {slug:<14} raw={row['raw_tok']:>7} cov={row['cov_pct']:>5.1f}% eff={row['eff_ratio']:>5.1f}x full={row['full_kept']} ledg={'OK' if row['ledger_balanced'] else 'ERR'}", flush=True)
    return ingested


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Prism v3 Open-Source Corpus Crawler & Token Parser")
    ap.add_argument("--workdir", required=True, help="Directory for clones, SQLite ledger, and ATLAS.md")
    ap.add_argument("--ingest-existing", default=None, help="Optional scratch dir holding Waves 2-5 clones to ingest on Prism v3")
    ap.add_argument("--limit", type=int, default=60, help="Max Wave 6-7 repos to crawl in this run")
    ap.add_argument("--reparse-slugs", default="", help="Comma-separated slugs to re-parse even if already marked done")
    ap.add_argument("--wave", default="", help="Optional wave filter (e.g. wave9)")
    ap.add_argument("--workers", type=int, default=3, help="Concurrent git sparse-clone workers")
    ap.add_argument("--prune-after-parse", action="store_true", help="Delete cloned files after recording Prism v3 metrics")
    ap.add_argument("--force", action="store_true", help="Re-parse repos already marked done")
    args = ap.parse_args(argv)

    workdir = pathlib.Path(args.workdir).resolve()
    clones_dir = workdir / "clones"
    clones_dir.mkdir(parents=True, exist_ok=True)
    db_path = workdir / "oss_crawl.sqlite3"
    cache_db = workdir / "oss_prism_cache.sqlite3"
    conn = init_db(db_path)

    reparse_set = {s.strip() for s in args.reparse_slugs.split(",") if s.strip()}
    if reparse_set:
        for s in reparse_set:
            conn.execute("DELETE FROM repos WHERE slug = ?", (s,))
        conn.commit()

    if args.ingest_existing:
        n_ing = ingest_prior_waves(pathlib.Path(args.ingest_existing).resolve(), conn, cache_db)
        print(f"=== Ingested {n_ing} prior-wave repos into Prism v4 Atlas ===", flush=True)
        write_atlas(conn, workdir)

    done_slugs = set() if args.force else {r[0] for r in conn.execute("SELECT slug FROM repos WHERE status='done'").fetchall()}
    def _wave_num(w: str) -> int:
        m = re.search(r"(\d+)$", w)
        return int(m.group(1)) if m else 999
    queue = [
        spec
        for spec in sorted(DEFAULT_MANIFEST, key=lambda s: (_wave_num(s.wave), s.priority, s.slug))
        if spec.slug not in done_slugs and (not args.wave or spec.wave == args.wave)
    ][: args.limit]
    print(f"=== Crawling {len(queue)} open-source repos (workers={args.workers}) ===", flush=True)

    # Phase 1: Parallel sparse-clone, serialized Prism v3 parse & SQLite commit
    def _clone_one(spec: RepoSpec) -> tuple[RepoSpec, bool, str, list[str], pathlib.Path]:
        dest = clones_dir / spec.slug
        ok, sha_or_err, files = sparse_clone_repo(spec, dest)
        return spec, ok, sha_or_err, files, dest

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(_clone_one, spec) for spec in queue]
        for fut in as_completed(futs):
            spec, ok, sha_or_err, files, dest = fut.result()
            if not ok:
                conn.execute(
                    "INSERT OR REPLACE INTO repos (slug, wave, domain, repo_url, status, error, updated_at) VALUES (?, ?, ?, ?, 'error', ?, ?)",
                    (spec.slug, spec.wave, spec.domain, spec.repo_url, sha_or_err[:400], time.time()),
                )
                conn.commit()
                print(f"[ERR] {spec.slug:<20} {sha_or_err[:120]}", flush=True)
                continue
            try:
                row, frows = parse_repo_with_prism_v3(
                    slug=spec.slug,
                    wave=spec.wave,
                    domain=spec.domain,
                    repo_url=spec.repo_url,
                    sha=sha_or_err,
                    root=dest,
                    files=files,
                    task=spec.task,
                    cache_db=cache_db,
                )
                save_repo_result(conn, row, frows)
                anoms = [f["anomaly"] for f in frows if f["anomaly"]]
                print(
                    f"[OK ] {spec.slug:<20} ({spec.domain:<11}) raw={row['raw_tok']:>7} cov={row['cov_pct']:>5.1f}% "
                    f"maxC={row['max_const']:>4} eff={row['eff_ratio']:>5.1f}x full={row['full_kept']} "
                    f"unp={row['unparsed_tok']:>6} {row['cold_ms']:.0f}->{row['warm_ms']:.0f}ms"
                    + (f" ANOM={anoms[:2]}" if anoms else ""),
                    flush=True,
                )
                if args.prune_after_parse:
                    shutil.rmtree(dest, ignore_errors=True)
            except Exception as exc:
                conn.execute(
                    "INSERT OR REPLACE INTO repos (slug, wave, domain, repo_url, commit_sha, status, error, updated_at) VALUES (?, ?, ?, ?, ?, 'error', ?, ?)",
                    (spec.slug, spec.wave, spec.domain, spec.repo_url, sha_or_err, f"{type(exc).__name__}: {exc}"[:400], time.time()),
                )
                conn.commit()
                print(f"[EXC] {spec.slug:<20} {type(exc).__name__}: {exc}", flush=True)
            write_atlas(conn, workdir)

    summary = write_atlas(conn, workdir)
    print(
        f"\n=== ATLAS READY: {summary['done_repos']} repos | {summary['tot_raw_tok']:,} raw -> "
        f"{summary['tot_pkt_tok']:,} pkt ({summary['agg_eff_ratio']}x eff) | "
        f"cache {summary['warm_speedup']}x | anomalies={summary['anomalies_count']} ===",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
