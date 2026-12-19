# Prism 0.19.0

Prism MCP can now pack identifiers and complete text in the same batch. An agent can recover small files and files without reliable names, even after restarting the server.

## Try it

Call `prism_skeleton` with `{"paths":["items.py","notes.md"],"pack":"lossless"}`. Pass the returned `packed_ids` string and a canonical `path` to `prism_hydrate`. For paths listed under `fallback_files`, the response returns the retained text. For indexed paths, it lists names. Add `event_ids` to fetch a named span.

- `fast` and `dense` keep only names, paths and hashes. `lossless` can include full decoded source text. Treat packets as private.
- The normal skeleton remains the default. Existing P1 identifier packets remain readable. A stale digest, altered text or ambiguous named selection fails explicitly.
- Keep original sources available. Reconnect running clients to load the updated tool schema. Large responses retain their existing limits.
- If you already have 0.19.0 from GitHub, update with `--force-reinstall`. Without it, pip keeps the copy you have while the version number is the same.
- No runtime dependency was added.

## On Windows

Most of the work since 0.18.1 went into Windows, and every change is now tested there too.

- **Output to a file or another program.** `prism kinetics . > report.txt` and four more commands stopped with an error, and the MCP server ended at the first `→` in a reply. Both work now.
- **More files are read:** UTF-16 from PowerShell 5.1 and SQL Server's editor, older character sets such as cp1252 with their letters intact, `.pyw` programs, files that start with a byte-order mark, paths over 260 characters, and accented names in `timelapse` and `replay`. What .NET builds and NuGet unpacks is left out.
- **VB6 and VBA:** class modules (`.cls`) are read as what they are. They used to pass for LaTeX, with one line in the map.
- **PowerShell scripts:** the map has every function. `$mode = 'Stop'` right before a function, or a brace in a text over several lines, could hide that function and all that followed: in a module that comes with Windows, 29 were missing. Functions inside an `if`, configurations, `data` sections and typed variables are entries too, and in a `.psd1` file each key has its whole value.
- **Links between files** are found. On Windows, imports used to lead nowhere. An `#include` is found with backslashes, in any letter case and in `<...>` too, and it is looked up among the project's files, not on the disk: `prism xray` and `focus` asked Windows for `\\server\share\x.h` when a line in the project named it.
- **Links between functions** are found in PowerShell (`Get-Total`), VB.NET, VBA, VB6, FoxPro and COBOL too, and for names like `Überstunden`. `prism topo`, `kinetics` and `field` had nothing to go on there. To PowerShell and VB `get-total 5` calls `Get-Total`, and now to Prism too. In PowerShell a name also counts as what it is: `Get-Item -Total 5` doesn't use a method `Get` or a `$Total`. And JavaScript files are no longer linked to each other because each says `module.exports`.
- **C#, Java, PowerShell, VBA, Delphi and many more:** `prism focus`, `prism furnace` and the tag team see the programming languages that the map reads.
- **Comments in PowerShell, VB, VBA and batch** are no longer taken for code. They changed what `phase-delta`, `isomers`, `fluor` and `primes` said, and a new comment made a function count as changed. And a path like `"C:\Temp\"` now ends at its quote: the code after it used to be visible in the `--blind` map, which hides every name. The same goes for C#, SQL, Lua, shell, Ruby, Perl, R and AutoHotkey. In shell scripts an awk program in `'...'` counts as a string when it takes several lines, and in Ruby `total=42# draft` ends with a comment.
- **Typing paths:** `prism src\*.py` and `prism ~\proj` work. PowerShell and cmd pass both on as typed, so Prism looked for a file called `*.py`, and `--out-dir ~\briefs` made a folder called `~`.
- **Windows paths in text:** when `prism replay` starts a second worker, it knows which files the first one used. The prompt linter counts `src\Pay.cs` as a named file. Both knew only `/`.
- **Set-up:** `prism mcp-config` prints a line that PowerShell and cmd read the same way, and now also the JSON for VS Code and Visual Studio.
- **AI tools as workers:** `claude`, `codex` and `gemini` also start when npm installed them. A time limit or Ctrl+C stops a worker together with everything it started, and so does Task Manager when it ends Prism. Claude Code has PowerShell next to Bash on Windows, and its workers may now use both.
- **Network drives:** a worker that is a batch file now works in the project when that lies on a network drive. It used to work in the Windows folder, which is where `cmd.exe` goes when it is started in `\\server\share`. And a project opened as `\\?\C:\shop`, the way some programs spell it, is read like any other: `prism .` found nothing there.
- **Safety:** commands no longer start a `git.exe` that lies in the project, and they follow no folder junction. `python -m prism` no longer runs a `secrets.py`, `random.py` or `lab` folder of the project in place of Python's and Prism's own.
- **When git can't read a project,** for example because another account owns the folder, the commands say why. They used to show an empty history.
- **Python 3.15, 32-bit Python and Windows on ARM** work too.
- **Speed:** on Python's standard library, `prism xray` takes 23 seconds instead of 37, and the map 3.4 instead of 5.7.

