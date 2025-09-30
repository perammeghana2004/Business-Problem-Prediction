import streamlit as st
import requests
import json
import time
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

# -----------------------------
# Config - Data & Auth
# -----------------------------
TENANT_ID = "talos"
AUTH_TOKEN = None
HEADERS_BASE = {"Content-Type": "application/json"}

ACCOUNTS = [
    "Select Customer",
    "Abbive", "BMS", "BLR Airport", "Chevron", "Coles", "DELL", "Microsoft",
    "Mu Labs", "Nike", "Skill Development", "Southwest Airlines", "THD", "Tmobile", "Walmart"
]

INDUSTRIES = [
    "Select Industry",
    "Airlines", "Automotive", "Consumer Goods", "E-commerce", "Education", "Energy",
    "Finance", "Healthcare", "Hospitality", "Logistics", "Other", "Pharma", "Retail", "Technology"
]

# -----------------------------
# API Configurations
# -----------------------------
API_CONFIGS = [
    # Vocabulary
    {
        "name": "vocabulary",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758548233201&level=1",
        "multiround_convo": 3,
        "description": "vocabulary",
        "prompt": lambda problem, outputs: (
            f"{problem}\n\nExtract the vocabulary from this problem statement."
        )
    },
    # Current System
    {
        "name": "current_system",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758549095254&level=1",
        "multiround_convo": 2,
        "description": "Current System in Place",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from vocabulary:\n{outputs.get('vocabulary','')}\n\n"
            "Describe the current system, inputs, outputs, and pain points."
        )
    },
    # Q1
    {
        "name": "q1_frequency",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758555344231&level=1",
        "multiround_convo": 2,
        "description": "Q1. What is the frequency and pace of change in the key inputs driving the business?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q1. What is the frequency and pace of change in the key inputs driving the business?\n"
            "Provide detailed answers/explanations grounded in business and functional realities.\n"
            "Act as an evaluator for this question based on the answer you provide.\n"
            "Score the problem statement between 0–5 (0 = no conflicts, 5 = significant conflicts).\n"
            "Do not consider technical aspects or implementation; rate only by the characteristics of the problem.\n"
            "Provide a detailed justification for the score."
        )
    },
    # Q2
    {
        "name": "q2_predictability",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758549615986&level=1",
        "multiround_convo": 2,
        "description": "Q2. To what extent are these changes cyclical and predictable versus sporadic and unpredictable?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q2. To what extent are these changes cyclical and predictable vs sporadic and unpredictable?\n"
            "Provide detailed answers/explanations grounded in business and functional realities.\n"
            "Act as an evaluator for this question based on the answer you provide.\n"
            "Score the problem statement between 0–5 (0 = no conflicts, 5 = significant conflicts).\n"
            "Do not consider technical aspects or implementation; rate only by the characteristics of the problem.\n"
            "Provide a detailed justification for the score."
        )
    },
    # Hardness / Summary
    {
        "name": "hardness_summary",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758619658634&level=1",
        "multiround_convo": 2,
        "description": "Hardness Level, Summary & Key Takeaways",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\n"
            "Context from all previous analysis:\n"
            f"Current System:\n{outputs.get('current_system','')}\n"
            f"Q1:\n{outputs.get('q1_frequency','')}\n"
            f"Q2:\n{outputs.get('q2_predictability','')}\n"
            "Provide Hardness Score, Level, Summary & Key Takeaways."
        )
    }
]

# -----------------------------
# Utility Functions
# -----------------------------
def json_to_text(data):
    if data is None: 
        return ""
    if isinstance(data, str): 
        return data
    if isinstance(data, dict):
        for key in ("result", "output", "content", "text"):
            if key in data and data[key]:
                return json_to_text(data[key])
        if "data" in data: 
            return json_to_text(data["data"])
        return "\n".join(f"{k}: {json_to_text(v)}" for k, v in data.items() if v)
    if isinstance(data, list): 
        return "\n".join(json_to_text(x) for x in data if x)
    return str(data)

