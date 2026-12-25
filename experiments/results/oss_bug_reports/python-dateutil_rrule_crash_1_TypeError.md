## Bug Report: Unhandled `TypeError` in `_dateutil_rrule`

### Summary
During hybrid fuzzing with **PyConFuzz**, an unhandled `TypeError` was triggered in `_dateutil_rrule` at `rrule.py:1573 in _parse_rfc_rrule`.

### Environment
- **Target**: `python-dateutil (rrule)` (`4.0.0`)
- **Python**: `3.11.4`
- **OS**: `Windows 10`
- **Discovery Mode / Seed Source**: `mutated:corpus_init` (iteration #149, 0.075s)

### Minimal Reproducer
```python
"""PyConFuzz 自动生成的最小缺陷复现脚本。"""

import pysnooper
from dateutil.rrule import _dateutil_rrule as target_func

if __name__ == '__main__':
    traced = pysnooper.snoop(depth=2, color=False)(target_func)
    traced(rule_str='RRULE:FREQ=MONTHLY;BYDAY=MO,FR;BYSETPOS=-1\rUNTIL=21T000000')
```

### Traceback
```text
Traceback (most recent call last):
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 245, in _run_loop
    _call_with_timeout_and_trace(
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 69, in _call_with_timeout_and_trace
    return func(**args)
           ^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\experiments\run_oss_fuzz.py", line 117, in _dateutil_rrule
    r = dateutil.rrule.rrulestr(rule_str)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\dateutil\rrule.py", line 1747, in __call__
    return self._parse_rfc(s, **kwargs)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\dateutil\rrule.py", line 1722, in _parse_rfc
    rset.rrule(self._parse_rfc_rrule(value, dtstart=dtstart,
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\dateutil\rrule.py", line 1573, in _parse_rfc_rrule
    return rrule(dtstart=dtstart, cache=cache, **rrkwargs)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: rrule.__init__() missing 1 required positional argument: 'freq'
```

### Dynamic Variable Trace (PySnooper)
```text
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
Starting var:.. call_kwargs = {'rule_str': 'RRULE:FREQ=MONTHLY;BYDAY=MO,FR;BYSETPOS=-1\rUNTIL=21T000000'}
Starting var:.. func = <function _dateutil_rrule at 0x0000017539FE0720>
14:46:47.970752 call       160     def _runner(**call_kwargs: Any) -> Any:
14:46:47.971804 line       161         return func(**call_kwargs)
    Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\experiments\run_oss_fuzz.py
    Starting var:.. rule_str = 'RRULE:FREQ=MONTHLY;BYDAY=MO,FR;BYSETPOS=-1\rUNTIL=21T000000'
    14:46:47.971804 call       116 def _dateutil_rrule(rule_str: str) -> Any:
    14:46:47.971804 line       117     r = dateutil.rrule.rrulestr(rule_str)
    14:46:47.971804 exception  117     r = dateutil.rrule.rrulestr(rule_str)
    Exception:..... TypeError: rrule.__init__() missing 1 required positional argument: 'freq'
    Call ended by exception
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
14:46:47.971804 exception  161         return func(**call_kwargs)
Exception:..... TypeError: rrule.__init__() missing 1 required positional argument: 'freq'
Call ended by exception
Elapsed time: 00:00:00.001052
```
