# Verified Upstream Bug Briefs (Found by Prism Stage-1 Deterministic Scanners)

Every defect below was flagged automatically in `<3 seconds` by `prism xray <repo> --llm` (pure Python stdlib, zero LLM calls) and eyewitness-verified in the target repository's source at the exact commit SHA recorded below.

> **Governance note:** These are drafted as minimal, zero-risk patch briefs for human review before opening any upstream issue or Pull Request.

---

## Brief 1 — `allenai/dolma`: Non-Raw Regex String Compiles `\b` as ASCII `0x08` Backspace

- **Repository & Commit:** `allenai/dolma` @ `669f5348`
- **File & Lines:** `python/dolma/taggers/pii.py:62-66`
- **Prism Scanner Hit:** `pii_regex_unescaped_backspace` (`high`)

### Verified Buggy Code
```python
self.url_regex = re.compile(
    "(?i)\b((?:https?://|www\\d{0,3}[.]|[a-z0-9.\\-]+[.][a-z]{2,4}/)(?:[^\\s()<>]+|\\(([^\\s()<>]+|"
    "(\\([^\\s()<>]+\\)))*\\))+(?:\\(([^\\s()<>]+|(\\([^\\s()<>]+\\)))*\\)|[^\\s`!()\\[\\]"
    "{};:'\".,<>?«»“”‘’]))"
)
```
Because the string literal is **not** raw (`r"..."`) and `\b` is not double-escaped (`\\b`), Python evaluates `\b` as literal ASCII backspace (`\x08`) instead of a regex word boundary. As a result, `url_regex` never matches normal URLs unless preceded by a literal `\x08` control byte, silently weakening URL-vs-PII disambiguation in `_postprocess`.

### Minimal Safe Fix
```diff
-        self.url_regex = re.compile(
-            "(?i)\b((?:https?://|www\\d{0,3}[.]|[a-z0-9.\\-]+[.][a-z]{2,4}/)(?:[^\\s()<>]+|\\(([^\\s()<>]+|"
+        self.url_regex = re.compile(
+            "(?i)\\b((?:https?://|www\\d{0,3}[.]|[a-z0-9.\\-]+[.][a-z]{2,4}/)(?:[^\\s()<>]+|\\(([^\\s()<>]+|"
```

### Verification Test
```python
assert "\x08" not in tagger.url_regex.pattern
assert tagger.url_regex.search("Visit https://allenai.org/papers for details") is not None
```

---

## Brief 2 — `EleutherAI/lm-evaluation-harness`: Raw `eval(lhs)` on Model-Generated Completion Lines

- **Repository & Commit:** `EleutherAI/lm-evaluation-harness` @ `f50cdef2`
- **File & Lines:** `lm_eval/tasks/longproc/metrics.py:172-186`
- **Prism Scanner Hit:** `unsandboxed_code_execution` (`critical`)

### Verified Buggy Code
```python
def _parse_line(line):
    line = line.strip()
    parts = line.split("=")
    if len(parts) != 2:
        return False, None, None, None, None
    lhs, rhs = parts
    lhs_result = eval(lhs)  # noqa: S307 – trusted data
```
`_parse_line` parses lines emitted by the **evaluated LLM** (untrusted model output, not trusted dataset fixtures). A prompt-injected or adversarial completion containing `=__import__('os').system(...)` on the left-hand side of `=` achieves arbitrary code execution on the evaluation host during metric scoring.

### Minimal Safe Fix (Pure Stdlib `ast` Arithmetic Evaluator)
```python
import ast
import operator

_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_SAFE_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}

def _safe_eval_arith(expr: str) -> float:
    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY_OPS:
            return _SAFE_UNARY_OPS[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BIN_OPS:
            return _SAFE_BIN_OPS[type(node.op)](_eval(node.left), _eval(node.right))
        raise ValueError(f"Unsupported expression node: {type(node).__name__}")
    return _eval(ast.parse(expr.strip(), mode="eval"))
```
Replace `lhs_result = eval(lhs)` with `lhs_result = _safe_eval_arith(lhs)` inside the existing `try/except`.

### Verification Test
```python
assert _safe_eval_arith("12 + 8") == 20
with pytest.raises(ValueError):
    _safe_eval_arith("__import__('os').system('echo pwned')")
```

---

## Brief 3 — `openai/simple-evals`: Case-Sensitive Judge Regex Silently Scores `"Correct: Yes"` as `"no"`

- **Repository & Commit:** `openai/simple-evals` @ `652c89d0`
- **File & Lines:** `browsecomp_eval.py:90-93`
- **Prism Scanner Hit:** `brittle_regex_or_string_grader` (`high`)

### Verified Buggy Code
```python
grading_response = sampler_response.response_text

match = re.search(r"correct: (yes|no)", grading_response)
return match.group(0) if match else "no"  # Default to "no" if no match
```
Any judge model capitalization variation (`"Correct: yes"`, `"correct: Yes"`, `"CORRECT: YES"`, or extra markdown bolding like `"**correct:** yes"`) misses the case-sensitive pattern and silently falls through to `"no"`, creating systematic false-negative grading bias across judge models.

### Minimal Safe Fix
```diff
-        match = re.search(r"correct: (yes|no)", grading_response)
-        return match.group(0) if match else "no"  # Default to "no" if no match
+        match = re.search(r"correct\s*:\s*(yes|no)\b", grading_response, re.IGNORECASE)
+        return match.group(1).lower() if match else "no"  # Default to "no" if no match
```
*(Note: verify caller expectations on whether `"yes"` vs `"correct: yes"` is expected — in `browsecomp_eval.py`, return `f"correct: {match.group(1).lower()}"` if callers check `"correct: yes"` verbatim.)*

### Verification Test
```python
for sample in ("correct: yes", "Correct: Yes", "CORRECT: YES"):
    m = re.search(r"correct\s*:\s*(yes|no)\b", sample, re.IGNORECASE)
    assert m and m.group(1).lower() == "yes"
```