def call_api(api_cfg, problem_text, outputs, tenant_id=TENANT_ID, auth_token=AUTH_TOKEN, tries=3):
    prompt = api_cfg["prompt"](problem_text, outputs)
    headers_list = []
    base = HEADERS_BASE.copy()

    if tenant_id:
        headers_list = [dict(base, **{"Tenant-ID": tenant_id}), dict(base, **{"X-Tenant-ID": tenant_id})]
    else:
        headers_list = [base]

    if auth_token:
        headers_list = [dict(h, **{"Authorization": f"Bearer {auth_token}"}) for h in headers_list]

    last_err = None
    for attempt in range(1, tries + 1):
        for headers in headers_list:
            try:
                resp = requests.post(api_cfg["url"], headers=headers, json={"prompt": prompt}, timeout=60)
                if resp.status_code == 200:
                    res = json_to_text(resp.json())
                    for r in range(1, api_cfg.get("multiround_convo", 1)):
                        resp2 = requests.post(api_cfg["url"], headers=headers, json={"prompt": res}, timeout=60)
                        if resp2.status_code == 200:
                            res = json_to_text(resp2.json())
                    return res
                else:
                    last_err = f"{resp.status_code}-{resp.text}"
            except Exception as e:
                last_err = str(e)
        time.sleep(1 + attempt * 0.5)
    return f"API failed after {tries} attempts. Last error: {last_err}"

def classify_hardness(text):
    text = (text or "").lower()
    if "high" in text:
        return "Hard"
    elif "low" in text:
        return "Not Hard"
    elif "moderate" in text:
        return "Moderate"
    return "Unknown"

def clean_summary(text):
    """Remove duplicate Hardness Score lines and keep summary clean."""
    if not text:
        return ""
    lines = text.splitlines()
    cleaned = []
    seen = set()
    for line in lines:
        if "hardness score" in line.lower():
            if "hardness" in seen:
                continue
            seen.add("hardness")
        cleaned.append(line)
    return "\n".join(cleaned)

# -----------------------------
# Streamlit UI
# -----------------------------
st.set_page_config(page_title="Business Problem Analyzer", page_icon="💡", layout="wide")
st.title("💡 Business Problem Analyzer")

# Two-column layout
col_left, col_right = st.columns([1, 1])

with col_left:
    customer = st.selectbox("Select Customer", ACCOUNTS)
    industry = st.selectbox("Select Industry", INDUSTRIES)
    problem = st.text_area("Describe the Business Problem", height=150, placeholder="Type the business problem here...")
    analyze = st.button("Analyze 🚀")

with col_right:
    hardness_placeholder = st.empty()
    score_placeholder = st.empty()

st.markdown("---")
outputs_placeholder = st.container()

if analyze:
    if customer == "Select Customer" or industry == "Select Industry" or not problem.strip():
        st.warning("Please select a customer, industry, and enter a problem statement.")
    else:
        st.info("⏳ Processing...")
        outputs = {}

        # Step 1: Vocabulary & Current System
        for api in API_CONFIGS[:2]:
            with outputs_placeholder.expander(api['description']):
                result = call_api(api, problem, outputs)
                outputs[api['name']] = result
                st.text(result)

        # Step 2: Q1-Q2 in Parallel
        futures = {}
        with ThreadPoolExecutor(max_workers=4) as executor:
            for api in API_CONFIGS[2:-1]:
                futures[executor.submit(call_api, api, problem, outputs)] = api

            for future in as_completed(futures):
                api = futures[future]
                outputs[api['name']] = future.result()

        for api in API_CONFIGS[2:-1]:
            with outputs_placeholder.expander(api['description']):
                st.text(outputs.get(api['name'], "No result returned"))

        # Step 3: Hardness Summary
        summary_api = API_CONFIGS[-1]
        with outputs_placeholder.expander(summary_api['description']):
            summary_result = call_api(summary_api, problem, outputs)
            outputs[summary_api['name']] = summary_result
            st.text(clean_summary(summary_result))

        # Step 4: Extract Hardness Level & Score
        hardness_level = classify_hardness(summary_result)
        match = re.search(r"\b([0-5])\b", summary_result)
        hardness_score = match.group(1) if match else "N/A"

        hardness_placeholder.markdown(f"## Hardness Level: {hardness_level}")
        score_placeholder.markdown(f"### Hardness Score: {hardness_score}")

        st.success("✅ Analysis Complete")
