# Example Docker submission: the minimal copilot as a JSON-lines program.
#
# Build it from inside this folder:
#
#     docker build -t submission .
#
# A submission needs its Dockerfile at the root of the submitted repository.
#
# Pinning. Every dependency must be pinned to an exact version.
# - The base image is pinned twice: by its full tag (Python patch version and
#   Debian release) and by its digest. The digest names one exact image, so
#   the build does not change when the tag is moved to a newer image.
# - git is the one exception. It is installed with apt from the Debian release
#   of the pinned base image, without an exact package version. Debian removes
#   old package versions from its mirrors, so an exact version here would
#   break the build later.
# - This example has no Python packages and no model. Pin yours exactly, for
#   example "pip install name==1.2.3".
FROM python:3.11.18-slim-trixie@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

# The copilot reads the repository history, so the image needs git.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY copilot.py /app/copilot.py

# The harness writes requests to standard input and reads replies from
# standard output. There is no network at run time, and the candidate data
# is mounted read-only at /data.
ENTRYPOINT ["python", "/app/copilot.py"]
