"""Guard that the product core (`prism/`) stays 100% Python stdlib with zero third-party dependencies."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PRISM_ROOT = Path(__file__).resolve().parents[1]


def test_prism_core_imports_and_runs_with_numpy_and_scipy_blocked():
    code = """
import sys
class _BlockThirdParty:
    def find_spec(self, fullname, path=None, target=None):
        root = fullname.split('.')[0]
        if root in ('numpy', 'scipy', 'wn', 'lab'):
            raise ImportError(f'{root} is blocked for prism core')
        return None
sys.meta_path.insert(0, _BlockThirdParty())

import prism
from prism import (
    FrozenPrefixSession,
    NodeBroker,
    alpha_normalize_source,
    analyze_name_prime_delta,
    compress_skeleton,
    extract_call_edges,
    extract_skeleton,
    hydrate_spans,
    render_blind_skeleton,
    render_skeleton,
)
from prism.lambdaphone import focus_lambdaphones
from prism.mcp_server import PrismMCPServer
from prism.platonic_hz import analyze_source_fft

src = 'def helper(x: int) -> int:\\n    return x + 1\\n\\ndef main():\\n    return helper(2)\\n'
events = extract_skeleton(src, 'app/demo.py')
edges = extract_call_edges(events, {'app/demo.py': src})
assert edges
assert alpha_normalize_source(src, 'app/demo.py').ident_map['f0'] == 'helper'
assert analyze_name_prime_delta('helper', src, path='app/demo.py').phase_delta >= 0.0
assert analyze_source_fft(src).spectral_centroid_hz >= 0.0
assert focus_lambdaphones('helper', {'app/demo.py': src}).hits
assert callable(PrismMCPServer)
sess = FrozenPrefixSession(events, {'app/demo.py': src})
t1 = sess.turn_one()
t2 = sess.append_delta(hydrate_ids=['app/demo.py::helper'])
assert t2.prompt_text.startswith(t1.prompt_text)
assert t2.prefix_intact is True

cpp_src = '#include <cstdint>\\nnamespace demo { inline int add(int a, int b) noexcept { return a + b; } }\\n'
cpp_events = extract_skeleton(cpp_src, 'include/demo.hpp')
assert cpp_events
print('ZERO_DEP_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "ZERO_DEP_OK" in proc.stdout
