<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-dia.svg">
  <img src="assets/hero-noche.svg" width="100%" alt="Mímir Gateway · Well beneath a moonlit sky">
</picture>

# Mímir Gateway

[Español](README.es.md)

**One local endpoint for your chat models.**

Point your OpenAI client at Mímir to switch between LM Studio and Ollama. If a server fails, Mímir can try your backup once for non-streaming chat. Check the model in each reply below.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/demo-dia.svg">
  <img src="assets/demo-noche.svg" width="100%" alt="send a model request → route to the local provider → check the fallback path">
</picture>

```text
north up -> north/main 200 Mint
north down -> south/spare 200 Mint
north up -> north/main 200 Mint
```

## Why use it?

- Switch models by changing the request’s `model` field. Keep the same client and base URL.
- Set `MIMIR_FAILOVER_ROUTE` for one retry. In the middle reply above, `south/spare` takes over from `north/main`.
- Enable the router and send `auto` to let the classifier pick a route.
- Use local providers to keep requests on your computer. Set your own key and inspect [what gets logged](mimir/).

## Quick start

From the project root, create and activate a local environment with Python 3.11.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS (bash, zsh)**

```sh
python3.11 -m venv .venv
source .venv/bin/activate
```

In the same terminal, run

```sh
python -m pip install -r requirements.txt
python -m examples.demo
```

Two simulated providers run inside the HTTP test client. No model download or account is required. To try real HTTP on a temporary local port, run `python -m examples.clients` with curl 7.55+ on PATH. Compare [both replies](examples/clients.txt) and [client code](examples/README.md).

<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/divider-dia.svg">
  <img src="assets/divider-noche.svg" width="100%" alt="">
</picture>

## How it works

<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/flow-dia.svg">
  <img src="assets/flow-noche.svg" width="100%" alt="request → route → fallback">
</picture>

A request to `/v1/chat/completions` selects a provider by prefix. A bare model name searches the registry. With `MIMIR_ROUTER_ENABLED=true`, `auto` asks a classifier to choose a route. A classifier failure uses `MIMIR_ROUTER_DEFAULT_ROUTE`.

For a live server, set `MIMIR_AUTH_TOKEN` privately in the environment and run `python -m mimir.cli`. The default address is `http://localhost:7001`. Try `mimir-responder` first. Configure `MIMIR_LMSTUDIO_URL` and `MIMIR_OLLAMA_URL` for your upstreams. Set `MIMIR_FAILOVER_ROUTE` to a different provider and installed model, for example `ollama/spare`. Leave it unset to disable retries.

## Limits and tests

Only non-streaming chat can retry once on a provider failure. A timeout can mean both providers processed a request. Use trusted endpoints. Streaming and the optional editing adapter never switch mid-request. Keep `MIMIR_CODER_AGENT_URL` unset unless you intend to enable edits. `/health` is public. The server writes request metadata to `logs/requests.jsonl`. Inspect `mimir/config.py` and `mimir/tests/test_failover.py` for the settings and exclusions.

```sh
python -B -m pytest -q
```

## Next steps

Replace the simulated targets with your own model IDs and check the returned `model` before enabling automatic routing.

## License

[MIT](LICENSE) · BrierStudios · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
