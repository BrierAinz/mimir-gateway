# Contributing

Use a clean Python 3.11 virtual environment. From the project root run

```sh
python -m pip install -r requirements.txt
python -B -m pytest -q
```

Keep tests offline. Simulate providers and verify how many times each request is sent.
Use original or licensed fixtures and document their origin. Run the demo in both README versions. Include actual output and platform limitations in your pull request.
