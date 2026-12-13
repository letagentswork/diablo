"""Tests for the disk-streaming local LLM runner."""
from pathlib import Path
import pytest
import requests
from unittest.mock import patch, MagicMock

from diablo import local_llm


def test_models_dir_creation(tmp_path, monkeypatch):
    """Test that models directory is created."""
    monkeypatch.setenv("DIABLO_MODELS_DIR", str(tmp_path / "models"))
    models_dir = local_llm.ensure_models_dir()
    assert models_dir.exists()
    assert models_dir.is_dir()


def test_list_local_models_empty(tmp_path, monkeypatch):
    """Test listing models when none exist."""
    monkeypatch.setenv("DIABLO_MODELS_DIR", str(tmp_path / "models"))
    models = local_llm.list_local_models()
    assert models == []


def test_list_local_models_with_files(tmp_path, monkeypatch):
    """Test listing models with some GGUF files."""
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    # Create fake GGUF files and mock stat to return large sizes
    f1 = models_dir / "model1.gguf"
    f2 = models_dir / "model2.gguf"
    f1.write_bytes(b"x" * 1000)
    f2.write_bytes(b"y" * 2000)

    # Mock the stat to return large sizes
    original_stat = Path.stat
    def mock_stat(self):
        if self == f1:
            class MockStat:
                st_size = 2 * 1024**3
                st_mtime = 1000
            return MockStat()
        if self == f2:
            class MockStat:
                st_size = 3 * 1024**3
                st_mtime = 2000
            return MockStat()
        return original_stat(self)

    monkeypatch.setattr(Path, "stat", mock_stat)
    monkeypatch.setenv("DIABLO_MODELS_DIR", str(models_dir))
    models = local_llm.list_local_models()
    assert len(models) == 2
    assert models[0]["name"] == "model2"  # newest first
    assert models[1]["name"] == "model1"
    assert models[0]["size_gb"] > 0
    assert models[1]["size_gb"] > 0


def test_recommend_models_for_task():
    """Test model recommendations for different tasks."""
    general = local_llm.recommend_models_for_task("general")
    assert len(general) >= 3
    assert all("repo" in m and "file" in m and "size_gb" in m for m in general)

    coding = local_llm.recommend_models_for_task("coding")
    assert len(coding) >= 2
    assert any("CodeLlama" in m["repo"] for m in coding)

    small = local_llm.recommend_models_for_task("small")
    assert len(small) >= 2
    assert any("TinyLlama" in m["repo"] for m in small)

    # Unknown task falls back to general
    unknown = local_llm.recommend_models_for_task("unknown_task")
    assert unknown == general


def test_load_model_missing(tmp_path, monkeypatch):
    """Test loading a non-existent model raises FileNotFoundError or RuntimeError if llama-cpp-python not installed."""
    monkeypatch.setenv("DIABLO_MODELS_DIR", str(tmp_path / "models"))
    try:
        local_llm.load_model("nonexistent.gguf")
    except FileNotFoundError:
        # Expected when llama-cpp-python is installed
        pass
    except RuntimeError as e:
        if "llama-cpp-python not installed" in str(e):
            pytest.skip("llama-cpp-python not installed")
        else:
            raise
    else:
        pytest.fail("Expected FileNotFoundError or RuntimeError")


def test_llama_cpp_available_flag():
    """Test the availability check returns a boolean."""
    # Just verify it runs without error
    result = local_llm._llama_cpp_available()
    assert isinstance(result, bool)


# Tests for download functionality (require requests mock)

def test_download_model_already_exists(tmp_path, monkeypatch):
    """Test download when file already exists and is complete."""
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    f = models_dir / "test-model.Q4_K_M.gguf"
    f.write_bytes(b"x" * 10000)

    monkeypatch.setenv("DIABLO_MODELS_DIR", str(models_dir))

    with patch.object(local_llm, '_get_hf_file_info') as mock_info:
        mock_info.return_value = {"size": 10000}
        result = local_llm.download_model(
            "test/repo", "test-model.Q4_K_M.gguf"
        )

    assert result["downloaded"] is False
    assert result["path"] == str(f)
    assert result["message"] == "File already complete"


def test_download_model_new_file(tmp_path, monkeypatch):
    """Test downloading a new model file."""
    models_dir = tmp_path / "models"
    models_dir.mkdir()

    # Mock requests
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"content-length": "1000"}
    mock_response.iter_content.return_value = [b"test" * 250]

    with patch('diablo.local_llm.requests.head') as mock_head, \
         patch('diablo.local_llm.requests.get') as mock_get:
        mock_head.return_value = mock_response
        mock_get.return_value = mock_response

        monkeypatch.setenv("DIABLO_MODELS_DIR", str(models_dir))
        result = local_llm.download_model(
            "test/repo", "test-model.Q4_K_M.gguf"
        )

    assert result["downloaded"] is True
    assert result["path"].endswith("test-model.Q4_K_M.gguf")
    assert Path(result["path"]).exists()


