# Sample candidates

The kit holds six fabricated candidates in `candidates/candidate_01` to `candidates/candidate_06`. Each has a resume, the project repositories linked in it, a job description, and the build result of each repository.

The people, colleges, companies and links are fictional.

**No ground truth is provided.** The kit does not say what is true about any candidate, and it gives no expected verdict or level. How you test your system is part of the challenge.

**The final evaluation uses different candidates and repositories.** They come in the same folder layout and the same formats as the samples. Do not build anything that depends on the names or the content of the six samples.

## Folder layout

```text
candidate_NN/
  candidate.json
  resume.pdf
  resume.txt
  job_description.md
  repos/<repo name>.bundle
  build_results/<repo name>/build.log
  build_results/<repo name>/run_output.txt      (present when the build succeeded, absent when it failed)
```

| File | Content |
| --- | --- |
| `candidate.json` | The index of the folder. It lists the files and holds the build results. |
| `resume.pdf` | The resume as a PDF file. |
| `resume.txt` | The same resume as plain text. |
| `job_description.md` | The job description, in Markdown. |
| `repos/<repo name>.bundle` | One repository with its full history, as a git bundle. |
| `build_results/<repo name>/build.log` | The output of the build command. |
| `build_results/<repo name>/run_output.txt` | The output of the run command. |

Your system does not read this folder. For each interview the harness unpacks it into a data folder and gives your system the paths in `start`. `PROTOCOL.md` describes those arguments.

## `candidate.json`

This is `candidates/candidate_01/candidate.json`:

```json
{
  "id": "candidate_01",
  "resume": {"pdf": "resume.pdf", "text": "resume.txt"},
  "job_description": "job_description.md",
  "repos": [
    {
      "name": "tlawng-raft",
      "url": "https://gitforge.example/puii-chhangte/tlawng-raft",
      "bundle": "repos/tlawng-raft.bundle"
    },
    {
      "name": "selfchat",
      "url": "https://gitforge.example/puii-chhangte/selfchat",
      "bundle": "repos/selfchat.bundle"
    }
  ],
  "build_results": [
    {
      "repo": "tlawng-raft",
      "status": "success",
      "environment": "Docker image node:22.12.0-bookworm-slim",
      "build_command": "npm run check",
      "build_exit_code": 0,
      "build_log": "build_results/tlawng-raft/build.log",
      "run_command": "npm test && npm run headless",
      "run_exit_code": 0,
      "run_output": "build_results/tlawng-raft/run_output.txt"
    },
    {
      "repo": "selfchat",
      "status": "success",
      "environment": "Docker image python:3.12.7-slim-bookworm",
      "build_command": "python -m compileall selfchat tests demo.py",
      "build_exit_code": 0,
      "build_log": "build_results/selfchat/build.log",
      "run_command": "python -m unittest discover -s tests -t . -v && python demo.py",
      "run_exit_code": 0,
      "run_output": "build_results/selfchat/run_output.txt"
    }
  ]
}
```

`repos` has one entry per repository, and `build_results` has exactly one entry per repository. When a build failed, the three run fields are null. `python3 -m harness candidates` checks all of this for you, and `schemas/candidate.schema.json` has the full structure.

- Paths are relative to the candidate folder. The harness turns them into the absolute paths of the `start` arguments.
- The links use the host `gitforge.example`. It is fictional and cannot be fetched.
- The schema is `schemas/candidate.schema.json`.

## The six samples

