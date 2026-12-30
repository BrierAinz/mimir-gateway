"""Exercise the HTTP endpoint in process without a server or model downloads."""

from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from mimir import server
from mimir.config import Settings
from mimir.providers import Registry, ProviderError


class Simulated:
    def __init__(self, name):
        self.name = name
        self.online = True
        self.calls = []

    async def chat(self, payload):
        self.calls.append(payload["model"])
        if not self.online:
            raise ProviderError("Offline")
        return {
            "id": "demo",
            "object": "chat.completion",
            "created": 1,
            "model": payload["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "Mint"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }


def run():
    first, second = Simulated("north"), Simulated("south")
    with TemporaryDirectory() as folder:
        settings = Settings(
            _env_file=None,
            auth_required=False,
            router_enabled=False,
            failover_route="south/spare",
            log_dir=Path(folder),
        )
        with (
            patch("mimir.config._settings", settings),
            patch.object(server, "_registry", Registry([first, second])),
            patch.object(server, "_router", None),
            TestClient(server.app) as client,
        ):
            for online in (True, False, True):
                first.online = online
                response = client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "north/main",
                        "messages": [{"role": "user", "content": "Name a green herb."}],
                    },
                )
                response.raise_for_status()
                data = response.json()
                print(
                    "north",
                    "up" if online else "down",
                    "->",
                    data["model"],
                    response.status_code,
                    data["choices"][0]["message"]["content"],
                )
    return first.calls, second.calls


if __name__ == "__main__":
    run()
