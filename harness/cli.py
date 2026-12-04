import argparse
import os
import shutil

from .candidate import validate_candidate_folder
from .console import emit, emit_error
from .errors import UsageError
from .gitutil import require_git
from .runner import check, find_kit_dir, rank_candidates, repro, run_interview
from .systems import (
    ClassSystem, ProcessSystem, class_factory, container_name, docker_command, split_command,
)

DESCRIPTION = (
    "Text harness between the interviewer and a copilot system. It runs interviews, checks "
    "the format of every reply and resolves the evidence. It never scores a system."
)

EXIT_CODES = (
    "exit codes: 0 no problems; 1 replies invalid (for repro also: the two runs differ; for "
    "candidates: a folder is invalid); 2 protocol error, system error or missed time limit; "
    "3 bad usage or bad input files, nothing was run; 130 the harness was interrupted with "
    "Ctrl-C or ended by SIGTERM or SIGHUP (the run folder then records a failed run, exit "
    "code 2)."
)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError("%s\n%s" % (message, self.format_usage().strip()))


def _add_interview_options(parser):
    parser.add_argument(
        "--candidate", metavar="DIR",
        help="candidate folder (default: HARNESS_CANDIDATE, else candidates/candidate_01 of the kit)",
    )
    parser.add_argument(
        "--mode", choices=["copilot", "ai_only"],
        help="interview mode (default: HARNESS_MODE, else copilot)",
    )
    parser.add_argument(
        "--job-description", metavar="FILE",
        help="use this job description in place of the one in the candidate folder "
             "(default: HARNESS_JOB_DESCRIPTION, else the one of the candidate)",
    )


def _add_system_options(parser):
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--class", dest="class_spec", metavar="FILE.py:ClassName",
        help="a Python class with the seven methods, created with no arguments",
    )
    group.add_argument(
        "--cmd", metavar="COMMAND",
        help="a command that speaks JSON lines on standard input and output",
    )
    group.add_argument(
        "--docker-image", metavar="IMAGE",
        help="a Docker image whose container speaks JSON lines on standard input and output",
    )
    parser.add_argument(
        "--out", metavar="DIR",
        help="output folder, new or empty (default: HARNESS_OUT, else a new folder below runs/)",
    )
    parser.add_argument(
        "--gpus", choices=["all"], help="pass --gpus all to docker run (only with --docker-image)"
    )
    parser.add_argument(
        "--lenient", action="store_true",
        help="keep going after a missed time limit; it is still recorded and the exit code is still 2",
    )


def build_parser():
    parser = _Parser(prog="python3 -m harness", description=DESCRIPTION, epilog=EXIT_CODES)
    commands = parser.add_subparsers(dest="command", metavar="{run,check,repro,rank,candidates}", parser_class=_Parser)
    commands.required = True

    run_parser = commands.add_parser("run", help="run one interview", epilog=EXIT_CODES)
    _add_system_options(run_parser)
    _add_interview_options(run_parser)
    run_parser.add_argument(
        "--script", metavar="FILE",
        help="interview script (default: HARNESS_SCRIPT, else the interview is interactive)",
    )

    check_parser = commands.add_parser(
        "check", help="validate the outputs of a finished run again", epilog=EXIT_CODES
    )
    check_parser.add_argument("--run", dest="run_dir", metavar="DIR", required=True, help="run folder")

    repro_parser = commands.add_parser(
        "repro", help="run the same script twice and compare the replies", epilog=EXIT_CODES
    )
    _add_system_options(repro_parser)
    _add_interview_options(repro_parser)
    repro_parser.add_argument("--script", metavar="FILE", help="interview script (needed; default: HARNESS_SCRIPT)")

    rank_parser = commands.add_parser(
        "rank", help="rank the candidates of several finished interviews for one job description",
        epilog=EXIT_CODES,
    )
    _add_system_options(rank_parser)
    rank_parser.add_argument(
        "--runs", nargs="+", metavar="DIR", required=True,
        help="the run folders of the interviews, one per candidate, all with the same job description",
    )

    candidates_parser = commands.add_parser(
        "candidates", help="validate candidate folders", epilog=EXIT_CODES
    )
    candidates_parser.add_argument(
        "folders", nargs="*", metavar="DIR",
        help="candidate folders (default: every folder in candidates/ of the kit)",
    )
    return parser


def _system_maker(args):
    if args.gpus and not args.docker_image:
        raise UsageError("--gpus all can only be used together with --docker-image.")
    if args.class_spec is not None:
        factory = class_factory(args.class_spec)
        return (lambda data_dir, run_dir: (ClassSystem(factory=factory), data_dir)), "class"
    if args.cmd is not None:
        command = split_command(args.cmd)

        def make_command(data_dir, run_dir):
            return ProcessSystem(command, "cmd", os.path.join(run_dir, "stderr.log")), data_dir

        return make_command, "cmd"
    if not args.docker_image.strip() or args.docker_image.startswith("-"):
        raise UsageError("--docker-image needs the name of an image.")
    if shutil.which("docker") is None:
        raise UsageError("The docker program was not found on the PATH. Docker mode needs Docker.")

    def make_container(data_dir, run_dir):
        if ":" in data_dir:
            raise UsageError(
                'The output folder path %s contains ":", which Docker cannot mount. Choose another '
                "folder with --out." % data_dir
            )
        name = container_name()
        command = docker_command(args.docker_image, data_dir, name, gpus=bool(args.gpus))
        system = ProcessSystem(
            command, "docker", os.path.join(run_dir, "stderr.log"), container=name
        )
        return system, "/data"

    return make_container, "docker"


def _candidates(folders):
    require_git()
    if not folders:
        kit = find_kit_dir()
        if kit is None:
            raise UsageError(
                "The starter kit folder was not found. Set STARTER_KIT_DIR to the kit folder, or "
                "name the candidate folders to check."
            )
        root = os.path.join(kit, "candidates")
        folders = [
            os.path.join(root, name) for name in sorted(os.listdir(root))
            if os.path.isdir(os.path.join(root, name))
        ]
        if not folders:
            raise UsageError("There are no candidate folders in %s." % root)
    for folder in folders:
        if not os.path.isdir(folder):
            raise UsageError("The candidate folder %s does not exist." % folder)
    invalid = 0
    for folder in folders:
        problems = validate_candidate_folder(folder)
        if problems:
            invalid += 1
            emit("INVALID %s" % folder)
            for problem in problems:
                emit("  - %s" % problem)
        else:
            emit("ok      %s" % folder)
    emit("%d folder(s) checked, %d invalid." % (len(folders), invalid))
    return 1 if invalid else 0


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
        if args.command == "check":
            return check(args.run_dir)
        if args.command == "candidates":
            return _candidates(args.folders)
        make_system, mode = _system_maker(args)
        if args.command == "rank":
            return rank_candidates(
                make_system, mode, args.runs, out_dir=args.out, lenient=args.lenient,
            ).exit_code
        if args.command == "repro":
            return repro(
                make_system, mode, candidate=args.candidate, script=args.script,
                out_dir=args.out, lenient=args.lenient,
                interview_mode=args.mode, job_description=args.job_description,
            )
        return run_interview(
            make_system, mode, candidate=args.candidate, script=args.script,
            out_dir=args.out, lenient=args.lenient,
            interview_mode=args.mode, job_description=args.job_description,
        ).exit_code
    except UsageError as exc:
        emit_error("harness: %s" % exc)
        return 3
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 0
