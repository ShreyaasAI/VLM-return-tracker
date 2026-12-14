# batch_label.py
import os, uuid, hashlib, random, time
from pathlib import Path
from routers.ai import look
from schema.db import con

# ---------- CONFIG ----------
IMAGE_FOLDER =Path( "data/test")      # change to your folder
# or put real photos here: "data/real_photos"

# How many images to process (set to 40+)
MAX_IMAGES = 50

# Simple defaults – change if you want
DEFAULT_PRICE = random.randint(800,3000)
DEFAULT_DAYS  = 7
# ----------------------------

def get_status():
    """Interactive label. Type a or r. Empty = random."""
    while True:
        s = input("  status [a]pproved / [r]ejected / [Enter]=random → ").strip().lower()
        if s == "":
            return random.choice(["approved", "rejected"])
        if s in ("a", "approved"):
            return "approved"
        if s in ("r", "rejected"):
            return "rejected"
        print("    type a or r")

def main():
    folder = Path(IMAGE_FOLDER)
    files = sorted([p for p in folder.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}])
    files = files[:MAX_IMAGES]

    print(f"Found {len(files)} images in {folder}")
    print("For each image the VLM will run, then you label approved/rejected.\n")

    for i, path in enumerate(files, 1):
        print(f"\n[{i}/{len(files)}] {path.name}")

        # 1. VLM
        try:
            v = look(str(path))
            print(f"  VLM → product={v['product_id']}  defect={v['defect']}  severity={v['severity']}")
        except Exception as e:
            print(f"  VLM failed: {e}")
            v = {"product_id": "unknown", "defect": "none", "severity": "low"}

        # 2. You label the final decision
        status = get_status()

        # 3. Fake the rest of the row (enough for risk.py)
        customer_id = f"batch_{random.randint(1, 40)}"
        image_hash  = hashlib.sha256(path.read_bytes()).hexdigest()
        n = con.execute("SELECT COUNT(*) FROM returns WHERE customer_id=%s", (customer_id,)).fetchone()[0]

        rec = {
            "customer_id": customer_id,
            "reason": "batch labelled",
            "image_path": str(path),
            "image_hash": image_hash,
            "product_id": v["product_id"],
            "defect": v["defect"],
            "severity": v["severity"],
            "days_since_purchase": DEFAULT_DAYS,
            "price": DEFAULT_PRICE,
            "duplicate": 0,
            "return_status": "human",          # doesn't matter
            
            "status": status,          # <-- this is what risk.py needs
        }

        cols = ", ".join(rec.keys())
        placeholders = ", ".join(["%s"] * len(rec))
        con.execute(f"INSERT INTO returns ({cols}) VALUES ({placeholders})", list(rec.values()))
        print(f"  → inserted as {status}")

        # tiny sleep so free-tier VLM doesn't rate-limit you
        time.sleep(1.5)

    print("\nDone. Now check how many labelled rows you have:")
    print("  SELECT status, COUNT(*) FROM returns GROUP BY status;")
    print("When you have ≥40 with both approved and rejected, run:")
    print("  python risk.py")

if __name__ == "__main__":
    main()