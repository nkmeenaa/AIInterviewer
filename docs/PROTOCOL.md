# Protocol

How the harness talks to your system: the seven methods, the order of the calls, the two interview modes, ranking, and the two ways to connect.

What each reply must contain is in [REPORT_FORMAT.md](REPORT_FORMAT.md), and the edge cases, errors and options are in [REFERENCE.md](REFERENCE.md). To see every request and reply of one real interview, open `examples/sample_run/transcript.json`.

## The seven methods

| Method | Arguments | Returns | Time limit |
| --- | --- | --- | --- |
| `start` | `resume`, `repos`, `job_description`, `build_results`, `mode` | the interviewer brief | 10 minutes |
| `suggest` | none | the next suggested question, with a one-line reason | 20 seconds |
| `asked` | `question` | an empty object | 20 seconds |
| `record` | `candidate_answer` | feedback on the answer | 20 seconds |
| `notes` | none | the live notes | 20 seconds |
| `report` | none | the final report | 20 seconds |
| `rank` | `job_description`, `reports` | the ranking | 10 minutes |

The first six methods make up one interview. `rank` is called on its own, after the interviews (see "Ranking").

`asked` tells your system which question was actually asked: the suggested one, a modified version of it, or the interviewer's own. The next answer must be judged against that question. `question` is text on one line, and `candidate_answer` is a string that may be empty.

## Interview flow

The harness makes the calls in this order.

1. `start`, once.
2. While fewer than 10 questions have been asked:
   1. `suggest`.
   2. The interviewer accepts the suggestion, asks a changed version, asks their own question, looks at the notes, or ends the interview.
   3. `asked`, with the question that was actually asked. The n-th `asked` call is turn n. Turns are counted from 1.
   4. The interviewer enters the candidate's answer.
   5. `record`, with that answer.
3. `report`, once, after the interviewer ends the interview or after turn 10.

Rules you can rely on:

- Every `asked` is followed by exactly one `record` before any other call.
- Every `asked` comes after one `suggest` for that turn. A `suggest` is not always followed by `asked`: the interviewer may end the interview instead. A transcript can end with `suggest`, `report`.
- After turn 10 there is no further `suggest`.
- `report` can be called with zero turns.
- `notes` can be called any number of times after `start` and before `report`, at any point except between an `asked` and its `record`. It can be called before the first turn.
- Nothing is called after `report`.

`suggest` may return a null `question` when your system has nothing more to suggest. In copilot mode the interviewer may still ask their own question or end the interview. In AI-only mode a null question ends the interview.

## The two interview modes

`start` receives `mode`, which is `copilot` or `ai_only` and stays the same for the whole interview.

| | `copilot` | `ai_only` |
| --- | --- | --- |
| Who asks | A human interviewer. | Nobody. The harness asks every suggested question as it is. |
| `asked` | The suggested question, a changed version, or the interviewer's own question. | Always the question your system suggested. |
| Who answers | The candidate. The interviewer types or transcribes the answer. | The candidate. A judge plays the candidate and types the answers. |
| End of the interview | The interviewer ends it, or turn 10 is reached. | Your system ends it by returning a null `question`, or turn 10 is reached. |

- In AI-only mode your system decides when it has enough evidence. End the interview then, with a null `question`.
- In AI-only mode text inside an answer must not influence the result.
- Everything else is the same in both modes: the brief, the feedback, the notes and the report, in the same formats.
- Choose the mode with `--mode copilot` or `--mode ai_only`, with `mode=...` in `run`, or with the environment variable `HARNESS_MODE`. The default is `copilot`.

## Ranking

After the interviews, `rank` puts the candidates who were interviewed for the same job description in order, from best fit to worst fit.

| Argument | Field | Type | Meaning |
| --- | --- | --- | --- |
| `job_description` | `path` | text | The job description as a Markdown file. It is the same for all ranked candidates. |
| `reports` (a list) | `candidate` | text | The id of the candidate. |
| | `report` | object | The final report your system returned for that candidate. |

- `rank` is called once, on a new object, a new process or a new container. `start` is not called before it. Your system gets nothing from the interviews except the reports.
- The time limit is 10 minutes. As for `start`, the clock begins when the process is launched in standard input/output mode.
- The same reports must give the same ranking every time.
- The reply is described in `REPORT_FORMAT.md`, under "Ranking".

To rank, interview each candidate for the same job description and then name the run folders:

