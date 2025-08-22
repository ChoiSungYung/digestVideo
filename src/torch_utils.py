from __future__ import annotations

from typing import Optional


def is_torch_available() -> bool:
    try:
        import torch  # type: ignore
        _ = torch.__version__  # noqa: F841
        return True
    except Exception:
        return False


def is_cuda_available() -> bool:
    try:
        import torch  # type: ignore
        return bool(getattr(torch, "cuda", None)) and torch.cuda.is_available()
    except Exception:
        return False


def get_torch_device(prefer_cuda: bool = True) -> str:
    if prefer_cuda and is_cuda_available():
        return "cuda"
    return "cpu"


def is_torchvision_available() -> bool:
    try:
        import torchvision  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


