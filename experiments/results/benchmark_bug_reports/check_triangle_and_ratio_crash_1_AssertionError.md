## Bug Report: Unhandled `AssertionError` in `check_triangle_and_ratio`

### Summary
During hybrid fuzzing with **PyConFuzz**, an unhandled `AssertionError` was triggered in `check_triangle_and_ratio` at `<__pyconfuzz_target__>:32 in check_triangle_and_ratio`.

### Environment
- **Target**: `benchmarks/targets.py` (`0.1.0`)
- **Python**: `3.11.4`
- **OS**: `Windows 10`
- **Discovery Mode / Seed Source**: `z3` (iteration #5, 0.003s)

### Minimal Reproducer
```python
"""PyConFuzz 自动生成的最小缺陷复现脚本。"""

import pysnooper
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location('target_mod', Path('C:\\Users\\tianying\\.gemini\\antigravity\\scratch\\pyconfuzz\\benchmarks\\targets.py'))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
target_func = getattr(_mod, 'check_triangle_and_ratio')

if __name__ == '__main__':
    traced = pysnooper.snoop(depth=2, color=False)(target_func)
    traced(a=777, b=777, c=777)
```

### Traceback
```text
Traceback (most recent call last):
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 229, in _run_loop
    _call_with_timeout_and_trace(
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 67, in _call_with_timeout_and_trace
    res = func(**args)
          ^^^^^^^^^^^^
  File "<__pyconfuzz_target__>", line 32, in check_triangle_and_ratio
AssertionError: reserved magic equilateral side
```

### Dynamic Variable Trace (PySnooper)
```text
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
Starting var:.. call_kwargs = {'a': 777, 'b': 777, 'c': 777}
Starting var:.. func = <function check_triangle_and_ratio at 0x000002220DBF20C0>
14:39:54.545063 call       160     def _runner(**call_kwargs: Any) -> Any:
14:39:54.546234 line       161         return func(**call_kwargs)
14:39:54.546234 exception  161         return func(**call_kwargs)
Exception:..... AssertionError: reserved magic equilateral side
Call ended by exception
Elapsed time: 00:00:00.001171
```
