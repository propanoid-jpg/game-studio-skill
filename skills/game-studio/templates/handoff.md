# Handoff template

Write as `handoff.txt` in the evidence folder (or the plan's handoff location). Plain, factual,
numbers exact. Claims must be checkable from the listed paths.
For WORKTREE assignments include the full final commit ID first in the summary, branch,
changed paths and any pending edits. List worktree-relative evidence files.

```text
<TASK NAME> - <ROLE> - HANDOFF <YYYY-MM-DD>
Status: READY (awaiting batch verification) | COMPLETE | PARTIAL (paused/stopped) | BLOCKED (<blocker, owner>)
Evidence: <evidence folder>; index/README if any.
Constraints honoured: <e.g. headless only, max N runs, not the slot owner, no format change>

CHANGES
- <path>: <what changed and why, one line each>
- Tests changed: <path>: <stale -> current behaviour | de-flaked | bounded>, dated comment, no coverage removed.
- Docs updated: <path>: <section>
- Vault lookup: <pages consulted | "vault does not answer: <question>" | "no vault configured">
- Vault gap for the keeper: <question or page to update | none>

DECISIONS
- <decision> - reason: <why>; alternatives rejected: <each one you weighed, or none>.

RESULTS
- READY only: <verification task ID, changed inputs, pending task/check numbers, existing evidence and mandatory gates completed>. Omit unrun result sections. Pending batch checks stay open without a failure or finding.
- Verification summary per affected check: <number, changed inputs, verified or unverified, exit status, exact proof path, reused or newly captured. Summarise any gap and next owner>
- Tests: <command> -> <N pass / M fail / K timeout>; results file: <path>. Logs grep clean: yes/no.
- Corpus: <area>: <seeds> seeds, <invalid> invalid, <fallback> fallbacks, max <t> s, showcase hash stable: yes/no.
- Visual: <criteria set> before <x/y> -> final <x/y> at <resolutions>; nothing loosened; iterations <paths>.
- Manual review: <what was looked at in the actual images, as a player, and what it shows>.
- Balance/other tables: <before -> after, with the before-data source>.
- Images to open first: <3-6 paths>.
- Evidence pruned: yes/no; folder size <N>; kept: <handoff, criteria, references, boards, ...>.

NOT DONE / LIMITS
- <unverified work, its assigned verification task, resume point or finding as applicable>

FINDINGS (gaps and defects I did not fix; each one is already in the ledger on its scope row)
1. [S0|S1|S2|S3] ledger finding <id>, row <key>: <finding> - evidence: <path, seed, command, log line>.

NEXT
- Remaining validation: <exact checks/criteria/evidence; settled design or unresolved root cause>.
- Next model: <runtime-valid model and current chunk complexity reason>.
- Next owner: <role and task>.
- Resume point (if PARTIAL): <exact next step, files mid-edit>.
```
