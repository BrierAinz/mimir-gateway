"""Run curl and the OpenAI SDK against an ephemeral local diagnostic endpoint."""

import argparse
import json
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

import httpx
from openai import OpenAI
import uvicorn
from mimir.config import Settings
from mimir.server import app


def ask(url, secret):
    request = Path(__file__).with_name("request.json")
    # Pass authorization on stdin so the command line contains no secret.
    result = subprocess.run(
        [
            "curl",
            "--disable",
            "--noproxy",
            "*",
            "--silent",
            "--show-error",
            "--fail",
            "--max-time",
            "10",
            "-H",
            "@-",
            "-H",
            "Content-Type: application/json",
            "--data-binary",
            "@" + str(request),
            url + "/chat/completions",
        ],
        input=f"Authorization: Bearer {secret}\n".encode(),
        stdout=subprocess.PIPE,
        check=True,
    )
    via_curl = json.loads(result.stdout)["choices"][0]["message"]["content"]
    with OpenAI(
        base_url=url,
        api_key=secret,
        http_client=httpx.Client(trust_env=False),
        max_retries=0,
    ) as client:
        response = client.chat.completions.create(**json.loads(request.read_text()))
    via_sdk = response.choices[0].message.content
    if via_curl != via_sdk or "Name a green herb." not in via_curl:
        raise RuntimeError("Unexpected diagnostic response")
    for name, reply in (("curl", via_curl), ("OpenAI SDK", via_sdk)):
        print(name, reply.splitlines()[2])


def run():
    import secrets

    with TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("localhost", 0))
        settings = Settings(
            _env_file=None,
            auth_required=True,
            auth_token=secrets.token_urlsafe(32),
            log_dir=Path(folder),
        )
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False, ws="none")
        )
        worker = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        with patch("mimir.config._settings", settings):
            worker.start()
            try:
                for _ in range(200):
                    if server.started:
                        break
                    time.sleep(0.025)
                else:
                    raise RuntimeError("Local server did not start")
                ask(f"http://localhost:{sock.getsockname()[1]}/v1", settings.auth_token)
            finally:
                server.should_exit = True
                worker.join(10)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    run()
