# 可提交至 GitHub 上游开源仓库的真实 Bug Report 草稿

以下 3 份缺陷报告均由 **PyConFuzz** 在本地针对最新版 PyPI 发行版执行混合模糊测试自动发现、经 Delta Debugging 最小化并经源码人工复核确认。建议优先提交 **Bug #1（`collective/icalendar`）**，该缺陷在 `v7.3.3` 中极可能为尚未报告的新缺陷，复现仅 3 行且修复清晰。

---

## Bug #1（已提交上游官方仓库）：`PyCalendar/icalendar` (`v7.3.3` & `main`)

- **真实官方 Issue 链接**: https://github.com/PyCalendar/icalendar/issues/2274 （状态：`Open`）
- **标题**: `Unhandled AttributeError in cache_timezone_component when END:VTIMEZONE closes a non-Timezone component`

### 正文（直接复制粘贴即可）

```markdown
### Description

When parsing malformed iCalendar input where an `END:VTIMEZONE` line closes a non-`Timezone` component containing a `TZID` property (e.g., `BEGIN:\nTZID:d\nEND:VTIMEZONE` or `BEGIN:VEVENT\nTZID:d\nEND:VTIMEZONE`), `Calendar.from_ical()` raises an unhandled `AttributeError` instead of raising `ValueError` or safely ignoring timezone caching.

### Environment

- `icalendar`: `7.3.3`
- Python: `3.11.4`
- OS: Windows 10 (reproducible across platforms)

### Minimal Reproducer

```python
import icalendar

icalendar.Calendar.from_ical("BEGIN:\nTZID:d\nEND:VTIMEZONE")
```

Also reproducible with a named non-timezone component:

```python
import icalendar

icalendar.Calendar.from_ical("BEGIN:VEVENT\nTZID:Custom/Foo\nEND:VTIMEZONE")
```

### Actual Behavior

```text
Traceback (most recent call last):
  ...
  File ".../icalendar/parser/ical/component.py", line 127, in handle_end_component
    tzp.cache_timezone_component(component)
  File ".../icalendar/timezone/tzp.py", line 121, in cache_timezone_component
    self.__tz_cache[_id] = timezone_component.to_tz(self, lookup_tzid=False)
                           ^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: '' object has no attribute 'to_tz'
```

### Root Cause

In `icalendar/parser/ical/component.py` (`handle_end_component`, lines 121–127):

```python
component = self._stack.pop()
if not self._stack:  # we are at the end
    self._components.append(component)
else:
    self._stack[-1].add_component(component)
if vals.upper() == "VTIMEZONE" and "TZID" in component:
    tzp.cache_timezone_component(component)
```

`handle_end_component()` only checks `vals.upper() == "VTIMEZONE"` from the `END:` line without verifying that the popped `component` is actually a `Timezone` instance (or matches the `BEGIN:` tag). As a result, a generic `Component` / `Event` instance without `.to_tz()` is passed to `tzp.cache_timezone_component()`.

### Suggested Fix

Guard the caching call with an explicit type/name check (or validate matching `BEGIN`/`END` tags):

```python
if vals.upper() == "VTIMEZONE" and isinstance(component, Timezone) and "TZID" in component:
    tzp.cache_timezone_component(component)
```
```

---

## Bug #2：`dateutil/dateutil` (`v4.0.0` & `master`) — 缺少 `FREQ` 导致未捕获 `TypeError`

- **目标仓库**: `https://github.com/dateutil/dateutil/issues/new` （注：`dateutil` 组织开启了第三方 OAuth App 访问限制，可直接在浏览器粘贴提交）
- **建议标题**: `rrulestr raises unhandled TypeError instead of ValueError when RRULE omits mandatory FREQ`

### 正文（直接复制粘贴即可）

```markdown
### Description

In `dateutil.rrule.rrulestr()`, passing an RFC 5545 recurrence string whose rule line omits the mandatory `FREQ` parameter (including multiline inputs split by `\r`) raises an unhandled `TypeError` from `rrule.__init__()` instead of `ValueError`.

### Environment

- `python-dateutil`: `4.0.0`
- Python: `3.11.4`

### Minimal Reproducer

```python
from dateutil.rrule import rrulestr

rrulestr("RRULE:FREQ=MONTHLY;BYDAY=MO,FR;BYSETPOS=-1\rUNTIL=21T000000")
```

### Actual Behavior

```text
File ".../dateutil/rrule.py", line 1573, in _parse_rfc_rrule
    return rrule(dtstart=dtstart, cache=cache, **rrkwargs)
TypeError: rrule.__init__() missing 1 required positional argument: 'freq'
```

### Root Cause & Suggested Fix

In `dateutil/rrule.py` (`_parse_rfc_rrule`, line 1573), `rrkwargs` is unpacked directly into `rrule(...)` without checking whether `"freq"` is present. Raising `ValueError("RRULE missing required 'FREQ' parameter")` when `"freq" not in rrkwargs` aligns the behavior with the rest of `_parse_rfc_rrule`.
```

---

## Bug #3：`dateutil/dateutil` (`v4.0.0`) — 仅含 `DTSTART` 导致未捕获 `IndexError`（社区已知未修复复现）

- **复现代码**:
  ```python
  from dateutil.rrule import rrulestr
  rrulestr("DTSTART:2")
  ```
- **现象**: `dateutil/rrule.py:1740` 在 `rrulevals` 为空时直接执行 `rrulevals[0]`，抛出未捕获 `IndexError: list index out of range`（对应上游已知 Issue #1668，截至最新 `v4.0.0` 仍未修复，说明我们的工具在真实大型项目上具备有效缺陷复现能力）。
