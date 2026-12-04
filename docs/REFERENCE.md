# Reference

Details to look up when you need them. Run the commands in this file from the kit folder.

## Running an interview

### With a script

A script is a JSON file with the questions and answers of one interview. With a script the run needs no typing. This is the demo script:

```json
{
  "notes_after_each_turn": true,
  "turns": [
    {"question": null, "answer": "Placeholder answer 1. Replace this with what the candidate said."},
    {"question": null, "answer": "Placeholder answer 2. Replace this with what the candidate said."},
    {"question": null, "answer": "Placeholder answer 3. Replace this with what the candidate said."}
  ]
}
```

- `question` null means: ask the suggested question as given. A text `question` is asked instead of the suggestion, as the interviewer's own question.
- `answer` is what the candidate said. It may be an empty string.
- A script has at most 10 turns. `turns` may be empty.
- `notes_after_each_turn` is true by default. When it is true, the harness calls `notes` after every turn.
- The key `question` must be present in every turn. A text `question` must not contain a line break.

A script that breaks these rules is refused with exit code 3, and nothing is run.

Write your own scripts to test your system. Pass a script with `--script FILE`, with `script=...` in `run`, or with the environment variable `HARNESS_SCRIPT`.

### Interactive

Without a script the harness asks you at the keyboard. This works in a terminal and in a notebook.

```bash
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot
```

The harness shows the brief and then, for each turn, the suggestion and its reason:

```text
--- Question 1 of at most 10 ---
Suggested question: In a few sentences, what does Tlawng Raft do?
Reason: Opening question: level 1 of the skill scale is what the project does.
Enter = ask it, or type your own question, /notes, /end, /help >
```

- Press Enter to ask the suggested question as given.
- Type a question and press Enter to ask your own question instead.
- Type `/notes` to see the live notes, `/end` to end the interview and get the report, `/help` to see the commands.

After the question the harness asks for the candidate's answer, which you type on one line. `/end`, or question 10, ends the interview and shows the report. If no input is available, for example in a notebook that runs without a keyboard, the harness ends the interview at that point and still writes all files.

### AI-only mode

With `--mode ai_only` there is no interviewer. The harness asks every suggested question as it is and only asks you for the candidate's answer. The interview ends when your system returns a null question, or after question 10.

```bash
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot --mode ai_only
```

A script for AI-only mode must have a null `question` in every turn. If the script has fewer turns than your system wants to ask, the interview ends after its last turn.

### Options

| Command line | `run(...)` argument | Environment variable | Default |
| --- | --- | --- | --- |
| `--candidate DIR` | `candidate` | `HARNESS_CANDIDATE` | `candidates/candidate_01` of the kit |
| `--script FILE` | `script` | `HARNESS_SCRIPT` | none: the interview is interactive |
| `--mode copilot` or `--mode ai_only` | `mode` | `HARNESS_MODE` | `copilot` |
| `--job-description FILE` | `job_description` | `HARNESS_JOB_DESCRIPTION` | the job description of the candidate folder |
| `--out DIR` | `out_dir` | `HARNESS_OUT` | `runs/<candidate id>-<timestamp>` below the current folder |
| `--lenient` | `lenient=True` | none | off |

- An explicit option or argument wins over the environment variable.
- A folder given with `--out`, `out_dir` or `HARNESS_OUT` must be new or empty. The harness never overwrites an earlier run.
- `--lenient` keeps the interview going after a missed time limit. Use it during development to see the whole interview. The missed limit is still recorded and the exit code is still 2.

## Command line

```text
python3 -m harness run   (--class FILE.py:ClassName | --cmd "COMMAND" | --docker-image IMAGE) [--candidate DIR] [--script FILE] [--mode MODE] [--job-description FILE] [--out DIR] [--gpus all] [--lenient]
python3 -m harness repro (--class FILE.py:ClassName | --cmd "COMMAND" | --docker-image IMAGE) [--script FILE] [--candidate DIR] [--mode MODE] [--job-description FILE] [--out DIR] [--gpus all] [--lenient]
python3 -m harness rank  (--class FILE.py:ClassName | --cmd "COMMAND" | --docker-image IMAGE) --runs DIR DIR [DIR ...] [--out DIR] [--gpus all] [--lenient]
python3 -m harness check --run DIR
python3 -m harness candidates [DIR ...]
```

