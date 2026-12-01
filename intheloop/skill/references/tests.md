# Tests, scenario coverage, traps, and browser checks

Read this at Step 4 after approval, before writing tests or code.

## Scenario markers and the manual list

`intheloop verify <change>` extracts every ADDED and MODIFIED scenario from the change's delta specs as `<requirement>/<scenario>`. Every scenario must be covered in one of two ways:

1. **Automated test marker** — a comment in a test file under `tests/` (or `test/`):

   ```js
   // scenario: Input/An empty field is refused
   test('empty field shows exact refusal', () => { ... });
   ```

   ```python
   # scenario: Export/Malformed line is reported
   def test_malformed_line():
       ...
   ```

   Markers count as automated **only when the test command exits 0**. Every assertion in your tests must trace to a requirement or scenario.

2. **Manual checklist entry** in `tests/manual.md` — for timing, focus, layout, or visual interaction that automated tests cannot check reliably:

   ```markdown
   - Theme/Toggle has focus ring: tab to the toggle and confirm the focus outline is visible
   - Layout/Works at 375 px: resize viewport to 375 px wide and confirm no horizontal overflow
   ```

   Matching ignores case, surrounding spaces, and markdown emphasis (`**`, `_`, backticks).

## Failure cases to cover in specs and tests

- **Three distinct failure outcomes:** nothing found vs target does not exist vs network/request error — each with its own message.
- **Malformed input:** stray spaces, uppercase, other scripts, empty input.
- **Parallel independent requests** rather than sequential waits.
- **Pending and repeat submits:** loading state shown, second submit replaces or cancels the first.
- **Narrow viewports:** 375 px wide with wrapping instead of overflow.

## Known test traps (from real trials)

- **Substring matches on URLs and query parameters:** `url.includes('type=A')` also matches `type=AAAA`. Always parse the URL (`new URL(u).searchParams.get('type') === 'A'` or `urllib.parse.parse_qs`).
- **Testing what the spec doesn't say:** every assertion must trace to a requirement or scenario. Drop invented assertions or update the spec via re-approval.
- **Blaming the code before rereading the spec:** when a test fails, check the failing assertion against the spec wording first; fix the test if the test misread the spec.
- **Disabled submit buttons:** disabling a `<button type="submit">` also blocks submitting the form with Enter.

## Browser checks

When the harness provides a browser tool, use it to exercise a web page's UI, layout, focus, and live interaction scenarios (such as checking 375 px width or visual focus rings). Anything verified in the browser that is not also covered by an automated test run by `intheloop verify` **must still be listed in `tests/manual.md`** so the user can check it too.