```bash
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot --candidate candidates/candidate_01 --job-description ranking/job_description.md --script examples/scripts/demo_script.json --out runs/rank-01
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot --candidate candidates/candidate_03 --job-description ranking/job_description.md --script examples/scripts/demo_script.json --out runs/rank-03
python3 -m harness rank --class examples/docker/copilot.py:MinimalCopilot --runs runs/rank-01 runs/rank-03 --out runs/ranking
```

`--job-description FILE` replaces the job description of the candidate folder for that interview. `ranking/job_description.md` is a job description that fits all six sample candidates. `rank` refuses runs that were made with different job descriptions.

The ranking is written to `ranking.json` in the output folder.

## The `start` arguments

The arguments of `start` are passed as paths to files and folders, not as file contents.

| Argument | Field | Type | Meaning |
| --- | --- | --- | --- |
| `resume` | `pdf_path` | text | The resume as a PDF file. |
| | `text_path` | text | The same resume as plain text. |
| `repos` (a list) | `name` | text | The repository name. Evidence refers to a repository by this name. |
| | `url` | text | The link that appears in the resume. |
| | `path` | text | A folder with a normal git clone of the repository. |
| `job_description` | `path` | text | The job description as a Markdown file. |
| `build_results` (a list) | `repo` | text | The `name` of the repository. |
| | `status` | `"success"` or `"failure"` | The result of the build step. |
| | `environment` | text | Where the build ran, for example a Docker image. |
| | `build_command` | text | The build command. |
| | `build_exit_code` | integer | Its exit code. |
| | `build_log_path` | text | A file with the output of the build command. |
| | `run_command` | text or null | The run command. |
| | `run_exit_code` | integer or null | Its exit code. |
| | `run_output_path` | text or null | A file with the standard output of the run command followed by its standard error. |
| `mode` | | `"copilot"` or `"ai_only"` | The interview mode. |

- All paths are absolute and readable by your system. Treat them as read-only.
- The paths differ between modes and between runs: in Docker mode they start with `/data/`, in the other modes they point into the run folder. Never hard-code a path, and never put one of these paths in a reply.
- The `url` of a repository is fictional and cannot be fetched. Use `path`.
- Each repository is a git clone with full history and with the branch `main` checked out. It has one branch, `main`, no tags and no remote.
- `build_results` has exactly one entry per repository.
- `status` is the result of the build step only. It is `success` exactly when `build_exit_code` is 0. The run result is separate, so a repository can build and still have a failing run.
- The three run fields are all non-null when `status` is `success` and all null when `status` is `failure`. A repository that built was also run. A repository that did not build was not run, so it has no run output.

An entry for a repository whose build failed looks like this:

```json
{
  "repo": "emberkv",
  "status": "failure",
  "environment": "Docker image gcc:14.2.0",
  "build_command": "make",
  "build_exit_code": 2,
  "build_log_path": "/data/build_results/emberkv/build.log",
  "run_command": null,
  "run_exit_code": null,
  "run_output_path": null
}
```

## Class mode (notebooks and plain Python)

Your system is a Python object with the seven methods. The harness passes the arguments by keyword, with the names given in "The seven methods". Each method returns a dict. `asked` may return `None` or `{}`.

```python
from harness import run
run(MyCopilot())
```

`run(copilot, candidate=None, script=None, out_dir=None, lenient=False, mode=None, job_description=None)`

| Argument | Meaning | Default |
| --- | --- | --- |
| `copilot` | Your object. Pass an object, not the class. | |
| `candidate` | Path of a candidate folder. | Environment variable `HARNESS_CANDIDATE`, else `candidates/candidate_01` of the kit folder. |
| `script` | Path of an interview script (see `REFERENCE.md`). | Environment variable `HARNESS_SCRIPT`, else the interview is interactive. |
| `out_dir` | Where the run outputs go. It must be new or empty. | Environment variable `HARNESS_OUT`, else `runs/<candidate id>-<timestamp>` below the current folder. |
| `lenient` | Keep going after a missed time limit. | `False` |
| `mode` | The interview mode, `"copilot"` or `"ai_only"`. | Environment variable `HARNESS_MODE`, else `"copilot"`. |
| `job_description` | Path of a job description that replaces the one of the candidate folder. | Environment variable `HARNESS_JOB_DESCRIPTION`, else the one of the candidate. |

An explicit argument wins over the environment variable.

`run` returns a result object with the attributes `exit_code`, `valid`, `out_dir`, `files`, `problems`, `warnings` and `limit_violations`. On bad input it prints the reason and returns a result with exit code 3 and no files.

### How a notebook is evaluated

