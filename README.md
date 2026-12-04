# Starter kit

This is the starter kit for the AI interviewer problem statement. Read the problem statement for challenge detail. 

## What is in the kit

| Path | What it is |
| --- | --- |
| `examples/` | A minimal example system, as a notebook and as a Docker container, a demo interview script, and the JSON files of one real run. | 
| `candidates/` | Six fabricated candidates: resume, repositories, job description and build results. | 
| `docs/` | The documents listed under "What to read next". |
| `harness/` | The harness: the text interface between the interviewer and your system. Python standard library only. | 
| `ranking/` | One job description that fits all six sample candidates, for ranking them. | 
| `schemas/` | JSON Schemas for every reply. | 

## What you do

1. Copy the example: `examples/notebook/minimal_copilot.ipynb` for a notebook submission, or `examples/docker/` for a Docker submission.
2. Replace the seven methods (`start`, `suggest`, `asked`, `record`, `notes`, `report`, `rank`) with your own system.
3. Run it on the sample candidates with the harness and read what the harness prints.

The example system is a format example only. 

## What the harness does

The harness runs one interview with your system, in copilot mode (with an interviewer) or in AI-only mode (without one). It calls the methods, checks the format of every reply, checks that every evidence object points at something that exists, and measures time.

**The harness is to validate the format of the system.**

No ground truth is provided for the sample candidates. How you test your system is part of the challenge. The final evaluation uses different candidates and repositories.

## Requirements

- Python 3.9 or newer.
- `git` on the PATH. The harness uses git to unpack the candidate repositories.
- Linux or macOS, which includes Kaggle and Colab. You can build your system on a Windows computer too: run the harness in Kaggle, in Colab, or in WSL. Running the harness directly in PowerShell or Command Prompt is not supported.
- Docker, only if you submit a Docker container.

Run the commands in this file from the kit folder. The commands use `python3`. If your machine calls it `python`, use that.

## Run the example

Each way below runs the example system on `candidates/candidate_01` with the demo script. The run prints the brief, three turns, the report and the harness result. The harness result must look like this:

```text
=== Harness result ===
No problems found in the replies.
The harness checks formats, evidence and time limits only. It does not score a system: a run without problems means the format is right, nothing more.
Exit code: 0
Files saved in: <run folder>
```

### Plain Python

Your system is a Python class with the seven methods:

```bash
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot --script examples/scripts/demo_script.json
```

### Kaggle notebook

1. Add the kit folder to the notebook as a Kaggle dataset.
2. Upload `examples/notebook/minimal_copilot.ipynb` to Kaggle as a new notebook.
3. Set the accelerator to a T4 GPU.
4. Run all cells.

### Google Colab notebook

1. Open `examples/notebook/minimal_copilot.ipynb` in Colab.
2. Copy the kit folder to `/content/starter-kit`.
3. Set the runtime type to a T4 GPU.
4. Run all cells.

### Docker

Build the example image from inside `examples/docker/`, then run it through the harness:

```bash
cd examples/docker
docker build -t submission .
cd ../..
python3 -m harness run --docker-image submission --script examples/scripts/demo_script.json
```

The first build downloads the pinned Python base image and installs git.

While you develop, you can skip the image and run the same program directly:

```bash
python3 -m harness run --cmd "python3 examples/docker/copilot.py" --script examples/scripts/demo_script.json
```

Without `--script` the interview is interactive: you type the questions and the answers yourself. To use another candidate, add `--candidate candidates/candidate_02`.

## The two modes and ranking

For AI-only mode, add `--mode ai_only` (the default is `--mode copilot`). There is no interviewer: every suggested question is asked as it is, you type only the candidate's answers, and your system ends the interview by suggesting no further question.

```bash
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot --mode ai_only
```

To rank, interview several candidates for the same job description and then rank the runs. `ranking/job_description.md` fits all six samples:

```bash
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot --candidate candidates/candidate_01 --job-description ranking/job_description.md --script examples/scripts/demo_script.json --out runs/rank-01
python3 -m harness run --class examples/docker/copilot.py:MinimalCopilot --candidate candidates/candidate_03 --job-description ranking/job_description.md --script examples/scripts/demo_script.json --out runs/rank-03
python3 -m harness rank --class examples/docker/copilot.py:MinimalCopilot --runs runs/rank-01 runs/rank-03 --out runs/ranking
```

## Limits

| Limit | Value |
| --- | --- |
| Preparation (`start`) | 10 minutes per candidate |
| Ranking (`rank`) | 10 minutes |
| Every other method | 20 seconds |
| Questions per interview | at most 10, counting both suggested questions and the interviewer's own questions |

The evaluation machine is equivalent to a free Kaggle GPU session: 1 NVIDIA T4 GPU with 16 GB VRAM, and 30 GB RAM.

## How submissions are run

You can submit in one of three forms. All three are judged the same way.

1. **Kaggle notebook:** a shared Kaggle notebook link, set to a T4 GPU or GPUs.
2. **Google Colab notebook:** a shared Colab notebook link, set to a T4 GPU.
3. **Docker container:** a Dockerfile in your repository.

### Notebooks

During evaluation your notebook is run from the first cell to the last without changes. The candidate, the interview script, the mode and the output folder are supplied from outside, through environment variables. The last cell of your notebook must therefore be exactly this, with your own class name:

```python
from harness import run
run(MyCopilot())
```

Do not pass a `candidate`, `script` or `mode` argument in that cell: it would override what is supplied from outside. The same cell is also used for the ranking, so your class needs a working `rank` method.

### Docker containers

The Dockerfile must be at the root of your repository. The example lives in `examples/docker/`, so copy `Dockerfile` and `copilot.py` to the root of your repository when you start from it. The image is built with this command:

```text
docker build -t submission .
```

The deliverables (repository, latency report, `RESEARCH.md`, `SOLUTION.md`) are listed in the problem statement.

## What to read next

| Document | Read it when |
| --- | --- |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | You write your seven methods: what each one receives, the order of the calls, the two interview modes, ranking, and how to connect. |
| [docs/REPORT_FORMAT.md](docs/REPORT_FORMAT.md) | You build your replies: the fields of the brief, suggestion, feedback, notes and report, and the evidence rules. |
| [docs/SAMPLES.md](docs/SAMPLES.md) | You look at the sample candidates or make your own. |
| [docs/REFERENCE.md](docs/REFERENCE.md) | You need a detail: options, run outputs, the latency report, exit codes, errors, troubleshooting. |
| `examples/sample_run/` | You want to see real replies: every request and reply of one interview. |



'''
To run your main.py system interactively so you can type answers and chat directly with your AI Interviewer, use this command in your terminal:

python3 -m harness run --class main.py:AIInterviewer --candidate candidates/candidate_03 --lenient


Why this command?

⚬ Interactive Mode: By removing the --script flag, the harness will print the AI's question to the screen and pause. You will type your answer on the keyboard and press Enter.
⚬ --class over --docker-image: For local testing on your Mac, using --class main.py:AIInterviewer is much faster because it runs natively on your Apple Metal GPU. The Docker container is emulating a Linux machine, which is why it was taking 30–40 seconds per turn earlier.
⚬ --lenient: Keeps the interview going even if you take a long time to type your answer.

Run that command, try answering the AI's questions, and see how it judges your responses!
'''