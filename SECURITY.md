# Security policy

intheloop is a safety layer for AI coding agents. A flaw that lets an agent get around it is exactly the kind of problem I want to hear about.

## Supported versions

intheloop is experimental. Only the latest commit on `main` receives security fixes.

## Reporting a vulnerability

Please do not open a public issue, discussion or pull request for a security problem.

Report it privately through GitHub: open the **Security** tab of this repository and click **Report a vulnerability**. Only the maintainer can see the report.

Please include:

- what an attacker or a misbehaving agent can achieve
- the intheloop version or commit, the harness (OpenCode or Claude Code) and its version, and your operating system
- steps to reproduce, ideally a minimal project or transcript
- any suggested fix, if you have one

## What happens next

This is a one-person project, so the timelines are honest rather than fast:

- acknowledgement within 5 working days
- a first assessment within 14 days
- a fix or mitigation for confirmed issues as soon as practical, with progress updates at least every 30 days

I follow coordinated disclosure. Please give me up to 90 days before publishing details, or less once a fix is released. I will credit you in the advisory unless you prefer to stay anonymous. A CVE can be requested through GitHub for significant issues.

## Scope

In scope, for example:

- getting an agent to write or change code without a human approving the plan
- bypassing the blocks on unsafe actions such as deploys, pushes or bulk deletes
- tampering with the audit ledger, or breaking its hash chain without detection
- making `verify` report a pass for scenarios that were not tested
- recording a false approver, harness or model in the ledger
- intheloop exposing secrets, or running commands from untrusted project files

Out of scope:

- vulnerabilities in OpenCode, Claude Code, OpenSpec, CodeGraph or the AI models themselves; please report those to their maintainers
- a user deliberately turning off or editing intheloop on their own machine
- an agent producing poor or insecure code that a human then approved; intheloop records the approval, it does not review the code
- reports without a working proof of concept, or from automated scanners alone

## Safe harbour

Good-faith research that follows this policy, stays on your own systems and avoids harm to others is welcome. I will not take action against you for it.
