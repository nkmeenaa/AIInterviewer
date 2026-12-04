# Report format

What each method must return: the brief, the suggestion, the feedback, the notes, the final report and the ranking. How the methods are called, and what `start` receives, is in [PROTOCOL.md](PROTOCOL.md).

The harness checks that every reply has this format and that every piece of evidence points at something that exists. It tells you exactly what is wrong when a check fails. Whether a statement is true, whether the evidence supports it and whether a verdict is right are judged by people, after the run.

In the tables, "text" is a string with at least one visible character. Every object may carry extra fields, which the harness ignores.

## Evidence

Evidence is a list of evidence objects. Every reply uses it.

| `type` | Fields | Refers to |
| --- | --- | --- |
| `code` | `repo` text, `path` text, `start_line` integer, `end_line` integer | Lines of a file in a repository. |
| `commit` | `repo` text, `commit` text | A commit in a repository. |
| `build` | `repo` text, `quote` text (optional) | The build result of a repository. |
| `answer` | `turn` integer, `quote` text | The candidate's answer of one turn. |
| `resume` | `quote` text | The resume. |
| `job_description` | `quote` text | The job description. |

```json
{"type": "code", "repo": "tlawng-raft", "path": "README.md", "start_line": 1, "end_line": 3}
```

```json
{"type": "commit", "repo": "tlawng-raft", "commit": "5736559900fb341f11ff06d8d20437dc2bf963ff"}
```

```json
{"type": "build", "repo": "tlawng-raft", "quote": "> tlawng-raft@1.0.0 check"}
```

```json
{"type": "answer", "turn": 1, "quote": "Placeholder answer 1. Replace this with what the"}
```

```json
{"type": "resume", "quote": "- Built a 2D canvas game in plain JavaScript with no libraries, no build step and no image files."}
```

```json
{"type": "job_description", "quote": "- SQL: you can write queries with joins, grouping and subqueries against a relational database, and explain what a query returns."}
```

- `repo` is the `name` of a repository given to `start`.
- `code` cites lines of a file committed on the branch `main`. `path` is relative to the repository root, for example `src/main.py`. Line numbers start at 1 and both ends are included.
- `commit` is a commit id on `main`: the full id or at least its first 7 characters.
- A quote must be copied exactly from its source. Only differences in spaces and line breaks are ignored.
- `build` quotes the build log or the run output of the repository. Without a `quote` it refers to the build status as a whole.
- `answer` quotes the candidate's answer of that turn, so a brief cannot contain it.

Every statement in the brief must be backed by the code, and every score, note and verdict must cite the conversation moment and the code it is based on. The harness enforces a minimum of this (at least one evidence object where a table below says so) and prints a warning when repository or conversation evidence is missing. Your system is judged against the full rule.

## Brief (returned by `start`)

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `summary` | text | yes | A short brief for the interviewer in plain language. |
| `projects` | list of project objects | yes | The projects listed in the resume. |
| `plan` | list of plan objects | yes | The interview plan. May be empty. |

Project object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `name` | text | yes | The project name. |
| `repo` | text or null | yes | The `name` of the matching repository, or null. |
| `overview` | text | yes | What the project does and how it is built. |
| `relevance` | text | yes | How the project relates to the job description. |
| `build_status` | `"success"`, `"failure"` or `"unknown"` | yes | The build status of the repository. |
| `claims` | list of claim objects | yes | The claims the resume makes about the project. May be empty. |
| `statements` | list of statement objects | yes | Facts about the project for the interviewer. May be empty. |

Claim object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `claim` | text | yes | The claim. |
| `status` | `"verified"`, `"contradicted"` or `"unverifiable"` | yes | What the repository says about the claim. |
| `evidence` | evidence list | yes | May be empty only for `unverifiable`. |

Statement object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `text` | text | yes | The statement. |
| `evidence` | evidence list | yes | At least one object. |

Plan object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `area` | `"ownership"`, `"understanding"`, `"design_reasoning"` or `"job_fit"` | yes | One of the four areas of the skill scale. |
| `focus` | text | yes | What to ask about in this area. |

- Every project listed in the resume appears once, ordered by relevance to the job description, most relevant first. Ranking only sets the order: every project must still be verified.
- `repo` is null when a resume project has no repository, and `build_status` is then `unknown`. Otherwise `build_status` equals the `status` of that repository's build result.
- Each repository belongs to at most one project, and project names are unique.
- The plan covers the four areas within the 10-question limit.

## Suggestion (returned by `suggest`)

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `question` | text or null | yes | The next suggested question. Null means there is nothing more to suggest. |
| `reason` | text | yes | The one-line reason for the question. |
| `area` | `"ownership"`, `"understanding"`, `"design_reasoning"` or `"job_fit"` | no | The area the question belongs to. |
| `project` | text | no | The project the question is about. |
| `evidence` | evidence list | no | What the question is based on. |

`question` and `reason` are each on one line. One question at a time, about the project and the job only: no personal questions and no questions about protected attributes.

```json
{
  "question": "In a few sentences, what does Tlawng Raft do?",
  "reason": "Opening question: level 1 of the skill scale is what the project does.",
  "area": "understanding",
  "project": "Tlawng Raft",
  "evidence": [
    {"type": "commit", "repo": "tlawng-raft", "commit": "5736559900fb341f11ff06d8d20437dc2bf963ff"},
    {"type": "code", "repo": "tlawng-raft", "path": "README.md", "start_line": 1, "end_line": 3}
  ]
}
```

