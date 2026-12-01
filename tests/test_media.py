"""Media store round trip (GitHub release assets, HTTP mocked)."""
from diablo import media
from diablo.config import ROOT


class R:
    def __init__(self, status=200, data=None, content=b""):
        self.status_code, self._data, self.content = status, data, content

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, n):
        yield self.content


def test_put_then_restore(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    media._release.clear()
    store = {}
    f = ROOT / "renders" / "test-media" / "reel.mp4"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"VIDEO")

    def get(url, **kw):
        if url.endswith("releases/tags/media"):
            return R(200, {"id": 1, "upload_url": "https://uploads/x/assets{?name,label}"})
        if url.endswith("releases/1/assets"):
            return R(200, [{"id": i, "name": n} for i, n in enumerate(store)])
        return R(200, content=list(store.values())[0])

    def post(url, params=None, data=None, **kw):
        store[params["name"]] = data.read()
        return R(201, {})

    monkeypatch.setattr(media.requests, "get", get)
    monkeypatch.setattr(media.requests, "post", post)
    monkeypatch.setattr(media.requests, "delete", lambda *a, **k: R(204))
    assert media.put(f) == "renders__test-media__reel.mp4"
    f.unlink()
    assert media.restore(f) and f.read_bytes() == b"VIDEO"
    f.unlink()
