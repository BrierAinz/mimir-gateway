import pytest
from fastapi.testclient import TestClient
from mimir import server, config
from mimir.providers import Registry, ProviderError
from examples.demo import Simulated


@pytest.mark.parametrize(
    "primary,backup,status,expected",
    [
        ("north", "south/spare", 400, 400),
        ("north", "north/again", 502, 502),
        ("aider", "south/spare", 502, 502),
        ("north", "aider/spare", 502, 502),
        ("north", None, 502, 502),
        ("north", "south/spare", 502, 502),
    ],
)
def test_retry_limits(primary, backup, status, expected, monkeypatch):
    first, second = Simulated(primary), Simulated("south")

    async def fail(payload):
        first.calls.append(payload["model"])
        raise ProviderError("Unavailable", status)

    first.chat = fail
    second.online = False
    monkeypatch.setattr(server, "_registry", Registry([first, second]))
    s = config.get_settings()
    s.auth_required = False
    s.failover_route = backup
    with TestClient(server.app) as client:
        r = client.post(
            "/v1/chat/completions",
            json={
                "model": primary + "/main",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        )
    assert r.status_code == expected
    assert first.calls == ["main"]
    assert second.calls == (
        ["spare"]
        if primary == "north" and backup == "south/spare" and status == 502
        else []
    )


def test_stream_stays_on_first_provider(monkeypatch):
    first, second = Simulated("north"), Simulated("south")

    async def stream(payload):
        yield b"data: partial\n\n"
        raise ProviderError("Disconnected")

    first.chat_stream = stream

    async def unexpected(payload):
        raise AssertionError("Stream unexpectedly retried")
        yield b""

    second.chat_stream = unexpected
    monkeypatch.setattr(server, "_registry", Registry([first, second]))
    s = config.get_settings()
    s.auth_required = False
    s.failover_route = "south/spare"
    with TestClient(server.app) as client:
        r = client.post(
            "/v1/chat/completions",
            json={
                "stream": True,
                "model": "north/main",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        )
    assert r.headers["x-mimir-route"] == "north/main"
    assert "partial" in r.text and "provider_error" in r.text
    assert r.text.count("[DONE]") == 1 and not second.calls


@pytest.mark.parametrize("status,expected", [(400, 400), (503, 502), (200, 502)])
async def test_invalid_upstream_response(monkeypatch, status, expected):
    import httpx
    from mimir.providers.lmstudio import LMStudioProvider

    async def post(self, url, **kwargs):
        return httpx.Response(
            status, content=b"invalid", request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with pytest.raises(ProviderError) as failure:
        await LMStudioProvider("http://localhost/v1").chat({})
    assert failure.value.status_code == expected
