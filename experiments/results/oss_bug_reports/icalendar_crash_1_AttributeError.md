## Bug Report: Unhandled `AttributeError` in `_icalendar_parse`

### Summary
During hybrid fuzzing with **PyConFuzz**, an unhandled `AttributeError` was triggered in `_icalendar_parse` at `tzp.py:121 in cache_timezone_component`.

### Environment
- **Target**: `icalendar` (`7.3.3`)
- **Python**: `3.11.4`
- **OS**: `Windows 10`
- **Discovery Mode / Seed Source**: `mutated:mutated:corpus_init` (iteration #35, 0.095s)

### Minimal Reproducer
```python
"""PyConFuzz 自动生成的最小缺陷复现脚本。"""

import pysnooper
from icalendar import _icalendar_parse as target_func

if __name__ == '__main__':
    traced = pysnooper.snoop(depth=2, color=False)(target_func)
    traced(ical_text='BEGIN:\nTZID:d\nEND:VTIMEZONE')
```

### Traceback
```text
Traceback (most recent call last):
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 245, in _run_loop
    _call_with_timeout_and_trace(
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 69, in _call_with_timeout_and_trace
    return func(**args)
           ^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\experiments\run_oss_fuzz.py", line 129, in _icalendar_parse
    return icalendar.Calendar.from_ical(ical_text)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\icalendar\cal\calendar.py", line 127, in from_ical
    "Calendar | list[Calendar]", super().from_ical(st, multiple=multiple)
                                 ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\icalendar\cal\component.py", line 566, in from_ical
    components = parser.parse()
                 ^^^^^^^^^^^^^^
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\icalendar\parser\ical\component.py", line 138, in parse
    self.parse_content_lines()
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\icalendar\parser\ical\component.py", line 157, in parse_content_lines
    self.handle_end_component(vals)
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\icalendar\parser\ical\component.py", line 127, in handle_end_component
    tzp.cache_timezone_component(component)
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\.venv\Lib\site-packages\icalendar\timezone\tzp.py", line 121, in cache_timezone_component
    self.__tz_cache[_id] = timezone_component.to_tz(self, lookup_tzid=False)
                           ^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'VTIMEZ8NE' object has no attribute 'to_tz'
```

### Dynamic Variable Trace (PySnooper)
```text
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
Starting var:.. call_kwargs = {'ical_text': 'BEGIN:\nTZID:d\nEND:VTIMEZONE'}
Starting var:.. func = <function _icalendar_parse at 0x0000017539FE0860>
14:46:50.348478 call       160     def _runner(**call_kwargs: Any) -> Any:
14:46:50.348478 line       161         return func(**call_kwargs)
    Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\experiments\run_oss_fuzz.py
    Starting var:.. ical_text = 'BEGIN:\nTZID:d\nEND:VTIMEZONE'
    14:46:50.348478 call       128 def _icalendar_parse(ical_text: str) -> Any:
    14:46:50.348478 line       129     return icalendar.Calendar.from_ical(ical_text)
    14:46:50.348478 exception  129     return icalendar.Calendar.from_ical(ical_text)
    Exception:..... AttributeError: '' object has no attribute 'to_tz'
    Call ended by exception
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
14:46:50.349477 exception  161         return func(**call_kwargs)
Exception:..... AttributeError: '' object has no attribute 'to_tz'
Call ended by exception
Elapsed time: 00:00:00.000999
```
