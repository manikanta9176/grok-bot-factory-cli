---
name: code-review
description: Review a proposed code change for correctness, security, regressions, and missing coverage.
---

# Code review

Use this workflow when asked to review a branch, pull request, or patch.

1. Read the repository instructions and inspect the entire diff.
2. Trace changed behavior through its callers and data boundaries.
3. Look for functional bugs, unsafe access, missing validation, and compatibility risks.
4. Report actionable findings first, ordered by severity.
5. Include a short explanation and the exact file and line for each finding.
6. If no findings are identified, state what was reviewed and what was not verified.

Do not edit files or approve, merge, or publish a change during a review unless separately requested.
