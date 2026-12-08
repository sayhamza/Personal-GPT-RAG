#!/usr/bin/env python3
"""
Detects available GPU acceleration and installs the appropriate PyTorch build.
Falls back to CPU-only if no GPU is found.

Usage:
    python scripts/install_torch.py               # local install
    python scripts/install_torch.py --prefix /install  # Docker build stage
"""

import argparse
import os
import shutil
import subprocess
import sys


_INDEX_URLS = {
    "cuda": "https://download.pytorch.org/whl/cu121",
    "rocm": "https://download.pytorch.org/whl/rocm5.8",
    "cpu":  "https://download.pytorch.org/whl/cpu",
}

_TORCH_SPECS = {
    "cuda": "torch>=2.5.1",
    "rocm": "torch>=2.5.1",
    "cpu":  "torch>=2.5.1+cpu",
}


def detect_gpu_type() -> str:
    """Returns 'cuda', 'rocm', or 'cpu'."""

    # NVIDIA — check nvidia-smi
    if shutil.which("nvidia-smi"):
        try:
            result = subprocess.run(
                ["nvidia-smi"], capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                print("[torch-install] NVIDIA GPU detected via nvidia-smi")
                return "cuda"
        except (subprocess.TimeoutExpired, OSError):
            pass

    # NVIDIA — check CUDA environment variables (common in CI/cloud)
    if os.environ.get("CUDA_HOME") or os.environ.get("CUDA_PATH"):
        print("[torch-install] NVIDIA CUDA detected via environment variables")
        return "cuda"

    # AMD — check ROCm installation paths
    rocm_paths = ["/opt/rocm", "/opt/rocm-5.8.0", "/opt/rocm-6.0.0"]
    if any(os.path.exists(p) for p in rocm_paths) or shutil.which("rocminfo"):
        print("[torch-install] AMD ROCm detected")
        return "rocm"

    print("[torch-install] No GPU found — installing CPU-only PyTorch")
    return "cpu"


def main() -> None:
    parser = argparse.ArgumentParser(description="Install PyTorch with auto GPU detection")
    parser.add_argument(
        "--prefix",
        default=None,
        help="pip install --prefix path (used in Docker multi-stage builds)",
    )
    args = parser.parse_args()

    gpu_type = detect_gpu_type()
    index_url = _INDEX_URLS[gpu_type]
    torch_spec = _TORCH_SPECS[gpu_type]

    print(f"[torch-install] Backend : {gpu_type}")
    print(f"[torch-install] Spec    : {torch_spec}")
    print(f"[torch-install] Index   : {index_url}")

    cmd = [
        sys.executable, "-m", "pip", "install",
        "--extra-index-url", index_url,
        torch_spec,
    ]
    if args.prefix:
        cmd += ["--prefix", args.prefix]

    subprocess.check_call(cmd)
    print(f"[torch-install] Done — PyTorch ({gpu_type}) installed successfully")


if __name__ == "__main__":
    main()
