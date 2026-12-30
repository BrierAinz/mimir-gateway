<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-dia.svg">
  <img src="assets/hero-noche.svg" width="100%" alt="Mímir Gateway · Pozo bajo la luna">
</picture>

# Mímir Gateway

[English](README.md)

**Conecta tu aplicación a varios modelos con una sola dirección local.**

Apunta tu cliente de OpenAI a Mímir y elige entre LM Studio y Ollama. Si falla el servidor y el chat no usa streaming, Mímir puede recurrir una vez al respaldo que configures. Fíjate en qué modelo responde.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/demo-dia.svg">
  <img src="assets/demo-noche.svg" width="100%" alt="Enviar una petición, dirigirla al proveedor local y comprobar el respaldo">
</picture>

```text
north up -> north/main 200 Mint
north down -> south/spare 200 Mint
north up -> north/main 200 Mint
```

## ¿Para qué sirve?

- Cambia el campo `model` de la petición sin cambiar de cliente ni de dirección.
- Configura `MIMIR_FAILOVER_ROUTE` para un segundo intento. En la respuesta de en medio, `south/spare` sustituye a `north/main`.
- Activa el enrutador y pide `auto` para que el clasificador elija la ruta.
- Con proveedores locales, las peticiones se quedan en tu equipo. Elige tu clave y consulta [qué se registra](mimir/).

## Primeros pasos

Desde la raíz del proyecto, crea y activa un entorno local con Python 3.11.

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

En la misma terminal, ejecuta

```sh
python -m pip install -r requirements.txt
python -m examples.demo
```

Los dos proveedores simulados funcionan dentro del cliente de prueba HTTP. No necesitas cuenta ni descargar modelos. Para probar HTTP real en un puerto local temporal, ejecuta `python -m examples.clients` con curl 7.55+ en PATH. Compara [ambas respuestas](examples/clients.txt) y [el código](examples/README.md).

<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/divider-dia.svg">
  <img src="assets/divider-noche.svg" width="100%" alt="">
</picture>

## Cómo funciona

<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/flow-dia.svg">
  <img src="assets/flow-noche.svg" width="100%" alt="Enviar una petición, dirigirla al proveedor local y comprobar el respaldo">
</picture>

Una petición a `/v1/chat/completions` elige proveedor por prefijo. Un nombre sin prefijo consulta el registro. Con `MIMIR_ROUTER_ENABLED=true`, `auto` pide una ruta al clasificador. Si falla, se usa `MIMIR_ROUTER_DEFAULT_ROUTE`.

Para levantar el servicio define `MIMIR_AUTH_TOKEN` en privado en el entorno y ejecuta `python -m mimir.cli`. La dirección inicial es `http://localhost:7001`. Prueba `mimir-responder`. Configura `MIMIR_LMSTUDIO_URL` y `MIMIR_OLLAMA_URL`. Asigna a `MIMIR_FAILOVER_ROUTE` otro proveedor con un modelo instalado, por ejemplo `ollama/spare`. Déjala sin definir para desactivar reintentos.

## Límites y pruebas

Solo el chat sin transmisión progresiva admite un reintento ante un fallo del proveedor. Si vence el plazo, ambos proveedores podrían procesar la petición. Usa destinos de confianza. Los flujos y el adaptador de edición quedan fuera del reintento. Mantén `MIMIR_CODER_AGENT_URL` sin definir salvo que quieras habilitar ediciones. `/health` es público. El servidor registra metadatos en `logs/requests.jsonl`. Consulta `mimir/config.py` y `mimir/tests/test_failover.py`.

```sh
python -B -m pytest -q
```

## Próximos pasos

Sustituye los destinos simulados por modelos instalados y revisa `model` antes de activar el enrutamiento automático.

## Licencia

[MIT](LICENSE) · BrierStudios · [Contribuir](CONTRIBUTING.md) · [Seguridad](SECURITY.md)
