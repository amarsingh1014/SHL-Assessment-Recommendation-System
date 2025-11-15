import os, pickle, numpy as np, pandas as pd, faiss, logging, time, hashlib
from sentence_transformers import SentenceTransformer, CrossEncoder
from rank_bm25 import BM25Okapi
from typing import Tuple, List, Dict, Any

logger = logging.getLogger("uvicorn.error")
ART_DIR = "./artifacts"

class Recommender:
    def __init__(self):
        t0 = time.time()
        self.meta = pd.read_parquet(f"{ART_DIR}/meta.parquet")
        self.index = faiss.read_index(f"{ART_DIR}/faiss.index")
        self.emb = np.load(f"{ART_DIR}/embeddings.npy")

        # Device fallback
        dev = "cuda" if os.environ.get("CUDA_VISIBLE_DEVICES","") != "" else "cpu"
        try:
            self.sbert = SentenceTransformer("intfloat/e5-large-v2", device=dev)
        except Exception:
            self.sbert = SentenceTransformer("intfloat/e5-large-v2", device="cpu")
        try:
            self.ce = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2", device=dev)
        except Exception:
            self.ce = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2", device="cpu")

        with open(f"{ART_DIR}/bm25.pkl","rb") as f:
            blob = pickle.load(f)
        self.bm25 = BM25Okapi(blob["corpus"])
        
        # simple in-memory TTL cache for demo/repeat queries
        self._cache: Dict[str, Tuple[float, Tuple[List[Dict[str,Any]], List[Dict[str,Any]]]]] = {}
        self._cache_ttl = 300.0  # seconds
        self._cache_max = 500
        logger.info("Recommender init done in %.2fs", time.time()-t0)

        
    def _cache_get(self, qkey: str):
        ent = self._cache.get(qkey)
        if not ent: return None
        ts, val = ent
        if time.time() - ts > self._cache_ttl:
            del self._cache[qkey]; return None
        return val

    def _cache_set(self, qkey: str, val):
        if len(self._cache) >= self._cache_max:
            # simple eviction: pop oldest
            oldest = min(self._cache.items(), key=lambda it: it[1][0])[0]
            self._cache.pop(oldest, None)
        self._cache[qkey] = (time.time(), val)    

    def _normalize(self, x: np.ndarray) -> np.ndarray:
        x = x.astype("float32")
        n = np.linalg.norm(x, axis=1, keepdims=True) + 1e-12
        return x / n

    def _mmr_balanced(self, idxs, scores, k, lambda_div=0.5):
        """
        MMR with mild diversification across test_type buckets (K: Knowledge/Skills, P: Personality/Behavior),
        as the assignment expects balance when a query spans multiple domains :contentReference[oaicite:1]{index=1}.
        """
        chosen = []
        vects = self._normalize(self.emb[idxs])
        test_types = self.meta.iloc[idxs]["test_type"].fillna("").str.upper().map(lambda s: "P" if "P" in s else ("K" if "K" in s else "U")).tolist()

        while len(chosen) < min(k, len(idxs)):
            if not chosen:
                best = int(np.argmax(scores))
                chosen.append(best); continue
            cand_set = [i for i in range(len(idxs)) if i not in chosen]
            # penalize picking too many from same bucket consecutively
            last_type = test_types[chosen[-1]]
            type_penalty = np.array([0.2 if test_types[i]==last_type else 0.0 for i in cand_set], dtype="float32")

            # MMR score
            sim_to_chosen = []
            for i in cand_set:
                sim_i = 0.0
                for j in chosen:
                    sim_i = max(sim_i, float(vects[i] @ vects[j]))
                sim_to_chosen.append(sim_i)
            sim_to_chosen = np.array(sim_to_chosen, dtype="float32")

            mmr = (1 - lambda_div) * scores[cand_set] - lambda_div * sim_to_chosen - type_penalty
            next_i = cand_set[int(np.argmax(mmr))]
            chosen.append(next_i)
        return [idxs[i] for i in chosen]

    def recommend(self, query: str, k: int = 10, candidate_size: int = 200, alpha_ce: float = 0.55, solution_penalty: float = 0.4):
        # Detect URL vs text
        t_start = time.time()
        qnorm = query.strip()
        qkey = hashlib.sha1(qnorm.encode("utf-8")).hexdigest() + f":{k}:{candidate_size}:{alpha_ce}"
        cached = self._cache_get(qkey)
        if cached:
            logger.info("recommend cache HIT (%.3fs)", time.time()-t_start)
            return cached

        # Detect URL vs text
        if qnorm.lower().startswith(("http://","https://")):
            from app.utils import fetch_url_text
            qtext = fetch_url_text(query) or query
        else:
            qtext = query

        # 1) Dense candidate gen
        qvec = self.sbert.encode([qtext], normalize_embeddings=True, convert_to_numpy=True).astype("float32")
        _, I = self.index.search(qvec, candidate_size)
        faiss_idxs = I[0].tolist()

        # 2) Sparse candidate gen
        toks = qtext.lower().split()
        bm_scores = self.bm25.get_scores(toks)
        bm_order = np.argsort(bm_scores)[::-1][:candidate_size].tolist()

        # 3) Merge candidates
        cand_idxs = list(dict.fromkeys(faiss_idxs + bm_order))  # de-dup, keep order

        if not cand_idxs: return []

        cand_texts = self.meta.iloc[cand_idxs]["text"].astype(str).tolist()
        # Dense sim for merged
        cand_emb = self.emb[cand_idxs].astype("float32")
        dense_sim = (qvec @ cand_emb.T).ravel()

        # CE scores
        pairs = [(qtext, t) for t in cand_texts]
        ce_scores = self.ce.predict(pairs).astype("float32")

        # Normalize
        def minmax(x):
            x = x.astype("float32")
            mn, mx = float(x.min()), float(x.max())
            if mx - mn < 1e-9: return np.zeros_like(x)
            return (x - mn) / (mx - mn)

        d_norm = minmax(dense_sim)
        ce_norm = minmax(ce_scores)
        final = alpha_ce * ce_norm + (1 - alpha_ce) * d_norm

        # Penalize too-long tests
        durations = self.meta.iloc[cand_idxs]["duration_minutes"].fillna(0).to_numpy("float32")
        final = final - (solution_penalty * (durations > 60).astype("float32"))

        # Balanced MMR selection
        order = np.argsort(final)[::-1]
        ordered_idxs = [cand_idxs[i] for i in order]
        ordered_scores = final[order]
        top_idxs = self._mmr_balanced(ordered_idxs, ordered_scores, k=k)

        # Format (minimum 1, maximum 10, include name+URL per spec) :contentReference[oaicite:2]{index=2}
        out = []
        for idx in top_idxs[:k]:
            row = self.meta.iloc[idx]
            url = str(row.get("url","")).replace("/products/", "/solutions/products/")
            out.append({
                "name": str(row.get("title","")).strip(),
                "url": url,
                "test_type": str(row.get("test_type","")).strip(),  # helpful in UI; not required by spec
                "duration_minutes": float(row.get("duration_minutes")) if pd.notna(row.get("duration_minutes")) else None
            })
        # Keep only required fields for API compliance while returning ‘full’ for app
        minimal = [{"name": o["name"], "url": o["url"]} for o in out]
        self._cache_set(qkey, (minimal, out))
        logger.info("recommend done in %.3fs (candidates=%d rerank=%d)", time.time()-t_start, len(cand_idxs))
        return minimal, out