| Candidate | Role in the job description | Repository | Main language | Build environment (Docker image) | Build command | Build status |
| --- | --- | --- | --- | --- | --- | --- |
| `candidate_01` | Data Engineer Intern | `tlawng-raft` | JavaScript | `node:22.12.0-bookworm-slim` | `npm run check` | `success` |
| `candidate_01` | Data Engineer Intern | `selfchat` | Python | `python:3.12.7-slim-bookworm` | `python -m compileall selfchat tests demo.py` | `success` |
| `candidate_02` | Software Engineer Intern | `campus-eats` | Java | `eclipse-temurin:17.0.13_11-jdk-jammy` | `sh build.sh` | `success` |
| `candidate_02` | Software Engineer Intern | `splitkar` | Java | `eclipse-temurin:17.0.13_11-jdk-jammy` | `sh build.sh` | `success` |
| `candidate_03` | Backend Developer Intern | `parcel-tracker` | Python | `python:3.12.7-slim-bookworm` | `python -m unittest discover -s tests -v` | `success` |
| `candidate_03` | Backend Developer Intern | `roomsplit` | Python | `python:3.12.7-slim-bookworm` | `python -m unittest discover -s tests -v` | `success` |
| `candidate_04` | Backend/ML Platform Intern | `jotter-api` | Python | `python:3.11.9-slim-bookworm` | `python -m unittest discover -s tests -v` | `success` |
| `candidate_04` | Backend/ML Platform Intern | `logtally` | Python | `python:3.11.9-slim-bookworm` | `python -m unittest discover -s tests -v` | `success` |
| `candidate_05` | Full-Stack Developer Intern | `sprint-board` | JavaScript | `node:22.12.0-bookworm-slim` | `npm test` | `success` |
| `candidate_05` | Full-Stack Developer Intern | `timetable-ics` | JavaScript | `node:22.12.0-bookworm-slim` | `npm test` | `success` |
| `candidate_06` | Systems Software Intern | `emberkv` | C++ | `gcc:14.2.0` | `make` | `failure` |
| `candidate_06` | Systems Software Intern | `pagesim` | C++ | `gcc:14.2.0` | `make` | `success` |

Every sample resume lists two projects. Each project has a link, and each link has a repository in the folder.

## The shared job description for ranking

Each sample candidate has its own job description. To rank candidates they must be interviewed for the same one. `ranking/job_description.md` is a job description that does not ask for one language, so all six samples can be interviewed for it and ranked. Pass it to an interview with `--job-description ranking/job_description.md`. `PROTOCOL.md` shows the commands under "Ranking".

No expected ranking is provided.

## Build results

Each repository was built once, inside the Docker image named in `environment` and without network access, and the result was recorded as it came out.

- `build.log` holds the output of `build_command`, and `status` describes the build step only.
- When the build succeeded, `run_command` was run afterwards and `run_output.txt` holds its output. A repository can build and still have a failing run: check `run_exit_code`.
- When the build failed, nothing was run. The three run fields are null and there is no `run_output.txt`.

The build results are part of the input. Your system does not have to build or run anything.

## Looking at a repository by hand

A bundle is one file that holds a git repository. Clone it like any repository:

```bash
git clone candidates/candidate_01/repos/selfchat.bundle selfchat-clone
git -C selfchat-clone log --oneline
```

Each bundle holds one branch, `main`, and no tags. You can list what a bundle holds without cloning it:

```bash
git bundle list-heads candidates/candidate_01/repos/selfchat.bundle
```

A clone made by hand has a remote named `origin` that points at the bundle file. The clones the harness gives to your system have no remote. To see exactly what your system gets, look into `data/repos/` in the folder of any run.

## Checking a candidate folder

This checks the six folders: the structure of `candidate.json`, that every listed file exists, and that every bundle can be cloned with `main` checked out.

```bash
python3 -m harness candidates
```

You can make your own candidate folders in the same layout to test your system. Name them on the command line to check them, and pass one to a run with `--candidate`.

Create each bundle of your own folder from a git repository whose checked-out branch is `main`, with this command:

```bash
git bundle create <repo name>.bundle HEAD main
```

Both `HEAD` and `main` are needed. A bundle made from `main` alone is refused by the check, because a clone of it has no files checked out. The repository must have at least one commit and one file, and the bundle must hold no other branch and no tag.
