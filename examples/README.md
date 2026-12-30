# Two clients, one local endpoint

Run `python -m examples.clients` with curl 7.55+ on PATH. It starts a local server on a free port, sends [the same request](request.json) through both clients, checks the replies and stops the server. See [the output](clients.txt).

For a running gateway use the following examples from the project root. Set MIMIR_AUTH_TOKEN privately to the same value in both processes. Keep authorization out of shared shell histories and logs.

```sh
printf 'Authorization: Bearer %s\n' "$MIMIR_AUTH_TOKEN" | curl --noproxy '*' --fail -H @- -H 'Content-Type: application/json' --data-binary @examples/request.json http://localhost:7001/v1/chat/completions
```

```python
import json, os
from pathlib import Path
from openai import OpenAI

with OpenAI(base_url="http://localhost:7001/v1", api_key=os.environ["MIMIR_AUTH_TOKEN"]) as client:
    request = json.loads(Path("examples/request.json").read_text())
    reply = client.chat.completions.create(**request)
    print(reply.choices[0].message.content)
```

The diagnostic responder echoes the input. To query a model, replace the model field with an installed provider/model pair.
