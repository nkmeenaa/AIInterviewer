from llama_cpp import Llama
import os

# Path to the model you just downloaded
MODEL_PATH = os.path.join("models", "mistral-7b-instruct-v0.2.Q4_K_M.gguf")

print(f"Loading model from {MODEL_PATH}...")
print("If you see 'ggml_metal_init: allocating', Metal GPU is working!\n")

# Load the model into memory
# n_gpu_layers=-1 tells it to offload everything to the Mac's GPU
# n_ctx=4096 gives it a 4K token memory window
llm = Llama(
    model_path=MODEL_PATH, 
    n_gpu_layers=-1, 
    n_ctx=4096,
    verbose=False # Set to True if you want to see all the underlying C++ logs
)

prompt = """[INST] You are an expert AI interviewer. I am a candidate who just submitted a Python backend project. Ask me one tough question about my system's architecture. [/INST]"""

print("Generating question...\n")

# Run inference
output = llm(
    prompt,
    max_tokens=100,
    temperature=0.7,
    echo=False
)

print("--- AI Output ---")
print(output['choices'][0]['text'].strip())
print("-----------------")
