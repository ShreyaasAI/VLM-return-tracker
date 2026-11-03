# Return Tracker

An AI-assisted returns dashboard for clothing stores. Customers' return photos and complaints are logged, a vision-language model (Qwen-VL) identifies the product and the defect, a classic ML model plus hard rules flag risky cases, a reasoning LLM routes each case to a human or handles it automatically, and a Streamlit dashboard shows which products are returned most and what customers complain about.

## How it works

```
photo + complaint
   -> FastAPI
   -> VLM (product_id, defect, severity)
   -> risk model (scikit-learn Pipeline) + duplicate-image check
   -> hard rules -> reasoning LLM (human | auto)
   -> PostgreSQL
   -> Streamlit dashboard (charts, complaints, review queue)
```

- **VLM:** reads the return photo and answers in JSON. Works with a base Qwen-VL from any OpenAI-compatible API, or with your own fine-tuned model.
- **Hard rules (code, run first):** duplicate image, risk flag, unknown product, or price above `PRICE_LIMIT` always go to a human.
- **LLM router:** for the remaining cases it returns `human` or `auto` with a one-sentence reason.
- **Risk model:** `risk.py` compares 7 algorithms on human-reviewed returns and tracks every run in MLflow.
- **Review queue:** staff approve or reject human-routed cases; those decisions become the labels for the risk model.

## Requirements

- Python 3.11
- PostgreSQL (Supabase, Neon, or local)
- An OpenAI-compatible API key for a vision model and a text reasoning model (for example OpenRouter free models)
- Optional, for fine-tuning: a Colab T4 (or a local NVIDIA GPU) and a GPU host for vLLM

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install fastapi uvicorn python-multipart openai streamlit pandas scikit-learn requests pytest pillow mlflow "psycopg[binary]"
```

Set these environment variables (export them or use a `.env` loader):

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | Postgres connection string (Supabase dashboard, or `postgresql://postgres:pw@localhost:5432/postgres` for local) |
| `VLM_URL` | OpenAI-compatible base URL for the vision model, e.g. `https://openrouter.ai/api/v1` |
| `VLM_KEY` | API key for the vision model |
| `VLM_MODEL` | Vision model ID (must accept images) |
| `LLM_URL` | OpenAI-compatible base URL for the routing LLM |
| `LLM_KEY` | API key for the routing LLM |
| `LLM_MODEL` | Text reasoning model ID |
| `CATALOG` | Comma-separated product IDs, printed by `ingest.py` (e.g. `jaket,polo,jeans,gaun`) |

Local Postgres with Docker:

```bash
docker run -e POSTGRES_PASSWORD=pw -p 5432:5432 -d postgres:16
```

## Data layout

```
catalogs/
  clothes/<category>/*.jpg        # e.g. Jaket/, Polo/, Jeans/, Gaun/
  fabrics/<defect folder>/*.jpg   # normal/, torn/, holes/, line stain/
```

`ingest.py` pastes fabric patches onto clothes photos, labels them, and writes `data/train.jsonl`, `data/test.jsonl` and the image folders `data/train/` and `data/test/`. Edit `DEFECT_MAP` in `ingest.py` if your fabric folder names differ.

## Run it

Run these in order from the project folder.

```bash
# 1. Build training/test data and get the CATALOG line
python ingest.py                 # paste the printed CATALOG=... into your env

# 2. Start the API (creates the table on first start)
python -m uvicorn main:app --reload

# 3. Start the dashboard (second terminal)
streamlit run ui.py

# 4. Check one image at http://localhost:8000/docs before seeding

# 5. Fill the database with test returns (about 8 minutes for 100 images)
python seed.py

# 6. In the dashboard's Review queue, approve or reject 40+ cases
#    (both outcomes are needed to train the risk model)

# 7. Train and compare risk models, then restart the API to load the best one
python risk.py
mlflow ui --backend-store-uri sqlite:///mlflow.db   # http://localhost:5000
```

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/returns` | Submit a return (form fields: `customer_id`, `complaint`, `days_since_purchase`, `price`, `image`) |
| `GET` | `/returns` | List all returns, newest first |
| `POST` | `/returns/{id}/resolve?status=approved\|rejected` | Record a human decision |

Interactive docs: `http://localhost:8000/docs`.

