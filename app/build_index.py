import os
import numpy as np
import pandas as pd
from pathlib import Path
from sentence_transformers import SentenceTransformer
import faiss
from rank_bm25 import BM25Okapi
from app.utils import clean_text

CATALOG_CSV = "./data/all_links_with_tags_minimal_attributes_with_flags.csv"
ART_DIR = Path("./artifacts"); ART_DIR.mkdir(exist_ok=True, parents=True)

# 1) Load catalogue
df = pd.read_csv(CATALOG_CSV)

# Keep only “individual test solutions”; drop “Pre-packaged Job Solutions” per spec.
if "category" in df.columns:
    df = df[df["category"].str.contains("individual", case=False, na=False)]

# Canonical text field
for col in ["title","description","job_levels","test_type","duration_minutes"]:
    if col not in df.columns: df[col] = ""

df["title"] = df["title"].map(clean_text)
df["description"] = df["description"].map(clean_text)
df["job_levels"] = df["job_levels"].map(clean_text)
df["test_type"] = df["test_type"].map(lambda x: x.upper() if isinstance(x,str) else "")
df["duration_minutes"] = pd.to_numeric(df["duration_minutes"], errors="coerce")

df["id"] = range(len(df))
df["text"] = (
    df["title"].astype(str)
    + "\n\nDESCRIPTION:\n" + df["description"].astype(str)
    + "\n\nJOB LEVELS:\n" + df["job_levels"].astype(str)
    + "\n\nTEST TYPE:\n" + df["test_type"].astype(str)
)

# 2) Embedding model with CPU/GPU fallback
device = "cuda" if os.environ.get("CUDA_VISIBLE_DEVICES", "") != "" else "cpu"
try:
    model = SentenceTransformer("intfloat/e5-large-v2", device=device)
except Exception:
    model = SentenceTransformer("intfloat/e5-large-v2", device="cpu")

emb = model.encode(df["text"].tolist(), batch_size=64, normalize_embeddings=True, convert_to_numpy=True).astype("float32")

# 3) FAISS index (inner product == cosine on normalized vecs)
d = emb.shape[1]
index = faiss.IndexFlatIP(d)
index.add(emb)

# 4) BM25 sparse index
def tokenize(s: str):
    return [t for t in s.lower().split()]
bm25_corpus = [tokenize(t) for t in df["text"].tolist()]
bm25 = BM25Okapi(bm25_corpus)

# 5) Save artifacts
np.save(ART_DIR / "embeddings.npy", emb)
faiss.write_index(index, str(ART_DIR / "faiss.index"))
df.to_parquet(ART_DIR / "meta.parquet", index=False)

# BM25 serialize (vocabless; we store tokens per doc to rebuild quickly)
import pickle
with open(ART_DIR / "bm25.pkl", "wb") as f:
    pickle.dump({"corpus": bm25_corpus}, f)

print(f"DONE. rows: {len(df)}")