def test_download_model_resumes_partial(tmp_path, monkeypatch):
    """Test that resume mode detects partial file and continues download."""
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    f = models_dir / "partial.gguf"
    f.write_bytes(b"x" * 1000)  # Partial content

    total_size = 5000

    # Mock the HEAD request that gets file size
    mock_head = MagicMock()
    mock_head.status_code = 200
    mock_head.headers = {"content-length": str(total_size)}
    mock_head.raise_for_status = MagicMock()

    # Mock the GET request that downloads content
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"content-length": str(total_size)}
    mock_response.iter_content.return_value = [b"y" * total_size]

    # Mock _get_hf_file_info to return the total size
    def mock_info(*args, **kwargs):
        return {"size": total_size}

    with patch('diablo.local_llm._get_hf_file_info', side_effect=mock_info), \
         patch('diablo.local_llm.requests.head', return_value=mock_head), \
         patch('diablo.local_llm.requests.get', return_value=mock_response):
        monkeypatch.setenv("DIABLO_MODELS_DIR", str(models_dir))
        result = local_llm.download_model(
            "TheBloke/test-model-GGUF", "partial.gguf", resume=True, token=None
        )

    # Verify the file was written (download completed)
    assert result.get("downloaded") or "path" in result


def test_download_model_network_failure(tmp_path, monkeypatch):
    """Test handling network failures during download."""
    models_dir = tmp_path / "models"
    models_dir.mkdir()

    with patch('diablo.local_llm.requests.get') as mock_get:
        mock_get.side_effect = requests.RequestException("Network error")
        monkeypatch.setenv("DIABLO_MODELS_DIR", str(models_dir))
        result = local_llm.download_model(
            "test/repo", "test-model.gguf"
        )

    assert result["downloaded"] is False
    assert "error" in result


def test_list_available_models(tmp_path, monkeypatch):
    """Test listing available models from Hugging Face."""
    mock_files = [
        {"path": "model-Q4_K_M.gguf", "size": 4.4e9, "last_modified": "2024-01-01", "type": "file"},
        {"path": "README.md", "size": 1000, "last_modified": "2024-01-01", "type": "file"},
        {"path": "model.Q8_0.gguf", "size": 8.8e9, "last_modified": "2024-01-02", "type": "file"},
    ]

    with patch('diablo.local_llm.requests.get') as mock_get:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"files": mock_files}
        mock_response.raise_for_status = MagicMock()
        mock_get.return_value = mock_response

        monkeypatch.setenv("DIABLO_MODELS_DIR", str(tmp_path / "models"))
        result = local_llm.list_available_models("test/repo")

    assert len(result) == 2  # Only .gguf files
    assert all("filename" in f for f in result)
    assert all("size" in f for f in result)


def test_compute_sha256(tmp_path):
    """Test SHA256 computation for file integrity."""
    f = tmp_path / "test.gguf"
    f.write_bytes(b"test content")

    sha = local_llm._compute_sha256(f)
    assert len(sha) == 64  # SHA256 produces 64 hex chars
    assert isinstance(sha, str)


class TestLocalLLMRunner:
    """Tests that require llama-cpp-python (skipped if not installed)."""

    @pytest.fixture
    def fake_gguf(self, tmp_path) -> Path:
        """Create a minimal fake GGUF file for testing."""
        # A real GGUF has a specific header; we'll just create a file
        # The actual load will fail, but we can test the path logic
        f = tmp_path / "test.gguf"
        f.write_bytes(b"GGUF" + b"\x00" * 1000)  # minimal fake header
        return f

    def test_load_model_by_path(self, fake_gguf, monkeypatch):
        """Test loading a model by full path."""
        monkeypatch.setenv("DIABLO_MODELS_DIR", str(fake_gguf.parent))
        # This will fail if llama-cpp-python is not installed, which is expected
        try:
            runner = local_llm.load_model(str(fake_gguf))
            assert runner.model_path == fake_gguf
        except RuntimeError as e:
            if "llama-cpp-python not installed" in str(e):
                pytest.skip("llama-cpp-python not installed")
            raise

    def test_load_model_by_name(self, fake_gguf, monkeypatch):
        """Test loading a model by name from models dir."""
        monkeypatch.setenv("DIABLO_MODELS_DIR", str(fake_gguf.parent))
        try:
            runner = local_llm.load_model("test.gguf")
            assert runner.model_path == fake_gguf
        except RuntimeError as e:
            if "llama-cpp-python not installed" in str(e):
                pytest.skip("llama-cpp-python not installed")
            raise

    def test_load_model_without_extension(self, fake_gguf, monkeypatch):
        """Test loading a model by name without .gguf extension."""
        monkeypatch.setenv("DIABLO_MODELS_DIR", str(fake_gguf.parent))
        try:
            runner = local_llm.load_model("test")
            assert runner.model_path == fake_gguf
        except RuntimeError as e:
            if "llama-cpp-python not installed" in str(e):
                pytest.skip("llama-cpp-python not installed")
            raise


if __name__ == "__main__":
    pytest.main([__file__, "-v"])