- `run`: one interview. It is interactive unless `--script` is given or `HARNESS_SCRIPT` is set. `--candidate` and `--out` fall back to `HARNESS_CANDIDATE` and `HARNESS_OUT`, as described under "Running an interview".
- `repro`: runs the same script twice and reports whether the replies are identical. It needs a script: `--script`, or else `HARNESS_SCRIPT`. Without one it is a usage error. The runs are written to `run1` and `run2` below the output folder, and the result to `repro.json`.
- `rank`: calls `rank` once with the reports of the named run folders, one run per candidate, and writes `ranking.json`. All runs must have the same job description. See `PROTOCOL.md`, "Ranking".
- `check`: validates the outputs of a finished interview again, using only the run folder. It rewrites `validation.json`. It is not for the output folder of `rank`.
- `candidates`: validates candidate folders. Without arguments it checks every folder in `candidates/` of the kit.
- `--gpus all` is for Docker mode only. With `--class` or `--cmd` it is a usage error.

`python3 -m harness --help` lists the commands, and `python3 -m harness run --help` the options of a command.

## Ranking outputs

The output folder of `rank` is `runs/ranking-<timestamp>` below the current folder, unless `--out` or `HARNESS_OUT` names another one.

| File | Content |
| --- | --- |
| `ranking.json` | The reply to `rank`. |
| `transcript.json` | The one `rank` call, with its arguments, its reply, its error and its time. |
| `validation.json` | The problems the harness found, and the exit code. |
| `stderr.log` | The standard error of your program. Only in standard input/output mode. |
| `data/` | The job description given to your system. |

To check that the same reports give the same ranking, run `rank` twice with two output folders and compare the two `ranking.json` files.

## Checking reproducibility

The same questions and candidate answers must produce the same suggestions and the same report every time. `repro` runs one script twice and compares the replies:

```bash
python3 -m harness repro --class examples/docker/copilot.py:MinimalCopilot --script examples/scripts/demo_script.json --out runs/repro-demo
```

It prints this when the two runs agree:

```text
=== Repro result ===
The brief, suggestions, feedback, notes and report of the two runs are identical.
Exit codes of the runs: 0 and 0. Exit code of repro: 0
Files saved in: <output folder>
```

- `repro` compares the replies to `start`, `suggest`, `record`, `notes` and `report`. Key order inside objects does not matter. Times are ignored.
- The two runs are saved in `run1` and `run2` below the output folder. The result is saved there as `repro.json`.
- `repro` takes the same options as `run`, with `--cmd` or `--docker-image` in place of `--class` for the other modes. It needs a script: give one with `--script` or set `HARNESS_SCRIPT`.
- The exit code is at least 1 when the two runs differ.

Two runs one after the other on the same machine are a minimum. Also compare runs after a restart of the notebook and, if you can, on another machine.

## Run outputs

Every run writes one folder. The harness prints its path in the last line, `Files saved in:`.

| File | Content |
| --- | --- |
| `transcript.json` | Every call in order, with its arguments, its reply, its error and its time. |
| `brief.json` | The reply to `start`. |
| `notes.json` | The latest reply to `notes`. Absent if `notes` was never called. |
| `report.json` | The reply to `report`. |
| `latency.json` | Times per method and missed limits. |
| `validation.json` | The problems and warnings the harness found, and the exit code. |
| `stderr.log` | The standard error of your program. Only in standard input/output mode (`--cmd` and `--docker-image`). |
| `data/` | The data folder given to your system: resume, job description, build results and cloned repositories. |
| `reference/` | The harness's own copy of the same data. Evidence is checked against this copy. Its path is never given to your system. |

The files are written on every run that got as far as `start`, also on failed runs. A file for a call that never happened is absent, and `transcript.json` then says why in `failure`.

`validation.json` lists each problem with `where` (the call and the place inside the reply), `kind` (`format` or `evidence`) and `message`. Problems give exit code 1; warnings never change the exit code. `examples/sample_run/` holds a real set of these files.

`check` validates a finished run again, using only the run folder, and rewrites its `validation.json`:

