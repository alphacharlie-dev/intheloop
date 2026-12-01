# The interview: real data and stated defaults

Read this at Step 2 before drafting the change. This page covers how to reach the stated defaults; `SKILL.md` covers drafting and the popup.

## The method

1. **Restate the request in one paragraph** in your own words so any misreading surfaces immediately.
2. **Gather real domain data before drafting.** Fetch actual API replies and read actual files — never rely on memory. Note every trap the real data reveals (missing fields, odd formats, status codes, quoting). Remember: before approval, only inspect; save fixtures under `tests/fixtures/` after approval.
3. **Turn every trap and open product decision into a stated default.**
   - Format each default plainly with its alternative, for example:
     - `Heading: "DNS lookup" (or say another)`
     - `No addresses: "<host> has no IPv4 address." (or say another)`
   - Include **at most 8** stated defaults, and include only choices that would change the visible result.
   - Never ask the user anything a reference, library, or real API reply can settle. Reserve defaults for product choices only the user can settle: exact wording, thresholds, scope lines, and handling of valid-looking but unexpected input.
4. **Check these categories** so nothing obvious is left silent:

   | Category | What to settle as a stated default |
   |---|---|
   | Inputs | Formats accepted, normalisation (spaces, case), quoting |
   | Outputs | Exact wording of every user-visible message |
   | Failure cases | Distinct messages for empty/not-found vs non-existent vs request/network failure |
   | Tricky data | Domain edge cases seen in the real replies |
   | Valid-looking bad input | Wrong value kind, non-ASCII/international form, extra path or query parts |
   | Platform & constraints | Language, dependencies, where it runs, what it must never do |
   | Look / output format | Narrow screen (375 px), wrapping, report layout, ordering |
   | Out of scope | What will explicitly not be built in this change |
