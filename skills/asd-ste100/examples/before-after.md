# Original authoring examples

These examples illustrate structural reconstruction and review. They are independently authored and **not dictionary-verified** while the official dataset is unavailable. Neither side is asserted to be fully Issue 9 compliant.

| Issue | Input | Candidate | Required review |
|---|---|---|---|
| Sequential instructions, 5.2 | Open the cover and read the number. | Open the cover. Read the number. | Confirm these actions are sequential, not simultaneous. Check each word's sense and forms. |
| Condition placement, 5.4 | Open the cover if the lamp is green. | If the lamp is green, open the cover. | Confirm the condition applies to opening the cover. |
| Known-agent passive, 3.6 | The service writes the file. The file is deleted by the service. | The service writes the file. The service deletes the file. | Preserve actor and action; verify technical terminology. |
| Complex auxiliary, 3.4 | The job may have failed. | No automatic candidate. | Find an equivalent permitted construction or report a meaning/conformity conflict. Do not assert that the job failed. |
| Technical authority, 1.8 | Refresh the frobnicator. | No automatic candidate. | Obtain the term's domain authority and eligible meaning before proposing approval or a replacement. |
| Ambiguous pronoun, GR-3 | Put the bracket beside the cover. Check it. | No automatic candidate. | Establish which item needs checking before replacing the pronoun. |

The final three examples deliberately stop rather than inventing information. A nonconforming input does not always contain enough information for a safe rewrite.

## Content preservation

Do not turn a recommendation into a command merely to obtain an imperative. Do not add a completeness check, a cause, a frequency claim, or a storage/security guarantee that the input did not state.

For example, "The client could be incompatible" does not justify "An incompatible client is the usual cause." The latter invents a causal and frequency claim.

## Simultaneous actions

"Hold the latch and turn the key at the same time" needs Rule 5.2's simultaneous-action review. Splitting it into two separate actions can change the operation. Shortening is subordinate to correctness.

## A passing linter is not enough

Check source senses, domain approval, relevant exceptions, and the relationship between the candidate and original. Record those decisions using the review template, then rerun the checker. An absent official dictionary remains a blocker.
