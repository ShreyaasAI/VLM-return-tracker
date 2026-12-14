"""Return intake shared by the FastAPI app and the Streamlit UI: VLM look -> hard rules / LLM route -> DB."""
import hashlib, io, os, uuid
from pathlib import Path
import joblib
import pandas as pd
from PIL import Image
from .routers.ai import decide, look
from .models.risk import C, F, risk_score
from .schema.db import con

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MODEL = joblib.load('risk_model.joblib') if os.path.exists('risk_model.joblib') else None
# image bytes live in the DB because Streamlit Cloud's disk is wiped on every restart
con.execute('ALTER TABLE returns ADD COLUMN IF NOT EXISTS image BYTEA')


def anomaly(row):
    if MODEL is None:
        return 0  # shortcut: no trained model yet, run models/comaprison.py
    return int(risk_score(MODEL['pipe'], pd.DataFrame([row])[F + C])[0] > MODEL['risky_threshold'])


def submit(customer_id, complaint, days_since_purchase, price, data):
    if len(data) > 5_000_000:
        raise ValueError('image too large, max 5MB')
    try:
        Image.open(io.BytesIO(data)).verify()  # don't trust the client's content-type
    except Exception:
        raise ValueError('file is not a valid image')
    h = hashlib.sha256(data).hexdigest()
    path = UPLOAD_DIR / (uuid.uuid4().hex + ".jpg")
    path.write_bytes(data)
    dup = int(con.execute('SELECT 1 FROM returns WHERE image_hash=%s', (h,)).fetchone() is not None)
    n = con.execute('SELECT COUNT(*) FROM returns WHERE customer_id=%s', (customer_id,)).fetchone()[0]
    row = dict(days_since_purchase=days_since_purchase, price=price, customer_returns=n)
    v = look(str(path))
    case = dict(**row, complaints=complaint, **v, duplicate=dup, anomaly=anomaly({**row, **v, 'duplicate': dup}))
    d = decide(case)
    rec = dict(**case, customer_id=customer_id, image_path=str(path), image_hash=h, **d,
               status='new' if d['route'] == 'human' else 'auto_approved')
    con.execute('INSERT INTO returns(' + ','.join(rec) + ',image) VALUES(' + ','.join(['%s'] * (len(rec) + 1)) + ')',
                list(rec.values()) + [data])
    return rec


def resolve(rid, status):
    if status not in ('approved', 'rejected'):
        raise ValueError('bad status')
    # only pending human-queue items; stops double-clicks / stale tabs from flipping a decision
    return con.execute("UPDATE returns SET status=%s WHERE id=%s AND status='new'", (status, rid)).rowcount == 1