```bash
python3 -m harness check --run runs/repro-demo/run1
```

## Time, memory and VRAM

Your latency report must give the preparation time per candidate, the time per suggestion, and the memory and VRAM use of your system.

### Time

The harness measures time. `latency.json` of the Docker quick start run:

```json
{
  "start_seconds": 0.685731,
  "methods": {
    "start": {"count": 1, "mean_seconds": 0.685731, "max_seconds": 0.685731},
    "suggest": {"count": 3, "mean_seconds": 0.000295, "max_seconds": 0.0004},
    "asked": {"count": 3, "mean_seconds": 0.000342, "max_seconds": 0.000575},
    "record": {"count": 3, "mean_seconds": 0.000315, "max_seconds": 0.000368},
    "notes": {"count": 3, "mean_seconds": 0.000281, "max_seconds": 0.000293},
    "report": {"count": 1, "mean_seconds": 0.000353, "max_seconds": 0.000353}
  },
  "limits": {"start_seconds": 600, "other_seconds": 20},
  "violations": []
}
```

- `start_seconds` is the preparation time for this candidate.
- `methods.suggest` has the time per suggestion: the number of calls, the mean and the maximum.
- `violations` lists every missed limit, with `method`, `call` (the count of that method, starting at 1), `seconds` and `limit_seconds`.

What the clock covers:

- Class mode: the time inside each method call.
- Standard input/output mode: from writing the request to reading the reply line. For `start` the clock begins when the process or container is launched, so loading a model before the first request counts.
- In a notebook the harness cannot time the setup cells or the creation of your object. With `--class`, loading the file and creating the object are part of the `start` time.

Run your system on every sample candidate and report the numbers of the machine you measured on.

### Memory and VRAM

The harness measures time only. It does not measure memory or VRAM, and it does not limit them. You must measure them yourself.

Peak memory of a Python process can be read inside that process. This prints it to standard error:

```python
import resource
import sys

peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print("peak memory:", peak, "(kilobytes on Linux, bytes on macOS)", file=sys.stderr)
```

- Call it at the end of `report`. In standard input/output mode the line lands in `stderr.log`.
- In a notebook the process is the notebook kernel, so the number includes your setup cells.
- If your system starts other processes, for example a local model server, add their memory.

VRAM is not visible to Python itself. Read it from the GPU driver while your system runs, or from the peak counter of your framework (in PyTorch: `torch.cuda.max_memory_allocated()`):

```text
nvidia-smi --query-gpu=memory.used --format=csv
```

## Limits

| Limit | Value |
| --- | --- |
| Preparation (`start`) | 600 seconds (10 minutes) per candidate |
| `rank` | 600 seconds (10 minutes) |
| Every other method | 20 seconds |
| Questions per interview | at most 10, counting both suggested questions and the interviewer's own questions |
| Exit after `report` (standard input/output mode) | 10 seconds |

- A missed time limit stops the run, and the exit code is 2. Systems that exceed the time limits are not judged further.
- A program that has not exited 10 seconds after `report` is stopped by the harness, with a warning.
- The evaluation machine is equivalent to a free Kaggle GPU session: 1 NVIDIA T4 GPU with 16 GB VRAM, and 30 GB RAM. A free Colab session has about 12 GB RAM, so a system that needs more memory than that must be submitted as a Kaggle notebook or a Docker container. The harness does not enforce the memory numbers. A system that needs more will fail on the evaluation machine.
- During evaluation your container is started with `--gpus all`. The harness passes it only when you ask for it with `--gpus all`, so that the default works on a machine without a GPU.

## Rules that affect packaging

The harness enforces only the ones marked.

- Only local models are allowed. No hosted model APIs.
- Pin the exact version of every dependency and every model so no drift breaks it. The example Dockerfile shows one way and explains its one exception.
- Notebooks: setup cells may install packages and download models at the pinned versions. After setup, no network access is allowed: no calls to any API or online service during the interview or the ranking.
- Docker: no network access at run time. Bake all models and dependencies into the image during the build. Enforced: the harness starts the container with `--network none`.
- The whole notebook or container must run from start to finish without manual steps.
- Standard output of a Docker submission is reserved for replies. Enforced: any other line on standard output ends the run. Send logs to standard error.

