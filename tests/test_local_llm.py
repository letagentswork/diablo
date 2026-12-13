"""Tests for the disk-streaming local LLM runner."""
from pathlib import Path
import pytest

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