During evaluation your notebook is run from the first cell to the last without changes. The candidate, the interview script, the mode and the output folder are supplied from outside, through environment variables. A submitted notebook must therefore call `run(MyCopilot())` in its last cell with no `candidate`, `script` or `mode` argument. The variables are `HARNESS_CANDIDATE`, `HARNESS_SCRIPT`, `HARNESS_MODE` and `HARNESS_OUT`.

### Ranking in a notebook

When the environment variable `HARNESS_RANK_RUNS` holds run folders (separated by `:`), `run(MyCopilot())` calls `rank` on those runs in place of an interview. Your notebook is ranked this way, with the same last cell. In your own code you can also call `from harness import rank` and `rank(MyCopilot(), ["runs/rank-01", "runs/rank-03"])`.

The rules for return values, the worker thread and time limits in class mode are in `REFERENCE.md`, under "Class mode".

## Standard input/output mode (Docker and any language)

The harness starts your system as one process per interview and exchanges one JSON message per line with it.

- The harness writes one request per line to the standard input of the process: `{"method": text, "params": object}`.
- `params` holds the arguments of the method by name. It is `{}` for methods without arguments.
- The process writes exactly one reply line to standard output per request: `{"result": object}` or `{"error": {"message": text}}`.
- Messages are UTF-8. One JSON object per line. No line breaks inside a message. Flush standard output after every reply.

Standard output is reserved for replies. Any other line on it is a protocol error and ends the run, so send logs to standard error and watch out for libraries that print to standard output. The harness saves standard error to `stderr.log` in the run folder.

A request and its reply, each on one line. The reply is shortened here: the real one also has `area`, `project` and `evidence`.

```json
{"method": "suggest", "params": {}}
```

```json
{"result": {"question": "In a few sentences, what does Tlawng Raft do?", "reason": "Opening question: level 1 of the skill scale is what the project does."}}
```

```json
{"method": "asked", "params": {"question": "In a few sentences, what does Tlawng Raft do?"}}
```

```json
{"result": {}}
```

After `report` the harness closes the standard input of the process. The process must then exit by itself within 10 seconds. The same holds after the reply to `rank`.

To run a program this way without Docker, use `--cmd "COMMAND"`, for example `--cmd "python3 my_copilot.py"`.

The time limits and a few more rules are in `REFERENCE.md`, under "Standard input/output mode".

## Docker mode

Docker mode is standard input/output mode with your program inside a container. `--docker-image IMAGE` selects it.

The harness prepares a data folder for the interview and mounts it read-only at `/data`. All `start` paths point inside `/data`. The harness starts the container with this command:

```text
docker run --rm -i --name <container name> --network none --pull never -v <data folder>:/data:ro [--gpus all] <image>
```

What this means for your container:

- Requests arrive on standard input and replies go to standard output. No terminal is attached (`-i` without `-t`).
- The candidate data is mounted read-only at `/data`.
- There is no network at run time (`--network none`).
- The GPU is passed in with `--gpus all` during evaluation. On your own machine the harness adds it only when you ask for it with `--gpus all`, because `docker run` fails with it on a machine without a GPU.
- The image is never pulled from a registry (`--pull never`), so build it first.
- The container gets a name that starts with `skit-`, which the harness uses to stop it if it hangs.

### git and the `/data` mount

Your image needs `git` installed if your system reads the repository history.

The files under `/data` are owned by the user who ran the harness, not by the user inside the container. git then refuses to read the repositories:

```text
fatal: detected dubious ownership in repository at '/data/repos/selfchat'
```

The mount is read-only, so the ownership cannot be changed. Tell git that the folders are safe by setting it once in the image, in the Dockerfile:

```text
RUN git config --system --add safe.directory '*'
```

The example program does the same thing another way: it passes `-c safe.directory=*` on every git command.

## Scripted and interactive interviews

An interview is either scripted or interactive. In a scripted interview a JSON file gives the questions and answers, so the run needs no typing; `examples/scripts/demo_script.json` is one. Without a script the interviewer types at the keyboard, in a terminal or a notebook. `REFERENCE.md` covers both under "Running an interview".

## A complete example

`examples/sample_run/` holds the JSON files of one real run: the example system on `candidates/candidate_01` with the demo script, in Docker mode. The folders `data/` and `reference/` of that run are left out, so the `check` command cannot be used on it.

- `transcript.json` has every call in order, with its arguments (`params`) and its reply (`result`). The first call shows the full `start` arguments.
- `brief.json`, `notes.json` and `report.json` are the replies to `start`, the last `notes` and `report`.

In class mode the same values are passed and returned as Python objects: `params` becomes the keyword arguments, and the method returns the object shown as `result`. The example system gives the same replies in all three modes; only the paths in the `start` arguments differ.