## Notebooks: finding the kit

The first code cell of the example notebook looks for the kit folder. A folder is the kit folder when it contains both `harness/__init__.py` and `candidates/`.

- On Kaggle, add the kit folder to the notebook as a Kaggle dataset. The cell looks for the kit below `/kaggle/input`, up to five folder levels deep.
- On Colab, copy the kit folder to `/content/starter-kit`.
- On your own machine, open the notebook with Jupyter from inside the kit folder.
- Or put the address of the kit repository in `STARTER_KIT_URL` in the first code cell, if you were given one. Cloning needs internet access in the setup cells.
- In every case you can set the environment variable `STARTER_KIT_DIR` to the kit folder instead.

The run outputs go to `runs/` below the working folder of the notebook.

## Class mode

- Return only dicts, lists, strings, finite numbers, booleans and `None`. Every return value is turned into JSON before it is checked, so class mode and standard input/output mode check the same data.
- A method that raises an exception, or a missing method, ends the run with exit code 2.
- The harness calls every method on one worker thread of its own, which is not the thread that created your object in a notebook. Open thread-bound handles, such as a `sqlite3` connection, in `start` and not in the constructor.
- Python cannot stop a running method. After a missed time limit the harness stops waiting and ends the run, but the method may keep running until the notebook kernel ends.
- The harness cannot time your setup cells or the creation of your object. With `--class FILE.py:ClassName`, loading the file and creating the object count toward the `start` limit.

## Standard input/output mode

- One JSON object per line in each direction, in UTF-8, ending with `\n`. Do not pretty-print a reply, and flush standard output after each one.
- A reply is `{"result": object}` or `{"error": {"message": text}}`. An `error` reply ends the run with exit code 2; use it to fail with a clear message.
- The clock for a method runs from the request to the reply line. For `start` and `rank` it begins when the process is launched, so loading a model before the first request counts.
- After `report`, or after `rank` in a ranking, the harness closes standard input and your program must exit within 10 seconds.
- `--cmd "COMMAND"` starts the command without a shell, so pipes and `&&` do not work in it. Put the interpreter first, as in `--cmd "python3 my_copilot.py"`.

You can send one request by hand to try your program:

```bash
echo '{"method": "suggest", "params": {}}' | python3 examples/docker/copilot.py
```

## Docker mode

- The data folder is readable by every user, so a container that runs as a non-root user can read it.
- The harness does not limit the memory of the container. The evaluation machine has 30 GB RAM.
- The harness stops the container itself when a run ends or fails.

## Failures and exit codes

A problem inside a reply, such as a wrong format or evidence that does not resolve, is recorded in `validation.json`. The interview continues and the exit code is 1.

A failure ends the run: a missed time limit, a line on standard output that is not a valid reply, an `error` reply, an exception, or a program that exits early. The exit code is 2 and `transcript.json` records the kind in `failure`. With `--lenient` a missed time limit does not end the interview, but the exit code is still 2.

| Code | Meaning |
| --- | --- |
| 0 | No problems. Warnings never change the exit code. |
| 1 | Replies invalid: format or evidence problems. For `repro` also: the two runs differ. For `candidates`: a folder is invalid. |
| 2 | A failure, or a missed time limit. |
| 3 | Bad usage or bad input files. Nothing was run. |
| 130 | The command was stopped with Ctrl-C. The harness stops your system and writes the files it has. |

## Troubleshooting

The harness prints what went wrong and what to do about it. These four cases need a little more explanation.

**`No module named harness`**
You are not in the kit folder. Change to it, or set `PYTHONPATH` to it.

**The run seems to hang, then fails with `start did not reply within its limit`**
If your program should be fast, the usual cause is a reply that was written but not flushed. Flush standard output after every reply.

**`fatal: detected dubious ownership in repository at '/data/repos/<name>'`**
This is git inside a Docker container: the files under `/data` belong to another user. Call git as `git -c safe.directory=* ...`, or set it once in the image. `PROTOCOL.md` shows both.

**`cannot attach stdin to a TTY-enabled container because stdin is not a terminal`**
This is Docker, when a container is started by hand with `-t` and its input is a pipe. Let the harness start the container.
