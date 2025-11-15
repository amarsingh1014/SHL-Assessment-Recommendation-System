STAGE 0 — notebooks first (exploration)

“create a new Jupyter notebook called 00_crawl_explore.ipynb.
inside this notebook:
– fetch 2–5 sample SHL pages
– print out HTML
– manually inspect CSS selectors
– extract title + description + bullet lists
– no DB, no index, just explore text extraction.
keep cells short.
do not write a crawler script yet.”

STAGE 1 — still notebook, manual embedding check

“create a new notebook 01_embedding_probe.ipynb
embed 5 sample text chunks using intfloat/e5-base-v2
compute cosine similarity between 3 queries and those 5 chunks
print the ranking
if similarity ordering looks intuitive → mark OK.”

STAGE 2 — still notebook, pipeline skeleton

“create 02_proto_recommend.ipynb
load 30 assessment texts manually (just paste them into a list)
embed all
embed a query
compute similarities
take top10
print URLs
this notebook is the pipeline idea proven in miniature.”

STAGE 3 — move to scripts (only after 02 works)

“create python script src/ingest.py
implement real crawling inside script using code extracted from notebook 00
read all URLs
extract clean (id, name, url, text)
save as parquet / sqlite”

“create python script src/build_index.py
run embedding over all rows
save FAISS index”

“create python module src/recommend.py
implement the exact logic from notebook 02 but using FAISS + cross-encoder”

STAGE 4 — evaluation

“create notebook 03_eval_train.ipynb
load train sheet
for each unique query → call recommend()
compute recall@10
print overall score
try toggling hyperparams inline in notebook (topK, rerank on/off, cluster cap)
pick the best config
write config into config.json”

STAGE 5 — freeze + API + web

only now after you have locked hyperparams from 03:

“create API module fastAPI api.py wrapping recommend()
create web UI calling API
generate test CSV using exactly the frozen config.json”