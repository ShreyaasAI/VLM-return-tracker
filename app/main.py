from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from psycopg.rows import dict_row
from . import pipeline
from .schema.db import con

app = FastAPI()


@app.post('/returns')
async def create(customer_id: str = Form(...), complaint: str = Form(...),
                 days_since_purchase: int = Form(...), price: float = Form(...),
                 image: UploadFile = File(...)):
    try:
        return pipeline.submit(customer_id, complaint, days_since_purchase, price, await image.read())
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get('/returns')
def list_returns():
    with con.cursor(row_factory=dict_row) as c:
        rows = c.execute('SELECT * FROM returns ORDER BY id DESC').fetchall()
    return [{k: v for k, v in r.items() if k != 'image'} for r in rows]  # raw bytes aren't JSON


@app.post('/returns/{rid}/resolve')
def resolve(rid: int, status: str):
    try:
        if not pipeline.resolve(rid, status):
            raise HTTPException(409, 'return not found or already resolved')
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {'ok': True}
