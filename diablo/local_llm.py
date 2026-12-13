"""Disk-Streaming Local LLM Runner for Enzo.

Runs GGUF models via llama-cpp-python with memory-mapped weights (mmap), enabling
large models to run on CPU-only machines by streaming layers from disk like Colibri.
Zero GPU, zero cloud cost, complete offline privacy.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Iterator

import requests

log = logging.getLogger(__name__)

# Hugging Face API endpoint for downloading files
HF_API_BASE = "https://huggingface.co/api"
HF_DOWNLOAD_BASE = "https://huggingface.co"


def _models_dir() -> Path:
    """Get the models directory (evaluated lazily for testability)."""
    return Path(os.environ.get("DIABLO_MODELS_DIR") or Path(__file__).parent.parent / "models")


def ensure_models_dir() -> Path:
    d = _models_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_local_models() -> list[dict]:
    """Return info about downloaded GGUF models."""
    models_dir = ensure_models_dir()
    models = []
    for f in models_dir.glob("*.gguf"):
        stat = f.stat()
        models.append({
            "name": f.stem,
            "path": str(f),
            "size_gb": round(stat.st_size / (1024 ** 3), 2),
            "modified": stat.st_mtime,
        })
    return sorted(models, key=lambda m: -m["modified"])


def _llama_cpp_available() -> bool:
    try:
        import llama_cpp  # noqa: F401
        return True
    except ImportError:
        return False


def download_model(repo_id: str, filename: str, token: str | None = None,
                   resume: bool = True, cache_dir: Path | None = None) -> dict:
    """Download a GGUF model file from Hugging Face Hub.

    Uses resumable downloads with standard HTTP range requests.
    Returns dict with info about the download.

    Args:
        repo_id: Hugging Face repo ID (e.g., "TheBloke/Mistral-7B-Instruct-v0.2-GGUF")
        filename: File name in the repo (e.g., "mistral-7b-instruct-v0.2.Q4_K_M.gguf")
        token: Optional Hugging Face token for private repos
        resume: Whether to resume partial downloads
        cache_dir: Cache directory (defaults to ~/.cache/huggingface/hub)

    Returns:
        dict with keys: downloaded (bool), path (str), size_gb (float),
                       bytes_downloaded (int), total_size (int), resumed (bool)
    """
    models_dir = ensure_models_dir()
    output_path = models_dir / filename

    # If file already exists and is complete, skip download
    if output_path.exists():
        existing_size = output_path.stat().st_size
        dl_info = _get_hf_file_info(repo_id, filename, token)
        total_size = dl_info.get("size", 0)

        if existing_size >= total_size:
            log.info("Model %s already downloaded (%s bytes)", filename, existing_size)
            return {
                "downloaded": False,
                "path": str(output_path),
                "size_gb": round(existing_size / (1024**3), 2),
                "bytes_downloaded": existing_size,
                "total_size": total_size,
                "resumed": False,
                "message": "File already complete"
            }

        if resume:
            log.info("Resuming partial download of %s", filename)

    # Download URL format for Hugging Face
    dl_url = f"{HF_DOWNLOAD_BASE}/datasets/{repo_id}/resolve/{filename}?download=true"
    if token:
        dl_url = f"{HF_DOWNLOAD_BASE}/{repo_id}/resolve/{filename}?download=true"

    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    # Get file size first
    try:
        head_response = requests.head(dl_url, headers=headers, timeout=30, allow_redirects=True)
        head_response.raise_for_status()
    except Exception as e:
        log.warning("Could not get file info for %s: %s", filename, e)
        return {"downloaded": False, "error": str(e)}

    total_size = int(head_response.headers.get("content-length", 0))

    # Check if we need to download
    existing_size = 0
    if output_path.exists():
        existing_size = output_path.stat().st_size

    if resume and existing_size >= total_size and total_size > 0:
        return {
            "downloaded": False,
            "path": str(output_path),
            "size_gb": round(existing_size / (1024**3), 2),
            "bytes_downloaded": existing_size,
            "total_size": total_size,
            "resumed": False,
            "message": "File already complete"
        }

    # Download with resuming support
    downloaded = existing_size
    chunk_size = 1024 * 1024  # 1 MB chunks

    try:
        range_headers = headers.copy()
        if resume and existing_size > 0:
            range_headers["Range"] = f"bytes={existing_size}-"

        response = requests.get(dl_url, headers=range_headers, stream=True, timeout=600)

        # If server doesn't support Range and we're resuming, start fresh
        if resume and existing_size > 0 and response.status_code == 200:
            if "Content-Range" not in response.headers:
                response.close()
                resume = False
                downloaded = 0
                response = requests.get(dl_url, headers=headers, stream=True, timeout=600)

        mode = "ab" if resume and existing_size > 0 else "wb"
        with open(output_path, mode) as f:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if downloaded % (100 * 1024 * 1024) == 0:  # Log every 100 MB
                        log.info("Downloaded %.1f%% of %s", downloaded / total_size * 100, filename)

        return {
            "downloaded": True,
            "path": str(output_path),
            "size_gb": round(downloaded / (1024**3), 2),
            "bytes_downloaded": downloaded,
            "total_size": total_size,
            "resumed": resume and existing_size > 0,
            "sha256": _compute_sha256(output_path) if total_size > 0 else None
        }

    except requests.RequestException as e:
        log.error("Download failed for %s: %s", filename, e)
        return {"downloaded": False, "error": str(e), "bytes_downloaded": downloaded}


def _get_hf_file_info(repo_id: str, filename: str, token: str | None = None) -> dict:
    """Get file info from Hugging Face API."""
    url = f"{HF_API_BASE}/repos/{repo_id}/blob/main/{filename}"
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        response = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
        response.raise_for_status()
        return response.json()
    except Exception:
        return {}


def _compute_sha256(filepath: Path) -> str:
    """Compute SHA256 hash of a file."""
    sha256_hash = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            sha256_hash.update(chunk)
    return sha256_hash.hexdigest()


def list_available_models(repo_id: str, token: str | None = None,
                          pattern: str = "*.gguf") -> list[dict]:
    """List available GGUF files in a Hugging Face repo.

    Args:
        repo_id: Hugging Face repo ID
        token: Optional Hugging Face token
        pattern: Glob pattern to filter files (default: *.gguf)

    Returns:
        List of dicts with filename, size, last_modified, and sha
    """
    import fnmatch

    url = f"{HF_API_BASE}/repos/{repo_id}/tree/main"
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        files = response.json().get("files", [])

        gguf_files = []
        for f in files:
            name = f.get("path", "")
            if fnmatch.fnmatch(os.path.basename(name), pattern):
                gguf_files.append({
                    "filename": name,
                    "size": f.get("size", 0),
                    "last_modified": f.get("last_modified", ""),
                    "type": f.get("type", "file")
                })

        return sorted(gguf_files, key=lambda x: x["filename"])

    except Exception as e:
        log.warning("Could not list files in %s: %s", repo_id, e)
        return []


class LocalLLMRunner:
    """Runs a GGUF model locally with disk-streaming (mmap) via llama-cpp-python.

    Uses memory-mapped weights so the full model never loads into RAM.
    Suitable for CPU-only machines with limited memory.
    """

    def __init__(
        self,
        model_path: str | Path,
        n_ctx: int = 4096,
        n_threads: int | None = None,
        n_gpu_layers: int = 0,  # 0 = CPU only (Colibri style)
        verbose: bool = False,
    ):
        if not _llama_cpp_available():
            raise RuntimeError(
                "llama-cpp-python not installed. Install with: pip install llama-cpp-python"
            )

        import llama_cpp

        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(f"Model not found: {model_path}")

        # llama-cpp-python uses mmap by default for GGUF files (disk streaming)
        # n_gpu_layers=0 forces CPU-only inference
        self.llm = llama_cpp.Llama(
            model_path=str(self.model_path),
            n_ctx=n_ctx,
            n_threads=n_threads or os.cpu_count() or 4,
            n_gpu_layers=n_gpu_layers,
            verbose=verbose,
            use_mmap=True,  # memory-map the model file (disk streaming)
            use_mlock=False,  # don't lock in RAM (allows OS to swap pages)
        )
        log.info("Loaded local model %s (ctx=%d, threads=%d, gpu_layers=%d)",
                 self.model_path.name, n_ctx, n_threads or os.cpu_count() or 4, n_gpu_layers)

    def generate(
        self,
        prompt: str,
        max_tokens: int = 512,
        temperature: float = 0.7,
        top_p: float = 0.95,
        stop: list[str] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        """Generate text from the model."""
        if stream:
            return self._stream_generate(prompt, max_tokens, temperature, top_p, stop)
        out = self.llm(
            prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            stop=stop,
            stream=False,
        )
        return out["choices"][0]["text"]

    def _stream_generate(
        self,
        prompt: str,
        max_tokens: int,
        temperature: float,
        top_p: float,
        stop: list[str] | None,
    ) -> Iterator[str]:
        """Stream tokens as they're generated."""
        for chunk in self.llm(
            prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            stop=stop,
            stream=True,
        ):
            token = chunk["choices"][0].get("text", "")
            if token:
                yield token

    def chat(
        self,
        messages: list[dict],
        max_tokens: int = 512,
        temperature: float = 0.7,
        top_p: float = 0.95,
        stop: list[str] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        """Chat completion using the model's chat template (if available)."""
        # Convert messages to a prompt using a simple format
        # llama-cpp-python applies the model's chat template automatically
        if stream:
            return self._stream_chat(messages, max_tokens, temperature, top_p, stop)
        out = self.llm.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            stop=stop,
            stream=False,
        )
        return out["choices"][0]["message"]["content"]

    def _stream_chat(
        self,
        messages: list[dict],
        max_tokens: int,
        temperature: float,
        top_p: float,
        stop: list[str] | None,
    ) -> Iterator[str]:
        for chunk in self.llm.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            stop=stop,
            stream=True,
        ):
            delta = chunk["choices"][0].get("delta", {})
            token = delta.get("content", "")
            if token:
                yield token

    def embed(self, text: str) -> list[float]:
        """Get embeddings (requires model with embedding support)."""
        return self.llm.embed(text)

    def tokenize(self, text: str) -> list[int]:
        return self.llm.tokenize(text.encode("utf-8"))

    def detokenize(self, tokens: list[int]) -> str:
        return self.llm.detokenize(tokens).decode("utf-8")


