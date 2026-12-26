# memory/
Required: memory as it stood at the end of each simulated week.

Long-term memory lives in the `memory` table of `var/business.db` (code: `operator_agent/persistence/memory.py`). `var/` is not in git, so this folder holds read-only exports of that table.

| File | Taken | Rows |
|---|---|---|
| `memory_2026-12-26.jsonl` | 2026-12-26, after the Sim Hours market runs of that day | 7 (1 `told`, 6 `promised`) |

Each line is one entry: `scope` (customer, company or business), `subject` (for example `C-0045`), `key` (`told` = a fact the customer gave us, `promised` = a sentence where we said what we will do), `value`, `source` (which message it came from), `at` (UTC). `replaced_by` points to the newer entry that replaced it. `forgotten` is set when the words were wiped on request: the row stays, the value is gone.

Not yet: one snapshot per simulated week. The runs so far did not mark week ends, so this is one snapshot of everything up to the export.
