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
    # --- Wave 10 (40 repos): Haskell + OCaml (27 languages!) + Flagship DBs, Networking, Security, Compilers, ML, CAD, DSP ---
    RepoSpec(
        slug="ghc_haskell",
        domain="haskell_compiler",
        repo_url="https://github.com/ghc/ghc.git",
        task="GHC Haskell Core simplifier iteration typechecker constraint solver monad",
        sparse_paths=(
            "compiler/GHC/Core/Opt/Simplify.hs",
            "compiler/GHC/Core/Opt/Simplify/Iteration.hs",
            "compiler/GHC/Tc/Solver/Monad.hs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="xmonad_haskell",
        domain="haskell_wm",
        repo_url="https://github.com/xmonad/xmonad.git",
        task="XMonad Haskell pure zipper StackSet workspace tiling core operations",
        sparse_paths=("src/XMonad/StackSet.hs", "src/XMonad/Core.hs", "src/XMonad/Operations.hs"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="pandoc_haskell",
        domain="haskell_parser",
        repo_url="https://github.com/jgm/pandoc.git",
        task="Pandoc Haskell Markdown reader HTML writer shared AST combinators",
        sparse_paths=("src/Text/Pandoc/Readers/Markdown.hs", "src/Text/Pandoc/Writers/HTML.hs", "src/Text/Pandoc/Shared.hs"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="ocaml_compiler",
        domain="ocaml_compiler",
        repo_url="https://github.com/ocaml/ocaml.git",
        task="OCaml typecore typechecker lambda translation C incremental major GC",
        sparse_paths=("typing/typecore.ml", "lambda/translcore.ml", "runtime/major_gc.c"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="dune_ocaml",
        domain="ocaml_build",
        repo_url="https://github.com/ocaml/dune.git",
        task="Dune OCaml incremental Memo dependency graph build_system exe_rules",
        sparse_paths=("src/memo/memo.ml", "src/dune_engine/build_system.ml", "src/dune_rules/exe_rules.ml"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="semgrep_ocaml",
        domain="ocaml_security",
        repo_url="https://github.com/semgrep/semgrep.git",
        task="Semgrep OCaml taint dataflow shape engine match search mode static security",
        sparse_paths=(
            "src/engine/Match_search_mode.ml",
            "src/tainting/OSS_dataflow_tainting.ml",
            "src/tainting/OSS_taint_shape.ml",
            "src/tainting/Taint.ml",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="cockroachdb_go",
        domain="go_database",
        repo_url="https://github.com/cockroachdb/cockroach.git",
        task="CockroachDB Go Raft replica write batching SQL Cascades memo optimizer",
        sparse_paths=(
            "pkg/kv/kvserver/replica_raft.go",
            "pkg/kv/kvserver/replica_write.go",
            "pkg/sql/opt/memo/memo.go",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="dragonfly_cpp",
        domain="cpp_database",
        repo_url="https://github.com/dragonflydb/dragonfly.git",
        task="Dragonfly C++ Dash lock-free hash table shared-nothing shard set Redis engine",
        sparse_paths=("src/core/dash.h", "src/core/dash_internal.h", "src/server/engine_shard_set.cc"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="scylladb_cpp",
        domain="cpp_database",
        repo_url="https://github.com/scylladb/scylladb.git",
        task="ScyllaDB C++ Seastar shard-per-core memtable compaction storage_proxy",
        sparse_paths=("replica/memtable.cc", "compaction/compaction.cc", "service/storage_proxy.cc"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="meilisearch_rust",
        domain="rust_search",
        repo_url="https://github.com/meilisearch/meilisearch.git",
        task="Meilisearch Rust milli ranking rules query graph bucket sort search",
        sparse_paths=(
            "crates/milli/src/search/new/ranking_rules.rs",
            "crates/milli/src/search/new/query_graph.rs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="tantivy_rust",
        domain="rust_search",
        repo_url="https://github.com/quickwit-oss/tantivy.git",
        task="Tantivy Rust inverted index segment_writer boolean_weight block postings SIMD",
        sparse_paths=(
            "src/indexer/segment_writer.rs",
            "src/query/boolean_query/boolean_weight.rs",
            "src/postings/block_segment_postings.rs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="lucene_java",
        domain="java_search",
        repo_url="https://github.com/apache/lucene.git",
        task="Apache Lucene Java DWPT TieredMergePolicy HNSW vector graph builder",
        sparse_paths=(
            "lucene/core/src/java/org/apache/lucene/index/DocumentsWriterPerThread.java",
            "lucene/core/src/java/org/apache/lucene/index/TieredMergePolicy.java",
            "lucene/core/src/java/org/apache/lucene/util/hnsw/HnswGraphBuilder.java",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="cassandra_java",
        domain="java_database",
        repo_url="https://github.com/apache/cassandra.git",
        task="Apache Cassandra Java CompactionManager StorageProxy TrieMemtable LSM",
        sparse_paths=(
            "src/java/org/apache/cassandra/db/compaction/CompactionManager.java",
            "src/java/org/apache/cassandra/service/StorageProxy.java",
            "src/java/org/apache/cassandra/db/memtable/TrieMemtable.java",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="lmdb_c",
        domain="c_database",
        repo_url="https://github.com/LMDB/lmdb.git",
        task="LMDB C copy-on-write B+tree mmap zero-copy MVCC page allocator midl",
        sparse_paths=("libraries/liblmdb/mdb.c", "libraries/liblmdb/midl.c"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="openssl_c",
        domain="c_security",
        repo_url="https://github.com/openssl/openssl.git",
        task="OpenSSL C TLS 1.3 handshake state machine statem server EVP cipher",
        sparse_paths=("ssl/statem/statem.c", "ssl/statem/statem_srvr.c", "crypto/evp/evp_enc.c"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="libsodium_c",
        domain="c_security",
        repo_url="https://github.com/jedisct1/libsodium.git",
        task="libsodium C Argon2 memory-hard KDF Ed25519 constant-time signature",
        sparse_paths=(
            "src/libsodium/crypto_pwhash/argon2/argon2-core.c",
            "src/libsodium/crypto_sign/ed25519/ref10/sign.c",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="tailscale_go",
        domain="go_networking",
        repo_url="https://github.com/tailscale/tailscale.git",
        task="Tailscale Go magicsock NAT traversal WireGuard netcheck STUN probe",
        sparse_paths=("wgengine/magicsock/magicsock.go", "net/netcheck/netcheck.go"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="quiche_rust",
        domain="rust_networking",
        repo_url="https://github.com/cloudflare/quiche.git",
        task="Cloudflare quiche Rust QUIC transport loss recovery congestion control HTTP/3",
        sparse_paths=("quiche/src/lib.rs", "quiche/src/recovery/mod.rs", "quiche/src/h3/mod.rs"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="pingora_rust",
        domain="rust_networking",
        repo_url="https://github.com/cloudflare/pingora.git",
        task="Cloudflare Pingora Rust async reverse proxy L4 connector cache lock metadata",
        sparse_paths=(
            "pingora-proxy/src/lib.rs",
            "pingora-core/src/connectors/l4.rs",
            "pingora-cache/src/lock.rs",
            "pingora-cache/src/meta.rs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="grpc_cpp",
        domain="cpp_networking",
        repo_url="https://github.com/grpc/grpc.git",
        task="gRPC C++ chttp2 HTTP/2 transport EventEngine posix call_spine promise",
        sparse_paths=(
            "src/core/ext/transport/chttp2/transport/chttp2_transport.cc",
            "src/core/lib/event_engine/posix_engine/posix_engine.cc",
            "src/core/call/call_spine.cc",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="coredns_go",
        domain="go_networking",
        repo_url="https://github.com/coredns/coredns.git",
        task="CoreDNS Go DNS plugin cache prefetch negative TTL forward healthcheck",
        sparse_paths=("plugin/cache/cache.go", "plugin/cache/handler.go", "plugin/forward/forward.go"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="traefik_go",
        domain="go_networking",
        repo_url="https://github.com/traefik/traefik.git",
        task="Traefik Go dynamic router weighted round-robin load balancer token bucket rate limiter",
        sparse_paths=(
            "pkg/server/router/router.go",
            "pkg/server/service/loadbalancer/wrr/wrr.go",
            "pkg/middlewares/ratelimiter/rate_limiter.go",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="ghostty_zig",
        domain="zig_terminal",
        repo_url="https://github.com/ghostty-org/ghostty.git",
        task="Ghostty Zig VT terminal parser screen page buffer selection ring",
        sparse_paths=("src/terminal/Parser.zig", "src/terminal/Selection.zig", "src/terminal/Screen.zig"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="tigerbeetle_zig",
        domain="zig_distributed",
        repo_url="https://github.com/tigerbeetle/tigerbeetle.git",
        task="TigerBeetle Zig Viewstamped Replication consensus replica LSM compaction tree",
        sparse_paths=("src/vsr/replica.zig", "src/lsm/tree.zig"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="bun_rust",
        domain="rust_compiler",
        repo_url="https://github.com/oven-sh/bun.git",
        task="Bun Rust bundler LinkerContext LinkerGraph Chunk splitting JS constant fold",
        sparse_paths=(
            "src/bundler/LinkerContext.rs",
            "src/bundler/LinkerGraph.rs",
            "src/bundler/Chunk.rs",
            "src/js_parser/fold.rs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="deno_rust",
        domain="rust_runtime",
        repo_url="https://github.com/denoland/deno.git",
        task="Deno Rust JS/TS runtime worker module_loader npm/import-map resolver",
        sparse_paths=("runtime/worker.rs", "cli/module_loader.rs", "cli/resolver.rs"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="ruff_rust",
        domain="rust_compiler",
        repo_url="https://github.com/astral-sh/ruff.git",
        task="Ruff Rust Python parser AST linter checker semantic scope model",
        sparse_paths=(
            "crates/ruff_python_parser/src/parser/mod.rs",
            "crates/ruff_linter/src/checkers/ast/mod.rs",
            "crates/ruff_python_semantic/src/model.rs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="swc_rust",
        domain="rust_compiler",
        repo_url="https://github.com/swc-project/swc.git",
        task="SWC Rust ECMAScript minifier dead-code optimize scope hygiene resolver",
        sparse_paths=(
            "crates/swc_ecma_minifier/src/compress/optimize/mod.rs",
            "crates/swc_ecma_transforms_base/src/resolver/mod.rs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="bazel_java",
        domain="java_build",
        repo_url="https://github.com/bazelbuild/bazel.git",
        task="Bazel Java Skyframe parallel incremental evaluator InMemoryNodeEntry dirty building state",
        sparse_paths=(
            "src/main/java/com/google/devtools/build/skyframe/AbstractParallelEvaluator.java",
            "src/main/java/com/google/devtools/build/skyframe/InMemoryNodeEntry.java",
            "src/main/java/com/google/devtools/build/skyframe/DirtyBuildingState.java",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="firecracker_rust",
        domain="rust_virtualization",
        repo_url="https://github.com/firecracker-microvm/firecracker.git",
        task="Firecracker Rust microVM KVM vCPU state virtio-net virtio-block ring",
        sparse_paths=(
            "src/vmm/src/vstate/vcpu.rs",
            "src/vmm/src/devices/virtio/net/device.rs",
            "src/vmm/src/devices/virtio/block/virtio/device.rs",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="kubernetes_go",
        domain="go_distributed",
        repo_url="https://github.com/kubernetes/kubernetes.git",
        task="Kubernetes Go kube-scheduler schedule_one plugin framework DeltaFIFO informer",
        sparse_paths=(
            "pkg/scheduler/schedule_one.go",
            "pkg/scheduler/framework/runtime/framework.go",
            "staging/src/k8s.io/client-go/tools/cache/delta_fifo.go",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="containerd_go",
        domain="go_virtualization",
        repo_url="https://github.com/containerd/containerd.git",
        task="containerd Go OCI content local store ingest overlay snapshotter",
        sparse_paths=(
            "plugins/content/local/store.go",
            "plugins/snapshots/overlay/overlay.go",
            "core/content/helpers.go",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="llama_cpp",
        domain="cpp_ml",
        repo_url="https://github.com/ggml-org/llama.cpp.git",
        task="llama.cpp C++ KV cache slot defragmentation context decode batch ubatch",
        sparse_paths=("src/llama-kv-cache.cpp", "src/llama-context.cpp", "src/llama-batch.cpp"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="onnxruntime_cpp",
        domain="cpp_ml",
        repo_url="https://github.com/microsoft/onnxruntime.git",
        task="ONNX Runtime C++ tensor allocation planner static memory reuse sequential executor graph transformer",
        sparse_paths=(
            "onnxruntime/core/framework/allocation_planner.cc",
            "onnxruntime/core/framework/sequential_executor.cc",
            "onnxruntime/core/optimizer/graph_transformer_mgr.cc",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="blender_cpp",
        domain="cpp_graphics",
        repo_url="https://github.com/blender/blender.git",
        task="Blender C++ depsgraph parallel evaluation BMesh topology Cycles BVH2 builder",
        sparse_paths=(
            "source/blender/depsgraph/intern/eval/deg_eval.cc",
            "source/blender/bmesh/intern/bmesh_mesh.cc",
            "intern/cycles/bvh/bvh2.cpp",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="godot_cpp",
        domain="cpp_graphics",
        repo_url="https://github.com/godotengine/godot.git",
        task="Godot C++ SceneTree notification signal Object forward clustered Vulkan renderer",
        sparse_paths=(
            "scene/main/scene_tree.cpp",
            "servers/rendering/renderer_rd/forward_clustered/render_forward_clustered.cpp",
            "core/object/object.cpp",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="kicad_cpp",
        domain="cpp_eda",
        repo_url="https://github.com/KiCad/kicad-source-mirror.git",
        task="KiCad C++ push-and-shove PCB router pns_shove line_placer ratsnest connectivity",
        sparse_paths=(
            "pcbnew/router/pns_shove.cpp",
            "pcbnew/router/pns_line_placer.cpp",
            "pcbnew/connectivity/connectivity_algo.cpp",
        ),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="ardour_cpp",
        domain="cpp_audio_dsp",
        repo_url="https://github.com/Ardour/ardour.git",
        task="Ardour C++ DAW real-time lock-free audio processing graph route session_process",
        sparse_paths=("libs/ardour/graph.cc", "libs/ardour/route.cc", "libs/ardour/session_process.cc"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="z3_cpp",
        domain="cpp_solver",
        repo_url="https://github.com/Z3Prover/z3.git",
        task="Z3 C++ CDCL SAT conflict-driven clause learning SMT context nonlinear arithmetic",
        sparse_paths=("src/sat/sat_solver.cpp", "src/smt/smt_context.cpp", "src/math/lp/nla_core.cpp"),
        priority=1,
        wave="wave10",
    ),
    RepoSpec(
        slug="openblas_c",
        domain="c_scientific",
        repo_url="https://github.com/OpenMathLib/OpenBLAS.git",
        task="OpenBLAS C tiled level3 GEMM cache blocking thread memory buffer pool",
        sparse_paths=("driver/level3/level3.c", "driver/others/memory.c", "interface/gemm.c"),
        priority=1,
        wave="wave10",
    ),
    # --- Wave 11 (42 repos): Polyglot Deepening Across All 27 Languages + Py<->C++/Rust + Pure-Python Primes + Eidophone Graphs ---
    RepoSpec(
        slug="lapack_fortran",
        domain="fortran_sci",
        repo_url="https://github.com/Reference-LAPACK/lapack.git",
        task="LAPACK Fortran blocked LU dgetrf divide-and-conquer SVD dgesdd eigensolver dsyevd QR dgeqrf",
        sparse_paths=("SRC/dgetrf.f", "SRC/dgesdd.f", "SRC/dsyevd.f", "SRC/dgeqrf.f"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="swift_stdlib",
        domain="swift_runtime",
        repo_url="https://github.com/swiftlang/swift.git",
        task="Swift stdlib Copy-on-Write Array Dictionary hash table StringStorage small string",
        sparse_paths=(
            "stdlib/public/core/Array.swift",
            "stdlib/public/core/Dictionary.swift",
            "stdlib/public/core/StringStorage.swift",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="alamofire_swift",
        domain="swift_networking",
        repo_url="https://github.com/Alamofire/Alamofire.git",
        task="Alamofire Swift HTTP Session Request state machine exponential backoff RetryPolicy",
        sparse_paths=("Source/Core/Session.swift", "Source/Core/Request.swift", "Source/Features/RetryPolicy.swift"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="tca_swift",
        domain="swift_architecture",
        repo_url="https://github.com/pointfreeco/swift-composable-architecture.git",
        task="Swift Composable Architecture Store unidirectional reducer Effect cancellation",
        sparse_paths=("Sources/ComposableArchitecture/Store.swift", "Sources/ComposableArchitecture/Effect.swift"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="okhttp_kotlin",
        domain="kotlin_networking",
        repo_url="https://github.com/square/okhttp.git",
        task="OkHttp Kotlin RealCall async dispatcher HTTP/2 multiplexed stream flow control Http2Connection",
        sparse_paths=(
            "okhttp/src/commonJvmAndroid/kotlin/okhttp3/internal/connection/RealCall.kt",
            "okhttp/src/commonJvmAndroid/kotlin/okhttp3/internal/http2/Http2Connection.kt",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="arrow_kotlin",
        domain="kotlin_fp",
        repo_url="https://github.com/arrow-kt/arrow.git",
        task="Arrow Kotlin Raise typed error continuation ParMap bounded coroutine concurrency Resource bracket",
        sparse_paths=(
            "arrow-libs/core/arrow-core/src/commonMain/kotlin/arrow/core/raise/Raise.kt",
            "arrow-libs/fx/arrow-fx-coroutines/src/commonMain/kotlin/arrow/fx/coroutines/ParMap.kt",
            "arrow-libs/fx/arrow-fx-coroutines/src/commonMain/kotlin/arrow/fx/coroutines/Resource.kt",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="roslyn_csharp",
        domain="csharp_compiler",
        repo_url="https://github.com/dotnet/roslyn.git",
        task="Roslyn C# compiler DefiniteAssignment dataflow analysis DirectiveParser DocumentationCommentParser",
        sparse_paths=(
            "src/Compilers/CSharp/Portable/FlowAnalysis/DefiniteAssignment.cs",
            "src/Compilers/CSharp/Portable/Parser/DirectiveParser.cs",
            "src/Compilers/CSharp/Portable/Parser/DocumentationCommentParser.cs",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="aspnetcore_csharp",
        domain="csharp_networking",
        repo_url="https://github.com/dotnet/aspnetcore.git",
        task="ASP.NET Core Kestrel C# HTTP/2 HTTP/1.1 connection zero-alloc DFA route matcher",
        sparse_paths=(
            "src/Servers/Kestrel/Core/src/Internal/Http2/Http2Connection.cs",
            "src/Http/Routing/src/Matching/DfaMatcher.cs",
            "src/Servers/Kestrel/Core/src/Internal/Http/Http1Connection.cs",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="efcore_csharp",
        domain="csharp_database",
        repo_url="https://github.com/dotnet/efcore.git",
        task="EF Core C# ChangeDetector snapshot diff QueryCompiler compiled cache QuerySqlGenerator",
        sparse_paths=(
            "src/EFCore/ChangeTracking/Internal/ChangeDetector.cs",
            "src/EFCore/Query/Internal/QueryCompiler.cs",
            "src/EFCore.Relational/Query/QuerySqlGenerator.cs",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="elasticsearch_java",
        domain="java_search",
        repo_url="https://github.com/elastic/elasticsearch.git",
        task="Elasticsearch Java InternalEngine Lucene translog seqNo checkpoint optimistic concurrency",
        sparse_paths=("server/src/main/java/org/elasticsearch/index/engine/InternalEngine.java",),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="trino_java",
        domain="java_database",
        repo_url="https://github.com/trinodb/trino.git",
        task="Trino Java IterativeOptimizer rule memo SqlTaskExecution PartitionedOutputBuffer backpressure",
        sparse_paths=(
            "core/trino-main/src/main/java/io/trino/sql/planner/iterative/IterativeOptimizer.java",
            "core/trino-main/src/main/java/io/trino/execution/SqlTaskExecution.java",
            "core/trino-main/src/main/java/io/trino/execution/buffer/PartitionedOutputBuffer.java",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="flink_java",
        domain="java_distributed",
        repo_url="https://github.com/apache/flink.git",
        task="Apache Flink Java CheckpointCoordinator Chandy-Lamport distributed snapshot barrier",
        sparse_paths=("flink-runtime/src/main/java/org/apache/flink/runtime/checkpoint/CheckpointCoordinator.java",),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="zio_scala",
        domain="scala_runtime",
        repo_url="https://github.com/zio/zio.git",
        task="ZIO Scala FiberRuntime stackless trampoline interruption ConcurrentWeakHashSet FastList",
        sparse_paths=(
            "core/shared/src/main/scala/zio/internal/FiberRuntime.scala",
            "core/shared/src/main/scala/zio/internal/ConcurrentWeakHashSet.scala",
            "core/shared/src/main/scala/zio/internal/FastList.scala",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="cats_effect_scala",
        domain="scala_runtime",
        repo_url="https://github.com/typelevel/cats-effect.git",
        task="Cats Effect Scala IOFiber cooperative yielding cancelation SelectorSystem runtime",
        sparse_paths=(
            "core/shared/src/main/scala/cats/effect/IOFiber.scala",
            "core/jvm/src/main/scala/cats/effect/unsafe/SelectorSystem.scala",
            "core/jvm/src/main/scala/cats/effect/unsafe/IORuntimeCompanionPlatform.scala",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="ecto_elixir",
        domain="elixir_database",
        repo_url="https://github.com/elixir-ecto/ecto.git",
        task="Elixir Ecto query planner SQL cache changeset validation repo queryable",
        sparse_paths=("lib/ecto/query/planner.ex", "lib/ecto/changeset.ex", "lib/ecto/repo/queryable.ex"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="liveview_elixir",
        domain="elixir_web",
        repo_url="https://github.com/phoenixframework/phoenix_live_view.git",
        task="Elixir Phoenix LiveView minimal wire diff fingerprint tree channel state engine",
        sparse_paths=(
            "lib/phoenix_live_view/diff.ex",
            "lib/phoenix_live_view/channel.ex",
            "lib/phoenix_live_view/engine.ex",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="apisix_lua",
        domain="lua_networking",
        repo_url="https://github.com/apache/apisix.git",
        task="Apache APISIX OpenResty Lua dynamic radixtree router balancer plugin hot reload",
        sparse_paths=("apisix/init.lua", "apisix/balancer.lua", "apisix/plugin.lua", "apisix/router.lua"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="tarantool_c_lua",
        domain="c_lua_database",
        repo_url="https://github.com/tarantool/tarantool.git",
        task="Tarantool C+Lua Vinyl LSM storage engine Memtx B+tree Lua configuration loader",
        sparse_paths=("src/box/vinyl.c", "src/box/memtx_tree.cc", "src/box/lua/load_cfg.lua"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="flux_julia",
        domain="julia_ml",
        repo_url="https://github.com/FluxML/Flux.jl.git",
        task="Flux.jl Julia differentiable neural layers dense conv recurrent training loop",
        sparse_paths=("src/layers/basic.jl", "src/layers/conv.jl", "src/layers/recurrent.jl", "src/train.jl"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="dataframes_julia",
        domain="julia_sci",
        repo_url="https://github.com/JuliaData/DataFrames.jl.git",
        task="DataFrames.jl Julia GroupedDataFrame split-apply-combine hash join composer",
        sparse_paths=(
            "src/groupeddataframe/groupeddataframe.jl",
            "src/join/composer.jl",
            "src/dataframe/dataframe.jl",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="dart_sdk",
        domain="dart_compiler",
        repo_url="https://github.com/dart-lang/sdk.git",
        task="Dart SDK incremental AnalysisDriver Future microtask scheduler StreamController",
        sparse_paths=(
            "pkg/analyzer/lib/src/dart/analysis/driver.dart",
            "sdk/lib/async/future_impl.dart",
            "sdk/lib/async/stream_controller.dart",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="riverpod_dart",
        domain="dart_reactive",
        repo_url="https://github.com/rrousselGit/riverpod.git",
        task="Riverpod Dart ProviderContainer reactive DAG ProviderElement AsyncValue mutations",
        sparse_paths=(
            "packages/riverpod/lib/src/core/provider_container.dart",
            "packages/riverpod/lib/src/core/element.dart",
            "packages/riverpod/lib/src/core/async_value.dart",
            "packages/riverpod/lib/src/core/mutations.dart",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="dplyr_r",
        domain="r_data",
        repo_url="https://github.com/tidyverse/dplyr.git",
        task="dplyr R tidy-eval data mask summarise mutate join-rows group-by",
        sparse_paths=("R/summarise.R", "R/mutate.R", "R/join-rows.R", "R/group-by.R"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="ggplot2_r",
        domain="r_graphics",
        repo_url="https://github.com/tidyverse/ggplot2.git",
        task="ggplot2 R Grammar of Graphics plot-build layout panel training scales facet-grid",
        sparse_paths=("R/plot-build.R", "R/layout.R", "R/scales-.R", "R/facet-grid-.R"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="composer_php",
        domain="php_solver",
        repo_url="https://github.com/composer/composer.git",
        task="Composer PHP CDCL SAT dependency Solver PoolBuilder RuleSetGenerator Decisions",
        sparse_paths=(
            "src/Composer/DependencyResolver/Solver.php",
            "src/Composer/DependencyResolver/PoolBuilder.php",
            "src/Composer/DependencyResolver/RuleSetGenerator.php",
            "src/Composer/DependencyResolver/Decisions.php",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="phpstan_php",
        domain="php_compiler",
        repo_url="https://github.com/phpstan/phpstan-src.git",
        task="PHPStan PHP static type inference MutatingScope flow narrowing NodeScopeResolver",
        sparse_paths=("src/Analyser/MutatingScope.php", "src/Analyser/NodeScopeResolver.php"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="sidekiq_ruby",
        domain="ruby_distributed",
        repo_url="https://github.com/sidekiq/sidekiq.git",
        task="Sidekiq Ruby concurrent job Processor Redis BasicFetch Capsule Launcher heartbeat",
        sparse_paths=("lib/sidekiq/processor.rb", "lib/sidekiq/fetch.rb", "lib/sidekiq/capsule.rb", "lib/sidekiq/launcher.rb"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="bundler_ruby",
        domain="ruby_build",
        repo_url="https://github.com/rubygems/rubygems.git",
        task="Bundler Ruby dependency graph Definition lockfile checksum CLI resolver",
        sparse_paths=("lib/bundler/definition.rb", "lib/bundler/cli.rb", "lib/bundler/checksum.rb"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="acme_shell",
        domain="shell_security",
        repo_url="https://github.com/acmesh-official/acme.sh.git",
        task="acme.sh POSIX shell ACME TLS certificate protocol JWS signing challenge validation",
        sparse_paths=("acme.sh",),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="mojolicious_perl",
        domain="perl_networking",
        repo_url="https://github.com/mojolicious/mojo.git",
        task="Mojolicious Perl non-blocking Mojo::IOLoop HTML DOM parser Routes UserAgent",
        sparse_paths=("lib/Mojo/IOLoop.pm", "lib/Mojo/DOM/HTML.pm", "lib/Mojolicious/Routes.pm", "lib/Mojo/UserAgent.pm"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="react_js",
        domain="js_ui",
        repo_url="https://github.com/facebook/react.git",
        task="React JS Fiber reconciler double-buffering alternate workInProgress child diff beginWork",
        sparse_paths=(
            "packages/react-reconciler/src/ReactFiber.js",
            "packages/react-reconciler/src/ReactChildFiber.js",
            "packages/react-reconciler/src/ReactFiberBeginWork.js",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="svelte_ts",
        domain="js_reactive",
        repo_url="https://github.com/sveltejs/svelte.git",
        task="Svelte 5 JS fine-grained runes signals reactivity runtime deriveds effects sources batch",
        sparse_paths=(
            "packages/svelte/src/internal/client/runtime.js",
            "packages/svelte/src/internal/client/reactivity/deriveds.js",
            "packages/svelte/src/internal/client/reactivity/effects.js",
            "packages/svelte/src/internal/client/reactivity/sources.js",
            "packages/svelte/src/internal/client/reactivity/batch.js",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="vite_ts",
        domain="ts_build",
        repo_url="https://github.com/vitejs/vite.git",
        task="Vite TS dev server ModuleGraph HMR invalidation pluginContainer dep optimizer",
        sparse_paths=(
            "packages/vite/src/node/server/moduleGraph.ts",
            "packages/vite/src/node/server/hmr.ts",
            "packages/vite/src/node/server/pluginContainer.ts",
            "packages/vite/src/node/optimizer/index.ts",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="citus_c_sql",
        domain="c_database",
        repo_url="https://github.com/citusdata/citus.git",
        task="Citus C distributed PostgreSQL multi_router_planner adaptive_executor metadata_sync",
        sparse_paths=(
            "src/backend/distributed/planner/multi_router_planner.c",
            "src/backend/distributed/executor/adaptive_executor.c",
            "src/backend/distributed/metadata/metadata_sync.c",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="cvxpy_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/cvxpy/cvxpy.git",
        task="CVXPY Python+C++ DCP canonicalization cone_matrix_stuffing LinOpOperations sparse matrix",
        sparse_paths=(
            "cvxpy/reductions/dcp2cone/cone_matrix_stuffing.py",
            "cvxpy/reductions/dcp2cone/dcp2cone.py",
            "cvxpy/lin_ops/lin_utils.py",
            "cvxpy/cvxcore/src/LinOpOperations.cpp",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="pydantic_core_pyrs",
        domain="py_rust_hybrid",
        repo_url="https://github.com/pydantic/pydantic-core.git",
        task="pydantic-core Rust PyO3 model validator typed_dict serializer Python core_schema",
        sparse_paths=(
            "src/validators/model.rs",
            "src/validators/typed_dict.rs",
            "src/serializers/type_serializers/model.rs",
            "python/pydantic_core/core_schema.py",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="ray_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/ray-project/ray.git",
        task="Ray C++ Plasma shared-memory object store eviction Python worker actor RPC bridge",
        sparse_paths=("src/ray/object_manager/plasma/store.cc", "python/ray/_private/worker.py"),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="fonttools_py",
        domain="python_prime",
        repo_url="https://github.com/fonttools/fonttools.git",
        task="fontTools pure Python cubic-to-quadratic Bezier cu2qu varLib merger subsetter areaPen",
        sparse_paths=(
            "Lib/fontTools/subset/__init__.py",
            "Lib/fontTools/varLib/merger.py",
            "Lib/fontTools/cu2qu/cu2qu.py",
            "Lib/fontTools/pens/areaPen.py",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="mpmath_py",
        domain="python_prime",
        repo_url="https://github.com/mpmath/mpmath.git",
        task="mpmath pure Python arbitrary-precision floating-point libmpf libelefun tanh-sinh quadrature optimization",
        sparse_paths=(
            "mpmath/libmp/libmpf.py",
            "mpmath/libmp/libelefun.py",
            "mpmath/calculus/quadrature.py",
            "mpmath/calculus/optimization.py",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="black_py",
        domain="python_prime",
        repo_url="https://github.com/psf/black.git",
        task="Black pure Python AST line splitting linegen bracket matching string normalization",
        sparse_paths=(
            "src/black/linegen.py",
            "src/black/lines.py",
            "src/black/brackets.py",
            "src/black/strings.py",
            "src/black/trans.py",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="pytest_py",
        domain="python_prime",
        repo_url="https://github.com/pytest-dev/pytest.git",
        task="pytest pure Python fixture dependency graph closure approx tolerance capture cacheprovider",
        sparse_paths=(
            "src/_pytest/fixtures.py",
            "src/_pytest/approx.py",
            "src/_pytest/capture.py",
            "src/_pytest/cacheprovider.py",
        ),
        priority=1,
        wave="wave11",
    ),
    RepoSpec(
        slug="pydantic_py",
        domain="python_prime",
        repo_url="https://github.com/pydantic/pydantic.git",
        task="Pydantic v2 pure Python core schema compiler _generate_schema fields discriminated union",
        sparse_paths=(
            "pydantic/_internal/_generate_schema.py",
            "pydantic/_internal/_fields.py",
            "pydantic/_internal/_decorators.py",
            "pydantic/_internal/_discriminated_union.py",
            "pydantic/_internal/_dataclasses.py",
        ),
        priority=1,
        wave="wave11",
    ),
    # --- Wave 12 (54 repos): Browsers, RTOS/Microkernels, Robotics/Autonomy, ZK/Crypto, Storage/FS, Physics/Raytracing, ML Compilers, Proof Assistants, Pure-Python Primes ---
    RepoSpec(
        slug="servo_rust",
        domain="rust_browser",
        repo_url="https://github.com/servo/servo.git",
        task="Servo Rust parallel CSS layout flow construct formatting context",
        sparse_paths=("components/layout/flow/construct.rs", "components/layout/flow/mod.rs"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="ladybird_cpp",
        domain="cpp_browser",
        repo_url="https://github.com/LadybirdBrowser/ladybird.git",
        task="Ladybird C++ LibWeb StyleComputer CSS cascade selector matching LibJS VM",
        sparse_paths=("Libraries/LibWeb/CSS/StyleComputer.cpp", "Libraries/LibJS/Runtime/VM.cpp"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="pdfjs_js",
        domain="js_browser",
        repo_url="https://github.com/mozilla/pdf.js.git",
        task="PDF.js JavaScript operator list evaluator stream parser worker pipeline",
        sparse_paths=("src/core/evaluator.js", "src/core/parser.js", "src/core/worker.js"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="zephyr_c",
        domain="c_rtos",
        repo_url="https://github.com/zephyrproject-rtos/zephyr.git",
        task="Zephyr RTOS C preemptive priority scheduler thread lifecycle delta timeout queue",
        sparse_paths=("kernel/sched.c", "kernel/thread.c", "kernel/timeout.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="freertos_c",
        domain="c_rtos",
        repo_url="https://github.com/FreeRTOS/FreeRTOS-Kernel.git",
        task="FreeRTOS C deterministic task scheduler priority inheritance queue software timers",
        sparse_paths=("tasks.c", "queue.c", "timers.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="sel4_c",
        domain="c_microkernel",
        repo_url="https://github.com/seL4/seL4.git",
        task="seL4 formally verified C microkernel thread IPC capability cnode endpoint fastpath",
        sparse_paths=("src/kernel/thread.c", "src/object/cnode.c", "src/object/endpoint.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="nuttx_c",
        domain="c_rtos",
        repo_url="https://github.com/apache/nuttx.git",
        task="Apache NuttX POSIX RTOS C ready-to-run scheduler task_create mm_malloc heap",
        sparse_paths=("sched/sched/sched_addreadytorun.c", "sched/task/task_create.c", "mm/mm_heap/mm_malloc.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="embassy_rust",
        domain="rust_rtos",
        repo_url="https://github.com/embassy-rs/embassy.git",
        task="Embassy embedded Rust zero-alloc async raw executor atomic task waker timer",
        sparse_paths=("embassy-executor/src/raw/mod.rs", "embassy-time/src/timer.rs"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="px4_cpp",
        domain="cpp_robotics",
        repo_url="https://github.com/PX4/PX4-Autopilot.git",
        task="PX4 C++ flight controller EKF2 sensor fusion PositionControl Commander safety state machine",
        sparse_paths=(
            "src/modules/ekf2/EKF/ekf.cpp",
            "src/modules/mc_pos_control/PositionControl/PositionControl.cpp",
            "src/modules/commander/Commander.cpp",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="ardupilot_cpp",
        domain="cpp_robotics",
        repo_url="https://github.com/ArduPilot/ardupilot.git",
        task="ArduPilot C++ NavEKF3 core real-time AP_Scheduler attitude AC_PosControl",
        sparse_paths=(
            "libraries/AP_NavEKF3/AP_NavEKF3_core.cpp",
            "libraries/AP_Scheduler/AP_Scheduler.cpp",
            "libraries/AC_AttitudeControl/AC_PosControl.cpp",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="ros2_rclcpp",
        domain="cpp_robotics",
        repo_url="https://github.com/ros2/rclcpp.git",
        task="ROS 2 C++ rclcpp Executor MultiThreadedExecutor callback group wait set",
        sparse_paths=("rclcpp/src/rclcpp/executor.cpp", "rclcpp/src/rclcpp/executors/multi_threaded_executor.cpp"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="drake_cpp",
        domain="cpp_robotics",
        repo_url="https://github.com/RobotLocomotion/drake.git",
        task="Drake C++ robotics DiagramBuilder Simulator continuous discrete dynamics MultibodyPlant",
        sparse_paths=(
            "systems/framework/diagram_builder.cc",
            "systems/analysis/simulator.cc",
            "multibody/plant/multibody_plant.cc",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="halo2_rust",
        domain="rust_zk",
        repo_url="https://github.com/zcash/halo2.git",
        task="Halo2 Rust PLONK zero-knowledge prover verifier keygen polynomial commitment",
        sparse_paths=(
            "halo2_proofs/src/plonk/prover.rs",
            "halo2_proofs/src/plonk/verifier.rs",
            "halo2_proofs/src/plonk/keygen.rs",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="arkworks_rust",
        domain="rust_zk",
        repo_url="https://github.com/arkworks-rs/algebra.git",
        task="Arkworks Rust Montgomery prime field Fp Pippenger MSM radix-2 NTT FFT",
        sparse_paths=(
            "ff/src/fields/models/fp/mod.rs",
            "ec/src/scalar_mul/variable_base/mod.rs",
            "poly/src/domain/radix2/fft.rs",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="rustls_rust",
        domain="rust_security",
        repo_url="https://github.com/rustls/rustls.git",
        task="Rustls Rust memory-safe TLS 1.3 typestate server client handshake machine",
        sparse_paths=("rustls/src/server/tls13.rs", "rustls/src/client/tls13.rs"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="gnark_go",
        domain="go_zk",
        repo_url="https://github.com/Consensys/gnark.git",
        task="gnark Go R1CS constraint system frontend builder zero-knowledge circuit compiler",
        sparse_paths=("frontend/cs/r1cs/builder.go",),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="openzfs_c",
        domain="c_storage",
        repo_url="https://github.com/openzfs/zfs.git",
        task="OpenZFS C Adaptive Replacement Cache ARC ghost lists DMU transaction group ZIO pipeline",
        sparse_paths=("module/zfs/arc.c", "module/zfs/dmu_tx.c", "module/zfs/zio.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="ceph_cpp",
        domain="cpp_storage",
        repo_url="https://github.com/ceph/ceph.git",
        task="Ceph C++ OSD PeeringState distributed PG recovery monitor Paxos consensus",
        sparse_paths=("src/osd/PeeringState.cc", "src/mon/Paxos.cc"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="redpanda_cpp",
        domain="cpp_distributed",
        repo_url="https://github.com/redpanda-data/redpanda.git",
        task="Redpanda C++ Seastar Raft consensus log_manager partition_manager zero-copy streaming",
        sparse_paths=(
            "src/v/raft/consensus.cc",
            "src/v/storage/log_manager.cc",
            "src/v/cluster/partition_manager.cc",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="tikv_rust",
        domain="rust_database",
        repo_url="https://github.com/tikv/tikv.git",
        task="TiKV Rust Multi-Raft peer store Percolator MVCC transaction scheduler",
        sparse_paths=(
            "components/raftstore/src/store/peer.rs",
            "src/storage/txn/scheduler.rs",
            "src/storage/mvcc/txn.rs",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="etcd_go",
        domain="go_distributed",
        repo_url="https://github.com/etcd-io/etcd.git",
        task="etcd Go server raft loop MVCC kvstore BoltDB revision compaction",
        sparse_paths=("server/etcdserver/raft.go", "server/storage/mvcc/kvstore.go"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="minio_go",
        domain="go_storage",
        repo_url="https://github.com/minio/minio.git",
        task="MinIO Go Reed-Solomon erasure coding quorum object write xl-storage",
        sparse_paths=("cmd/erasure-coding.go", "cmd/erasure-object.go", "cmd/xl-storage.go"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="pbrt_cpp",
        domain="cpp_graphics",
        repo_url="https://github.com/mmp/pbrt-v4.git",
        task="pbrt-v4 C++ physically based path tracing integrators BVH aggregates stratified sampling",
        sparse_paths=("src/pbrt/cpu/integrators.cpp", "src/pbrt/cpu/aggregates.cpp", "src/pbrt/util/sampling.cpp"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="jolt_physics_cpp",
        domain="cpp_physics",
        repo_url="https://github.com/jrouwe/JoltPhysics.git",
        task="JoltPhysics C++ lock-free BroadPhaseQuadTree job-graph PhysicsSystem ContactConstraintManager",
        sparse_paths=(
            "Jolt/Physics/PhysicsSystem.cpp",
            "Jolt/Physics/Collision/BroadPhase/BroadPhaseQuadTree.cpp",
            "Jolt/Physics/Constraints/ContactConstraintManager.cpp",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="box2d_c",
        domain="c_physics",
        repo_url="https://github.com/erincatto/box2d.git",
        task="Box2D v3 C SIMD SoftStep constraint solver dynamic AABB tree persistent islands",
        sparse_paths=("src/solver.c", "src/dynamic_tree.c", "src/island.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="gdal_cpp",
        domain="cpp_gis",
        repo_url="https://github.com/OSGeo/gdal.git",
        task="GDAL C++ raster block LRU cache gdalrasterblock SIMD gdalwarpkernel resampling",
        sparse_paths=("gcore/gdalrasterblock.cpp", "alg/gdalwarpkernel.cpp"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="pipewire_c",
        domain="c_audio_dsp",
        repo_url="https://github.com/PipeWire/pipewire.git",
        task="PipeWire C real-time audio graph impl-node impl-link eventfd data-loop scheduling",
        sparse_paths=("src/pipewire/impl-node.c", "src/pipewire/impl-link.c", "src/pipewire/data-loop.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="triton_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/triton-lang/triton.git",
        task="Triton C++ MLIR GPU SoftwarePipeliner Python JIT kernel compiler specialization cache",
        sparse_paths=(
            "lib/Dialect/TritonGPU/Transforms/Pipeliner/SoftwarePipeliner.cpp",
            "python/triton/compiler/compiler.py",
            "python/triton/runtime/jit.py",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="jax_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/jax-ml/jax.git",
        task="JAX Python Jaxpr partial_eval staging reverse-mode autodiff pjit XLA lowering",
        sparse_paths=(
            "jax/_src/interpreters/partial_eval.py",
            "jax/_src/interpreters/ad.py",
            "jax/_src/pjit.py",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="petsc_c",
        domain="c_scientific",
        repo_url="https://github.com/petsc/petsc.git",
        task="PETSc C Krylov GMRES solver SNES line search CSR sparse matrix AIJ",
        sparse_paths=("src/ksp/ksp/impls/gmres/gmres.c", "src/snes/impls/ls/ls.c", "src/mat/impls/aij/seq/aij.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="typst_rust",
        domain="rust_typesetting",
        repo_url="https://github.com/typst/typst.git",
        task="Typst Rust incremental memoized Knuth-Plass linebreak flow layout evaluator",
        sparse_paths=(
            "crates/typst-layout/src/flow/mod.rs",
            "crates/typst-layout/src/inline/linebreak.rs",
            "crates/typst-eval/src/lib.rs",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="gleam_rust",
        domain="rust_compiler",
        repo_url="https://github.com/gleam-lang/gleam.git",
        task="Gleam Rust BEAM Erlang code generator Hindley-Milner AST lowering",
        sparse_paths=("compiler-core/src/erlang.rs",),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="lean4_cpp",
        domain="cpp_proof",
        repo_url="https://github.com/leanprover/lean4.git",
        task="Lean 4 C++ dependent type_checker kernel Perceus RC object runtime instantiate",
        sparse_paths=("src/kernel/type_checker.cpp", "src/runtime/object.cpp", "src/kernel/instantiate.cpp"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="rocq_ocaml",
        domain="ocaml_proof",
        repo_url="https://github.com/rocq-prover/rocq.git",
        task="Rocq Coq OCaml proof kernel typeops dependent reduction conversion",
        sparse_paths=("kernel/typeops.ml", "kernel/reduction.ml"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="purescript_haskell",
        domain="haskell_compiler",
        repo_url="https://github.com/purescript/purescript.git",
        task="PureScript Haskell Hindley-Milner row-polymorphic typechecker Unify JS codegen",
        sparse_paths=(
            "src/Language/PureScript/TypeChecker/Types.hs",
            "src/Language/PureScript/TypeChecker/Unify.hs",
            "src/Language/PureScript/CodeGen/JS.hs",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="buck2_rust",
        domain="rust_build",
        repo_url="https://github.com/facebook/buck2.git",
        task="Buck2 Rust remote/local action execution manager incremental build",
        sparse_paths=("app/buck2_execute/src/execute/manager.rs",),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="graal_java",
        domain="java_compiler",
        repo_url="https://github.com/oracle/graal.git",
        task="GraalVM Java sea-of-nodes CanonicalizerPhase fixpoint graph SchedulePhase",
        sparse_paths=(
            "compiler/src/jdk.graal.compiler/src/jdk/graal/compiler/phases/common/CanonicalizerPhase.java",
            "compiler/src/jdk.graal.compiler/src/jdk/graal/compiler/phases/schedule/SchedulePhase.java",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="pyomo_py",
        domain="python_prime",
        repo_url="https://github.com/Pyomo/pyomo.git",
        task="Pyomo pure Python algebraic expression visitor standard_repn linear matrix walker",
        sparse_paths=(
            "pyomo/core/expr/visitor.py",
            "pyomo/repn/standard_repn.py",
            "pyomo/repn/linear.py",
            "pyomo/core/base/block.py",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="deap_py",
        domain="python_prime",
        repo_url="https://github.com/DEAP/deap.git",
        task="DEAP pure Python NSGA-II NSGA-III emo genetic programming CMA-ES evolutionary loops",
        sparse_paths=("deap/tools/emo.py", "deap/gp.py", "deap/cma.py", "deap/algorithms.py"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="biopython_py",
        domain="python_prime",
        repo_url="https://github.com/biopython/biopython.git",
        task="Biopython pure Python sequence alignment phylogenetic UPGMA NJ TreeConstruction PDB motif PWM",
        sparse_paths=(
            "Bio/Align/__init__.py",
            "Bio/Phylo/TreeConstruction.py",
            "Bio/PDB/Superimposer.py",
            "Bio/motifs/matrix.py",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="dask_py",
        domain="python_prime",
        repo_url="https://github.com/dask/dask.git",
        task="Dask pure Python task graph optimization fusion cull memory-minimizing order local scheduler",
        sparse_paths=(
            "dask/optimization.py",
            "dask/highlevelgraph.py",
            "dask/order.py",
            "dask/local.py",
            "dask/core.py",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="jinja2_py",
        domain="python_prime",
        repo_url="https://github.com/pallets/jinja.git",
        task="Jinja2 pure Python template lexer parser AST compiler constant-folding optimizer nodes",
        sparse_paths=(
            "src/jinja2/parser.py",
            "src/jinja2/compiler.py",
            "src/jinja2/lexer.py",
            "src/jinja2/optimizer.py",
            "src/jinja2/nodes.py",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="pysat_pycpp",
        domain="py_cpp_hybrid",
        repo_url="https://github.com/pysathq/pysat.git",
        task="PySAT Python+C++ cardinality encodings totalizer CNF solvers bridge",
        sparse_paths=("pysat/card.py", "pysat/solvers.py"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="grpc_go",
        domain="go_networking",
        repo_url="https://github.com/grpc/grpc-go.git",
        task="gRPC-Go HTTP/2 client server flow control loopyWriter balancer wrapper",
        sparse_paths=("internal/transport/http2_client.go", "internal/transport/http2_server.go", "balancer_wrapper.go"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="broadway_elixir",
        domain="elixir_distributed",
        repo_url="https://github.com/dashbitco/broadway.git",
        task="Elixir Broadway GenStage backpressured producer processor batcher ack pipeline",
        sparse_paths=(
            "lib/broadway/topology/processor_stage.ex",
            "lib/broadway/topology/batcher_stage.ex",
            "lib/broadway/topology/producer_stage.ex",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="xmake_lua",
        domain="lua_build",
        repo_url="https://github.com/xmake-io/xmake.git",
        task="xmake Lua coroutine job scheduler project dependency graph builder",
        sparse_paths=("xmake/core/project/project.lua", "xmake/core/base/scheduler.lua"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="diffeq_julia",
        domain="julia_sci",
        repo_url="https://github.com/SciML/OrdinaryDiffEq.jl.git",
        task="OrdinaryDiffEq.jl Julia adaptive-timestep ODE integrator solve loop error control",
        sparse_paths=(
            "lib/OrdinaryDiffEqCore/src/solve.jl",
            "lib/OrdinaryDiffEqCore/src/integrators/integrator_utils.jl",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="avalonia_csharp",
        domain="csharp_ui",
        repo_url="https://github.com/AvaloniaUI/Avalonia.git",
        task="Avalonia C# LayoutManager measure/arrange queue AvaloniaObject reactive property Compositor",
        sparse_paths=(
            "src/Avalonia.Base/Layout/LayoutManager.cs",
            "src/Avalonia.Base/AvaloniaObject.cs",
            "src/Avalonia.Base/Rendering/Composition/Compositor.cs",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="mill_scala",
        domain="scala_build",
        repo_url="https://github.com/com-lihaoyi/mill.git",
        task="Mill Scala build tool Execution DAG PlanImpl GroupExecution incremental cache",
        sparse_paths=(
            "core/exec/src/mill/exec/Execution.scala",
            "core/exec/src/mill/exec/PlanImpl.scala",
            "core/exec/src/mill/exec/GroupExecution.scala",
        ),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="guzzle_php",
        domain="php_networking",
        repo_url="https://github.com/guzzle/guzzle.git",
        task="Guzzle PHP async Client CurlMultiHandler promise Pool concurrency limiter",
        sparse_paths=("src/Client.php", "src/Handler/CurlMultiHandler.php", "src/Pool.php"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="puma_ruby",
        domain="ruby_web",
        repo_url="https://github.com/puma/puma.git",
        task="Puma Ruby threaded HTTP Server ThreadPool auto-trim Reactor nio4r Cluster",
        sparse_paths=("lib/puma/server.rb", "lib/puma/thread_pool.rb", "lib/puma/reactor.rb", "lib/puma/cluster.rb"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="awesome_lua",
        domain="lua_wm",
        repo_url="https://github.com/awesomeWM/awesome.git",
        task="AwesomeWM Lua tiling layout gears object signal hierarchy widget tree",
        sparse_paths=("lib/awful/layout/suit/tile.lua", "lib/gears/object.lua", "lib/wibox/hierarchy.lua"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="sway_c",
        domain="c_wm",
        repo_url="https://github.com/swaywm/sway.git",
        task="Sway C Wayland compositor container tree arrange input seat focus",
        sparse_paths=("sway/tree/arrange.c", "sway/tree/container.c", "sway/input/seat.c"),
        priority=1,
        wave="wave12",
    ),
    RepoSpec(
        slug="bevy_rust",
        domain="rust_ecs",
        repo_url="https://github.com/bevyengine/bevy.git",
        task="Bevy Rust ECS multi_threaded DAG schedule executor Archetype table QueryState bitset",
        sparse_paths=(
            "crates/bevy_ecs/src/schedule/executor/multi_threaded.rs",
            "crates/bevy_ecs/src/archetype.rs",
            "crates/bevy_ecs/src/query/state.rs",
        ),
        priority=1,
        wave="wave12",
    ),
    # ══════════════════════════════════════════════════════════════════
    # WAVE 13 — Compilers/MLIR/Wasm/EDA, Vector/Lakehouse/Zero-GC DBs,
    # eBPF/QUIC/Mesh/Crypto, GPU/Media/CAD, Pure-Py Primes & Polyglot Deep
    # ══════════════════════════════════════════════════════════════════
    RepoSpec(
        slug="llvm_mlir_cpp",
        domain="cpp_compiler",
        repo_url="https://github.com/llvm/llvm-project.git",
        task="LLVM MLIR PatternMatch RewritePattern PassManager Canonicalizer dialect rewrite",
        sparse_paths=(
            "mlir/lib/IR/PatternMatch.cpp",
            "mlir/lib/Pass/Pass.cpp",
            "mlir/lib/Transforms/Canonicalizer.cpp",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="binaryen_cpp",
        domain="cpp_compiler",
        repo_url="https://github.com/WebAssembly/binaryen.git",
        task="Binaryen WebAssembly OptimizeInstructions DeadCodeElimination wasm binary codec",
        sparse_paths=(
            "src/passes/OptimizeInstructions.cpp",
            "src/passes/DeadCodeElimination.cpp",
            "src/wasm/wasm-binary.cpp",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="regalloc2_rust",
        domain="rust_compiler",
        repo_url="https://github.com/bytecodealliance/regalloc2.git",
        task="regalloc2 IonMonkey register allocator backtracking bundle split spill traversal",
        sparse_paths=(
            "src/ion/mod.rs",
            "src/ion/process.rs",
            "src/ion/reg_traversal.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="salsa_rust",
        domain="rust_incremental",
        repo_url="https://github.com/salsa-rs/salsa.git",
        task="Salsa incremental computation query execute maybe_changed_after durability zalsa",
        sparse_paths=(
            "src/function/execute.rs",
            "src/function/maybe_changed_after.rs",
            "src/zalsa.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="oxc_rust",
        domain="rust_compiler",
        repo_url="https://github.com/oxc-project/oxc.git",
        task="Oxc Rust JavaScript TypeScript expression parser semantic scope builder transformer",
        sparse_paths=(
            "crates/oxc_parser/src/js/expression.rs",
            "crates/oxc_semantic/src/builder.rs",
            "crates/oxc_transformer/src/lib.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="uv_rust",
        domain="rust_pkg",
        repo_url="https://github.com/astral-sh/uv.git",
        task="uv Rust Python PubGrub dependency version resolver fork backtrack installer",
        sparse_paths=(
            "crates/uv-resolver/src/resolver/mod.rs",
            "crates/uv-resolver/src/pubgrub/package.rs",
            "crates/uv-installer/src/installer.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="zed_rust",
        domain="rust_editor",
        repo_url="https://github.com/zed-industries/zed.git",
        task="Zed Rust SumTree Rope CRDT text anchor multi_buffer collaborative edit",
        sparse_paths=(
            "crates/rope/src/rope.rs",
            "crates/text/src/text.rs",
            "crates/multi_buffer/src/multi_buffer.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="helix_rust",
        domain="rust_editor",
        repo_url="https://github.com/helix-editor/helix.git",
        task="Helix Rust modal editor Transaction ChangeSet tree-sitter syntax highlight Document",
        sparse_paths=(
            "helix-core/src/transaction.rs",
            "helix-core/src/syntax.rs",
            "helix-view/src/document.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="verilator_cpp",
        domain="cpp_eda",
        repo_url="https://github.com/verilator/verilator.git",
        task="Verilator Verilog to C++ V3Order dependency graph V3Const V3Sched static schedule",
        sparse_paths=(
            "src/V3Order.cpp",
            "src/V3Const.cpp",
            "src/V3Sched.cpp",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="yosys_cpp",
        domain="cpp_eda",
        repo_url="https://github.com/YosysHQ/yosys.git",
        task="Yosys RTL logic synthesis RTLIL opt_expr constant propagation ABC techmap",
        sparse_paths=(
            "kernel/rtlil.cc",
            "passes/opt/opt_expr.cc",
            "passes/techmap/abc.cc",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="cargo_rust",
        domain="rust_pkg",
        repo_url="https://github.com/rust-lang/cargo.git",
        task="Cargo Rust dependency resolver conflict_cache backtracking feature unification",
        sparse_paths=(
            "src/resolver/resolve.rs",
            "src/resolver/conflict_cache.rs",
            "src/resolver/features.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="datafusion_rust",
        domain="rust_db",
        repo_url="https://github.com/apache/datafusion.git",
        task="Apache DataFusion Rust SQL logical optimizer hash_join physical exec planner",
        sparse_paths=(
            "datafusion/optimizer/src/optimizer.rs",
            "datafusion/physical-plan/src/joins/hash_join/exec.rs",
            "datafusion/sql/src/planner.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="qdrant_rust",
        domain="rust_vectordb",
        repo_url="https://github.com/qdrant/qdrant.git",
        task="Qdrant Rust HNSW vector index graph_layers_builder heuristic link update_worker",
        sparse_paths=(
            "lib/segment/src/index/hnsw_index/hnsw.rs",
            "lib/segment/src/index/hnsw_index/graph_layers_builder.rs",
            "lib/collection/src/update_workers/update_worker.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="garnet_csharp",
        domain="csharp_cache",
        repo_url="https://github.com/microsoft/garnet.git",
        task="Microsoft Garnet C# Tsavorite epoch latch-free hybrid log RespServerSession MainStore",
        sparse_paths=(
            "libs/storage/Tsavorite/cs/src/core/Index/Tsavorite/Tsavorite.cs",
            "libs/server/Resp/RespServerSession.cs",
            "libs/server/Storage/Functions/MainStore/MainSessionFunctions.cs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="questdb_java",
        domain="java_tsdb",
        repo_url="https://github.com/questdb/questdb.git",
        task="QuestDB zero-GC Java CairoEngine TableReader O3OpenColumnJob SqlCompilerImpl",
        sparse_paths=(
            "core/src/main/java/io/questdb/cairo/CairoEngine.java",
            "core/src/main/java/io/questdb/cairo/TableReader.java",
            "core/src/main/java/io/questdb/cairo/O3OpenColumnJob.java",
            "core/src/main/java/io/questdb/griffin/SqlCompilerImpl.java",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="iceberg_java",
        domain="java_lakehouse",
        repo_url="https://github.com/apache/iceberg.git",
        task="Apache Iceberg Java SnapshotProducer MergingSnapshotProducer optimistic commit ManifestGroup",
        sparse_paths=(
            "core/src/main/java/org/apache/iceberg/SnapshotProducer.java",
            "core/src/main/java/org/apache/iceberg/MergingSnapshotProducer.java",
            "core/src/main/java/org/apache/iceberg/ManifestGroup.java",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="delta_scala",
        domain="scala_lakehouse",
        repo_url="https://github.com/delta-io/delta.git",
        task="Delta Lake Scala OptimisticTransaction Snapshot ConflictChecker ACID commit log",
        sparse_paths=(
            "spark/src/main/scala/org/apache/spark/sql/delta/OptimisticTransaction.scala",
            "spark/src/main/scala/org/apache/spark/sql/delta/Snapshot.scala",
            "spark/src/main/scala/org/apache/spark/sql/delta/ConflictChecker.scala",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="valkey_c",
        domain="c_cache",
        repo_url="https://github.com/valkey-io/valkey.git",
        task="Valkey C kvstore per-slot hashtable evict LFU approximation cluster slot stats",
        sparse_paths=(
            "src/kvstore.c",
            "src/evict.c",
            "src/cluster_slot_stats.c",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="surrealdb_rust",
        domain="rust_db",
        repo_url="https://github.com/surrealdb/surrealdb.git",
        task="SurrealDB Rust KVS Datastore distributed clock doc_ids_reclaim MVCC",
        sparse_paths=(
            "surrealdb/core/src/kvs/ds.rs",
            "surrealdb/core/src/kvs/clock.rs",
            "surrealdb/core/src/kvs/ds/doc_ids_reclaim.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="vitess_go",
        domain="go_db",
        repo_url="https://github.com/vitessio/vitess.git",
        task="Vitess Go vtgate sharded SQL planbuilder vttablet tx_engine query_executor",
        sparse_paths=(
            "go/vt/vtgate/planbuilder/planner.go",
            "go/vt/vttablet/tabletserver/tx_engine.go",
            "go/vt/vttablet/tabletserver/query_executor.go",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="pgvector_c_sql",
        domain="c_sql_vectordb",
        repo_url="https://github.com/pgvector/pgvector.git",
        task="pgvector PostgreSQL C HNSW build scan IVFFlat index SQL operator class",
        sparse_paths=(
            "src/hnswbuild.c",
            "src/hnswscan.c",
            "src/ivfbuild.c",
            "sql/vector.sql",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="cilium_go",
        domain="go_c_ebpf",
        repo_url="https://github.com/cilium/cilium.git",
        task="Cilium eBPF C bpf_lxc datapath Go endpoint regeneration policy repository",
        sparse_paths=(
            "bpf/bpf_lxc.c",
            "pkg/endpoint/endpoint.go",
            "pkg/policy/repository.go",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="hashicorp_raft_go",
        domain="go_consensus",
        repo_url="https://github.com/hashicorp/raft.git",
        task="HashiCorp Raft Go leader election pipeline replication snapshot transfer",
        sparse_paths=(
            "raft.go",
            "replication.go",
            "snapshot.go",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="linkerd2_proxy_rust",
        domain="rust_proxy",
        repo_url="https://github.com/linkerd/linkerd2-proxy.git",
        task="Linkerd2-proxy Rust EWMA peak-load P2C balancer outbound HTTP route policy",
        sparse_paths=(
            "linkerd/proxy/balance/src/lib.rs",
            "linkerd/app/outbound/src/http/logical/policy/route.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="libp2p_rust",
        domain="rust_p2p",
        repo_url="https://github.com/libp2p/rust-libp2p.git",
        task="rust-libp2p Swarm network behaviour Kademlia DHT Gossipsub mesh scoring",
        sparse_paths=(
            "swarm/src/lib.rs",
            "protocols/kad/src/behaviour.rs",
            "protocols/gossipsub/src/behaviour.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="quic_go",
        domain="go_net",
        repo_url="https://github.com/quic-go/quic-go.git",
        task="quic-go QUIC connection sent_packet_handler loss detection congestion hybrid slow start",
        sparse_paths=(
            "connection.go",
            "internal/ackhandler/sent_packet_handler.go",
            "internal/congestion/hybrid_slow_start.go",
            "internal/congestion/pacer.go",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="mosquitto_c",
        domain="c_broker",
        repo_url="https://github.com/eclipse-mosquitto/mosquitto.git",
        task="Eclipse Mosquitto C MQTT wildcard topic tree subs message database epoll loop",
        sparse_paths=(
            "src/subs.c",
            "src/database.c",
            "src/loop.c",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="wireguard_go",
        domain="go_crypto_vpn",
        repo_url="https://github.com/WireGuard/wireguard-go.git",
        task="WireGuard Go Noise IKpsk2 handshake nonce anti-replay encrypt send receive",
        sparse_paths=(
            "device/noise-protocol.go",
            "device/send.go",
            "device/receive.go",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="openssh_c",
        domain="c_security",
        repo_url="https://github.com/openssh/openssh-portable.git",
        task="OpenSSH portable C key exchange kex ControlMaster mux transport packet cipher",
        sparse_paths=(
            "kex.c",
            "mux.c",
            "packet.c",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="boringssl_cpp",
        domain="cpp_crypto",
        repo_url="https://github.com/google/boringssl.git",
        task="BoringSSL C++ TLS 1.3 client server state machine handshake transcript",
        sparse_paths=(
            "ssl/tls13_client.cc",
            "ssl/tls13_server.cc",
            "ssl/handshake.cc",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="temporal_go",
        domain="go_workflow",
        repo_url="https://github.com/temporalio/temporal.git",
        task="Temporal Go durable workflow history mutable_state event state machine transfer queue",
        sparse_paths=(
            "service/history/workflow/mutable_state_impl.go",
            "service/history/transfer_queue_active_task_executor.go",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="wgpu_rust",
        domain="rust_gpu",
        repo_url="https://github.com/gfx-rs/wgpu.git",
        task="wgpu Rust WebGPU command render pass resource state tracker Naga shader validator",
        sparse_paths=(
            "wgpu-core/src/command/render.rs",
            "wgpu-core/src/track/mod.rs",
            "naga/src/valid/function.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="obs_c",
        domain="c_media",
        repo_url="https://github.com/obsproject/obs-studio.git",
        task="OBS Studio libobs C video render pipeline source graph audio-io resampling mixer",
        sparse_paths=(
            "libobs/obs-video.c",
            "libobs/obs-source.c",
            "libobs/media-io/audio-io.c",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="openscad_cpp",
        domain="cpp_cad",
        repo_url="https://github.com/openscad/openscad.git",
        task="OpenSCAD C++ GeometryEvaluator CSGTreeEvaluator boolean mesh cache",
        sparse_paths=(
            "src/geometry/GeometryEvaluator.cc",
            "src/core/CSGTreeEvaluator.cc",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="libigl_cpp",
        domain="cpp_geometry",
        repo_url="https://github.com/libigl/libigl.git",
        task="libigl C++ discrete geometry mesh decimate cotmatrix Laplacian ARAP solver",
        sparse_paths=(
            "include/igl/decimate.cpp",
            "include/igl/cotmatrix.cpp",
            "include/igl/arap.cpp",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="sdl_c",
        domain="c_platform",
        repo_url="https://github.com/libsdl-org/SDL.git",
        task="SDL3 C audio device ring stream lockless events queue video subsystem",
        sparse_paths=(
            "src/audio/SDL_audio.c",
            "src/events/SDL_events.c",
            "src/video/SDL_video.c",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="alacritty_rust",
        domain="rust_terminal",
        repo_url="https://github.com/alacritty/alacritty.git",
        task="Alacritty Rust terminal emulator grid ring buffer damage tracking glyph_cache",
        sparse_paths=(
            "alacritty_terminal/src/term/mod.rs",
            "alacritty_terminal/src/grid/mod.rs",
            "alacritty/src/renderer/text/glyph_cache.rs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="airflow_py",
        domain="py_workflow",
        repo_url="https://github.com/apache/airflow.git",
        task="Apache Airflow Python DAG scheduler_job_runner DagRun state serialized_objects",
        sparse_paths=(
            "airflow-core/src/airflow/jobs/scheduler_job_runner.py",
            "airflow-core/src/airflow/models/dagrun.py",
            "airflow-core/src/airflow/serialization/serialized_objects.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="celery_py",
        domain="py_distributed",
        repo_url="https://github.com/celery/celery.git",
        task="Celery Python canvas chord chain group workflow consumer worker strategy",
        sparse_paths=(
            "celery/canvas.py",
            "celery/worker/consumer/consumer.py",
            "celery/worker/strategy.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="pyparsing_py",
        domain="py_parser",
        repo_url="https://github.com/pyparsing/pyparsing.git",
        task="pyparsing Python recursive descent parser combinator packrat cache core helpers",
        sparse_paths=(
            "pyparsing/core.py",
            "pyparsing/helpers.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="pulp_py",
        domain="py_optimization",
        repo_url="https://github.com/coin-or/pulp.git",
        task="PuLP Python LP linear programming LpAffineExpression LpProblem MPS LP writer",
        sparse_paths=(
            "pulp/pulp.py",
            "pulp/mps_lp.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="pgmpy_py",
        domain="py_probabilistic",
        repo_url="https://github.com/pgmpy/pgmpy.git",
        task="pgmpy Python Bayesian network VariableElimination ExactInference DiscreteFactor HillClimbSearch",
        sparse_paths=(
            "pgmpy/inference/ExactInference.py",
            "pgmpy/factors/discrete/DiscreteFactor.py",
            "pgmpy/estimators/HillClimbSearch.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="shap_pycpp",
        domain="py_cpp_ml",
        repo_url="https://github.com/shap/shap.git",
        task="SHAP Python C++ TreeExplainer tree_shap.h polynomial dynamic programming C extension",
        sparse_paths=(
            "shap/explainers/_tree.py",
            "shap/cext/tree_shap.h",
            "shap/cext/_cext.cc",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="pandas_pycpp",
        domain="py_cpp_data",
        repo_url="https://github.com/pandas-dev/pandas.git",
        task="pandas Python groupby merge BlockManager internal array consolidation",
        sparse_paths=(
            "pandas/core/groupby/groupby.py",
            "pandas/core/reshape/merge.py",
            "pandas/core/internals/managers.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="taichi_pycpp",
        domain="py_cpp_compiler",
        repo_url="https://github.com/taichi-dev/taichi.git",
        task="Taichi Python AST transformer CHI IR algebraic simplification GPU kernel offload",
        sparse_paths=(
            "python/taichi/lang/ast/ast_transformer.py",
            "taichi/transforms/alg_simp.cpp",
            "taichi/transforms/offload.cpp",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="dask_distributed_py",
        domain="py_distributed",
        repo_url="https://github.com/dask/distributed.git",
        task="Dask distributed Python Scheduler state machine work stealing WorkerState",
        sparse_paths=(
            "distributed/scheduler.py",
            "distributed/stealing.py",
            "distributed/worker_state_machine.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="hypothesis_py",
        domain="py_testing",
        repo_url="https://github.com/HypothesisWorks/hypothesis.git",
        task="Hypothesis Python Conjecture property testing shrinker engine datatree pareto front",
        sparse_paths=(
            "hypothesis/src/hypothesis/internal/conjecture/shrinker.py",
            "hypothesis/src/hypothesis/internal/conjecture/engine.py",
            "hypothesis/src/hypothesis/internal/conjecture/datatree.py",
            "hypothesis/src/hypothesis/internal/conjecture/pareto.py",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="spring_java",
        domain="java_framework",
        repo_url="https://github.com/spring-projects/spring-framework.git",
        task="Spring Framework Java AbstractAutowireCapableBeanFactory DefaultSingletonBeanRegistry circular DI",
        sparse_paths=(
            "spring-beans/src/main/java/org/springframework/beans/factory/support/AbstractAutowireCapableBeanFactory.java",
            "spring-beans/src/main/java/org/springframework/beans/factory/support/DefaultSingletonBeanRegistry.java",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="swift_collections",
        domain="swift_stdlib",
        repo_url="https://github.com/apple/swift-collections.git",
        task="Apple swift-collections Deque circular buffer OrderedSet HAMT TreeDictionary copy-on-write",
        sparse_paths=(
            "Sources/DequeModule/Deque/Deque.swift",
            "Sources/OrderedCollections/OrderedSet/OrderedSet.swift",
            "Sources/HashTreeCollections/TreeDictionary/TreeDictionary.swift",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="http4s_scala",
        domain="scala_http",
        repo_url="https://github.com/http4s/http4s.git",
        task="http4s Scala functional HTTP routes Ember streaming parser server connection pool",
        sparse_paths=(
            "core/shared/src/main/scala/org/http4s/HttpRoutes.scala",
            "ember-core/shared/src/main/scala/org/http4s/ember/core/Parser.scala",
            "ember-server/shared/src/main/scala/org/http4s/ember/server/internal/ServerHelpers.scala",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="nx_elixir",
        domain="elixir_ml",
        repo_url="https://github.com/elixir-nx/nx.git",
        task="Elixir Nx numerical tensors defn JIT compiler expression graph BinaryBackend",
        sparse_paths=(
            "nx/lib/nx/defn/compiler.ex",
            "nx/lib/nx/defn/expr.ex",
            "nx/lib/nx/binary_backend.ex",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="modelingtoolkit_julia",
        domain="julia_symbolic",
        repo_url="https://github.com/SciML/ModelingToolkit.jl.git",
        task="ModelingToolkit.jl Julia Pantelides DAE index reduction symbolic tearing alias elimination",
        sparse_paths=(
            "src/structural_transformation/pantelides.jl",
            "src/structural_transformation/symbolics_tearing.jl",
            "src/systems/alias_elimination.jl",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="pub_dart",
        domain="dart_pkg",
        repo_url="https://github.com/dart-lang/pub.git",
        task="Dart Pub original PubGrub CDCL version solver incompatibility conflict resolution partial solution",
        sparse_paths=(
            "lib/src/solver/version_solver.dart",
            "lib/src/solver/incompatibility.dart",
            "lib/src/solver/partial_solution.dart",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="tidyr_r",
        domain="r_data",
        repo_url="https://github.com/tidyverse/tidyr.git",
        task="tidyr R pivot_longer pivot_wider unnest spec rectangling reshape",
        sparse_paths=(
            "R/pivot-long.R",
            "R/pivot-wide.R",
            "R/unnest.R",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="shellcheck_haskell",
        domain="haskell_static_analysis",
        repo_url="https://github.com/koalaman/shellcheck.git",
        task="ShellCheck Haskell shell AST Parser Analytics dataflow CFG static checker",
        sparse_paths=(
            "src/ShellCheck/Parser.hs",
            "src/ShellCheck/Analytics.hs",
            "src/ShellCheck/CFG.hs",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="merlin_ocaml",
        domain="ocaml_ide",
        repo_url="https://github.com/ocaml/merlin.git",
        task="OCaml Merlin incremental mpipeline mtyper snapshot recovery completion",
        sparse_paths=(
            "src/kernel/mpipeline.ml",
            "src/kernel/mtyper.ml",
            "src/analysis/completion.ml",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="base_ocaml",
        domain="ocaml_stdlib",
        repo_url="https://github.com/janestreet/base.git",
        task="Jane Street Base OCaml Hashtbl resize List tail-recursive Sequence lazy streams",
        sparse_paths=(
            "src/hashtbl.ml",
            "src/list.ml",
            "src/sequence.ml",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="doctrine_orm_php",
        domain="php_orm",
        repo_url="https://github.com/doctrine/orm.git",
        task="Doctrine ORM PHP UnitOfWork change tracking DQL Parser TopologicalSort StronglyConnectedComponents",
        sparse_paths=(
            "src/UnitOfWork.php",
            "src/Query/Parser.php",
            "src/Internal/TopologicalSort.php",
            "src/Internal/StronglyConnectedComponents.php",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="rspec_ruby",
        domain="ruby_testing",
        repo_url="https://github.com/rspec/rspec-core.git",
        task="RSpec Ruby core Runner ExampleGroup DSL metadata FilterManager",
        sparse_paths=(
            "lib/rspec/core/runner.rb",
            "lib/rspec/core/example_group.rb",
            "lib/rspec/core/filter_manager.rb",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="lua_resty_core",
        domain="lua_ffi",
        repo_url="https://github.com/openresty/lua-resty-core.git",
        task="OpenResty lua-resty-core LuaJIT FFI regex cache shdict lock-free request bridge",
        sparse_paths=(
            "lib/resty/core/regex.lua",
            "lib/resty/core/shdict.lua",
            "lib/resty/core/request.lua",
        ),
        priority=1,
        wave="wave13",
    ),
    RepoSpec(
        slug="bats_shell",
        domain="shell_testing",
        repo_url="https://github.com/bats-core/bats-core.git",
        task="Bats-core Bash test runner preprocessing test_functions TAP formatter",
        sparse_paths=(
            "lib/bats-core/preprocessing.bash",
            "lib/bats-core/test_functions.bash",
            "lib/bats-core/formatter.bash",
        ),
        priority=1,
        wave="wave13",
    ),
    # ══════════════════════════════════════════════════════════════════
    # WAVE 14 — Tier-8 Languages (Erlang, Clojure, CUDA GPU Kernels),
    # OS/Compilers, Lakehouse/LSM/Vector DBs, Net/Mesh, Physics, Py Primes
    # ══════════════════════════════════════════════════════════════════
    RepoSpec(
        slug="otp_erlang",
        domain="erlang_runtime",
        repo_url="https://github.com/erlang/otp.git",
        task="Erlang OTP stdlib gen_statem state machine gen_server supervisor restart strategy",
        sparse_paths=(
            "lib/stdlib/src/gen_statem.erl",
            "lib/stdlib/src/gen_server.erl",
            "lib/stdlib/src/supervisor.erl",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="rabbitmq_erlang",
        domain="erlang_broker",
        repo_url="https://github.com/rabbitmq/rabbitmq-server.git",
        task="RabbitMQ Erlang AMQP queue process credit flow channel consumer dispatch",
        sparse_paths=(
            "deps/rabbit/src/rabbit_amqqueue_process.erl",
            "deps/rabbit/src/rabbit_channel.erl",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="emqx_erlang",
        domain="erlang_broker",
        repo_url="https://github.com/emqx/emqx.git",
        task="EMQX Erlang MQTT broker session inflight window topic trie router",
        sparse_paths=(
            "apps/emqx/src/emqx_broker.erl",
            "apps/emqx/src/emqx_session.erl",
            "apps/emqx/src/emqx_router.erl",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="couchdb_erlang",
        domain="erlang_db",
        repo_url="https://github.com/apache/couchdb.git",
        task="Apache CouchDB Erlang append-only copy-on-write couch_btree db_updater fabric_rpc",
        sparse_paths=(
            "src/couch/src/couch_btree.erl",
            "src/couch/src/couch_db_updater.erl",
            "src/fabric/src/fabric_rpc.erl",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="clojure_clj",
        domain="clojure_stdlib",
        repo_url="https://github.com/clojure/clojure.git",
        task="Clojure core persistent data structures transducers lazy sequences set walk",
        sparse_paths=(
            "src/clj/clojure/core.clj",
            "src/clj/clojure/set.clj",
            "src/clj/clojure/walk.clj",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="datascript_clj",
        domain="clojure_db",
        repo_url="https://github.com/tonsky/datascript.git",
        task="DataScript Clojure immutable Datalog database EAVT index query engine pull_api",
        sparse_paths=(
            "src/datascript/db.cljc",
            "src/datascript/query.cljc",
            "src/datascript/pull_api.cljc",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="metabase_clj",
        domain="clojure_analytics",
        repo_url="https://github.com/metabase/metabase.git",
        task="Metabase Clojure query processor middleware cache compilation pipeline",
        sparse_paths=(
            "src/metabase/query_processor/middleware/cache.clj",
            "src/metabase/query_processor/compile.clj",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="flash_attention_cu",
        domain="cuda_ml",
        repo_url="https://github.com/Dao-AILab/flash-attention.git",
        task="FlashAttention CUDA tiled softmax flash_fwd_kernel flash_bwd_kernel flash_api",
        sparse_paths=(
            "csrc/flash_attn/src/flash_fwd_kernel.h",
            "csrc/flash_attn/src/flash_bwd_kernel.h",
            "csrc/flash_attn/flash_api.cpp",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="cutlass_cu",
        domain="cuda_ml",
        repo_url="https://github.com/NVIDIA/cutlass.git",
        task="NVIDIA CUTLASS CUDA GEMM kernel threadblock multistage async pipeline mma",
        sparse_paths=(
            "include/cutlass/gemm/kernel/gemm.h",
            "include/cutlass/gemm/threadblock/mma_multistage.h",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="cccl_cu",
        domain="cuda_parallel",
        repo_url="https://github.com/NVIDIA/cccl.git",
        task="NVIDIA CCCL CUB CUDA device dispatch_radix_sort block_scan warp primitives",
        sparse_paths=(
            "cub/cub/device/dispatch/dispatch_radix_sort.cuh",
            "cub/cub/block/block_scan.cuh",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="redox_rust",
        domain="rust_os",
        repo_url="https://github.com/redox-os/kernel.git",
        task="Redox OS Rust microkernel context switch memory page allocator scheme",
        sparse_paths=(
            "src/context/switch.rs",
            "src/memory/mod.rs",
            "src/scheme/mod.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="serenity_cpp",
        domain="cpp_os",
        repo_url="https://github.com/SerenityOS/serenity.git",
        task="SerenityOS C++ Kernel Scheduler MemoryManager VirtualFileSystem",
        sparse_paths=(
            "Kernel/Tasks/Scheduler.cpp",
            "Kernel/Memory/MemoryManager.cpp",
            "Kernel/FileSystem/VirtualFileSystem.cpp",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="biome_rust",
        domain="rust_compiler",
        repo_url="https://github.com/biomejs/biome.git",
        task="Biome Rust JS expression parser Wadler-Lindig formatter printer",
        sparse_paths=(
            "crates/biome_js_parser/src/syntax/expr.rs",
            "crates/biome_formatter/src/printer/mod.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="babel_ts",
        domain="ts_compiler",
        repo_url="https://github.com/babel/babel.git",
        task="Babel TypeScript AST NodePath traversal scope binding expression parser",
        sparse_paths=(
            "packages/babel-traverse/src/path/index.ts",
            "packages/babel-parser/src/parser/expression.ts",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="rollup_ts",
        domain="ts_bundler",
        repo_url="https://github.com/rollup/rollup.git",
        task="Rollup TypeScript tree-shaking Graph Chunk Module cycle execution order",
        sparse_paths=(
            "src/Graph.ts",
            "src/Chunk.ts",
            "src/Module.ts",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="webpack_js",
        domain="js_bundler",
        repo_url="https://github.com/webpack/webpack.git",
        task="Webpack JavaScript Compilation module graph NormalModule SplitChunksPlugin",
        sparse_paths=(
            "lib/Compilation.js",
            "lib/NormalModule.js",
            "lib/optimize/SplitChunksPlugin.js",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="starrocks_cpp",
        domain="cpp_db",
        repo_url="https://github.com/StarRocks/starrocks.git",
        task="StarRocks C++ OLAP lake compaction_task vectorized pipeline_driver_executor",
        sparse_paths=(
            "be/src/storage/lake/compaction_task.cpp",
            "be/src/exec/pipeline/pipeline_driver_executor.cpp",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="nebula_cpp",
        domain="cpp_graphdb",
        repo_url="https://github.com/vesoft-inc/nebula.git",
        task="NebulaGraph C++ graph query Optimizer storage TransactionManager",
        sparse_paths=(
            "src/graph/optimizer/Optimizer.cpp",
            "src/storage/transaction/TransactionManager.cpp",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="knowhere_cpp",
        domain="cpp_vectordb",
        repo_url="https://github.com/zilliztech/knowhere.git",
        task="Knowhere Milvus C++ vector index HNSW IVF search build",
        sparse_paths=(
            "src/index/hnsw/hnsw.cc",
            "src/index/ivf/ivf.cc",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="lancedb_rust",
        domain="rust_vectordb",
        repo_url="https://github.com/lancedb/lance.git",
        task="Lance Rust columnar vector IVF index builder PQ quantization",
        sparse_paths=(
            "rust/lance-index/src/vector/ivf/builder.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="slatedb_rust",
        domain="rust_storage",
        repo_url="https://github.com/slatedb/slatedb.git",
        task="SlateDB Rust object-storage LSM db_state manifest compactor",
        sparse_paths=(
            "slatedb/src/db_state.rs",
            "slatedb/src/compactor.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="arrow_rs",
        domain="rust_data",
        repo_url="https://github.com/apache/arrow-rs.git",
        task="Apache Arrow Rust Parquet arrow_reader vectorized take kernel lexsort",
        sparse_paths=(
            "parquet/src/arrow/arrow_reader/mod.rs",
            "arrow-select/src/take.rs",
            "arrow-ord/src/sort.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="calcite_java",
        domain="java_optimizer",
        repo_url="https://github.com/apache/calcite.git",
        task="Apache Calcite Java VolcanoPlanner Cascades cost-based optimizer HepPlanner",
        sparse_paths=(
            "core/src/main/java/org/apache/calcite/plan/volcano/VolcanoPlanner.java",
            "core/src/main/java/org/apache/calcite/plan/hep/HepPlanner.java",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="presto_java",
        domain="java_db",
        repo_url="https://github.com/prestodb/presto.git",
        task="Presto Java SQL LogicalPlanner distributed stage SqlQueryScheduler",
        sparse_paths=(
            "presto-main-base/src/main/java/com/facebook/presto/sql/planner/LogicalPlanner.java",
            "presto-main-base/src/main/java/com/facebook/presto/execution/scheduler/SqlQueryScheduler.java",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="druid_java",
        domain="java_tsdb",
        repo_url="https://github.com/apache/druid.git",
        task="Apache Druid Java IncrementalIndex lock-free rollup BalanceSegments cost balancer",
        sparse_paths=(
            "processing/src/main/java/org/apache/druid/segment/incremental/IncrementalIndex.java",
            "server/src/main/java/org/apache/druid/server/coordinator/duty/BalanceSegments.java",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="consul_go",
        domain="go_distributed",
        repo_url="https://github.com/hashicorp/consul.git",
        task="HashiCorp Consul Go immutable radix MemDB state catalog Raft leader loop",
        sparse_paths=(
            "agent/consul/state/catalog.go",
            "agent/consul/leader.go",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="nomad_go",
        domain="go_scheduler",
        repo_url="https://github.com/hashicorp/nomad.git",
        task="HashiCorp Nomad Go optimistic bin-packing generic_sched eval_broker priority queue",
        sparse_paths=(
            "scheduler/generic_sched.go",
            "nomad/eval_broker.go",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="istio_go",
        domain="go_mesh",
        repo_url="https://github.com/istio/istio.git",
        task="Istio Pilot Go xDS ADS debounce push_context snapshot incremental config push",
        sparse_paths=(
            "pilot/pkg/xds/ads.go",
            "pilot/pkg/model/push_context.go",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="nats_rs",
        domain="rust_messaging",
        repo_url="https://github.com/nats-io/nats.rs.git",
        task="NATS Rust async-nats connection reconnect buffer JetStream pull consumer",
        sparse_paths=(
            "async-nats/src/connection.rs",
            "async-nats/src/jetstream/consumer/pull.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="hyper_rust",
        domain="rust_http",
        repo_url="https://github.com/hyperium/hyper.git",
        task="Hyper Rust HTTP/1.1 dispatch pipeline HTTP/2 client server state machine",
        sparse_paths=(
            "src/proto/h1/dispatch.rs",
            "src/proto/h2/client.rs",
            "src/proto/h2/server.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="tower_rust",
        domain="rust_middleware",
        repo_url="https://github.com/tower-rs/tower.git",
        task="Tower Rust P2C load balancer bounded mpsc buffer worker token-bucket rate limit",
        sparse_paths=(
            "tower/src/balance/p2c/service.rs",
            "tower/src/buffer/worker.rs",
            "tower/src/limit/rate/service.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="shadowsocks_rust",
        domain="rust_net",
        repo_url="https://github.com/shadowsocks/shadowsocks-rust.git",
        task="Shadowsocks Rust UDP NAT association LRU eviction TCP AEAD proxy stream",
        sparse_paths=(
            "crates/shadowsocks-service/src/local/net/udp/association.rs",
            "crates/shadowsocks/src/relay/tcprelay/proxy_stream/client.rs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="age_go",
        domain="go_crypto",
        repo_url="https://github.com/FiloSottile/age.git",
        task="age Go modern encryption STREAM chunked AEAD X25519 scrypt recipient",
        sparse_paths=(
            "age.go",
            "scrypt.go",
            "x25519.go",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="certmagic_go",
        domain="go_tls",
        repo_url="https://github.com/caddyserver/certmagic.git",
        task="CertMagic Go automatic ACME TLS cert cache OCSP stapling renewal maintain",
        sparse_paths=(
            "certmagic.go",
            "cache.go",
            "maintain.go",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="crowdsec_go",
        domain="go_security",
        repo_url="https://github.com/crowdsecurity/crowdsec.git",
        task="CrowdSec Go stateful leaky-bucket intrusion detection manager_run",
        sparse_paths=(
            "pkg/leakybucket/bucket.go",
            "pkg/leakybucket/manager_run.go",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="assimp_cpp",
        domain="cpp_graphics",
        repo_url="https://github.com/assimp/assimp.git",
        task="Assimp C++ 3D mesh JoinVertices spatial hash Triangulate OptimizeGraph",
        sparse_paths=(
            "code/PostProcessing/JoinVerticesProcess.cpp",
            "code/PostProcessing/TriangulateProcess.cpp",
            "code/PostProcessing/OptimizeGraph.cpp",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="mujoco_c",
        domain="c_physics",
        repo_url="https://github.com/google-deepmind/mujoco.git",
        task="MuJoCo DeepMind C physics engine_core_constraint Newton/PGS engine_solver collision",
        sparse_paths=(
            "src/engine/engine_core_constraint.c",
            "src/engine/engine_solver.c",
            "src/engine/engine_collision_driver.c",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="bullet_cpp",
        domain="cpp_physics",
        repo_url="https://github.com/bulletphysics/bullet3.git",
        task="Bullet3 C++ physics btSequentialImpulseConstraintSolver dynamic AABB tree btDbvt",
        sparse_paths=(
            "src/BulletDynamics/ConstraintSolver/btSequentialImpulseConstraintSolver.cpp",
            "src/BulletCollision/BroadphaseCollision/btDbvt.cpp",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="dealii_cpp",
        domain="cpp_fem",
        repo_url="https://github.com/dealii/dealii.git",
        task="deal.II C++ finite element adaptive mesh refinement Triangulation DoFHandler",
        sparse_paths=(
            "source/dofs/dof_handler_policy.cc",
            "source/grid/tria.cc",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="fftw_c",
        domain="c_dsp",
        repo_url="https://github.com/FFTW/fftw3.git",
        task="FFTW3 C dynamic-programming FFT wisdom planner Cooley-Tukey kalloc",
        sparse_paths=(
            "kernel/planner.c",
            "kernel/kalloc.c",
            "dft/ct.c",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="ortools_pycpp",
        domain="py_cpp_sat",
        repo_url="https://github.com/google/or-tools.git",
        task="Google OR-Tools CP-SAT C++ portfolio cp_model_solver Python cp_model builder",
        sparse_paths=(
            "ortools/sat/cp_model_solver.cc",
            "ortools/sat/python/cp_model.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="scrapy_py",
        domain="py_crawler",
        repo_url="https://github.com/scrapy/scrapy.git",
        task="Scrapy Python async crawler ExecutionEngine priority Scheduler Downloader slots",
        sparse_paths=(
            "scrapy/core/engine.py",
            "scrapy/core/scheduler.py",
            "scrapy/core/downloader/__init__.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="ansible_py",
        domain="py_infra",
        repo_url="https://github.com/ansible/ansible.git",
        task="Ansible Python TaskQueueManager StrategyBase VariableManager precedence merge",
        sparse_paths=(
            "lib/ansible/executor/task_queue_manager.py",
            "lib/ansible/plugins/strategy/__init__.py",
            "lib/ansible/vars/manager.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="poetry_py",
        domain="py_pkg",
        repo_url="https://github.com/python-poetry/poetry.git",
        task="Poetry Python Mixology PubGrub VersionSolver puzzle conflict resolution",
        sparse_paths=(
            "src/poetry/puzzle/solver.py",
            "src/poetry/mixology/version_solver.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="pip_py",
        domain="py_pkg",
        repo_url="https://github.com/pypa/pip.git",
        task="pip Python resolvelib dependency backtracking resolver provider preference",
        sparse_paths=(
            "src/pip/_internal/resolution/resolvelib/resolver.py",
            "src/pip/_internal/resolution/resolvelib/provider.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="textual_py",
        domain="py_tui",
        repo_url="https://github.com/Textualize/textual.git",
        task="Textual Python reactive TUI DOMNode MessagePump async event dispatch",
        sparse_paths=(
            "src/textual/dom.py",
            "src/textual/message_pump.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="django_py",
        domain="py_web",
        repo_url="https://github.com/django/django.git",
        task="Django Python ORM SQLCompiler Query AST migration graph autodetector",
        sparse_paths=(
            "django/db/models/sql/compiler.py",
            "django/db/models/sql/query.py",
            "django/db/migrations/autodetector.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="tornado_py",
        domain="py_net",
        repo_url="https://github.com/tornadoweb/tornado.git",
        task="Tornado Python IOLoop HTTP1Connection coroutine gen runner",
        sparse_paths=(
            "tornado/ioloop.py",
            "tornado/http1connection.py",
            "tornado/gen.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="aiohttp_py",
        domain="py_net",
        repo_url="https://github.com/aio-libs/aiohttp.git",
        task="aiohttp Python TCPConnector connection pool HttpParser UrlDispatcher",
        sparse_paths=(
            "aiohttp/connector.py",
            "aiohttp/http_parser.py",
            "aiohttp/web_urldispatcher.py",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="cvxopt_pycpp",
        domain="py_cpp_opt",
        repo_url="https://github.com/cvxopt/cvxopt.git",
        task="CVXOPT Python interior-point coneprog cvxprog C CHOLMOD sparse Cholesky",
        sparse_paths=(
            "src/python/coneprog.py",
            "src/python/cvxprog.py",
            "src/C/cholmod.c",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="gradle_java",
        domain="java_build",
        repo_url="https://github.com/gradle/gradle.git",
        task="Gradle Java incremental build execution pipeline ExecuteStep IdentifyStep",
        sparse_paths=(
            "platforms/core-execution/execution/src/main/java/org/gradle/internal/execution/steps/ExecuteStep.java",
            "platforms/core-execution/execution/src/main/java/org/gradle/internal/execution/steps/IdentifyStep.java",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="cabal_haskell",
        domain="haskell_pkg",
        repo_url="https://github.com/haskell/cabal.git",
        task="Cabal Haskell modular backtracking dependency Solver conflict-set Explore",
        sparse_paths=(
            "cabal-install-solver/src/Distribution/Solver/Modular/Solver.hs",
            "cabal-install-solver/src/Distribution/Solver/Modular/Explore.hs",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="livebook_elixir",
        domain="elixir_notebook",
        repo_url="https://github.com/livebook-dev/livebook.git",
        task="Livebook Elixir reactive notebook Session dependency graph Evaluator",
        sparse_paths=(
            "lib/livebook/session.ex",
            "lib/livebook/runtime/evaluator.ex",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="fs2_scala",
        domain="scala_streaming",
        repo_url="https://github.com/typelevel/fs2.git",
        task="FS2 Scala purely functional streaming Pull interpreter Stream chunk algebraic effects",
        sparse_paths=(
            "core/shared/src/main/scala/fs2/Pull.scala",
            "core/shared/src/main/scala/fs2/Stream.scala",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="swift_algorithms",
        domain="swift_stdlib",
        repo_url="https://github.com/apple/swift-algorithms.git",
        task="Apple swift-algorithms Permutations Partition Chunked lazy sequence iterators",
        sparse_paths=(
            "Sources/Algorithms/Permutations.swift",
            "Sources/Algorithms/Partition.swift",
            "Sources/Algorithms/Chunked.swift",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="jekyll_ruby",
        domain="ruby_ssg",
        repo_url="https://github.com/jekyll/jekyll.git",
        task="Jekyll Ruby static site generator Site regeneration Renderer Convertible",
        sparse_paths=(
            "lib/jekyll/site.rb",
            "lib/jekyll/renderer.rb",
            "lib/jekyll/convertible.rb",
        ),
        priority=1,
        wave="wave14",
    ),
    RepoSpec(
        slug="shiny_r",
        domain="r_reactive",
        repo_url="https://github.com/rstudio/shiny.git",
        task="Shiny R reactive invalidation DAG reactives.R graph.R flushReact scheduler",
        sparse_paths=(
            "R/reactives.R",
            "R/graph.R",
            "R/shiny.R",
        ),
        priority=1,
        wave="wave14",
    ),
    # ══════════════════════════════════════════════════════════════════
    # WAVE 15 — Tier-9 Languages (Solidity #31, SystemVerilog #32, Nim #33),
    # Allocators/Emulators/Codecs/SAT/MIP/Storage/Compilers/Polyglot Deep
    # ══════════════════════════════════════════════════════════════════
    RepoSpec(
        slug="uniswap_v4_sol",
        domain="solidity_defi",
        repo_url="https://github.com/Uniswap/v4-core.git",
        task="Uniswap v4 Solidity singleton PoolManager flash accounting Pool swap TickMath",
        sparse_paths=(
            "src/PoolManager.sol",
            "src/libraries/Pool.sol",
            "src/libraries/TickMath.sol",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="openzeppelin_sol",
        domain="solidity_security",
        repo_url="https://github.com/OpenZeppelin/openzeppelin-contracts.git",
        task="OpenZeppelin Solidity Governor timelock voting ERC20 MerkleTree cryptographic proof",
        sparse_paths=(
            "contracts/governance/Governor.sol",
            "contracts/token/ERC20/ERC20.sol",
            "contracts/utils/structs/MerkleTree.sol",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="aave_v3_sol",
        domain="solidity_defi",
        repo_url="https://github.com/aave/aave-v3-core.git",
        task="Aave v3 Solidity lending Pool LiquidationLogic interest rate eMode",
        sparse_paths=(
            "contracts/protocol/pool/Pool.sol",
            "contracts/protocol/libraries/logic/LiquidationLogic.sol",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="ibex_riscv_sv",
        domain="sv_cpu",
        repo_url="https://github.com/lowRISC/ibex.git",
        task="lowRISC Ibex SystemVerilog RISC-V CPU ibex_core id_stage load_store_unit pipeline",
        sparse_paths=(
            "rtl/ibex_core.sv",
            "rtl/ibex_id_stage.sv",
            "rtl/ibex_load_store_unit.sv",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="cva6_riscv_sv",
        domain="sv_cpu",
        repo_url="https://github.com/openhwgroup/cva6.git",
        task="CVA6 Ariane SystemVerilog 64-bit out-of-order RISC-V scoreboard commit_stage issue_read_operands",
        sparse_paths=(
            "core/scoreboard.sv",
            "core/commit_stage.sv",
            "core/issue_read_operands.sv",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="opentitan_sv",
        domain="sv_security",
        repo_url="https://github.com/lowRISC/opentitan.git",
        task="OpenTitan SystemVerilog hardware root of trust aes_core hmac_core masking",
        sparse_paths=(
            "hw/ip/aes/rtl/aes_core.sv",
            "hw/ip/hmac/rtl/hmac_core.sv",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="nim_compiler",
        domain="nim_compiler",
        repo_url="https://github.com/nim-lang/Nim.git",
        task="Nim compiler semantic analysis sem.nim semexprs.nim overload resolution generics",
        sparse_paths=(
            "compiler/sem.nim",
            "compiler/semexprs.nim",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="nimbus_eth2_nim",
        domain="nim_consensus",
        repo_url="https://github.com/status-im/nimbus-eth2.git",
        task="Nimbus Ethereum 2 Nim consensus blockchain_dag fork choice block_processor",
        sparse_paths=(
            "beacon_chain/consensus_object_pools/blockchain_dag.nim",
            "beacon_chain/gossip_processing/block_processor.nim",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="dolphin_cpp",
        domain="cpp_emulator",
        repo_url="https://github.com/dolphin-emu/dolphin.git",
        task="Dolphin C++ PowerPC Jit64 dynamic recompiler block cache EXI bus",
        sparse_paths=(
            "Source/Core/Core/PowerPC/Jit64/Jit.cpp",
            "Source/Core/Core/HW/EXI/EXI.cpp",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="rpcs3_cpp",
        domain="cpp_emulator",
        repo_url="https://github.com/RPCS3/rpcs3.git",
        task="RPCS3 C++ PS3 Cell PPUThread SPUThread atomic reservation scheduler",
        sparse_paths=(
            "rpcs3/Emu/Cell/PPUThread.cpp",
            "rpcs3/Emu/Cell/SPUThread.cpp",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="btrfs_progs_c",
        domain="c_filesystem",
        repo_url="https://github.com/kdave/btrfs-progs.git",
        task="Btrfs C copy-on-write ctree B-tree extent-tree delayed refs",
        sparse_paths=(
            "kernel-shared/ctree.c",
            "kernel-shared/extent-tree.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="fio_c",
        domain="c_storage",
        repo_url="https://github.com/axboe/fio.git",
        task="fio C I/O engine backend io_u queue io_uring submission completion",
        sparse_paths=(
            "backend.c",
            "io_u.c",
            "engines/io_uring.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="liburing_c",
        domain="c_kernel_io",
        repo_url="https://github.com/axboe/liburing.git",
        task="liburing C Linux io_uring lockless SQ/CQ ring queue setup buffer register",
        sparse_paths=(
            "src/queue.c",
            "src/setup.c",
            "src/register.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="jemalloc_c",
        domain="c_allocator",
        repo_url="https://github.com/jemalloc/jemalloc.git",
        task="jemalloc C multi-arena allocator tcache thread cache extent decay purge",
        sparse_paths=(
            "src/arena.c",
            "src/tcache.c",
            "src/extent.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="tcmalloc_cpp",
        domain="cpp_allocator",
        repo_url="https://github.com/google/tcmalloc.git",
        task="Google TCMalloc C++ transfer_cache lock-free batching page_allocator hugepage",
        sparse_paths=(
            "tcmalloc/transfer_cache.cc",
            "tcmalloc/page_allocator.cc",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="folly_cpp",
        domain="cpp_concurrency",
        repo_url="https://github.com/facebook/folly.git",
        task="Meta Folly C++ hazard-pointer ConcurrentHashMap CPUThreadPoolExecutor FiberManager",
        sparse_paths=(
            "folly/concurrency/ConcurrentHashMap.h",
            "folly/executors/CPUThreadPoolExecutor.cpp",
            "folly/fibers/FiberManager.cpp",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="abseil_cpp",
        domain="cpp_stdlib",
        repo_url="https://github.com/abseil/abseil-cpp.git",
        task="Google Abseil C++ SwissTable SIMD raw_hash_set PerThreadSem Mutex wait queue",
        sparse_paths=(
            "absl/container/internal/raw_hash_set.h",
            "absl/synchronization/mutex.cc",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="protobuf_cpp",
        domain="cpp_serialization",
        repo_url="https://github.com/protocolbuffers/protobuf.git",
        task="Protobuf C++ wire_format varint parse_context zero-copy EpsCopyInputStream",
        sparse_paths=(
            "src/google/protobuf/wire_format.cc",
            "src/google/protobuf/parse_context.cc",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="flatbuffers_cpp",
        domain="cpp_serialization",
        repo_url="https://github.com/google/flatbuffers.git",
        task="FlatBuffers C++ schema idl_parser zero-copy binary table idl_gen_cpp",
        sparse_paths=(
            "src/idl_parser.cpp",
            "src/idl_gen_cpp.cpp",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="capnproto_cpp",
        domain="cpp_rpc",
        repo_url="https://github.com/capnproto/capnproto.git",
        task="Cap'n Proto C++ zero-copy pointer layout KJ promise event-loop async",
        sparse_paths=(
            "c++/src/capnp/layout.c++",
            "c++/src/kj/async.c++",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="lz4_c",
        domain="c_compression",
        repo_url="https://github.com/lz4/lz4.git",
        task="LZ4 C ultra-fast hash-table match lz4.c lz4hc optimal parser lz4frame",
        sparse_paths=(
            "lib/lz4.c",
            "lib/lz4hc.c",
            "lib/lz4frame.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="brotli_c",
        domain="c_compression",
        repo_url="https://github.com/google/brotli.git",
        task="Google Brotli C Huffman prefix coding compress_fragment streaming decode",
        sparse_paths=(
            "c/enc/compress_fragment.c",
            "c/dec/decode.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="zlib_ng_c",
        domain="c_compression",
        repo_url="https://github.com/zlib-ng/zlib-ng.git",
        task="zlib-ng C SIMD-accelerated deflate sliding window inflate Huffman",
        sparse_paths=(
            "deflate.c",
            "inflate.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="harfbuzz_cpp",
        domain="cpp_text",
        repo_url="https://github.com/harfbuzz/harfbuzz.git",
        task="HarfBuzz C++ OpenType glyph shaping hb-ot-shape GSUB/GPOS lookup hb-subset",
        sparse_paths=(
            "src/hb-ot-shape.cc",
            "src/hb-ot-layout-gsubgpos.hh",
            "src/hb-subset.cc",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="freetype_c",
        domain="c_graphics",
        repo_url="https://github.com/freetype/freetype.git",
        task="FreeType C smooth anti-aliased Bezier rasterizer ftgrays auto-hinter aflatin",
        sparse_paths=(
            "src/smooth/ftgrays.c",
            "src/autofit/aflatin.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="libpng_c",
        domain="c_imaging",
        repo_url="https://github.com/pnggroup/libpng.git",
        task="libpng C row filter transform pngrtran chunk validator pngrutil",
        sparse_paths=(
            "pngrtran.c",
            "pngrutil.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="libjpeg_turbo_c",
        domain="c_imaging",
        repo_url="https://github.com/libjpeg-turbo/libjpeg-turbo.git",
        task="libjpeg-turbo C Huffman entropy decode jdhuff progressive DCT coefficient jdcoefct",
        sparse_paths=(
            "src/jdhuff.c",
            "src/jdcoefct.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="rav1e_rust",
        domain="rust_video",
        repo_url="https://github.com/xiph/rav1e.git",
        task="rav1e Rust AV1 video encoder RDO rate-distortion motion estimation rate control",
        sparse_paths=(
            "src/rdo.rs",
            "src/me.rs",
            "src/rate.rs",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="symphonia_rust",
        domain="rust_audio",
        repo_url="https://github.com/pdeljanov/Symphonia.git",
        task="Symphonia Rust pure audio decoder AAC filterbank Matroska demuxer",
        sparse_paths=(
            "symphonia-codec-aac/src/aac/mod.rs",
            "symphonia-format-mkv/src/demuxer.rs",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="pulsar_java",
        domain="java_streaming",
        repo_url="https://github.com/apache/pulsar.git",
        task="Apache Pulsar Java PersistentTopic cursor PersistentDispatcherMultipleConsumers",
        sparse_paths=(
            "pulsar-broker/src/main/java/org/apache/pulsar/broker/service/persistent/PersistentTopic.java",
            "pulsar-broker/src/main/java/org/apache/pulsar/broker/service/persistent/PersistentDispatcherMultipleConsumers.java",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="bookkeeper_java",
        domain="java_storage",
        repo_url="https://github.com/apache/bookkeeper.git",
        task="Apache BookKeeper Java group-commit WAL Journal distributed ensemble LedgerHandle",
        sparse_paths=(
            "bookkeeper-server/src/main/java/org/apache/bookkeeper/bookie/Journal.java",
            "bookkeeper-server/src/main/java/org/apache/bookkeeper/client/LedgerHandle.java",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="zookeeper_java",
        domain="java_consensus",
        repo_url="https://github.com/apache/zookeeper.git",
        task="Apache ZooKeeper Java ZAB FastLeaderElection quorum Leader broadcast",
        sparse_paths=(
            "zookeeper-server/src/main/java/org/apache/zookeeper/server/quorum/FastLeaderElection.java",
            "zookeeper-server/src/main/java/org/apache/zookeeper/server/quorum/Leader.java",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="hadoop_hdfs_java",
        domain="java_filesystem",
        repo_url="https://github.com/apache/hadoop.git",
        task="Apache Hadoop HDFS Java BlockManager replication FSDirectory namespace tree",
        sparse_paths=(
            "hadoop-hdfs-project/hadoop-hdfs/src/main/java/org/apache/hadoop/hdfs/server/blockmanagement/BlockManager.java",
            "hadoop-hdfs-project/hadoop-hdfs/src/main/java/org/apache/hadoop/hdfs/server/namenode/FSDirectory.java",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="hbase_java",
        domain="java_db",
        repo_url="https://github.com/apache/hbase.git",
        task="Apache HBase Java LSM HStore compaction MVCC HRegion memstore flush",
        sparse_paths=(
            "hbase-server/src/main/java/org/apache/hadoop/hbase/regionserver/HStore.java",
            "hbase-server/src/main/java/org/apache/hadoop/hbase/regionserver/HRegion.java",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="neo4j_scala",
        domain="scala_graphdb",
        repo_url="https://github.com/neo4j/neo4j.git",
        task="Neo4j Cypher Scala IDPSolver iterative dynamic programming join order planner",
        sparse_paths=(
            "community/cypher/cypher-planner/src/main/scala/org/neo4j/cypher/internal/compiler/planner/logical/idp/IDPSolver.scala",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="badger_go",
        domain="go_db",
        repo_url="https://github.com/dgraph-io/badger.git",
        task="BadgerDB Go WiscKey value-log LSM db.go levels compaction SSI txn",
        sparse_paths=(
            "db.go",
            "levels.go",
            "txn.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="dgraph_go",
        domain="go_graphdb",
        repo_url="https://github.com/dgraph-io/dgraph.git",
        task="Dgraph Go distributed graph posting list delta compression Raft worker draft",
        sparse_paths=(
            "edgraph/server.go",
            "posting/list.go",
            "worker/draft.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="bbolt_go",
        domain="go_db",
        repo_url="https://github.com/etcd-io/bbolt.git",
        task="bbolt Go mmap B+tree db.go MVCC tx.go node split rebalance",
        sparse_paths=(
            "db.go",
            "tx.go",
            "node.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="victoriametrics_go",
        domain="go_tsdb",
        repo_url="https://github.com/VictoriaMetrics/VictoriaMetrics.git",
        task="VictoriaMetrics Go mergeset LSM table storage partition time-series merge",
        sparse_paths=(
            "lib/mergeset/table.go",
            "lib/storage/partition.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="loki_go",
        domain="go_observability",
        repo_url="https://github.com/grafana/loki.git",
        task="Grafana Loki Go log ingester chunk flush ring querier split_by_interval",
        sparse_paths=(
            "pkg/ingester/ingester.go",
            "pkg/querier/queryrange/split_by_interval.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="syncthing_go",
        domain="go_sync",
        repo_url="https://github.com/syncthing/syncthing.git",
        task="Syncthing Go block-level delta sync folder_sendrecv BEP protocol",
        sparse_paths=(
            "lib/model/folder_sendrecv.go",
            "lib/protocol/protocol.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="rclone_go",
        domain="go_storage",
        repo_url="https://github.com/rclone/rclone.git",
        task="rclone Go concurrent cloud sync two-directory march accounting transfer throttle",
        sparse_paths=(
            "fs/sync/sync.go",
            "fs/march/march.go",
            "fs/accounting/transfer.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="restic_go",
        domain="go_backup",
        repo_url="https://github.com/restic/restic.git",
        task="restic Go Rabin CDC deduplicating archiver concurrent packfile packer_manager",
        sparse_paths=(
            "internal/archiver/archiver.go",
            "internal/repository/packer_manager.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="frp_go",
        domain="go_net",
        repo_url="https://github.com/fatedier/frp.git",
        task="frp Go reverse NAT tunnel client proxy multiplexing server service",
        sparse_paths=(
            "client/proxy/proxy.go",
            "server/service.go",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="aya_rust",
        domain="rust_ebpf",
        repo_url="https://github.com/aya-rs/aya.git",
        task="Aya Rust pure-Rust eBPF ELF loader relocator bpf.rs kernel HashMap",
        sparse_paths=(
            "aya/src/bpf.rs",
            "aya/src/maps/hash_map/mod.rs",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="rust_analyzer_rust",
        domain="rust_ide",
        repo_url="https://github.com/rust-lang/rust-analyzer.git",
        task="rust-analyzer Rust HIR bidirectional type inference infer.rs dot completion",
        sparse_paths=(
            "crates/hir-ty/src/infer.rs",
            "crates/ide-completion/src/completions/dot.rs",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="polars_engine_rust",
        domain="rust_data",
        repo_url="https://github.com/pola-rs/polars.git",
        task="Polars Rust logical plan optimizer predicate pushdown parallel hash_join",
        sparse_paths=(
            "crates/polars-plan/src/plans/optimizer/mod.rs",
            "crates/polars-ops/src/frame/join/hash_join/mod.rs",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="skimage_py",
        domain="py_imaging",
        repo_url="https://github.com/scikit-image/scikit-image.git",
        task="scikit-image Python flood_fill region adjacency graph RAG SLIC superpixels",
        sparse_paths=(
            "src/skimage/morphology/_flood_fill.py",
            "src/skimage/graph/_rag.py",
            "src/skimage/segmentation/slic_superpixels.py",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="astropy_py",
        domain="py_science",
        repo_url="https://github.com/astropy/astropy.git",
        task="Astropy Python SkyCoord coordinate frame graph modeling fitting Lomb-Scargle fast FFT",
        sparse_paths=(
            "astropy/coordinates/sky_coordinate.py",
            "astropy/modeling/fitting.py",
            "astropy/timeseries/periodograms/lombscargle/implementations/fast_impl.py",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="nltk_py",
        domain="py_nlp",
        repo_url="https://github.com/nltk/nltk.git",
        task="NLTK Python CFG ChartParser EarleyChartParser Viterbi HMM tagger",
        sparse_paths=(
            "nltk/parse/chart.py",
            "nltk/parse/earleychart.py",
            "nltk/tag/hmm.py",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="gensim_py",
        domain="py_ml",
        repo_url="https://github.com/piskvorky/gensim.git",
        task="Gensim Python online variational Bayes LdaModel streaming Word2Vec",
        sparse_paths=(
            "gensim/models/ldamodel.py",
            "gensim/models/word2vec.py",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="scs_c",
        domain="c_optimization",
        repo_url="https://github.com/cvxgrp/scs.git",
        task="SCS C ADMM conic optimizer Anderson acceleration aa.c cone projections",
        sparse_paths=(
            "src/scs.c",
            "src/aa.c",
            "src/cones.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="osqp_c",
        domain="c_optimization",
        repo_url="https://github.com/osqp/osqp.git",
        task="OSQP C ADMM quadratic programming osqp_api Ruiz equilibration scaling polish",
        sparse_paths=(
            "src/osqp_api.c",
            "src/scaling.c",
            "src/polish.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="highs_cpp",
        domain="cpp_optimization",
        repo_url="https://github.com/ERGO-Code/HiGHS.git",
        task="HiGHS C++ world-class LP/MIP dual simplex HEkkDual branch-and-cut HighsMipSolver Presolve",
        sparse_paths=(
            "highs/simplex/HEkkDual.cpp",
            "highs/mip/HighsMipSolver.cpp",
            "highs/presolve/PresolveComponent.cpp",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="cbc_cpp",
        domain="cpp_optimization",
        repo_url="https://github.com/coin-or/Cbc.git",
        task="COIN-OR Cbc C++ branch-and-bound MIP CbcModel search CbcTree",
        sparse_paths=(
            "src/CbcModel.cpp",
            "src/CbcTree.cpp",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="kissat_c",
        domain="c_sat",
        repo_url="https://github.com/arminbiere/kissat.git",
        task="Kissat C world-champion CDCL SAT solver search analyze 1-UIP propsearch reduce",
        sparse_paths=(
            "src/search.c",
            "src/analyze.c",
            "src/propsearch.c",
            "src/reduce.c",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="cadical_cpp",
        domain="cpp_sat",
        repo_url="https://github.com/arminbiere/cadical.git",
        task="CaDiCaL C++ CDCL SAT solver 1-UIP analyze watched-literal propagate clause vivify",
        sparse_paths=(
            "src/analyze.cpp",
            "src/propagate.cpp",
            "src/vivify.cpp",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="scala3_compiler",
        domain="scala_compiler",
        repo_url="https://github.com/scala/scala3.git",
        task="Scala 3 Dotty compiler Typer TypeComparer subtyping DOT calculus",
        sparse_paths=(
            "compiler/src/dotty/tools/dotc/typer/Typer.scala",
            "compiler/src/dotty/tools/dotc/core/TypeComparer.scala",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="kotlin_compiler",
        domain="kotlin_compiler",
        repo_url="https://github.com/JetBrains/kotlin.git",
        task="Kotlin K2 FIR compiler FirExpressionsResolveTransformer type inference",
        sparse_paths=(
            "compiler/fir/resolve/src/org/jetbrains/kotlin/fir/resolve/transformers/body/resolve/FirExpressionsResolveTransformer.kt",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="koreader_lua",
        domain="lua_ui",
        repo_url="https://github.com/koreader/koreader.git",
        task="KOReader Lua e-ink UIManager event scheduler repaint Document cache",
        sparse_paths=(
            "frontend/ui/uimanager.lua",
            "frontend/document/document.lua",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="zygote_julia",
        domain="julia_autodiff",
        repo_url="https://github.com/FluxML/Zygote.jl.git",
        task="Zygote.jl Julia source-to-source reverse-mode AD SSA IR adjoint compiler",
        sparse_paths=(
            "src/compiler/reverse.jl",
            "src/compiler/interface2.jl",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="rlang_r",
        domain="r_metaprogramming",
        repo_url="https://github.com/r-lib/rlang.git",
        task="rlang R tidy evaluation quosure data mask eval-tidy environment",
        sparse_paths=(
            "R/eval-tidy.R",
            "R/env.R",
        ),
        priority=1,
        wave="wave15",
    ),
    RepoSpec(
        slug="eio_ocaml",
        domain="ocaml_effects",
        repo_url="https://github.com/ocaml-multicore/eio.git",
        task="OCaml 5 Eio algebraic effects structured concurrency fiber cancel switch",
        sparse_paths=(
            "lib_eio/core/fiber.ml",
            "lib_eio/core/cancel.ml",
            "lib_eio/core/switch.ml",
        ),
        priority=1,
        wave="wave15",
    ),
    # ══════════════════════════════════════════════════════════════════
    # WAVE 16 — Tier-10 Languages (Lisp/Elisp/Scheme/Racket #34, Groovy #35,
    # F# #36 = 36 langs) + 500-Repo Milestone!
    # ══════════════════════════════════════════════════════════════════
    RepoSpec(
        slug="magit_elisp",
        domain="elisp_vcs",
        repo_url="https://github.com/magit/magit.git",
        task="Magit Emacs Lisp git status diff incremental section tree refresh",
        sparse_paths=(
            "lisp/magit-status.el",
            "lisp/magit-diff.el",
            "lisp/magit-section.el",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="sbcl_lisp",
        domain="lisp_compiler",
        repo_url="https://github.com/sbcl/sbcl.git",
        task="SBCL Common Lisp compiler IR1 translation pack register allocation",
        sparse_paths=(
            "src/compiler/ir1tran.lisp",
            "src/compiler/pack.lisp",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="chez_scheme",
        domain="scheme_compiler",
        repo_url="https://github.com/cisco/ChezScheme.git",
        task="Chez Scheme compiler cp0 partial evaluation np-register allocator",
        sparse_paths=(
            "s/cp0.ss",
            "s/np-register.ss",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="racket_rkt",
        domain="racket_compiler",
        repo_url="https://github.com/racket/racket.git",
        task="Racket pattern match decision-tree compiler higher-order contract arrow",
        sparse_paths=(
            "racket/collects/racket/match/compiler.rkt",
            "racket/collects/racket/contract/private/arrow-val-first.rkt",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="nextflow_groovy",
        domain="groovy_workflow",
        repo_url="https://github.com/nextflow-io/nextflow.git",
        task="Nextflow Groovy dataflow bioinformatics Session TaskProcessor",
        sparse_paths=(
            "modules/nextflow/src/main/groovy/nextflow/Session.groovy",
            "modules/nextflow/src/main/groovy/nextflow/processor/TaskProcessor.groovy",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="fsharp_compiler",
        domain="fsharp_compiler",
        repo_url="https://github.com/dotnet/fsharp.git",
        task="F# compiler Optimizer inlining decision tree constant folding",
        sparse_paths=(
            "src/Compiler/Optimize/Optimizer.fs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="fable_fsharp",
        domain="fsharp_compiler",
        repo_url="https://github.com/fable-compiler/Fable.git",
        task="Fable F#-to-JS compiler FSharp2Fable AST lowering",
        sparse_paths=(
            "src/Fable.Transforms/FSharp2Fable.fs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="xv6_riscv_c",
        domain="c_os",
        repo_url="https://github.com/mit-pdos/xv6-riscv.git",
        task="MIT xv6-riscv C kernel proc scheduler vm Sv39 pagetable fs crash-recovery log",
        sparse_paths=(
            "kernel/proc.c",
            "kernel/vm.c",
            "kernel/fs.c",
            "kernel/log.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="minix_c",
        domain="c_os",
        repo_url="https://github.com/Stichting-MINIX-Research-Foundation/minix.git",
        task="MINIX 3 C microkernel proc scheduler userspace VM pagetable",
        sparse_paths=(
            "minix/kernel/proc.c",
            "minix/servers/vm/pagetable.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="wolfssl_c",
        domain="c_crypto",
        repo_url="https://github.com/wolfSSL/wolfssl.git",
        task="wolfSSL embedded C TLS 1.3 state machine key schedule",
        sparse_paths=(
            "src/tls13.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="mbedtls_c",
        domain="c_crypto",
        repo_url="https://github.com/Mbed-TLS/mbedtls.git",
        task="Mbed TLS C TLS 1.3 client server state machine ssl_tls",
        sparse_paths=(
            "library/ssl_tls13_client.c",
            "library/ssl_tls13_server.c",
            "library/ssl_tls.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="gnupg_c",
        domain="c_security",
        repo_url="https://github.com/gpg/gnupg.git",
        task="GnuPG C OpenPGP keydb keyring lookup parse-packet",
        sparse_paths=(
            "g10/keydb.c",
            "g10/parse-packet.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="suricata_c",
        domain="c_ids",
        repo_url="https://github.com/OISF/suricata.git",
        task="Suricata C IDS multi-pattern detect-engine flow-hash stream-tcp reassembly",
        sparse_paths=(
            "src/detect-engine.c",
            "src/flow-hash.c",
            "src/stream-tcp.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="zeek_cpp",
        domain="cpp_ids",
        repo_url="https://github.com/zeek/zeek.git",
        task="Zeek C++ network security monitor Conn Event queue TCP analyzer",
        sparse_paths=(
            "src/Conn.cc",
            "src/Event.cc",
            "src/analyzer/protocol/tcp/TCP.cc",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="wireshark_c",
        domain="c_net",
        repo_url="https://github.com/wireshark/wireshark.git",
        task="Wireshark C dissector engine packet.c fragment reassemble tvbuff bounds-checked",
        sparse_paths=(
            "epan/packet.c",
            "epan/reassemble.c",
            "epan/tvbuff.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="nmap_cpp",
        domain="cpp_security",
        repo_url="https://github.com/nmap/nmap.git",
        task="Nmap C++ ultra_scan congestion scan_engine adaptive timing OS fingerprint osscan2",
        sparse_paths=(
            "scan_engine.cc",
            "timing.cc",
            "osscan2.cc",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="john_c",
        domain="c_security",
        repo_url="https://github.com/openwall/john.git",
        task="John the Ripper C cracker bitmap salt loader wordlist rules",
        sparse_paths=(
            "src/cracker.c",
            "src/loader.c",
            "src/wordlist.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="hashcat_c",
        domain="c_security",
        repo_url="https://github.com/hashcat/hashcat.git",
        task="Hashcat C GPU heterogeneous dispatch hashes binary-search backend",
        sparse_paths=(
            "src/dispatch.c",
            "src/hashes.c",
            "src/backend.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="radare2_c",
        domain="c_reversing",
        repo_url="https://github.com/radareorg/radare2.git",
        task="radare2 C binary reverse engineering CFG analysis canal fcn",
        sparse_paths=(
            "libr/core/canal.c",
            "libr/anal/fcn.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="ghidra_cpp",
        domain="cpp_decompiler",
        repo_url="https://github.com/NationalSecurityAgency/ghidra.git",
        task="NSA Ghidra C++ decompiler SSA heritage phi placement funcdata CFG recovery",
        sparse_paths=(
            "Ghidra/Features/Decompiler/src/decompile/cpp/heritage.cc",
            "Ghidra/Features/Decompiler/src/decompile/cpp/funcdata.cc",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="lld_cpp",
        domain="cpp_linker",
        repo_url="https://github.com/llvm/llvm-project.git",
        task="LLVM LLD ELF linker Driver parallel MarkLive GC sections Relocations",
        sparse_paths=(
            "lld/ELF/Driver.cpp",
            "lld/ELF/MarkLive.cpp",
            "lld/ELF/Relocations.cpp",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="tcc_c",
        domain="c_compiler",
        repo_url="https://github.com/TinyCC/tinycc.git",
        task="TinyCC single-pass C compiler tccgen tccpp macro preprocessor tccelf linker",
        sparse_paths=(
            "tccgen.c",
            "tccpp.c",
            "tccelf.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="qbe_c",
        domain="c_compiler",
        repo_url="https://github.com/8l/qbe.git",
        task="QBE compact C compiler backend SSA construction rega linear-scan isel",
        sparse_paths=(
            "ssa.c",
            "rega.c",
            "isel.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="micropython_c",
        domain="c_vm",
        repo_url="https://github.com/micropython/micropython.git",
        task="MicroPython C bytecode VM mark-sweep compacting GC compiler",
        sparse_paths=(
            "py/vm.c",
            "py/gc.c",
            "py/compile.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="wren_c",
        domain="c_vm",
        repo_url="https://github.com/wren-lang/wren.git",
        task="Wren C NaN-boxed fiber VM single-pass Pratt bytecode compiler",
        sparse_paths=(
            "src/vm/wren_vm.c",
            "src/vm/wren_compiler.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="janet_c",
        domain="c_vm",
        repo_url="https://github.com/janet-lang/janet.git",
        task="Janet C register-based fiber VM mark-sweep GC peg compiler",
        sparse_paths=(
            "src/core/vm.c",
            "src/core/gc.c",
            "src/core/compile.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="yyjson_c",
        domain="c_parser",
        repo_url="https://github.com/ibireme/yyjson.git",
        task="yyjson ultra-fast C JSON parser reader writer fast float parsing",
        sparse_paths=(
            "src/yyjson.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="simdjson_cpp",
        domain="cpp_parser",
        repo_url="https://github.com/simdjson/simdjson.git",
        task="simdjson C++ SIMD On-Demand tape-free JSON parser-inl",
        sparse_paths=(
            "include/simdjson/generic/ondemand/parser-inl.h",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="re2_cpp",
        domain="cpp_regex",
        repo_url="https://github.com/google/re2.git",
        task="Google RE2 C++ linear-time lazy-DFA state cache NFA Thompson compile",
        sparse_paths=(
            "re2/dfa.cc",
            "re2/nfa.cc",
            "re2/compile.cc",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="pcre2_c",
        domain="c_regex",
        repo_url="https://github.com/PCRE2Project/pcre2.git",
        task="PCRE2 C regex bytecode match compile SLJIT jit_compile",
        sparse_paths=(
            "src/pcre2_match.c",
            "src/pcre2_compile.c",
            "src/pcre2_jit_compile.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="hyperscan_cpp",
        domain="cpp_regex",
        repo_url="https://github.com/intel/hyperscan.git",
        task="Intel Hyperscan C++ SIMD LimEx NFA Rose multi-pattern compiler",
        sparse_paths=(
            "src/nfa/limex_compile.cpp",
            "src/rose/rose_build_compile.cpp",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="leveldb_cpp",
        domain="cpp_db",
        repo_url="https://github.com/google/leveldb.git",
        task="Google LevelDB C++ LSM db_impl group-commit version_set compaction write_batch",
        sparse_paths=(
            "db/db_impl.cc",
            "db/version_set.cc",
            "db/write_batch.cc",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="wiredtiger_c",
        domain="c_db",
        repo_url="https://github.com/wiredtiger/wiredtiger.git",
        task="MongoDB WiredTiger C lock-free hazard-pointer btree bt_read snapshot MVCC txn",
        sparse_paths=(
            "src/btree/bt_read.c",
            "src/txn/txn.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="redb_rust",
        domain="rust_db",
        repo_url="https://github.com/cberner/redb.git",
        task="redb Rust pure-Rust CoW B-tree page_manager buddy allocator ACID transactions",
        sparse_paths=(
            "src/tree_store/btree.rs",
            "src/tree_store/page_store/page_manager.rs",
            "src/transactions.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="sled_rust",
        domain="rust_db",
        repo_url="https://github.com/spacejam/sled.git",
        task="sled Rust lock-free Bw-tree epoch-reclaimed tree",
        sparse_paths=(
            "src/tree.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="arroy_rust",
        domain="rust_vectordb",
        repo_url="https://github.com/meilisearch/arroy.git",
        task="Meilisearch Arroy Rust LMDB-backed Annoy random-projection vector index",
        sparse_paths=(
            "src/writer.rs",
            "src/reader.rs",
            "src/parallel.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="quickwit_rust",
        domain="rust_search",
        repo_url="https://github.com/quickwit-oss/quickwit.git",
        task="Quickwit Rust stateless S3 search actor indexer distributed leaf search",
        sparse_paths=(
            "quickwit/quickwit-indexing/src/actors/indexer.rs",
            "quickwit/quickwit-search/src/leaf.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="risingwave_rust",
        domain="rust_streaming",
        repo_url="https://github.com/risingwavelabs/risingwave.git",
        task="RisingWave Rust incremental streaming hash_join Hummock S3 LSM compactor",
        sparse_paths=(
            "src/stream/src/executor/hash_join.rs",
            "src/storage/src/hummock/compactor/mod.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="materialize_rust",
        domain="rust_streaming",
        repo_url="https://github.com/MaterializeInc/materialize.git",
        task="Materialize Rust incremental differential dataflow MIR transform optimizer",
        sparse_paths=(
            "src/transform/src/lib.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="arroyo_rust",
        domain="rust_streaming",
        repo_url="https://github.com/ArroyoSystems/arroyo.git",
        task="Arroyo Rust Chandy-Lamport streaming checkpoint engine logical SQL planner",
        sparse_paths=(
            "crates/arroyo-worker/src/engine.rs",
            "crates/arroyo-planner/src/logical.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="vector_rust",
        domain="rust_observability",
        repo_url="https://github.com/vectordotdev/vector.git",
        task="Datadog Vector Rust observability topology DAG builder adaptive sink batcher",
        sparse_paths=(
            "src/topology/builder.rs",
            "src/sinks/util/batch.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="rolldown_rust",
        domain="rust_bundler",
        repo_url="https://github.com/rolldown/rolldown.git",
        task="Rolldown Rust JS/TS bundler link_stage tree-shaking module graph",
        sparse_paths=(
            "crates/rolldown/src/stages/link_stage/mod.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="nix_cpp",
        domain="cpp_build",
        repo_url="https://github.com/NixOS/nix.git",
        task="Nix C++ lazy purely-functional expression evaluator thunk blackholing",
        sparse_paths=(
            "src/libexpr/eval.cc",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="meson_py",
        domain="py_build",
        repo_url="https://github.com/mesonbuild/meson.git",
        task="Meson Python build system interpreter Ninja backend DAG generator",
        sparse_paths=(
            "mesonbuild/interpreter/interpreter.py",
            "mesonbuild/backend/ninjabackend.py",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="scons_py",
        domain="py_build",
        repo_url="https://github.com/SCons/scons.git",
        task="SCons Python dependency DAG Taskmaster parallel Node build engine",
        sparse_paths=(
            "SCons/Taskmaster/__init__.py",
            "SCons/Node/__init__.py",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="igraph_c",
        domain="c_graph",
        repo_url="https://github.com/igraph/igraph.git",
        task="igraph C graph algorithms Dijkstra shortest paths Leiden community VF2 isomorphism",
        sparse_paths=(
            "src/paths/dijkstra.c",
            "src/community/leiden.c",
            "src/isomorphism/vf2.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="cgal_cpp",
        domain="cpp_geometry",
        repo_url="https://github.com/CGAL/cgal.git",
        task="CGAL C++ computational geometry exact Triangulation_2 3D Delaunay Refine_cells_3",
        sparse_paths=(
            "Triangulation_2/include/CGAL/Triangulation_2.h",
            "Mesh_3/include/CGAL/Mesh_3/Refine_cells_3.h",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="qhull_c",
        domain="c_geometry",
        repo_url="https://github.com/qhull/qhull.git",
        task="Qhull C n-dimensional convex hull coplanar facet merge_r",
        sparse_paths=(
            "src/libqhull_r/merge_r.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="suitesparse_c",
        domain="c_linear_algebra",
        repo_url="https://github.com/DrTimothyAldenDavis/SuiteSparse.git",
        task="SuiteSparse CXSparse C sparse direct solvers cs_lu cs_qr cs_chol elimination tree",
        sparse_paths=(
            "CXSparse/Source/cs_lu.c",
            "CXSparse/Source/cs_qr.c",
            "CXSparse/Source/cs_chol.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="gsl_c",
        domain="c_science",
        repo_url="https://github.com/ampl/gsl.git",
        task="GNU Scientific Library C Golub-Reinsch SVD conjugate gradient RKF45 adaptive ODE",
        sparse_paths=(
            "linalg/svd.c",
            "multimin/conjugate_fr.c",
            "ode-initval2/rkf45.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="catboost_cpp",
        domain="cpp_ml",
        repo_url="https://github.com/catboost/catboost.git",
        task="CatBoost C++ oblivious decision tree greedy_tensor_search ordered approx_calcer",
        sparse_paths=(
            "catboost/private/libs/algo/greedy_tensor_search.cpp",
            "catboost/private/libs/algo/approx_calcer.cpp",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="ggml_c",
        domain="c_ml",
        repo_url="https://github.com/ggml-org/ggml.git",
        task="ggml C tensor compute graph quantization ggml-alloc zero-fragmentation memory planner",
        sparse_paths=(
            "src/ggml.c",
            "src/ggml-alloc.c",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="whisper_cpp",
        domain="cpp_ml",
        repo_url="https://github.com/ggml-org/whisper.cpp.git",
        task="whisper.cpp C++ beam search mel spectrogram encoder-decoder inference",
        sparse_paths=(
            "src/whisper.cpp",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="mlx_cpp",
        domain="cpp_ml",
        repo_url="https://github.com/ml-explore/mlx.git",
        task="Apple MLX C++ unified-memory lazy graph scheduler functional AD transforms",
        sparse_paths=(
            "mlx/scheduler.h",
            "mlx/transforms.cpp",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="tvm_cpp",
        domain="cpp_ml_compiler",
        repo_url="https://github.com/apache/tvm.git",
        task="Apache TVM C++ Relax operator fusion Dominator tree fuse_ops",
        sparse_paths=(
            "src/relax/transform/fuse_ops.cc",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="halide_cpp",
        domain="cpp_compiler",
        repo_url="https://github.com/halide/Halide.git",
        task="Halide C++ image pipeline ScheduleFunctions BoundsInference StorageFlattening",
        sparse_paths=(
            "src/ScheduleFunctions.cpp",
            "src/BoundsInference.cpp",
            "src/StorageFlattening.cpp",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="pymoo_py",
        domain="py_optimization",
        repo_url="https://github.com/anyoptimization/pymoo.git",
        task="pymoo Python multi-objective optimization fast_non_dominated_sort NSGA-II crowding",
        sparse_paths=(
            "pymoo/util/nds/fast_non_dominated_sort.py",
            "pymoo/algorithms/moo/nsga2.py",
            "pymoo/operators/survival/rank_and_crowding/metrics.py",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="clarabel_rust",
        domain="rust_optimization",
        repo_url="https://github.com/oxfordcontrol/Clarabel.rs.git",
        task="Clarabel Rust interior-point conic IPM solver KKT LDL factorization",
        sparse_paths=(
            "src/solver/implementations/default/solver.rs",
            "src/solver/implementations/default/kktsystem.rs",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="manim_py",
        domain="py_graphics",
        repo_url="https://github.com/ManimCommunity/manim.git",
        task="Manim Python mathematical animation Scene play updater VMobject Bezier curves",
        sparse_paths=(
            "manim/scene/scene.py",
            "manim/mobject/types/vectorized_mobject.py",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="matplotlib_py",
        domain="py_graphics",
        repo_url="https://github.com/matplotlib/matplotlib.git",
        task="Matplotlib Python Axes plotting dispatch constrained layout_engine",
        sparse_paths=(
            "lib/matplotlib/axes/_axes.py",
            "lib/matplotlib/layout_engine.py",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="urllib3_py",
        domain="py_net",
        repo_url="https://github.com/urllib3/urllib3.git",
        task="urllib3 Python HTTPConnectionPool LRU PoolManager Retry backoff state machine",
        sparse_paths=(
            "src/urllib3/connectionpool.py",
            "src/urllib3/poolmanager.py",
            "src/urllib3/util/retry.py",
        ),
        priority=1,
        wave="wave16",
    ),
    RepoSpec(
        slug="requests_py",
        domain="py_net",
        repo_url="https://github.com/psf/requests.git",
        task="Requests Python HTTP Session redirect cookie merge HTTPAdapter",
        sparse_paths=(
            "src/requests/sessions.py",
            "src/requests/adapters.py",
        ),
        priority=1,
        wave="wave16",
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
        "# Prism v5.3 Open-Source Corpus Token Atlas",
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
