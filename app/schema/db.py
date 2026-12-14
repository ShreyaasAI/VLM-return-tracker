import os, psycopg
from dotenv import load_dotenv
load_dotenv()
con = psycopg.connect(conninfo=os.environ["DATABASE_URL"], autocommit=True)
con.execute('''CREATE TABLE IF NOT EXISTS returns(
  id SERIAL PRIMARY KEY, created TIMESTAMPTZ DEFAULT now(),
  customer_id TEXT, complaints TEXT, image_path TEXT, image_hash TEXT,
  product_id TEXT, defect TEXT, severity TEXT,
  days_since_purchase INT, price REAL, customer_returns INT,
  anomaly INT, duplicate INT, route TEXT, reason TEXT, status TEXT)''')
# CREATE IF NOT EXISTS never alters an older table (the Supabase one predates these columns), so add them
for col in ('complaints TEXT', 'customer_returns INT', 'anomaly INT', 'route TEXT'):
    con.execute('ALTER TABLE returns ADD COLUMN IF NOT EXISTS ' + col)
con.execute('''CREATE TABLE IF NOT EXISTS users(
  email TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, created TIMESTAMPTZ DEFAULT now())''')