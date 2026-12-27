FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04@sha256:517da2300c184c9999ec203c2665244bdebd3578d12fcc7065e83667932643d9

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MODEL_PATH=/app/models/mistral-7b-instruct-v0.2.Q4_K_M.gguf

WORKDIR /app

# Install Python 3.12 (required by numpy==2.5.5), git, CA certs, curl, and OpenMP runtime.
# git safe.directory='*' is required because /data is mounted read-only from the host user.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    software-properties-common \
    curl \
    git \
    libgomp1 \
    && add-apt-repository -y ppa:deadsnakes/ppa \
    && apt-get update && apt-get install -y --no-install-recommends \
    python3.12 \
    python3.12-venv \
    && curl -fsSL https://bootstrap.pypa.io/get-pip.py | python3.12 \
    && ln -sf /usr/bin/python3.12 /usr/bin/python3 \
    && git config --system --add safe.directory '*' \
    && rm -rf /var/lib/apt/lists/*

# 1. Install prebuilt CUDA 12.4 wheel for llama-cpp-python (no source compile at build time)
RUN python3 -m pip install --no-cache-dir --only-binary=llama-cpp-python \
    llama-cpp-python==0.3.37 \
    --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124

# 2. Install remaining pinned runtime dependencies (llama-cpp-python excluded from requirements.txt)
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt \
    && python3 -c "import importlib.metadata, git, tree_sitter, tree_sitter_python, tree_sitter_javascript, tree_sitter_java, tree_sitter_cpp; assert importlib.metadata.version('llama-cpp-python') == '0.3.37'"

# 3. Download pinned model weights at build time and verify SHA256
#    (kept before COPY of source files so Docker caches this 4.37 GB layer)
ARG MODEL_URL=https://huggingface.co/TheBloke/Mistral-7B-Instruct-v0.2-GGUF/resolve/3a6fbf4a41a1d52e415a4958cde6856d34b2db93/mistral-7b-instruct-v0.2.Q4_K_M.gguf
ARG MODEL_SHA256=3e0039fd0273fcbebb49228943b17831aadd55cbcbf56f0af00499be2040ccf9
RUN mkdir -p /app/models \
    && curl --http1.1 -fSL --retry 5 --retry-delay 5 --retry-all-errors -C - "$MODEL_URL" -o "$MODEL_PATH" \
    && echo "${MODEL_SHA256}  ${MODEL_PATH}" | sha256sum -c - \
    && test -f "$MODEL_PATH"

# 4. Copy only runtime source files
COPY main.py interviewer_helpers.py git_sleuth.py codebase_parser.py ./

# Requests arrive on stdin as JSON lines and replies go to stdout; no network at run time.
ENTRYPOINT ["python3", "main.py"]
