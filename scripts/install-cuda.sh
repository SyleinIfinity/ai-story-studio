#!/usr/bin/env bash
set -euo pipefail
root="${STORY_STUDIO_CUDA_RUNTIME:-$HOME/.local/share/AIStoryStudio/providers/cuda12-bench}"
uv venv --allow-existing --python 3.12 "$root/venv"
uv pip install --python "$root/venv/bin/python" \
    onnxruntime-gpu==1.24.4 nvidia-cublas-cu12==12.8.4.1 \
    nvidia-cudnn-cu12==9.10.2.21 nvidia-cuda-runtime-cu12==12.8.90 \
    nvidia-cufft-cu12==11.3.3.83 nvidia-nvjitlink-cu12==12.9.86
