"""Generate submission.jsonl from expanded dataset/test_pairs.json."""
import json
from pathlib import Path
from bot import compose
ROOT = Path(__file__).parent

def load(folder, key):
    result = {}
    for path in (ROOT / "expanded" / folder).glob("*.json"):
        item = json.loads(path.read_text(encoding="utf-8"))
        result[item[key]] = item
    return result

categories = load("categories", "slug")
merchants = load("merchants", "merchant_id")
customers = load("customers", "customer_id")
triggers = load("triggers", "id")
pairs = json.loads((ROOT / "expanded" / "test_pairs.json").read_text(encoding="utf-8"))["pairs"]
with (ROOT / "submission.jsonl").open("w", encoding="utf-8") as out:
    for pair in pairs:
        merchant = merchants[pair["merchant_id"]]
        customer = customers.get(pair.get("customer_id")) if pair.get("customer_id") else None
        result = compose(categories[merchant["category_slug"]], merchant, triggers[pair["trigger_id"]], customer)
        out.write(json.dumps({"test_id": pair["test_id"], **result}, ensure_ascii=False) + "\n")
print(f"Wrote {len(pairs)} test responses to submission.jsonl")
