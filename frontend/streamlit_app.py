import streamlit as st
import requests
import os
from typing import Any

# MUST be the first Streamlit command in the script
st.set_page_config(page_title="SHL Assessment Recommender", layout="wide")

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = int(os.environ.get("API_TIMEOUT", "120"))

def _format_bool(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "Yes" if v else "No"
    s = str(v).strip().lower()
    return "Yes" if s in ("yes", "true", "1") else "No" if s in ("no", "false", "0") else str(v)

st.title("SHL Assessment Recommender")
st.write("Enter a natural language query or a Job Description URL. The system recommends relevant **individual test solutions**.")

query = st.text_area(
    "Query or JD URL",
    height=120,
    placeholder="e.g., I am hiring for Java developers who can also collaborate effectively with business teams."
)
k = st.slider("How many recommendations?", min_value=1, max_value=10, value=5)

sort_by = st.selectbox(
    "Sort results by",
    options=[
        "Relevance",
        "Duration: Short → Long",
        "Duration: Long → Short",
    ],
    index=0,
)

go = st.button("Recommend")

if go and query.strip():
    with st.spinner("Finding assessments..."):
        try:
            resp = requests.get(
                f"{API_URL}/recommend",
                params={"q": query, "k": k},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
            rows = data.get("recommendations", []) or []
        except Exception as e:
            st.error(f"API error: {e}")
            rows = []

    if rows and sort_by != "Relevance":
        if sort_by == "Duration: Short → Long":
            def _key_short(row):
                v = row.get("duration_minutes")
                return float(v) if v is not None else float("inf")
            rows = sorted(rows, key=_key_short)
        elif sort_by == "Duration: Long → Short":
            def _key_long(row):
                v = row.get("duration_minutes")
                # place None at the end
                return float(v) if v is not None else float("-inf")
            rows = sorted(rows, key=_key_long, reverse=True)
    
    if rows:
        st.subheader("Recommendations")
        for i, rec in enumerate(rows, 1):
            # support both 'title' and legacy 'name'
            title = rec.get("title") or rec.get("name") or "Untitled"
            url = rec.get("url") or ""
            test_type = rec.get("test_type_full") or rec.get("test_type") or "—"
            duration = rec.get("duration_minutes")
            description = rec.get("description") or ""
            job_levels = rec.get("job_levels") or "—"
            languages = rec.get("languages") or "—"
            remote_testing = _format_bool(rec.get("remote_testing"))
            adaptive_irt = _format_bool(rec.get("adaptive_irt"))
            score = rec.get("score") or "—"
            rank = rec.get("rank") or i

            with st.container():
                st.markdown(f"**{i}. {title}**")
                if url:
                    st.markdown(f"[Open link]({url})")
                summary = f"**Type:** {test_type}  •  **Duration:** {duration if duration is not None else '—'} mins  •  **Languages:** {languages}"
                st.write(summary)
                cols = st.columns(4)
                cols[0].write(f"**Job levels**\n{job_levels}")
                cols[1].write(f"**Remote testing**\n{remote_testing}")
                cols[2].write(f"**Adaptive IRT**\n{adaptive_irt}")
                cols[3].write(f"**Score / Rank**\n{score} / {rank}")
                if description:
                    with st.expander("Description"):
                        st.write(description)
                st.markdown("---")
    else:
        st.warning("No recommendations found. Try rephrasing your query.")