# Reversible identifiers and lossless fallback

Use `pack: "lossless"` to keep short files, unnamed text and ambiguous names usable in a mixed batch. The file index still needs the original source. Fallback packets contain recoverable source text, so keep them private.

## Run a local demonstration

From a checkout with the codec, run these commands. The demonstration creates synthetic fixtures in a temporary folder and uses only the Python standard library.

```sh
python3 scripts/check_lossless.py
python3 -m pytest -q tests/test_id_codec.py tests/test_mcp_server.py
```

The first command verifies empty strings, Unicode, line endings and a numerical sequence. It packs two files, creates a new MCP server, checks 200 exact lookups and a fallback file, then changes the file and verifies that the old packet is refused. Fixture compression depends on Python and liblzma versions. The larger measurements below used a separate local corpus.

## Use the tools

Request a mixed packet with `prism_skeleton`.

```json
{"paths":["items.py","tiny.md"],"pack":"lossless"}
```

Pass the exact returned `packed_ids` string to `prism_hydrate`. Use a canonical path from the response. The two examples show a fallback lookup and a named lookup.

```json
{"path":"tiny.md","packed_ids":"<returned string>"}
```

```json
{"path":"items.py","packed_ids":"<returned string>","event_ids":["::item_42"]}
```

For a fallback file, read `spans[0].source`. Large responses require `allow_large: true` or a smaller `lines` request. For a named file, omit `event_ids` to list names. Use an exact listed name or a one-based ordinal such as `@1`. A duplicate name still needs line ranges. The full fallback text retains its original decoded line endings. A named span uses Prism's ordinary line normalization.

## What changed

1. **P1 identifiers** retain file context, share common prefixes and repeated lists, and encode numeric runs. Existing identifier-only packets still work.
2. **PF fallback** prefixes each string with its character count and a newline before compression. That handles empty strings, arbitrary delimiters and Unicode. The decoder validates all lengths and checks the checksum before returning pieces.
3. **Mixed packets** carry a table of canonical paths and file digests followed by the fallback strings in table order. The server uses the caller's allowed path, verifies its SHA-256 and compares the decoded names or text with the current file. It refuses mismatches and partial packets. CRC checks transport integrity only.
4. **Bulk indexing** can share an entire ordered list across files. The measured layout sorted the distinct lists by their first 192 UTF-8 bytes, stored each once and recorded each path's list number and block. The directory is charged in the comparison. A normal MCP call is bounded to the requested files and creates a self-contained packet.

The defaults and the existing `fast` and `dense` modes remain identifier-only when packing is requested. Only `lossless` can add raw text to a packed response. The new lossless mode tries DEFLATE and ordinary LZMA, then also tries LZMA with a four-bit literal context and no byte-position bits. The shortest supported representation wins. Names and raw text are never silently dropped to reach a budget.

## Measured results

The comparison used the same 1,430,868 distinct, locally available source files on both sides. Seven files failed the earlier snapshot check and were excluded. All 32,167,161 eligible identifiers, 157,132 raw pieces and 175 exceptional maps had to survive. Each previous fallback block was regenerated from its verified source.

| Layout | Prism estimated tokens | o200k_base tokens |
|---|---:|---:|
| Previous identifier and fallback blocks | 29,043,588 | 87,061,125 |
| Repacked names grouped by extension, with new fallback blocks | 23,880,551 | — |
| Shared name lists, including path references | 20,730,180 | 62,148,809 |
| New fallback blocks alone | 2,638,884 | 7,908,957 |
| Combined shared lists and new fallback blocks | **23,369,064** | **70,057,766** |

That saves 19.54% by Prism's UTF-8 length estimate and 19.53% under o200k_base. The measurements count the encoded packets, including framing, Base85 and the shared directory. The separate file inventory, source hashes, lookup code, ZIP framing and JSON-RPC overhead are outside both totals. Interactive packets include their own hashes. The measured bulk ratio does not predict a particular repository or prompt.

A separate offline experiment mapped pairs of compressed bytes to 65,536 single-token words from o200k_base. Every packet decoded exactly. The text cost 37,456,281 tokens including one copy of the vocabulary. This representation depends on the tokenizer, produces opaque text and needs a decoder. It is an experiment outside the MCP protocol.

## Compatibility and release

The new mode is additive. Reconnect an already running MCP client after deploying updated code. A release should run the standard regression suite, validate the tools/list schema size, exercise old P1 packets and run the mixed example above in a new process. Do not publish private archives, corpus paths, hashes or source snippets in release artifacts.
