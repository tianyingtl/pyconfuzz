## Bug Report: Unhandled `IndexError` in `schedule_window_validator`

### Summary
During hybrid fuzzing with **PyConFuzz**, an unhandled `IndexError` was triggered in `schedule_window_validator` at `<__pyconfuzz_target__>:126 in schedule_window_validator`.

### Environment
- **Target**: `benchmarks/targets.py` (`0.1.0`)
- **Python**: `3.11.4`
- **OS**: `Windows 10`
- **Discovery Mode / Seed Source**: `z3` (iteration #7, 0.003s)

### Minimal Reproducer
```python
"""PyConFuzz 自动生成的最小缺陷复现脚本。"""

import pysnooper
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location('target_mod', Path('C:\\Users\\tianying\\.gemini\\antigravity\\scratch\\pyconfuzz\\benchmarks\\targets.py'))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
target_func = getattr(_mod, 'schedule_window_validator')

if __name__ == '__main__':
    traced = pysnooper.snoop(depth=2, color=False)(target_func)
    traced(start=0, end=360, step=15, tag='CRON_    ')
```

### Traceback
```text
Traceback (most recent call last):
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 229, in _run_loop
    _call_with_timeout_and_trace(
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 67, in _call_with_timeout_and_trace
    res = func(**args)
          ^^^^^^^^^^^^
  File "<__pyconfuzz_target__>", line 126, in schedule_window_validator
IndexError: list index out of range
```

### Dynamic Variable Trace (PySnooper)
```text
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
Starting var:.. call_kwargs = {'start': 0, 'end': 360, 'step': 15, 'tag': 'CRON_    '}
Starting var:.. func = <function schedule_window_validator at 0x000002220DBF3D80>
14:40:01.284410 call       160     def _runner(**call_kwargs: Any) -> Any:
14:40:01.284410 line       161         return func(**call_kwargs)
14:40:01.284410 exception  161         return func(**call_kwargs)
Exception:..... IndexError: list index out of range
Call ended by exception
Elapsed time: 00:00:00.000000
```
