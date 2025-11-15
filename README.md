## SHL Assessment Recommendation System

Implements the assignment: takes a NL query or JD URL and returns 1–10 relevant **individual test solutions** (name + URL), with API and Streamlit UI. Balances between Knowledge/Skills (K) and Personality/Behavior (P) via MMR diversification when needed. See assignment PDF for details. :contentReference[oaicite:6]{index=6}

### Setup
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app/build_index.py
uvicorn app.api:app --host 0.0.0.0 --port 8000
# In another shell:
streamlit run app/streamlit_app.py
