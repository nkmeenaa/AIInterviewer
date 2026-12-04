FROM python:3.11-slim

# Install git, compilers, and cmake
RUN apt-get update && apt-get install -y git build-essential cmake && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory '*'

WORKDIR /app

# Install dependencies
RUN pip install --no-cache-dir gitpython tree-sitter tree-sitter-python tree-sitter-java tree-sitter-cpp

# Install llama-cpp-python with CUDA support
RUN pip install --no-cache-dir llama-cpp-python \
    --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121

# Copy the application logic and the models folder containing the GGUF file
COPY . /app/

ENTRYPOINT ["python3", "main.py"]
