## Bug Report: Unhandled `ZeroDivisionError` in `parse_protocol_frame`

### Summary
During hybrid fuzzing with **PyConFuzz**, an unhandled `ZeroDivisionError` was triggered in `parse_protocol_frame` at `<__pyconfuzz_target__>:75 in parse_protocol_frame`.

### Environment
- **Target**: `benchmarks/targets.py` (`0.1.0`)
- **Python**: `3.11.4`
- **OS**: `Windows 10`
- **Discovery Mode / Seed Source**: `z3` (iteration #9, 0.002s)

### Minimal Reproducer
```python
"""PyConFuzz 自动生成的最小缺陷复现脚本。"""

import pysnooper
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location('target_mod', Path('C:\\Users\\tianying\\.gemini\\antigravity\\scratch\\pyconfuzz\\benchmarks\\targets.py'))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
target_func = getattr(_mod, 'parse_protocol_frame')

if __name__ == '__main__':
    traced = pysnooper.snoop(depth=2, color=False)(target_func)
    traced(payload='HDR:SYNC=')
```

### Traceback
```text
Traceback (most recent call last):
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 229, in _run_loop
    _call_with_timeout_and_trace(
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 67, in _call_with_timeout_and_trace
    res = func(**args)
          ^^^^^^^^^^^^
  File "<__pyconfuzz_target__>", line 75, in parse_protocol_frame
ZeroDivisionError: empty sync divisor
```

### Dynamic Variable Trace (PySnooper)
```text
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
Starting var:.. call_kwargs = {'payload': 'HDR:SYNC='}
Starting var:.. func = <function parse_protocol_frame at 0x000002220C08C680>
14:39:56.163710 call       160     def _runner(**call_kwargs: Any) -> Any:
14:39:56.163710 line       161         return func(**call_kwargs)
14:39:56.163710 exception  161         return func(**call_kwargs)
Exception:..... ZeroDivisionError: empty sync divisor
Call ended by exception
Elapsed time: 00:00:00.000000
```