## Dashboard

- **Most returned:** bar charts of returns per product and per defect, plus a complaints table filterable by product.
- **Review queue:** human-routed cases with the photo, detected product and defect, complaint, and routing reason. Approve or reject here.
- **Submit test:** upload a photo and fill in the form to try the whole pipeline.

## Fine-tuning the VLM (optional)

The app works on a base vision model. Fine-tuning can be added later without code changes.

1. Train on `data/train.jsonl` with Unsloth (Colab T4, QLoRA). Use the exact prompt from `VLM_PROMPT` in `ai.py`, with the same `CATALOG` string.
2. Push merged 16-bit weights to Hugging Face: `model.push_to_hub_merged('you/returns-vlm', tokenizer, save_method='merged_16bit', token='hf_...')`.
3. Serve with vLLM on a GPU: `vllm serve you/returns-vlm --dtype half --max-model-len 4096 --api-key mysecret`.
4. Point only the VLM at it: set `VLM_URL`, `VLM_KEY`, `VLM_MODEL`.
5. Compare against the base model: `python eval.py` (uses `data/test.jsonl`) and `python eval.py data/real_test.jsonl` (15-20 real phone photos you add). Runs are logged to MLflow.

Keep the fine-tuned model only if it beats the base model on real photos.

## Tests

```bash
pytest
```

## Project structure

```
db.py          Postgres connection and the returns table
ai.py          VLM call (look), LLM routing (decide), JSON parsing
main.py        FastAPI endpoints
risk.py        scikit-learn Pipeline, 7 algorithms, MLflow tracking
ui.py          Streamlit dashboard
ingest.py      Builds training/test data from catalogs/
seed.py        Fills the database with test returns
eval.py        Scores a VLM on a test set, logs to MLflow
test_ai.py     Unit tests
uploads/       Saved return photos (paths stored in Postgres)
data/          Generated by ingest.py
risk_model.joblib   Best risk model, written by risk.py
mlflow.db      MLflow tracking store
```

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `422 ... complaint Field required` | The form field is missing or blank. Make sure `ui.py` sends `complaint` (singular) and the box is not empty, or give the field a default of `''` in `main.py`. |
| Review queue is empty | It only shows `route == human` and `status == new`. Check the API response for errors; `auto` cases appear only in the Most returned table. A price above `PRICE_LIMIT` forces the human route for testing. |
| `Expecting value: line 1 column 1` | The VLM reply was empty or not JSON. Print the raw reply and finish reason in `ask()`. Common causes: a reasoning model used up `max_tokens`, the model does not accept images, a free-tier rate limit, or prose around the JSON. |
| `ModuleNotFoundError: No module named 'psycopg'` | Installed into a different Python than the one running uvicorn. Run `python -m pip install "psycopg[binary]"` and start with `python -m uvicorn`. |
| `risk.py` exits asking for labeled rows | You need 40+ human-resolved returns with both approved and rejected outcomes. Use the Review queue. |
| Many `unknown` products or `llm failed` reasons | The fallback is hiding an API problem (rate limit, wrong model, no image support). Check the server log and test one image in `/docs`. |

## Known limits

- Product identification is at category level (the clothes folder name), not SKU.
- Bill OCR, login, and a customer-facing app are not included. Price and days since purchase come from the submit form.
- Features for the risk model must be known before the decision. Never use `status`, `route`, `reason` or `anomaly` as features.
- Scores on the composite (pasted-patch) test set are inflated. Trust real photos.
- Free-tier models can change, rate-limit, or disappear. Keep model IDs in environment variables.
- Only human-routed cases get labels, so the risk model's training sample leans toward risky cases.
- Retrain `risk.py` after swapping the VLM, because `defect` and `severity` come from it.
