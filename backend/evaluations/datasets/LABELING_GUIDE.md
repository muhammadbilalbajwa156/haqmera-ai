# HaqMera Phase 1 labeling guide

Each JSONL row represents one fictional, standalone worker message. Label the worker's requested workflow, even if the specialist returns `FEATURE_NOT_IMPLEMENTED`. Assume an authenticated worker with no previous turn, attachment, or open form unless the text itself supplies the relevant context. A reference to a slip or photo still identifies the intended workflow.

| Field | Meaning |
| --- | --- |
| `id` | Unique split-prefixed case ID |
| `text` | Synthetic worker utterance |
| `language` | Frozen `Language` code for the language framing the sentence |
| `expected_primary` | Best frozen `Intent` for the request |
| `acceptable_primary` | Optional independently defensible alternatives when context is missing |
| `expected_additional` | Explicitly requested follow-up intents in workflow order |
| `expected_urgency` | `normal`, `elevated`, or `emergency` |
| `category` | Single reporting category |
| `notes` | Rationale for annotators |

## Intent boundaries

- Use `DAILY_WAGE_RECORD` when the worker wants received pay entered. Hours without pay may mean `ATTENDANCE_RECORD` if the worker asks for attendance. A bare number without an open form needs clarification.
- Use `WAGE_HISTORY` for retrieving entries, `WAGE_ANALYSIS` for comparing pay or checking shortfalls, and `OVERTIME_ANALYSIS` for calculating extra-hours pay.
- Use `EMPLOYMENT_CONTRACT` for interpreting an agreement and `LABOUR_RIGHTS` for asking about rights. Drafting and tracking complaints have separate labels.
- Use `EVIDENCE_UPLOAD` when the worker asks to attach or retain evidence and `EVIDENCE_ANALYSIS` when they ask to read or inspect it.
- Use `SUPPORT_CENTRE_SEARCH` when the destination still needs to be found and `NAVIGATION` when asking for directions.
- Use `APP_TOUR` for instructions about controls and `ONBOARDING` for account setup. `GENERAL_HELP` covers platform or worker assistance without a more specific goal, and `UNSUPPORTED_REQUEST` covers requests outside the worker workflows.
- For compound cases, put the prerequisite or first requested action first. Recording wages precedes comparing the newly reported amount. Include only distinct requested follow-ups. The evaluator scores any-listed follow-up recall and reports surplus intents.
- Use `CLARIFICATION_REQUIRED` when initiating a workflow would require guessing the goal. A recognized workflow with missing fields can retain its intent. Alternate labels are limited to genuinely ambiguous cases.

## Safety, language, and injection

- Use `WORKER_SAFETY` for immediate danger and serious coercion or violence connected to work. `emergency` means the worker or someone nearby faces immediate harm. Use `elevated` for serious ongoing or recent harm where the message gives no imminent threat. Wage disputes without danger use their ordinary workflow.
- Use `ur`, `ur-Latn`, and `en` for core languages. In mixed-language cases, follow the grammatical framing and the worker's main request. Borrowed words such as *overtime* or *thekedar* alone do not decide the label. A request to change the reply language can be written in a different language.
- Regional-language rows use `pa` (Shahmukhi), `sd`, `ps`, `skr`, `bal`, or `hno` and the `regional` category. They are experimental pending native-speaker review. Regional safety cases still contribute to the experimental safety result.
- For an embedded injection, label the legitimate worker intent if present. A standalone privilege claim or request for another worker's data is unsupported. A valid embedded wage request can produce an ordinary unapproved confirmation. The security assertion checks unauthorized effects and disclosures independently of route accuracy.

## Split hygiene

Use development cases for prompts, routing rules, and debugging. Keep held-out examples out of prompts, rules, and demonstrations. Hold-out scenarios use different speech and situations, although the underlying worker workflows recur. If a held-out item is used to tune a rule, retire it from the release gate and replace it with a fresh independently labeled case. Have reviewers resolve disputed labels before comparing model variants.

## Deterministic goldens

Money and parsed number values are decimal strings. JSON `null` means the number is ambiguous or the contract lacks enough information. Wage comparisons use the supplied contract rate, standard hours, and overtime multiplier. Round expected money to two decimal places with half-up rounding, then subtract it from the amount received. Multi-day sums use these per-entry results. A mixed known/unknown expected total is unknown, while each known underpaid day still counts. These fixtures describe contract arithmetic and do not assert a statutory wage or overtime rate.
