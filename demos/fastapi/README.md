<!-- coderabbit-ai-generated:v1 -->

# FastAPI invoice balance

Run from the repository root with Python 3.12 or later:

~~~sh
python -m venv .venv
.venv/bin/python -m pip install -r demos/fastapi/requirements.txt
.venv/bin/python -m uvicorn app:app --app-dir demos/fastapi --host 127.0.0.1 --port 8000
~~~

In another terminal:

~~~sh
curl -fsS http://127.0.0.1:8000/invoices/balance \
  -H 'Content-Type: application/json' \
  -d '{"amount_cents":1200,"paid_cents":500}'
~~~

Expect `{"balance_cents":700}`. A nonpositive invoice amount or a negative payment returns HTTP 422. Visit [Swagger UI](http://127.0.0.1:8000/docs) for the generated request schema.
