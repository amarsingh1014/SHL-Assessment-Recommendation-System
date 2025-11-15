ok — now we add the **runtime observability / experiment mgmt** layer
(this is where LangSmith / Weights & Biases / MLflow live)

you do **NOT** use these tools for model training here
you use them so you can *SEE* every single retrieval step, compare runs, and prove you improved recall.

this actually becomes your differentiator.

---

## FULL PLAN (final, all moving parts)

### 0) pre-project

pin everything:

* python 3.11
* venv
* lock versions in `requirements.txt`

---

## 1) DATA INGEST

* script: `ingest.py`
* read catalog → extract (id, name, url, type K/P, summary_text)
* minimal db: sqlite or parquet file
* commit the DB file to repo

---

## 2) EMBEDDING STATIC BUILD

* script: `build_index.py`

steps:

1. load DB rows
2. embed summary_text using E5 base v2
3. save embeddings numpy array
4. create FAISS index (HNSW or IVF Flat)
5. persist index to disk → `faiss.index`

---

## 3) RUNTIME PIPELINE (recommend)

`recommend(query)` does:

| stage         | tool                 | responsibility |
| ------------- | -------------------- | -------------- |
| q-embed       | E5                   | encode query   |
| candidate gen | FAISS                | get top-50     |
| rerank        | cross-encoder-miniLM | reorder 50     |
| final select  | simple heuristics    | pick 10        |
| output        | canonicalize URLs    | return JSON    |

this is the only functional core.

---

## 4) TRAIN EVAL LOOP (tuning stage)

script: `eval.py`

for each hyperparam config:

* run recommend on all *train csv* unique queries
* compute recall@10 (very trivial function)
* print score

but crucial part now:

### here you instrument **LangSmith** or **W&B**:

each query evaluation → you log:

| field      | meaning                                 |
| ---------- | --------------------------------------- |
| query      | the string                              |
| top50      | FAISS candidate list                    |
| reranked50 | scored list                             |
| final10    | selected URLs                           |
| recall_hit | 0/1 if any hit in that query’s gold set |
| recall_set | how many gold inside top10              |

→ so you get visual trace of end-to-end pipeline.

this is your **“why did this run score 0.53 vs 0.47?”** lens.

LangSmith is particularly nice because:

* you can view each query as a “trace graph”
* you can click down on FAISS stage → rerank stage

**where to call** LangSmith log?

→ inside `recommend()` at each stage
FAISS output, then cross encoder output, then final select.

that’s it.

---

## 5) after you find best hyperparams on train

freeze:

* FAISS topK = ???   (ex: 50)
* diversity max per cluster = ??? (ex: 2)
* K/P switch = on

commit a `config.json`.

---

## 6) generate test predictions

script: `predict_test.py`

* load test excel
* for each unique query
  → `recommend(query)`
  → write rows to CSV exactly as spec

---

## 7) API layer — only wraps `recommend()`

FastAPI endpoints:

* `GET /health`
* `POST /recommend {query:"..."}` → returns final10

log every request & response also into LangSmith
→ so now production behaviour also is inspectable.

---

## 8) web front-end

just hits API `/recommend`

---

## 9) 2 page writeup

sections:

* “pipeline = retrieval + rerank”
* screenshots of LangSmith traces
* table: recall@10 baseline vs tuned

this gives you credibility & interpretability
because they see you didn’t just guess hyperparams
you traced decisions.

---

## summary diagram (with observability)

```
                        LangSmith traces
                           ▲       ▲
                           │       │
Query ──> embed ──> FAISS ─┴─> cross-enc ──> final-10 ──> output JSON
                           │       │
                           └───────┘
```

**LangSmith attaches to both branches** (rough + rerank)

---

## where EXACTLY does LangSmith go?

answer:

**every output of every stage → `.log()` a structured dict**

* after query embed
* after FAISS retrieve topK
* after rerank 50
* after final select10

→ this gives end-to-end introspection.

---

## why this is powerful

when a query fails on train — you can view trace:

* did FAISS return bad initial candidates?
* or did cross-encoder mis-score?
* or did K/P heuristic ruin ranking?

this gives you debug ability without re-coding.
