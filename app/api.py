from pathlib import Path
import hashlib
import logging
import os
import time
import asyncio
from typing import Optional, Any, Dict, List

import numpy as np
import pandas as pd
from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="SHL Assessment Recommender API")

# Development-friendly CORS so a local Vite dev server (default: http://localhost:5173)
# can call this API from the browser. For production, tighten this to specific origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# globals
rec: Optional[object] = None
ART_DIR = Path(os.environ.get("ARTIFACTS_DIR", "artifacts"))
RECOMMEND_TIMEOUT = float(os.environ.get("RECOMMEND_TIMEOUT", "300"))


class RecommendResponse(BaseModel):
    query: str
    recommendations: List[Dict[str, Any]]


@app.on_event("startup")
def load_recommender():
    global rec
    try:
        # lazy import of heavy Recommender class
        from app.recommend import Recommender  # noqa: WPS300

        logger.info("ARTIFACTS_DIR=%s", ART_DIR)
        meta_path = ART_DIR / "meta.parquet"
        emb_path = ART_DIR / "embeddings.npy"

        # instantiate recommender (may load models/index)
        rec = Recommender()
        logger.info("Recommender instance created")

        # load metadata and validate
        if not meta_path.exists():
            logger.error("meta.parquet not found at %s", meta_path)
            raise FileNotFoundError(meta_path)
        if not emb_path.exists():
            logger.error("embeddings.npy not found at %s", emb_path)
            raise FileNotFoundError(emb_path)

        meta = pd.read_parquet(meta_path)
        emb = np.load(emb_path, allow_pickle=False)

        logger.info("Loaded meta rows=%d cols=%s", len(meta), list(meta.columns))
        logger.info("Loaded embeddings shape=%s dtype=%s", emb.shape, emb.dtype)

        if len(meta) != emb.shape[0]:
            logger.error("meta rows (%d) != embeddings rows (%d)", len(meta), emb.shape[0])
            raise RuntimeError("meta.parquet and embeddings.npy row count mismatch")

        # attach meta and build fast lookups
        rec.meta = meta.reset_index(drop=True)
        rec._meta_by_url = {}  # type: Dict[str, Dict[str, Any]]
        rec._meta_by_title = {}  # type: Dict[str, Dict[str, Any]]
        rec._meta_by_id = {}  # type: Dict[Any, Dict[str, Any]]

        if "url" in rec.meta.columns:
            for _, r in rec.meta[rec.meta["url"].notna()].iterrows():
                rec._meta_by_url[str(r["url"]).strip()] = r.to_dict()

        if "title" in rec.meta.columns:
            # use cleaned lower-case title keys for stable lookup
            for _, r in rec.meta[rec.meta["title"].notna()].iterrows():
                key = str(r["title"]).strip().lower()
                rec._meta_by_title[key] = r.to_dict()

        if "id" in rec.meta.columns:
            for _, r in rec.meta.iterrows():
                rec._meta_by_id[r["id"]] = r.to_dict()

        logger.info("Built lookups urls=%d titles=%d ids=%d", len(rec._meta_by_url), len(rec._meta_by_title), len(rec._meta_by_id))
        logger.info("meta sample: %s", rec.meta.iloc[0].to_dict())
    except Exception:
        logger.exception("Failed to initialize Recommender and load artifacts")
        raise


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/recommend_debug")
def recommend_debug(q: str = "", k: int = 10):
    logger.info("recommend_debug called q=%r k=%s", q, k)
    return {"status": "ok", "q": q, "k": k}


def _normalize_bool(val: Any) -> Optional[bool]:
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in ("yes", "true", "1"):
        return True
    if s in ("no", "false", "0"):
        return False
    return None