def load_model(model_name_or_path: str, **kwargs) -> LocalLLMRunner:
    """Load a model by name (from MODELS_DIR) or full path."""
    path = Path(model_name_or_path)
    if not path.exists():
        # Try in models directory
        models_dir = ensure_models_dir()
        path = models_dir / model_name_or_path
        if not path.exists() and not model_name_or_path.endswith(".gguf"):
            # Try with .gguf extension
            path = models_dir / f"{model_name_or_path}.gguf"
    return LocalLLMRunner(path, **kwargs)


def recommend_models_for_task(task: str) -> list[dict]:
    """Recommend GGUF models for a given task (returns Hugging Face repo IDs)."""
    # Curated list of popular open GGUF models suitable for CPU inference
    recommendations = {
        "general": [
            {"repo": "TheBloke/Mistral-7B-Instruct-v0.2-GGUF", "file": "mistral-7b-instruct-v0.2.Q4_K_M.gguf", "size_gb": 4.4, "desc": "Strong general-purpose, good instruction following"},
            {"repo": "TheBloke/Llama-2-7B-Chat-GGUF", "file": "llama-2-7b-chat.Q4_K_M.gguf", "size_gb": 3.8, "desc": "Meta's Llama 2 chat, reliable"},
            {"repo": "TheBloke/zephyr-7b-beta-GGUF", "file": "zephyr-7b-beta.Q4_K_M.gguf", "size_gb": 4.4, "desc": "Fine-tuned Mistral, great for chat"},
        ],
        "coding": [
            {"repo": "TheBloke/CodeLlama-7B-Instruct-GGUF", "file": "codellama-7b-instruct.Q4_K_M.gguf", "size_gb": 3.8, "desc": "Meta's CodeLlama for code generation"},
            {"repo": "TheBloke/DeepSeek-Coder-6.7B-Instruct-GGUF", "file": "deepseek-coder-6.7b-instruct.Q4_K_M.gguf", "size_gb": 3.8, "desc": "Strong code model"},
        ],
        "small": [
            {"repo": "TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF", "file": "tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf", "size_gb": 0.7, "desc": "Tiny but capable, runs on very low RAM"},
            {"repo": "TheBloke/Phi-2-GGUF", "file": "phi-2.Q4_K_M.gguf", "size_gb": 1.6, "desc": "Microsoft's Phi-2, strong for its size"},
        ],
    }
    return recommendations.get(task, recommendations["general"])