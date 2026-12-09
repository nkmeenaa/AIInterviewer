FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MODEL_PATH=/app/models/mistral-7b-instruct-v0.2.Q4_K_M.gguf

WORKDIR /app

# Install Python 3.12, git, and OpenMP runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    software-properties-common \
    curl \
    git \
    libgomp1 \
    && add-apt-repository -y ppa:deadsnakes/ppa \
    && apt-get update && apt-get install -y --no-install-recommends \
    python3.12 \
    python3.12-venv \
    python3.12-tk \
    && curl -sS https://bootstrap.pypa.io/get-pip.py | python3.12 \
    && ln -sf /usr/bin/python3.12 /usr/bin/python3 \
    && rm -rf /var/lib/apt/lists/*


# 1. Install prebuilt CUDA 12.4 wheel for llama-cpp-python (latest available is 0.3.37)
RUN python3 -m pip install --no-cache-dir --only-binary=llama-cpp-python \
    llama-cpp-python==0.3.37 \
    --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124

# 2. Install remaining pinned dependencies 
# IMPORTANT: Make sure llama-cpp-python is REMOVED from your requirements.txt file!
COPY requirements.txt .
RUN python3 -m pip install --no-cache-dir -r requirements.txt

# 3. Copy code and model
COPY . .
RUN test -f "$MODEL_PATH" 

ENTRYPOINT ["python3", "main.py"]
