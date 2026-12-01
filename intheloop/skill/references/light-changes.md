# Light changes and follow-up changes

Read this at Step 2 for a small fix, a tweak to a single capability, or a follow-up change on a project that already has archived specs under `openspec/specs/`.

## The light form

For a small fix or a tweak to one capability, skip `design.md` and `tasks.md` unless steps are genuinely needed. Include only:

1. `openspec/changes/<change>/proposal.md` (`## Why` and `## What Changes`)
2. `openspec/changes/<change>/specs/<capability>/spec.md` (the spec delta)

Keep it tight and validate with `openspec validate <change> --strict`.

## Follow-up changes and MODIFIED requirements

When building on a project with existing specs in `openspec/specs/`:

1. **Check for pending changes first:** only one change should be in progress at a time. If an unapproved change already sits under `openspec/changes/`, name it to the user before starting another.
2. **Read the current spec** under `openspec/specs/<capability>/spec.md` before writing a delta.
3. **Restate full text in `## MODIFIED Requirements`:** OpenSpec replaces the whole requirement block on archive. A `MODIFIED` requirement MUST restate the entire requirement text AND **every scenario it keeps**, not just the new or edited lines — otherwise omitted scenarios are silently dropped when `intheloop archive` runs.
4. **Use `## ADDED Requirements`** for brand-new requirements and **`## REMOVED Requirements`** (with reason) only when retiring a requirement intentionally.
5. **Re-run `openspec validate <change> --strict`** before asking `Approve plan`.
