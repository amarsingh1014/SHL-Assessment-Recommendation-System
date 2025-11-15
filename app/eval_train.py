import pandas as pd
from app.recommend import Recommender

# Train sheet provided in the assignment :contentReference[oaicite:5]{index=5}
df = pd.read_excel("./data/Gen_AI Dataset.xlsx", sheet_name="Train-Set")

rec = Recommender()
queries = df['Query'].unique().tolist()

scores = []
for q in queries:
    gold = set(df[df['Query']==q]['Assessment_url'].tolist())
    preds_min, _ = rec.recommend(q, k=10)
    preds = set(p["url"] for p in preds_min)
    hit = len(gold.intersection(preds))
    denom = len(gold) if len(gold)>0 else 1
    recall = hit / denom
    scores.append(recall)
    print(f"{q[:60]!r} -> recall@10: {recall:.3f}")

print("-"*50)
print(f"MEAN Recall@10 on TRAIN: {sum(scores)/len(scores):.4f}")