@app.get("/recommend", response_model=RecommendResponse)
async def recommend(q: str = Query(..., description="Natural language query or JD URL"), k: int = 10):
    logger.info("/recommend called q=%r k=%s", q, k)
    if rec is None:
        raise HTTPException(status_code=503, detail="Recommender not loaded")

    k = max(1, min(50, k))
    start_ts = time.time()

    try:
        result = await asyncio.wait_for(
            run_in_threadpool(rec.recommend, q, k=k),
            timeout=RECOMMEND_TIMEOUT,
        )
    except asyncio.TimeoutError:
        logger.error("recommend timed out after %.1fs", RECOMMEND_TIMEOUT)
        raise HTTPException(status_code=504, detail="Recommendation timed out")
    except Exception:
        logger.exception("recommend failed")
        raise HTTPException(status_code=500, detail="Recommendation failed")

    # normalize result shape: expect (minimal, full) or list-of-dicts
    if isinstance(result, tuple) and len(result) >= 2:
        _, full = result[0], result[1]
    elif isinstance(result, list):
        full = result
    else:
        full = result

    enriched: List[Dict[str, Any]] = []
    for pos, item in enumerate(full, start=1):
        # normalize incoming item to dict
        if isinstance(item, (list, tuple)) and len(item) >= 1 and isinstance(item[0], dict):
            item_dict = dict(item[0])
            if len(item) > 1:
                item_dict.setdefault("score", item[1])
        elif isinstance(item, dict):
            item_dict = dict(item)
        else:
            item_dict = {"name": str(item)}

        # try to find metadata row: prefer url, then id, then title/name
        meta_row = None
        url_val = item_dict.get("url")
        if url_val and hasattr(rec, "_meta_by_url"):
            meta_row = rec._meta_by_url.get(str(url_val).strip())

        if meta_row is None and "id" in item_dict and hasattr(rec, "_meta_by_id"):
            meta_row = rec._meta_by_id.get(item_dict.get("id"))

        if meta_row is None and item_dict.get("title") and hasattr(rec, "_meta_by_title"):
            meta_row = rec._meta_by_title.get(str(item_dict.get("title")).strip().lower())

        if meta_row is None and item_dict.get("name") and hasattr(rec, "_meta_by_title"):
            meta_row = rec._meta_by_title.get(str(item_dict.get("name")).strip().lower())

        # assemble enriched record (keys Streamlit expects)
        rec_out: Dict[str, Any] = {}
        # core fields from item or meta
        rec_out["title"] = item_dict.get("title") or item_dict.get("name") or (meta_row.get("title") if meta_row else None)
        rec_out["url"] = item_dict.get("url") or (meta_row.get("url") if meta_row else None)
        rec_out["test_type_full"] = item_dict.get("test_type_full") or (meta_row.get("test_type_full") if meta_row else None)
        rec_out["test_type"] = item_dict.get("test_type") or (meta_row.get("test_type") if meta_row else None)
        rec_out["duration_minutes"] = item_dict.get("duration_minutes") if item_dict.get("duration_minutes") is not None else (meta_row.get("duration_minutes") if meta_row else None)
        rec_out["description"] = item_dict.get("description") or (meta_row.get("description") if meta_row else None)
        rec_out["job_levels"] = item_dict.get("job_levels") or (meta_row.get("job_levels") if meta_row else None)
        rec_out["languages"] = item_dict.get("languages") or (meta_row.get("languages") if meta_row else None)
        rec_out["remote_testing"] = _normalize_bool(item_dict.get("remote_testing") if "remote_testing" in item_dict else (meta_row.get("remote_testing") if meta_row else None))
        rec_out["adaptive_irt"] = _normalize_bool(item_dict.get("adaptive_irt") if "adaptive_irt" in item_dict else (meta_row.get("adaptive_irt") if meta_row else None))
        rec_out["score"] = item_dict.get("score")
        rec_out["rank"] = item_dict.get("rank") or pos
        if "id" in item_dict:
            rec_out["id"] = item_dict.get("id")
        elif meta_row and "id" in meta_row:
            rec_out["id"] = meta_row.get("id")

        enriched.append(rec_out)

    logger.info("recommend duration: %.3fs", time.time() - start_ts)
    return {"query": q, "recommendations": enriched}