## Feedback (returned by `record`)

`asked` returns an empty object, `{}`. `record` receives `candidate_answer`, a string that may be empty, and returns:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `assessment` | text | yes | How the answer was, judged against the question that was actually asked. |
| `follow_up` | text or null | yes | A good follow-up question, or null. The key must be present. |
| `evidence` | evidence list | no | What the assessment is based on. |

```json
{
  "assessment": "Turn 1 is recorded. The answer has 10 word(s). This example does not judge answers.",
  "follow_up": null,
  "evidence": [{"type": "answer", "turn": 1, "quote": "Placeholder answer 1. Replace this with what the"}]
}
```

## Notes (returned by `notes`)

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `verified` | list of note objects | yes | What is verified so far. |
| `contradicted` | list of note objects | yes | What is contradicted so far. |
| `unclear` | list of note objects | yes | What is still unclear. |

Note object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `text` | text | yes | The note. |
| `evidence` | evidence list | yes | May be empty only under `unclear`. |

All three keys are always present, also before the first turn.

## Report (returned by `report`)

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `verdict` | `"Author"`, `"Not Author"` or `"Inconclusive"` | yes | The overall verdict. |
| `evidence` | evidence list | yes | The evidence behind the overall verdict. |
| `summary` | text | yes | A short summary for the interviewer. |
| `projects` | list of project verdict objects | yes | One verdict per project. |
| `skills` | object | yes | The keys `ownership`, `understanding` and `design_reasoning`. Each holds a skill object. |
| `job_fit` | list of job fit objects | yes | One entry per requirement of the job description. May be empty. |
| `heuristics` | list of heuristic objects | yes | Every heuristic number your system uses. May be empty. |

Project verdict object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `name` | text | yes | The project name. |
| `repo` | text or null | yes | The `name` of the matching repository, or null. |
| `verdict` | `"Author"`, `"Not Author"` or `"Inconclusive"` | yes | The verdict for this project. |
| `evidence` | evidence list | yes | The evidence behind it. |

Skill object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `level` | 1, 2, 3, 4 or null | yes | The level on the skill scale. |
| `evidence` | evidence list | yes | The evidence behind it. |

Job fit object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `requirement` | text | yes | One concrete requirement of the job description. |
| `level` | 1, 2, 3, 4 or null | yes | The level on the skill scale. |
| `evidence` | evidence list | yes | The evidence behind it. |

Heuristic object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `name` | text | yes | What the heuristic measures. |
| `raw_value` | number or text | yes | The raw signal value. |
| `threshold` | number or text | yes | The threshold it was compared with. |
| `verdict` | text | yes | What the heuristic concluded from the value, in free text. For example "single bulk commit". It is not one of the three verdict words. |
| `source` | text | yes | Where the threshold came from. |

- The top-level `verdict` answers "did the candidate build what they claim?". Your system decides it; each project also gets its own verdict. The projects are the same as in the brief.
- A verdict of `Author` or `Not Author`, and a level of 1 to 4, need at least one evidence object. `Inconclusive` and a null level may have none.
- When the evidence is not enough, say `Inconclusive`. Do not guess.
- A skill level describes the candidate across all projects. `job_fit` has one entry per concrete requirement in the job description.
- A null `level` means no level from 1 to 4 could be given: either the area was not covered well enough, or the candidate was asked and did not reach level 1. The `summary` should say which.
- Declare every heuristic number your system uses in `heuristics`, with the raw value, the threshold, the verdict and where the threshold came from.

The levels:

| Level | The candidate can |
| --- | --- |
| 1 | Describe **what** the project does |
| 2 | Explain **how** it works |
| 3 | Explain **why** each trade-off was made |
| 4 | **Extend or adapt** the project to new constraints |

In the formats the four areas are written `ownership`, `understanding`, `design_reasoning` and `job_fit`, and the verdicts `Author`, `Not Author` and `Inconclusive`, with exactly this spelling.

## Ranking (returned by `rank`)

`rank` receives the job description and the final reports of the candidates (see `PROTOCOL.md`, "Ranking").

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `ranking` | list of ranking objects | yes | The candidates from best fit to worst fit. The first entry is the best fit. |

Ranking object:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `candidate` | text | yes | The id of a candidate, as given in `reports`. |
| `reason` | text | yes | The one-line reason for this position. |

```json
{
  "ranking": [
    {"candidate": "candidate_03", "reason": "Format example only. Nothing is compared: the order given is kept."},
    {"candidate": "candidate_01", "reason": "Format example only. Nothing is compared: the order given is kept."}
  ]
}
```

- Every candidate given in `reports` appears exactly once, and `reason` is on one line.
- Rank on evidence: verified ownership and the job fit levels count most. Fluent answers, a longer resume or more projects must not move a candidate up.
- A candidate whose report is `Inconclusive` is not treated as `Not Author`. The reason should say where the uncertainty matters.
- The same reports give the same ranking every time.

## Examples

`examples/sample_run/` holds the real replies of the example system in one interview: `brief.json`, `notes.json`, `report.json`, and every `suggest` and `record` reply in `transcript.json`.