## Fixed on every system

- **A folder of a larger repository** now works as a project of its own. `timelapse`, `replay`, `git-evo` and the check for hidden contracts missed its history or named the wrong files. A tag-team worker with its own worktree started in the wrong folder.
- **Imports in TypeScript and Python** are followed in many more projects: `./hours.service`, `./rates.js` for `rates.ts`, `@/lib/rates`, a package in `src` or an app in `backend`, and a look at a package's own folder, such as `prism xray src/shop`. Their files used to stand alone, so `xray` found no cycle among them.
- **Several servers** can share one cache, also when they start at the same moment.
- **Names with letters outside A to Z,** such as `Überstunden` or `合計`, are in the map as they are written. Most languages cut them or left them out.
- **The blind map** (`--blind`) also hides names like `größe` or `合計`. It used to cut them, as in `f0ößv0`, or leave them as they are.
- **Tasks in any language:** `prism focus`, the tag team and the map's ranking by task read every alphabet, and accents make no difference. A task in Russian or Japanese used to match nothing.
- **Long logs:** `prism_log` keeps what failed in the output of PowerShell, cmd, Pester, `dotnet test`, MSBuild, ESLint, Jest, Vitest, Mocha, Cargo, Ruff and git, with the file and line, and the values. It used to drop much of that from the middle of a long log.
- **Recorded sessions:** `prism fingerprint` reads recordings that PowerShell 5.1 saved with `>`. They are in UTF-16, and the table stayed empty. And `python -m prism.watchdog` sees a tool give the same answer again and again in Claude's message format too.
- **The map of a large folder:** a call to the MCP server takes 64 files of a folder at most. `prism_skeleton`, `prism_session` and `prism_spectrum` gave the first 64 as if they were all. Now `files_left_out` says how many more there are, and which are too large or can't be read. A file that you name is no longer dropped when a folder before it fills the call.
- **After an update,** a running server whose tool fails says that it needs a restart.
- **Virtual environments** stay out of the map and of every command, whatever their name is. Before, one that wasn't called `.venv` or `venv` put all of its packages in, and the MCP server could give nothing else. `prism chem` read even `.venv` and `node_modules`.
- **One very long expression,** such as a generated sum with thousands of parts, no longer ends every command with a `RecursionError`. Python on Windows gives up on those much earlier than on Linux. `prism xray` now also names the Python files it couldn't read.
- **A folder that doesn't exist** is named as missing. `prism focus` and `prism fingerprint` took it for an empty one and reported no hits, and `prism.hub serve` made the misspelled folder and served that. `prism mcp-config` now says so as well.
- **What a report leaves out:** `prism xray` and `prism phase-delta` look at 400 files at most, and at none over 260 KB. Now they say what that leaves out, so "Clean" no longer passes for the whole project. If `xray` could read no file at all, it says "Nothing checked" and gives no grade, where it used to say "Clean" and "A (100/100)". `phase-delta` has `--max-files` too. `prism focus` counts the files over its limit of 2,000. All three, the map, `topo`, `thermo`, `isomers` and `chem` also name the files and folders they can't read, for example those of another account, or OneDrive's online-only files while OneDrive isn't running.

## Measurement

A local benchmark on 1,430,868 distinct files reduced the bulk map and fallback payload from 29,043,588 to 23,369,064 Prism-estimated tokens. Sharing name lists across files and repacking fallback pieces saved 19.54%. The o200k_base tokenizer measured a 19.53% reduction for the same standard representation. These are bulk results. An individual MCP call can have a different ratio.

See [the design and benchmark](lossless-packing.md) for protocol details and the separate tokenizer-specific experiment. From a source checkout, run `python3 scripts/check_lossless.py` to exercise the codec without using private data.
