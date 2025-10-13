import streamlit as st
import requests
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

# -----------------------------
# Config - Data & Auth
# -----------------------------
TENANT_ID = "talos"
AUTH_TOKEN = None
HEADERS_BASE = {"Content-Type": "application/json"}

# -----------------------------
# EXPANDED ACCOUNTS with Industry Mapping (Final Corrected Version)
# -----------------------------
ACCOUNT_INDUSTRY_MAP = {
    "Select Account": "Select Industry",

    # --- Priority Accounts (shown first) ---
    "Abbvie": "Pharma",
    "BMS": "Pharma",
    "BLR Airport": "Other",
    "Chevron": "Energy",
    "Coles": "Retail",
    "DELL": "Technology",
    "Microsoft": "Technology",
    "Mu Labs": "Technology",
    "Nike": "Consumer Goods",
    "Skill Development": "Education",
    "Southwest Airlines": "Airlines",
    "Sabic": "Energy",
    "Johnson & Johnson": "Pharma",
    "THD": "Retail",
    "Tmobile": "Telecom",
    "Walmart": "Retail",

    # --- Rest of the Accounts ---
    # Pharmaceutical
    "Pfizer": "Pharma",
    "Novartis": "Pharma",
    "Merck": "Pharma",
    "Roche": "Pharma",

    # Technology
    "IBM": "Technology",
    "Oracle": "Technology",
    "SAP": "Technology",
    "Salesforce": "Technology",
    "Adobe": "Technology",

    # Retail
    "Target": "Retail",
    "Costco": "Retail",
    "Kroger": "Retail",
    "Tesco": "Retail",
    "Carrefour": "Retail",

    # Airlines
    "Delta Airlines": "Airlines",
    "United Airlines": "Airlines",
    "American Airlines": "Airlines",
    "Emirates": "Airlines",
    "Lufthansa": "Airlines",

    # Consumer Goods
    "Adidas": "Consumer Goods",
    "Unilever": "Consumer Goods",
    "Procter & Gamble": "Consumer Goods",
    "Coca-Cola": "Consumer Goods",
    "PepsiCo": "Consumer Goods",

    # Energy
    "ExxonMobil": "Energy",
    "Shell": "Energy",
    "BP": "Energy",
    "TotalEnergies": "Energy",

    # Finance
    "JPMorgan Chase": "Finance",
    "Bank of America": "Finance",
    "Wells Fargo": "Finance",
    "Goldman Sachs": "Finance",
    "Morgan Stanley": "Finance",
    "Citigroup": "Finance",

    # Healthcare
    "UnitedHealth": "Healthcare",
    "CVS Health": "Healthcare",
    "Anthem": "Healthcare",
    "Humana": "Healthcare",
    "Kaiser Permanente": "Healthcare",

    # Logistics
    "FedEx": "Logistics",
    "UPS": "Logistics",
    "DHL": "Logistics",
    "Maersk": "Logistics",
    "Amazon Logistics": "Logistics",

    # E-commerce
    "Amazon": "E-commerce",
    "Alibaba": "E-commerce",
    "eBay": "E-commerce",
    "Shopify": "E-commerce",
    "Flipkart": "E-commerce",

    # Automotive
    "Tesla": "Automotive",
    "Ford": "Automotive",
    "General Motors": "Automotive",
    "Toyota": "Automotive",
    "Volkswagen": "Automotive",

    # Hospitality
    "Marriott": "Hospitality",
    "Hilton": "Hospitality",
    "Hyatt": "Hospitality",
    "Airbnb": "Hospitality",

    # Education
    "Coursera": "Education",
    "Udemy": "Education",
    "Khan Academy": "Education",
    "Mars": "Confectionery",
}

# --- Priority Account Order ---
PRIORITY_ACCOUNTS = [
    "Abbvie", "BMS", "BLR Airport", "Chevron", "Coles", "DELL",
    "Microsoft","Mars", "Mu Labs", "Nike", "Skill Development",
    "Southwest Airlines", "Sabic", "Johnson & Johnson",
    "THD", "Tmobile", "Walmart"
]

# --- Add Remaining Accounts (Alphabetically), keeping 'Others' at the end ---
OTHER_ACCOUNTS = [
    acc for acc in ACCOUNT_INDUSTRY_MAP.keys()
    if acc not in PRIORITY_ACCOUNTS and acc != "Select Account"
]
OTHER_ACCOUNTS.sort()
OTHER_ACCOUNTS.append("Others")

# --- Final Ordered Account List ---
ACCOUNTS = ["Select Account"] + PRIORITY_ACCOUNTS + OTHER_ACCOUNTS

# --- Add 'Others' Industry mapping ---
ACCOUNT_INDUSTRY_MAP["Others"] = "Other"

# --- Unique Industries ---
INDUSTRIES = sorted(list(set(ACCOUNT_INDUSTRY_MAP.values())))

# === API CONFIGURATION ===
API_CONFIGS = [
    {
        "name": "vocabulary",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758548233201&level=1",
        "multiround_convo": 3,
        "description": "Extract Vocabulary",
        "prompt": lambda problem, outputs: f"{problem}\n\nExtract the vocabulary from this problem statement."
    },
    {
        "name": "current_system",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758549095254&level=1",
        "multiround_convo": 2,
        "description": "Describe Current System",
        "prompt": lambda problem, outputs: f"Problem statement - {problem}\n\nContext from vocabulary:\n{outputs.get('vocabulary','')}\n\nDescribe the current system, inputs, outputs, and pain points."
    },
    {
        "name": "Q1",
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
    {
        "name": "Q2",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758549615986&level=1",
        "multiround_convo": 2,
        "description": "Q2. To what extent are these changes cyclical and predictable versus sporadic and unpredictable?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q2. To what extent are these changes cyclical and predictable vs sporadic and unpredictable?\nScore 0–5. Provide justification."
        )
    },
    {
        "name": "Q3",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758614550482&level=1",
        "multiround_convo": 2,
        "description": "Q3. How resilient is the current system in absorbing these changes without requiring significant rework or disruption?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q3. How resilient is the current system in absorbing these changes? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q4",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758614809984&level=1",
        "multiround_convo": 2,
        "description": "Q4. To what extent do stakeholders share a common understanding of the key terms and concepts?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q4. To what extent do stakeholders share a common understanding and goals about the problem? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q5",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758615038050&level=1",
        "multiround_convo": 2,
        "description": "Q5. Are there any conflicting definitions or interpretations that could create confusion?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q5. Are there significant conflicts or tradeoffs between stakeholders or system elements? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q6",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758615386880&level=1",
        "multiround_convo": 2,
        "description": "Q6. Are objectives, priorities, and constraints clearly communicated and well-defined?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q6. How clear is the problem definition and scope? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q7",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758615778653&level=1",
        "multiround_convo": 2,
        "description": "Q7. To what extent are key inputs interdependent?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q7. How adequate are current resources (people, budget, technology) to handle the issue? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q8",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758616081630&level=1",
        "multiround_convo": 2,
        "description": "Q8. How well are the governing rules, functions, and relationships between inputs understood?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q8. How complex is the problem in terms of stakeholders, processes, or technology involved? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q9",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758616793510&level=1",
        "multiround_convo": 2,
        "description": "Q9. Are there any hidden or latent dependencies that could impact outcomes?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q9. How dependent is the problem on external factors or third parties? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q10",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758617140479&level=1",
        "multiround_convo": 2,
        "description": "Q10. What is the risk/impact if this problem remains unresolved?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q10. What is the risk/impact if this problem remains unresolved? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q11",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758618137301&level=1",
        "multiround_convo": 2,
        "description": "Q11. How urgent is it to address this problem?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q11. How urgent is it to address this problem? Score 0–5. Provide justification."
        )
    },
    {
        "name": "Q12",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758619317968&level=1",
        "multiround_convo": 2,
        "description": "Q12. How well does solving this problem align with organizational strategy or goals?",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\nContext from Current System:\n{outputs.get('current_system','')}\n\n"
            "Q12. How well does solving this problem align with organizational strategy or goals? Score 0–5. Provide justification."
        )
    },
    {
        "name": "hardness_summary",
        "url": "https://eoc.mu-sigma.com/talos-engine/agency/reasoning_api?society_id=1757657318406&agency_id=1758619658634&level=1",
        "multiround_convo": 2,
        "description": "Hardness Level, Summary & Key Takeaways",
        "prompt": lambda problem, outputs: (
            f"Problem statement - {problem}\n\n"
            "Context from all previous analysis:\n"
            f"Current System:\n{outputs.get('current_system','')}\n"
            f"Q1:\n{outputs.get('Q1','')}\n"
            f"Q2:\n{outputs.get('Q2','')}\n"
            f"Q3:\n{outputs.get('Q3','')}\n"
            f"Q4:\n{outputs.get('Q4','')}\n"
            f"Q5:\n{outputs.get('Q5','')}\n"
            f"Q6:\n{outputs.get('Q6','')}\n"
            f"Q7:\n{outputs.get('Q7','')}\n"
            f"Q8:\n{outputs.get('Q8','')}\n"
            f"Q9:\n{outputs.get('Q9','')}\n"
            f"Q10:\n{outputs.get('Q10','')}\n"
            f"Q11:\n{outputs.get('Q11','')}\n"
            f"Q12:\n{outputs.get('Q12','')}\n\n"
            "Provide Hardness Score, Level, Summary & Key Takeaways."
        )
    }
]

# Dimension mapping
DIMENSION_QUESTIONS = {
    "Volatility": ["Q1", "Q2", "Q3"],
    "Ambiguity": ["Q4", "Q5", "Q6"],
    "Interconnectedness": ["Q7", "Q8", "Q9"],
    "Uncertainty": ["Q10", "Q11", "Q12"]
}

# ----------------------------- UTILITY FUNCTIONS -----------------------------
def json_to_text(data):
    """Convert JSON response to readable text"""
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

def clean_output(text):
    """Remove markdown artifacts and clean up text"""
    if not text:
        return ""
    # Fix the "s" character issue - remove stray 's' characters at the beginning
    text = re.sub(r'^\s*s\s+', '', text.strip())
    text = re.sub(r'\n\s*s\s+', '\n', text)
    text = re.sub(r'Q\d+\s*Answer\s*Explanation\s*:', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    text = re.sub(r'`(.*?)`', r'\1', text)
    text = re.sub(r'#+\s*', '', text)
    text = re.sub(r'!\[.*?\]\(.*?\)', '', text)
    text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r' {2,}', ' ', text)
    text = re.sub(r'^\s*[-*]\s+', '• ', text, flags=re.MULTILINE)
    text = re.sub(r'<\/?[^>]+>', '', text)
    text = re.sub(r'&amp;', '&', text)
    text = re.sub(r'& Key Takeaway:', 'Key Takeaway:', text)
    return text.strip()

def call_api(api_cfg, problem_text, outputs, tenant_id=TENANT_ID, auth_token=AUTH_TOKEN, tries=3):
    """Calls the API with retry logic"""
    prompt = api_cfg["prompt"](problem_text, outputs)
    
    headers_list = []
    base = HEADERS_BASE.copy()
    if tenant_id:
        headers_list = [
            dict(base, **{"Tenant-ID": tenant_id}),
            dict(base, **{"X-Tenant-ID": tenant_id})
        ]
    else:
        headers_list = [base]
    if auth_token:
        headers_list = [dict(h, **{"Authorization": f"Bearer {auth_token}"}) for h in headers_list]

    last_err = None
    for attempt in range(1, tries + 1):
        for headers in headers_list:
            try:
                payload = {
                    "agency_goal": prompt,
                    "multiround_convo": api_cfg.get("multiround_convo", 1),
                    "user_id": "talos-rest-endpoint"
                }
                
                resp = requests.post(api_cfg["url"], headers=headers, json=payload, timeout=60)
                
                if resp.status_code == 200:
                    res = json_to_text(resp.json())
                    return res
                else:
                    last_err = f"{resp.status_code}-{resp.text}"
            except Exception as e:
                last_err = str(e)
        time.sleep(1 + attempt * 0.5)
    return f"API failed after {tries} attempts. Last error: {last_err}"


def extract_score_from_response(text, question_name):
    """Extract score from individual question responses"""
    if not text:
        return 0.0
    
    # Look for score patterns in the response
    patterns = [
        r"Score.*?(\d+\.\d+)",
        r"(\d+\.\d+)\s*\/\s*5",
        r"rating.*?(\d+\.\d+)",
        r"(\d+\.\d+)\s*out of\s*5",
        r"score.*?(\d+(?:\.\d+)?)"
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                score = float(match.group(1))
                return min(5.0, max(0, score))
            except ValueError:
                continue
    
    return 0.0

def extract_difficulty_score(text):
    """Extract overall difficulty score from text (0-5 scale)"""
    if not text:
        return 0.0
        
    patterns = [
        r"Overall Difficulty Score.*?(\d+\.\d+)",
        r"Overall.*?Score.*?(\d+\.\d+)",
        r"difficulty score.*?(\d+\.\d+)",
        r"Score.*?(\d+\.\d+)\s*\/\s*5",
        r"(\d+\.\d+)\s*out of\s*5",
        r"Hardness[:\s]*(\d+(?:\.\d+)?)"
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                score = float(match.group(1))
                return min(5.0, max(0, score))
            except ValueError:
                continue
    
    return 0.0

def extract_dimension_scores(outputs):
    """Extract VUIA dimension scores from individual question responses"""
    scores = {
        "Volatility": 0.0,
        "Ambiguity": 0.0,
        "Interconnectedness": 0.0,
        "Uncertainty": 0.0
    }
    
    # Calculate dimension averages from individual questions
    for dimension, questions in DIMENSION_QUESTIONS.items():
        dimension_scores = []
        for question in questions:
            if question in outputs:
                score = extract_score_from_response(outputs[question], question)
                if score > 0:
                    dimension_scores.append(score)
        
        if dimension_scores:
            scores[dimension] = round(sum(dimension_scores) / len(dimension_scores), 2)
    
    return scores

def calculate_overall_score(dimension_scores):
    """Calculate overall score from dimension scores"""
    valid_scores = [score for score in dimension_scores.values() if score > 0]
    if valid_scores:
        return round(sum(valid_scores) / len(valid_scores), 2)
    return 0.0

def get_difficulty_level(score):
    """Convert numerical score to difficulty level - UPDATED LOGIC"""
    if score < 4.0:  # 1 to 3.99 is "Not Hard"
        return "NOT HARD"
    else:  # 4.0 to 5.0 is "Hard"
        return "HARD"

def get_difficulty_color(score):
    """Get color for difficulty level based on score"""
    if score < 4.0:  # Not Hard
        return "#27ae60"  # Green
    else:  # Hard
        return "#e74c3c"  # Red

def get_difficulty_background_color(score):
    """Get background color for difficulty level box"""
    if score < 4.0:  # Not Hard
        return "linear-gradient(135deg, #d4edda 0%, #c3e6cb 100%)"  # Light green
    else:  # Hard
        return "linear-gradient(135deg, #f8d7da 0%, #f5c6cb 100%)"  # Light red

def format_system_text(text):
    """Format system text by removing markdown and converting to bullet points"""
    if not text:
        return "No information available"
    
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    text = re.sub(r'`(.*?)`', r'\1', text)
    text = re.sub(r'\d+\.\s+', '• ', text)
    text = re.sub(r'•\s+', '\n• ', text)
    
    return text.strip()

def format_vocabulary_text(text):
    """Format vocabulary text for better presentation"""
    if not text:
        return "No vocabulary data available"
    
    text = clean_output(text)
    text = re.sub(r'\n\s*\n', '\n\n', text)
    
    lines = text.split('\n')
    formatted_lines = []
    
    for line in lines:
        line = line.strip()
        if line:
            if re.match(r'^(\d+\.|\-|\*|•)', line):
                formatted_lines.append(line)
            else:
                formatted_lines.append(f"• {line}")
    
    return '\n'.join(formatted_lines)

def get_industry_for_account(account):
    """Get the industry for a given account"""
    return ACCOUNT_INDUSTRY_MAP.get(account, "Select Industry")

def extract_full_sme_justification(text):
    """Extract the complete SME Justification section from hardness summary"""
    if not text:
        return "", ""
    
    # Look for SME section and extract both SME content and Justification
    sme_content = ""
    justification_content = ""
    
    # Pattern to extract SME content (before Justification)
    sme_patterns = [
        r"SME[:\s]*((?:.|\n)*?)(?=\n\s*Justification)",
        r"SME Recommendation[:\s]*((?:.|\n)*?)(?=\n\s*Justification)",
    ]
    
    # Pattern to extract Justification content
    justification_patterns = [
        r"Justification[:\s]*((?:.|\n)*?)(?=\n\s*(?:Summary|Key Takeaways|Key Takeaway|Individual Question Scores|Dimension Averages|Overall Difficulty Score|Hardness Level|$))",
        r"SME Justification[:\s]*((?:.|\n)*?)(?=\n\s*(?:Summary|Key Takeaways|Key Takeaway|Individual Question Scores|Dimension Averages|Overall Difficulty Score|Hardness Level|$))",
    ]
    
    # Extract SME content
    for pattern in sme_patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            sme_content = match.group(1).strip()
            break
    
    # Extract Justification content
    for pattern in justification_patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            justification_content = match.group(1).strip()
            break
    
    # If no structured content found, try to extract meaningful content
    if not sme_content and not justification_content:
        return extract_fallback_content(text)
    
    return sme_content, justification_content

def extract_fallback_content(text):
    """Extract fallback content when no structured sections found"""
    lines = text.split('\n')
    sme_lines = []
    justification_lines = []
    
    # Look for meaningful content (avoid scores and calculations)
    for line in lines:
        line = line.strip()
        if line and len(line) > 30:  # Meaningful content lines
            # Skip lines with scores, calculations, or technical details
            if not any(word in line.lower() for word in ['score', 'rating', 'average', '=', 'q1', 'q2', 'q3', 'q4', 'q5', 'q6', 'q7', 'q8', 'q9', 'q10', 'q11', 'q12', 'avg']):
                if not justification_lines:  # First meaningful content goes to SME
                    sme_lines.append(line)
                else:
                    justification_lines.append(line)
            elif not sme_lines:  # If we have no SME content yet, use the first meaningful line
                sme_lines.append("The analysis reveals significant business challenges that require specialized expertise.")
    
    sme_content = " ".join(sme_lines[:2]) if sme_lines else "The analysis reveals systemic business challenges that require specialized domain expertise."
    justification_content = " ".join(justification_lines[:3]) if justification_lines else "The complexity assessment indicates multiple interdependent factors that would benefit from expert consultation."
    
    return sme_content, justification_content

def sanitize_text(text):
    """Clean and sanitize text for display"""
    if not text:
        return ""
    
    # Remove markdown artifacts
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    text = re.sub(r'`(.*?)`', r'\1', text)
    text = re.sub(r'#+\s*', '', text)
    
    # Remove mathematical calculations
    text = re.sub(r'\(\s*Q\d+\s*[\+\-]\s*Q\d+[^)]*\)\s*[/\d.=]+', '', text)
    text = re.sub(r'Avg\s+\w+\s*=\s*[^\.]+\.[^\.]+', '', text)
    
    # Clean up whitespace
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    return text.strip()

def scroll_to_top():
    """Scroll to top of the page"""
    st.markdown("""
    <script>
        window.scrollTo(0, 0);
    </script>
    """, unsafe_allow_html=True)

# ----------------------------- PAGE CONFIG -----------------------------
st.set_page_config(
    page_title="Business Problem Analyzer",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ----------------------------- SESSION STATE -----------------------------
if 'outputs' not in st.session_state:
    st.session_state.outputs = {}
if 'analysis_complete' not in st.session_state:
    st.session_state.analysis_complete = False
if 'difficulty_score' not in st.session_state:
    st.session_state.difficulty_score = 0.0
if 'dimension_scores' not in st.session_state:
    st.session_state.dimension_scores = {
        "Volatility": 0.0,
        "Ambiguity": 0.0,
        "Interconnectedness": 0.0,
        "Uncertainty": 0.0
    }
if 'current_page' not in st.session_state:
    st.session_state.current_page = "Home"
if 'problem_statement' not in st.session_state:
    st.session_state.problem_statement = ""
if 'analysis_in_progress' not in st.session_state:
    st.session_state.analysis_in_progress = False
if 'progress_value' not in st.session_state:
    st.session_state.progress_value = 0
if 'show_progress_on_home' not in st.session_state:
    st.session_state.show_progress_on_home = False
if 'summary_info' not in st.session_state:
    st.session_state.summary_info = ""
if 'question_scores' not in st.session_state:
    st.session_state.question_scores = {}
if 'selected_customer' not in st.session_state:
    st.session_state.selected_customer = "Select Account"
if 'selected_industry' not in st.session_state:
    st.session_state.selected_industry = "Select Industry"
if 'selected_dimension' not in st.session_state:
    st.session_state.selected_dimension = None
if 'show_vocabulary' not in st.session_state:
    st.session_state.show_vocabulary = False

# ----------------------------- CUSTOM CSS -----------------------------
st.markdown("""
<style>
    /* Global Styles - REMOVED WHITE BACKGROUND */
    .main {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        min-height: 100vh;
        font-family: 'Inter', 'Segoe UI', sans-serif;
    }
    
    /* Remove white background from main content */
    .main-content {
        background: transparent !important;
        backdrop-filter: none !important;
        border-radius: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        box-shadow: none !important;
        border: none !important;
    }
    
    /* Sidebar Styling */
    .css-1d391kg, .css-1lcbmhc {
        background: linear-gradient(180deg, #2c3e50 0%, #34495e 100%) !important;
        color: white !important;
    }
    
    .sidebar .sidebar-content {
        background: linear-gradient(180deg, #2c3e50 0%, #34495e 100%);
    }
    
    /* Sidebar Navigation Items */
    .nav-item {
        padding: 14px 20px;
        margin: 6px 0;
        border-radius: 12px;
        cursor: pointer;
        transition: all 0.3s ease;
        color: #ecf0f1;
        font-weight: 500;
        display: flex;
        align-items: center;
        gap: 12px;
        border: 1px solid transparent;
    }
    
    .nav-item:hover {
        background: rgba(52, 152, 219, 0.3);
        transform: translateX(5px);
        border-color: #3498db;
    }
    
    .nav-item.active {
        background: linear-gradient(135deg, #3498db 0%, #2980b9 100%);
        box-shadow: 0 4px 15px rgba(52, 152, 219, 0.4);
        border-color: #2980b9;
    }
    
    /* Content Header - SMALLER SIZE */
    .content-header {
        background: linear-gradient(135deg, #3498db 0%, #2980b9 100%);
        padding: 1.5rem 2rem !important; /* Reduced padding */
        border-radius: 15px !important; /* Smaller radius */
        margin: 10px 20px 1.5rem 20px !important; /* Reduced margins */
        box-shadow: 0 10px 25px rgba(52, 152, 219, 0.3) !important; /* Smaller shadow */
        color: white;
        text-align: center;
        border: none;
        position: relative;
        overflow: hidden;
    }
    
    .content-header::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        bottom: 0;
        background: linear-gradient(45deg, transparent 30%, rgba(255,255,255,0.1) 50%, transparent 70%);
        animation: shimmer 3s infinite;
    }
    
    @keyframes shimmer {
        0% { transform: translateX(-100%); }
        100% { transform: translateX(100%); }
    }
    
    /* Content Card - SMALLER SIZE for problem details */
    .content-card {
        background: linear-gradient(135deg, #ffffff 0%, #f8f9fa 100%);
        border-radius: 15px !important; /* Smaller radius */
        padding: 1.5rem !important; /* Reduced padding */
        margin: 10px 20px 1.5rem 20px !important; /* Reduced margins */
        box-shadow: 0 6px 20px rgba(0,0,0,0.08) !important; /* Smaller shadow */
        border: 1px solid rgba(255,255,255,0.5);
        transition: all 0.4s ease;
        position: relative;
        overflow: hidden;
    }
    
    .content-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 3px !important; /* Thinner top border */
        background: linear-gradient(90deg, #3498db, #9b59b6, #e74c3c, #f39c12);
    }
    
    .content-card:hover {
        box-shadow: 0 12px 30px rgba(0,0,0,0.12) !important; /* Smaller hover shadow */
        transform: translateY(-3px) !important; /* Less lift on hover */
    }
    
    /* Score Cards */
    .score-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        gap: 1.5rem !important; /* Reduced gap */
        margin: 1.5rem 0 !important; /* Reduced margin */
    }
    
    .score-card {
        background: linear-gradient(135deg, #ffffff 0%, #f8f9fa 100%);
        padding: 1.5rem !important; /* Reduced padding */
        border-radius: 15px !important; /* Smaller radius */
        text-align: center;
        box-shadow: 0 6px 20px rgba(0,0,0,0.08) !important; /* Smaller shadow */
        border: 1px solid rgba(255,255,255,0.5);
        transition: all 0.4s ease;
        position: relative;
        overflow: hidden;
    }
    
    .score-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        bottom: 0;
        background: linear-gradient(135deg, transparent 0%, rgba(255,255,255,0.1) 100%);
        opacity: 0;
        transition: opacity 0.3s ease;
    }
    
    .score-card:hover::before {
        opacity: 1;
    }
    
    .score-card:hover {
        transform: translateY(-5px) !important; /* Less lift */
        box-shadow: 0 15px 35px rgba(0,0,0,0.12) !important; /* Smaller hover shadow */
    }
    
    .score-card-primary {
        background: linear-gradient(135deg, #3498db 0%, #2980b9 100%);
        color: white;
    }
    
    .score-card-success {
        background: linear-gradient(135deg, #27ae60 0%, #229954 100%);
        color: white;
    }
    
    .score-card-warning {
        background: linear-gradient(135deg, #f39c12 0%, #e67e22 100%);
        color: white;
    }
    
    .score-card-danger {
        background: linear-gradient(135deg, #e74c3c 0%, #c0392b 100%);
        color: white;
    }
    
    /* Progress Bars */
    .progress-container {
        background: linear-gradient(135deg, #ecf0f1 0%, #bdc3c7 100%);
        border-radius: 12px !important; /* Smaller radius */
        padding: 1.5rem !important; /* Reduced padding */
        margin: 1.5rem 0 !important; /* Reduced margin */
        box-shadow: inset 0 3px 10px rgba(0,0,0,0.1) !important; /* Smaller shadow */
    }
    
    .progress-bar {
        height: 14px !important; /* Thinner bar */
        background: rgba(255,255,255,0.8);
        border-radius: 8px !important; /* Smaller radius */
        overflow: hidden;
        margin: 12px 0 !important; /* Reduced margin */
        box-shadow: inset 0 1px 5px rgba(0,0,0,0.1) !important; /* Smaller shadow */
    }
    
    .progress-fill {
        height: 100%;
        border-radius: 8px !important; /* Smaller radius */
        transition: width 0.8s ease;
        background: linear-gradient(90deg, #3498db, #9b59b6);
        box-shadow: 0 1px 6px rgba(52, 152, 219, 0.5) !important; /* Smaller shadow */
    }
    
    /* Dimension Cards - SMALLER SIZE & HORIZONTAL */
    .dimension-grid {
        display: grid;
        /* Forced 4-column layout for horizontal arrangement */
        grid-template-columns: repeat(4, 1fr); 
        gap: 1rem !important; /* Reduced gap */
        margin: 1.5rem 0 !important; /* Reduced margin */
    }
    
    .dimension-card {
        background: white;
        padding: 0.8rem !important; /* Smaller padding */
        border-radius: 12px !important; /* Smaller radius */
        text-align: center;
        box-shadow: 0 4px 15px rgba(0,0,0,0.08) !important; /* Smaller shadow */
        border: 1px solid rgba(255,255,255,0.5);
        transition: all 0.3s ease;
        position: relative;
        overflow: hidden;
        cursor: default;
        min-height: 100px !important; /* Reduced min-height */
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
    }
    
    .dimension-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 3px !important; /* Thinner top border */
        background: linear-gradient(90deg, var(--card-color), transparent);
    }
    
    .dimension-card:hover {
        transform: translateY(-3px) scale(1.02) !important; /* Less lift and scale */
        box-shadow: 0 10px 25px rgba(0,0,0,0.12) !important; /* Smaller hover shadow */
    }
    
    .dimension-card.active {
        transform: translateY(-2px) !important; /* Less lift */
        box-shadow: 0 8px 20px rgba(0,0,0,0.15) !important; /* Smaller shadow */
        border: 2px solid var(--card-color);
    }
    
    .dimension-volatility { --card-color: #e74c3c; }
    .dimension-ambiguity { --card-color: #3498db; }
    .dimension-interconnectedness { --card-color: #27ae60; }
    .dimension-uncertainty { --card-color: #f39c12; }
    
    /* Buttons */
    .stButton button {
        background: linear-gradient(135deg, #3498db 0%, #2980b9 100%) !important;
        color: white !important;
        border: none !important;
        border-radius: 10px !important; /* Smaller radius */
        padding: 12px 24px !important; /* Reduced padding */
        font-weight: 600 !important;
        transition: all 0.3s ease !important;
        box-shadow: 0 4px 15px rgba(52, 152, 219, 0.3) !important; /* Smaller shadow */
    }
    
    .stButton button:hover {
        transform: translateY(-2px) !important; /* Less lift */
        box-shadow: 0 8px 20px rgba(52, 152, 219, 0.4) !important; /* Smaller hover shadow */
    }
    
    /* Input Fields */
    .stTextInput>div>div>input, .stSelectbox>div>div>select {
        border-radius: 10px !important; /* Smaller radius */
        border: 2px solid #e9ecef !important;
        padding: 12px 16px !important; /* Reduced padding */
        font-size: 14px !important; /* Slightly smaller font */
        transition: all 0.3s ease !important;
        background: rgba(255,255,255,0.9) !important;
    }
    
    .stTextInput>div>div>input:focus, .stSelectbox>div>div>select:focus {
        border-color: #3498db !important;
        box-shadow: 0 0 0 3px rgba(52, 152, 219, 0.1) !important; /* Smaller focus shadow */
        transform: translateY(-1px); /* Less lift */
    }
    
    .stTextArea textarea {
        border-radius: 10px !important; /* Smaller radius */
        border: 2px solid #e9ecef !important;
        padding: 14px !important; /* Reduced padding */
        font-size: 14px !important; /* Slightly smaller font */
        transition: all 0.3s ease !important;
        background: rgba(255,255,255,0.9) !important;
        height: 140px !important; /* Reduced height */
    }
    
    .stTextArea textarea:focus {
        border-color: #3498db !important;
        box-shadow: 0 0 0 3px rgba(52, 152, 219, 0.1) !important; /* Smaller focus shadow */
        transform: translateY(-1px); /* Less lift */
    }
    
    /* Analysis Sections */
    .analysis-section {
        background: linear-gradient(135deg, rgba(52, 152, 219, 0.05) 0%, rgba(155, 89, 182, 0.05) 100%);
        border-radius: 12px !important; /* Smaller radius */
        padding: 1.5rem !important; /* Reduced padding */
        margin: 1.5rem 0 !important; /* Reduced margin */
        border-left: 4px solid #3498db; /* Thinner border */
        box-shadow: 0 4px 15px rgba(0,0,0,0.05) !important; /* Smaller shadow */
    }
    
    .question-response {
        background: white;
        border-radius: 10px !important; /* Smaller radius */
        padding: 1.5rem !important; /* Reduced padding */
        margin: 1rem 0 !important; /* Reduced margin */
        box-shadow: 0 4px 15px rgba(0,0,0,0.08) !important; /* Smaller shadow */
        border-left: 4px solid #27ae60; /* Thinner border */
        transition: all 0.3s ease;
    }
    
    .question-response:hover {
        transform: translateX(3px) !important; /* Less shift */
        box-shadow: 0 6px 20px rgba(0,0,0,0.1) !important; /* Smaller hover shadow */
    }
    
    /* Navigation Buttons for Dimensions */
    .nav-buttons {
        display: flex;
        justify-content: space-between;
        margin: 1.5rem 0 !important; /* Reduced margin */
        gap: 0.8rem !important; /* Reduced gap */
    }
    
    .nav-button {
        flex: 1;
        padding: 0.8rem !important; /* Reduced padding */
        border-radius: 10px !important; /* Smaller radius */
        text-align: center;
        background: linear-gradient(135deg, #3498db 0%, #2980b9 100%);
        color: white;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.3s ease;
        box-shadow: 0 4px 15px rgba(52, 152, 219, 0.3) !important; /* Smaller shadow */
        border: none;
    }
    
    .nav-button:hover {
        transform: translateY(-2px) !important; /* Less lift */
        box-shadow: 0 8px 20px rgba(52, 152, 219, 0.4) !important; /* Smaller hover shadow */
    }
    
    .nav-button:disabled {
        background: #bdc3c7;
        cursor: not-allowed;
        transform: none;
        box-shadow: none;
    }
    
    /* Responsive Design */
    @media (max-width: 768px) {
        .score-grid, .dimension-grid {
            grid-template-columns: 1fr;
        }
        
        .content-card {
            padding: 1.2rem !important; /* Even smaller on mobile */
        }
        
        .dimension-grid {
            grid-template-columns: repeat(2, 1fr);
        }
    }
    
    /* SME Section */
    .sme-section {
        background: linear-gradient(135deg, #f8f9fa 0%, #e9ecef 100%);
        border-radius: 12px !important; /* Smaller radius */
        padding: 1.5rem !important; /* Reduced padding */
        margin: 1.5rem 0 !important; /* Reduced margin */
        border-left: 4px solid #3498db; /* Thinner border */
        box-shadow: 0 3px 10px rgba(0,0,0,0.05) !important; /* Smaller shadow */
    }
    
    /* Equal Button Container */
    .equal-buttons-container {
        display: flex;
        gap: 0.8rem !important; /* Reduced gap */
        margin: 1.5rem 0 !important; /* Reduced margin */
    }
    
    .equal-button {
        flex: 1;
        min-width: 0;
    }
    
    /* Difficulty Level Box Colors - UPDATED FOR NEW LOGIC */
    .difficulty-not-hard {
        background: linear-gradient(135deg, #d4edda 0%, #c3e6cb 100%) !important;
        color: #155724 !important;
        border: 2px solid #c3e6cb !important;
    }
    
    .difficulty-hard {
        background: linear-gradient(135deg, #f8d7da 0%, #f5c6cb 100%) !important;
        color: #721c24 !important;
        border: 2px solid #f5c6cb !important;
    }
</style>
""", unsafe_allow_html=True)

# ----------------------------- SIDEBAR NAVIGATION -----------------------------
def render_sidebar():
    """Render the sidebar navigation"""
    with st.sidebar:
        st.markdown("""
        <div style="text-align: center; padding: 2rem 0 3rem 0;">
            <h2 style="color: black; margin: 0; font-size: 1.8rem; font-weight: 700;">🚀 Business Analyzer</h2>
            <p style="color: black; margin: 0.5rem 0 0 0; font-size: 1rem;">Problem Complexity Assessment</p>
        </div>
        """, unsafe_allow_html=True)
        
        # Navigation items - REMOVED VOCABULARY
        nav_items = [
            {"icon": "🏠", "label": "Home", "page": "Home"},
            {"icon": "📊", "label": "Analysis Dashboard", "page": "Analysis"},
            {"icon": "🔍", "label": "VUIA Dimensions", "page": "VUIA"},
        ]
        
        for item in nav_items:
            is_active = st.session_state.current_page == item["page"]
            active_class = "active" if is_active else ""
            
            if st.button(
                f"{item['icon']} {item['label']}",
                key=f"nav_{item['page']}",
                use_container_width=True,
                type="primary" if is_active else "secondary"
            ):
                if item["page"] in ["Analysis", "VUIA"]:
                    if not st.session_state.analysis_complete:
                        st.warning("Please complete analysis first")
                    else:
                        st.session_state.current_page = item["page"]
                        st.rerun()
                else:
                    st.session_state.current_page = item["page"]
                    st.rerun()
        
        st.markdown("---")
        
        # Reset button at bottom
        if st.button("🔄 Reset Analysis", use_container_width=True, type="secondary"):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.session_state.current_page = "Home"
            st.session_state.analysis_complete = False
            st.session_state.analysis_in_progress = False
            st.session_state.problem_statement = ""
            st.session_state.difficulty_score = 0.0
            st.session_state.dimension_scores = {
                "Volatility": 0.0,
                "Ambiguity": 0.0,
                "Interconnectedness": 0.0,
                "Uncertainty": 0.0
            }
            st.session_state.selected_customer = "Select Account"
            st.session_state.selected_industry = "Select Industry"
            st.session_state.selected_dimension = None
            st.session_state.show_vocabulary = False
            st.rerun()
        
        # Status indicator
        if st.session_state.analysis_complete:
            st.markdown("""
            <div style="background: rgba(39, 174, 96, 0.2); padding: 1rem; border-radius: 12px; margin-top: 2rem; border: 2px solid #27ae60;">
                <p style="color: #27ae60; margin: 0; text-align: center; font-weight: 600; font-size: 1rem;">✅ Analysis Complete</p>
            </div>
            """, unsafe_allow_html=True)

# ----------------------------- ANALYSIS FUNCTION -----------------------------
def run_analysis(problem):
    """Run the complete analysis and store results in session state"""
    outputs = {}
    question_scores = {}
    
    try:
        # Only show progress on home page
        if st.session_state.current_page == "Home":
            st.session_state.show_progress_on_home = True
        
        # Progress bar simulation
        if st.session_state.show_progress_on_home:
            progress_bar = st.progress(0)
            status_text = st.empty()
        
        total_apis = len(API_CONFIGS)
        completed_apis = 0
        
        # Run all APIs sequentially
        for i, api_cfg in enumerate(API_CONFIGS):
            api_name = api_cfg["name"]
            if st.session_state.show_progress_on_home:
                status_text.text(f"🔍 Processing {api_name}...")
            
            result = call_api(api_cfg, problem, outputs)
            outputs[api_name] = clean_output(result)
            
            # Extract score for individual questions
            if api_name.startswith('Q'):
                score = extract_score_from_response(result, api_name)
                question_scores[api_name] = score
            
            completed_apis += 1
            progress = int((completed_apis / total_apis) * 100)
            st.session_state.progress_value = progress
            if st.session_state.show_progress_on_home:
                progress_bar.progress(progress)
            
            time.sleep(1)  # Small delay between API calls
        
        # Calculate scores
        st.session_state.dimension_scores = extract_dimension_scores(outputs)
        st.session_state.difficulty_score = calculate_overall_score(st.session_state.dimension_scores)
        st.session_state.question_scores = question_scores
        
        # Store results
        st.session_state.outputs = outputs
        st.session_state.analysis_complete = True
        st.session_state.analysis_in_progress = False
        
        if st.session_state.show_progress_on_home:
            status_text.text("✅ Analysis Complete!")
            time.sleep(1)
            status_text.empty()
            progress_bar.empty()
            st.session_state.show_progress_on_home = False
        
    except Exception as e:
        st.error(f"An error occurred during analysis: {str(e)}")
        st.session_state.analysis_complete = False
        st.session_state.analysis_in_progress = False
        st.session_state.progress_value = 0
        st.session_state.show_progress_on_home = False

def generate_sme_content():
    """Generate SME recommendation and justification based on analysis results"""
    # Get the hardness summary content
    hardness_content = st.session_state.outputs.get("hardness_summary", "")
    
    # Default content if no hardness summary
    default_sme = "The current system analysis reveals significant business challenges that require specialized domain expertise to address effectively."
    default_justification = "The complexity assessment indicates multiple interdependent factors across various business dimensions that would benefit from expert consultation to ensure optimal resolution."
    
    if not hardness_content:
        return default_sme, default_justification
    
    # Try to extract meaningful content from hardness summary
    try:
        # Clean the content first
        cleaned_content = clean_output(hardness_content)
        
        # Split into lines and filter out score-related content
        lines = cleaned_content.split('\n')
        meaningful_lines = []
        
        for line in lines:
            line = line.strip()
            # Skip empty lines and lines with scores/calculations
            if (line and len(line) > 25 and 
                not any(word in line.lower() for word in [
                    'score', 'rating', 'average', '=', 'q1', 'q2', 'q3', 'q4', 'q5', 'q6', 
                    'q7', 'q8', 'q9', 'q10', 'q11', 'q12', 'avg', 'calculation', 'mathematical',
                    'overall difficulty', 'hardness level', 'individual question', 'dimension averages'
                ])):
                meaningful_lines.append(line)
        
        if meaningful_lines:
            # Use first 2-3 lines for SME content
            sme_content = " ".join(meaningful_lines[:2])
            
            # Use remaining lines for justification, or create based on context
            if len(meaningful_lines) > 2:
                justification_content = " ".join(meaningful_lines[2:4])
            else:
                # Create contextual justification
                d_scores = st.session_state.dimension_scores
                high_dimensions = [dim for dim, score in d_scores.items() if score >= 3.0]
                if high_dimensions:
                    dim_text = ", ".join(high_dimensions).lower()
                    justification_content = f"The analysis reveals significant complexity in {dim_text}, indicating the need for specialized expertise to address these interconnected business challenges effectively."
                else:
                    justification_content = "The assessment demonstrates various business complexities that would benefit from SME intervention to ensure comprehensive solution development."
            
            return sme_content, justification_content
        else:
            return default_sme, default_justification
            
    except Exception as e:
        # Fallback in case of any errors
        return default_sme, default_justification

# ----------------------------- PAGE 1: HOME -----------------------------
def render_page_1():
    # Scroll to top when page loads
    scroll_to_top()
    st.markdown("""
    <div class="content-header">
        <h1 style="margin:0; font-size: 2.5rem; font-weight: 800;">Business Problem Analyzer</h1>
        <p style="margin:0; font-size: 1.2rem; opacity: 0.95; margin-top: 0.8rem;">Transform Business Challenges into Actionable Insights</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Input Form
    with st.container():
        st.markdown("""
        <div class="content-card">
            <h3 style="color: #2c3e50; margin-bottom: 1.5rem; text-align: center; font-size: 1.6rem;">📋 Enter Problem Details</h3>
        """, unsafe_allow_html=True)
        
        col1, col2 = st.columns(2)
        
        with col1:
            customer = st.selectbox(
                "Customer Account",
                ACCOUNTS,
                key="page1_customer",
                index=ACCOUNTS.index(st.session_state.selected_customer) if st.session_state.selected_customer in ACCOUNTS else 0
            )
            
            # Auto-detect industry when customer changes
            if customer != st.session_state.selected_customer:
                st.session_state.selected_customer = customer
                industry = get_industry_for_account(customer)
                st.session_state.selected_industry = industry
                st.rerun()
        
        with col2:
            # Display industry (read-only when customer is selected)
            if st.session_state.selected_customer != "Select Account":
                industry = st.selectbox(
                    "Industry Domain",
                    [st.session_state.selected_industry],  # Only show the detected industry
                    key="page1_industry",
                    index=0,
                    disabled=True
                )
                st.session_state.selected_industry = industry
                st.info(f"✅ Industry: {industry}")
            else:
                industry = st.selectbox(
                    "Industry Domain",
                    INDUSTRIES,
                    key="page1_industry",
                    index=INDUSTRIES.index(st.session_state.selected_industry) if st.session_state.selected_industry in INDUSTRIES else 0
                )
                st.session_state.selected_industry = industry
        
        problem = st.text_area(
            "Describe Your Business Challenge",
            value=st.session_state.problem_statement,
            height=140,  # Reduced height
            placeholder="Describe your business problem in detail...\n\n• Current situation and context\n• Main challenges and pain points\n• Desired outcomes and objectives\n• Key stakeholders involved\n• Any constraints or limitations",
            key="page1_problem"
        )
        
        if problem != st.session_state.problem_statement:
            st.session_state.problem_statement = problem
        
        st.markdown('</div>', unsafe_allow_html=True)
    
    # Action Buttons
    if st.session_state.analysis_in_progress:
        st.button(
            "🔄 Processing Analysis...", 
            key="analyzing_btn", 
            disabled=True,
            use_container_width=True
        )
    elif st.session_state.analysis_complete:
        # Show multiple buttons when analysis is complete - USING EQUAL COLUMNS
        st.markdown('<div class="equal-buttons-container">', unsafe_allow_html=True)
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if st.button("📊 View Analysis Dashboard", key="go_to_analysis", use_container_width=True, type="primary"):
                st.session_state.current_page = "Analysis"
                st.rerun()
        
        with col2:
            if st.button("🔄 Reset Analysis", key="reset_home", use_container_width=True, type="secondary"):
                for key in list(st.session_state.keys()):
                    del st.session_state[key]
                st.session_state.current_page = "Home"
                st.session_state.analysis_complete = False
                st.session_state.analysis_in_progress = False
                st.session_state.problem_statement = ""
                st.session_state.difficulty_score = 0.0
                st.session_state.dimension_scores = {
                    "Volatility": 0.0,
                    "Ambiguity": 0.0,
                    "Interconnectedness": 0.0,
                    "Uncertainty": 0.0
                }
                st.session_state.selected_customer = "Select Account"
                st.session_state.selected_industry = "Select Industry"
                st.session_state.selected_dimension = None
                st.session_state.show_vocabulary = False
                st.rerun()
        
        with col3:
            if st.button("📚 Show Vocabulary", key="show_vocab", use_container_width=True, type="secondary"):
                st.session_state.show_vocabulary = not st.session_state.show_vocabulary
                st.rerun()
        
        st.markdown('</div>', unsafe_allow_html=True)
    else:
        if st.button("🚀 Launch Comprehensive Analysis", key="analyze_btn", use_container_width=True, type="primary"):
            if (st.session_state.get('page1_customer', 'Select Customer') == "Select Customer" or
                st.session_state.get('page1_industry', 'Select Industry') == "Select Industry" or
                not st.session_state.get('page1_problem', '').strip()):
                st.warning("Please select a customer, industry, and provide a detailed problem statement.")
            else:
                st.session_state.customer = st.session_state.page1_customer
                st.session_state.industry = st.session_state.page1_industry
                st.session_state.problem = st.session_state.page1_problem
                st.session_state.problem_statement = st.session_state.page1_problem
                
                st.session_state.analysis_in_progress = True
                st.session_state.progress_value = 0
                st.session_state.show_progress_on_home = True
                st.rerun()
    
    # Show progress
    if st.session_state.analysis_in_progress and st.session_state.show_progress_on_home:
        with st.container():
            st.markdown("""
            <div class="progress-container">
                <h4 style="text-align: center; color: #2c3e50; margin-bottom: 1.2rem; font-size: 1.2rem;">🔄 Analysis in Progress</h4>
            """, unsafe_allow_html=True)
            
            progress = st.session_state.progress_value
            st.markdown(f"""
            <div class="progress-bar">
                <div class="progress-fill" style="width: {progress}%;"></div>
            </div>
            <p style="text-align: center; color: #7f8c8d; margin: 0; font-size: 1rem;">Processing {progress}% complete</p>
            """, unsafe_allow_html=True)
            
            st.markdown('</div>', unsafe_allow_html=True)
    
    # Show Vocabulary if toggled
    if st.session_state.analysis_complete and st.session_state.show_vocabulary and st.session_state.outputs.get("vocabulary"):
        with st.container():
            st.markdown("""
            <div class="content-card">
                <h3 style="color: #2c3e50; margin-bottom: 1.2rem; font-size: 1.4rem;">📚 Extracted Vocabulary & Key Terms</h3>
            """, unsafe_allow_html=True)
            
            formatted_vocabulary = format_vocabulary_text(st.session_state.outputs['vocabulary'])
            
            st.markdown(f"""
            <div class="analysis-section">
                <div style="line-height: 1.7; color: #2c3e50; white-space: pre-wrap; font-size: 1rem;">
                    {formatted_vocabulary}
                </div>
            </div>
            """, unsafe_allow_html=True)
            
            st.markdown('</div>', unsafe_allow_html=True)
    
    # Score Cards (only show after analysis)
    if st.session_state.analysis_complete:
        score = st.session_state.difficulty_score
        difficulty_level = get_difficulty_level(score)
        difficulty_color = get_difficulty_color(score)
        
        # Generate SME content
        sme_content, justification_content = generate_sme_content()

        with st.container():
            st.markdown("### 📈 Analysis Results")
            
            st.markdown(f"""
            <div class="progress-bar">
                <div class="progress-fill" style="width: {score/5*100}%; background: {difficulty_color};"></div>
            </div>
            <div style="text-align: center; margin-bottom: 1.5rem;">
                <strong style="font-size: 1.2rem;">Overall Score: {score:.1f}/5.0</strong> • 
                <span style="color: {difficulty_color}; font-weight: bold; font-size: 1.2rem;">{difficulty_level}</span>
            </div>
            """, unsafe_allow_html=True)
            
            st.markdown('<div class="score-grid">', unsafe_allow_html=True)
            
            col1, col2 = st.columns(2)
            
            with col1:
                st.markdown(f"""
                <div class="score-card score-card-primary">
                    <h4 style="margin:0; font-size: 1rem;">Overall Score</h4>
                    <h2 style="margin:0; font-size: 2.5rem; margin: 1rem 0;">{score:.1f}/5.0</h2>
                    <p style="margin:0; opacity: 0.9; font-size: 0.9rem;">Problem Complexity Rating</p>
                </div>
                """, unsafe_allow_html=True)
            
            with col2:
                # Apply dynamic CSS class based on difficulty level
                difficulty_class = f"difficulty-{difficulty_level.lower().replace(' ', '-')}"
                st.markdown(f"""
                <div class="score-card {difficulty_class}">
                    <h4 style="margin:0; font-size: 1rem;">Difficulty Level</h4>
                    <h2 style="margin:0; font-size: 2rem; margin: 1rem 0;">{difficulty_level}</h2>
                    <p style="margin:0; opacity: 0.9; font-size: 0.9rem;">Complexity Assessment</p>
                </div>
                """, unsafe_allow_html=True)
            
            st.markdown('</div>', unsafe_allow_html=True)
            
            # SME Section - CORRECTED FORMAT
            st.markdown("""
            <div class="sme-section">
                <h4 style="color: #2c3e50; margin-bottom: 1.2rem; font-size: 1.3rem;">👨‍💼 Subject Matter Expert (SME) Recommendation & Justification</h4>
            </div>
            """, unsafe_allow_html=True)
            
            # SME Content with proper styling
            st.markdown("**SME:**")
            st.markdown(f"""
            <div style="background: rgba(52, 152, 219, 0.05); padding: 1.2rem; border-radius: 8px; margin-bottom: 1.2rem; border-left: 3px solid #3498db;">
                <p style="color: #2c3e50; margin: 0; font-size: 1rem; line-height: 1.6; text-align: justify;">
                    {sme_content}
                </p>
            </div>
            """, unsafe_allow_html=True)
            
            # Justification Content with proper styling
            st.markdown("**Justification:**")
            st.markdown(f"""
            <div style="background: rgba(39, 174, 96, 0.05); padding: 1.2rem; border-radius: 8px; border-left: 3px solid #27ae60;">
                <p style="color: #2c3e50; margin: 0; font-size: 1rem; line-height: 1.6; text-align: justify;">
                    {justification_content}
                </p>
            </div>
            """, unsafe_allow_html=True)

# ----------------------------- PAGE 2: ANALYSIS -----------------------------
def render_page_2():
    # Scroll to top when page loads
    scroll_to_top()
    st.markdown("""
    <div class="content-header">
        <h1 style="margin:0; font-size: 2.5rem; font-weight: 800;">Analysis Dashboard</h1>
        <p style="margin:0; font-size: 1.2rem; opacity: 0.95; margin-top: 0.8rem;">Comprehensive Insights into Your Business Challenge</p>
    </div>
    """, unsafe_allow_html=True)
    
    if not st.session_state.analysis_complete:
        st.warning("No analysis completed yet. Please go to the Home page to start an analysis.")
        return
    
    # Display problem statement
    if st.session_state.problem_statement:
        with st.container():
            st.markdown("""
            <div class="content-card">
                <h3 style="color: #2c3e50; margin-bottom: 1.2rem; font-size: 1.4rem;">📋 Business Problem Statement</h3>
            """, unsafe_allow_html=True)
            
            st.info(st.session_state.problem_statement)
            st.markdown('</div>', unsafe_allow_html=True)
    
    # Current System Analysis
    if st.session_state.outputs.get("current_system"):
        with st.container():
            st.markdown("""
            <div class="content-card">
                <h3 style="color: #2c3e50; margin-bottom: 1.2rem; font-size: 1.4rem;">🏢 Current System Analysis</h3>
            """, unsafe_allow_html=True)
            
            current_system_text = st.session_state.outputs['current_system']
            st.markdown(f"""
            <div class="analysis-section">
                <div style="line-height: 1.7; color: #2c3e50; font-size: 1rem;">
                    {current_system_text}
                </div>
            </div>
            """, unsafe_allow_html=True)
            
            st.markdown('</div>', unsafe_allow_html=True)
    
    # REMOVED: Difficulty Assessment & Recommendations section

# ----------------------------- PAGE 3: VUIA DIMENSIONS -----------------------------
def render_page_3():
    # Scroll to top when page loads
    scroll_to_top()
    st.markdown("""
    <div class="content-header">
        <h1 style="margin:0; font-size: 2.5rem; font-weight: 800;">VUIA Dimension Analysis</h1>
        <p style="margin:0; font-size: 1.2rem; opacity: 0.95; margin-top: 0.8rem;">Four Dimensions of Business Complexity</p>
    </div>
    """, unsafe_allow_html=True)
    
    if not st.session_state.analysis_complete:
        st.warning("No analysis completed yet. Please go to the Home page to start an analysis.")
        return
    
    # Overall Score
    overall_score = st.session_state.difficulty_score
    difficulty_level = get_difficulty_level(overall_score)
    difficulty_color = get_difficulty_color(overall_score)
    
    with st.container():
        st.markdown("""
        <div class="content-card">
            <h3 style="color: #2c3e50; margin-bottom: 1.5rem; text-align: center; font-size: 1.6rem;">📊 Overall Difficulty Assessment</h3>
        """, unsafe_allow_html=True)
        
        col1, col2, col3 = st.columns([1, 2, 1])
        with col2:
            st.markdown(f"""
            <div style="text-align: center;">
                <div style="font-size: 4rem; font-weight: bold; color: {difficulty_color}; margin: 0.8rem 0;">
                    {overall_score:.1f}<span style="font-size: 2rem; opacity: 0.7;">/5.0</span>
                </div>
                <div style="font-size: 1.5rem; font-weight: bold; color: #3498db; margin-bottom: 1.2rem;">
                    {difficulty_level}
                </div>
            </div>
            """, unsafe_allow_html=True)
        
        st.markdown('</div>', unsafe_allow_html=True)
    
    # VUIA Dimension Scores - NON-CLICKABLE CARDS WITH SEPARATE BUTTONS
    with st.container():
        st.markdown("""
        <div class="content-card">
            <h3 style="color: #2c3e50; margin-bottom: 1.5rem; font-size: 1.6rem;">🔍 VUIA Dimension Scores</h3>
        """, unsafe_allow_html=True)
        
        st.markdown('<div class="dimension-grid">', unsafe_allow_html=True)
        
        # Dimensions are listed in the order to match the image: Volatility, Ambiguity, Interconnectedness, Uncertainty
        dimensions = [
            ("Volatility", "🌪️", "dimension-volatility", "Rate of Change", "Q1-Q3"),
            ("Ambiguity", "🎭", "dimension-ambiguity", "Clarity & Information", "Q4-Q6"),
            ("Interconnectedness", "🕸️", "dimension-interconnectedness", "System Dependencies", "Q7-Q9"),
            ("Uncertainty", "❓", "dimension-uncertainty", "Predictability", "Q10-Q12")
        ]
        
        cols = st.columns(4)  # Force 4 columns for horizontal layout

        for idx, (dimension, icon, css_class, description, questions) in enumerate(dimensions):
            score = st.session_state.dimension_scores[dimension]
            
            with cols[idx]:
                # Dimension Card (NON-CLICKABLE)
                st.markdown(f"""
                <div class="dimension-card {css_class}" style="margin-top: -1.2rem; border-color: transparent; cursor: default;">
                    <div style="font-size: 1.5rem; margin-bottom: 0.4rem; color: #2c3e50;">{score:.1f}</div>
                    <div style="font-size: 1rem; font-weight: bold; color: #2c3e50; margin-bottom: 0.4rem;">{dimension}</div>
                    <div style="font-size: 0.8rem; color: #7f8c8d; margin-bottom: 0.2rem;">{description}</div>
                    <div style="font-size: 0.6rem; color: #3498db; font-weight: 600;">{questions}</div>
                </div>
                """, unsafe_allow_html=True)
                
                # Separate Button for Detailed Report
                if st.button(f"📋 View {dimension} Details", key=f"btn_{dimension}", use_container_width=True):
                    st.session_state.selected_dimension = dimension
                    st.rerun()

        st.markdown('</div>', unsafe_allow_html=True)
        
        # Show detailed dimension analysis when a dimension is selected
        if st.session_state.selected_dimension:
            render_dimension_details(st.session_state.selected_dimension)
        
        st.markdown('</div>', unsafe_allow_html=True)

def render_dimension_details(dimension_name):
    """Render detailed questions for the selected dimension"""
    dimension_info = {
        "Volatility": {
            "icon": "🌪️",
            "description": "Measures the rate and predictability of changes in key business inputs and the system's ability to absorb these changes.",
            "questions": DIMENSION_QUESTIONS["Volatility"],
            "color": "#e74c3c"
        },
        "Ambiguity": {
            "icon": "🎭",
            "description": "Assesses clarity in stakeholder understanding, definitions, goals, and problem scope.",
            "questions": DIMENSION_QUESTIONS["Ambiguity"],
            "color": "#3498db"
        },
        "Interconnectedness": {
            "icon": "🕸️",
            "description": "Evaluates resource adequacy, system complexity, and dependencies on external factors.",
            "questions": DIMENSION_QUESTIONS["Interconnectedness"],
            "color": "#27ae60"
        },
        "Uncertainty": {
            "icon": "❓",
            "description": "Examines risk impact, urgency, and strategic alignment of addressing the problem.",
            "questions": DIMENSION_QUESTIONS["Uncertainty"],
            "color": "#f39c12"
        }
    }
    
    info = dimension_info[dimension_name]
    dimension_score = st.session_state.dimension_scores.get(dimension_name, 0.0)
    
    with st.container():
        st.markdown(f"""
        <div class="content-card" style="border-left: 4px solid {info['color']}; margin-top: 1.5rem;">
            <div style="display: flex; align-items: center; margin-bottom: 1.5rem;">
                <span style="font-size: 2.5rem; margin-right: 0.8rem;">{info['icon']}</span>
                <div>
                    <h3 style="color: #2c3e50; margin: 0; font-size: 1.6rem;">{dimension_name} Analysis</h3>
                    <p style="color: #7f8c8d; margin: 0.4rem 0 0 0; font-size: 1rem;">{info['description']}</p>
                </div>
                <div style="margin-left: auto; text-align: right;">
                    <div style="font-size: 2rem; font-weight: bold; color: {info['color']};">
                        {dimension_score:.1f}<span style="font-size: 1.2rem; opacity: 0.7;">/5.0</span>
                    </div>
                    <div style="font-size: 0.9rem; color: #7f8c8d;">Dimension Score</div>
                </div>
            </div>
        """, unsafe_allow_html=True)
        
        # Progress bar for dimension score
        st.markdown(f"""
        <div class="progress-bar">
            <div class="progress-fill" style="width: {dimension_score/5*100}%; background: {info['color']};"></div>
        </div>
        """, unsafe_allow_html=True)
        
        # Questions for this dimension
        st.markdown("""
        <div style="margin-top: 1.5rem;">
            <h4 style="color: #2c3e50; margin-bottom: 1.2rem; font-size: 1.3rem;">📋 Detailed Assessment Questions</h4>
        """, unsafe_allow_html=True)
        
        for i, question in enumerate(info['questions'], 1):
            if question in st.session_state.outputs:
                score = st.session_state.question_scores.get(question, 0.0)
                response = st.session_state.outputs[question]
                question_desc = API_CONFIGS[[cfg['name'] for cfg in API_CONFIGS].index(question)]['description']
                
                # Find the API config for this question
                api_cfg = next((cfg for cfg in API_CONFIGS if cfg['name'] == question), None)
                if api_cfg:
                    question_desc = api_cfg['description']
                
                with st.container():
                    st.markdown(f"""
                    <div class="question-response" style="border-left: 3px solid {info['color']};">
                        <div style="display: flex; justify-content: between; align-items: start; margin-bottom: 0.8rem;">
                            <h5 style="color: #2c3e50; margin: 0; flex: 1; font-size: 1.1rem;">
                                Q{i}: {question_desc}
                            </h5>
                            <div style="background: {info['color']}; color: white; padding: 0.4rem 0.8rem; border-radius: 6px; font-weight: bold; margin-left: 0.8rem;">
                                Score: {score:.1f}/5.0
                            </div>
                        </div>
                        <div style="background: rgba(255,255,255,0.7); padding: 1.2rem; border-radius: 6px; border: 1px solid rgba(0,0,0,0.1);">
                            <p style="color: #2c3e50; line-height: 1.6; margin: 0; font-size: 1rem; white-space: pre-wrap;">{response}</p>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
        
        # Navigation buttons for dimensions
        dimensions_list = list(DIMENSION_QUESTIONS.keys())
        current_index = dimensions_list.index(dimension_name)
        
        st.markdown('<div class="nav-buttons">', unsafe_allow_html=True)
        
        col_prev, col_close, col_next = st.columns([1, 1, 1])
        
        with col_prev:
            if current_index > 0:
                prev_dimension = dimensions_list[current_index - 1]
                if st.button("⬅️ Previous Dimension", key=f"prev_{dimension_name}", use_container_width=True):
                    st.session_state.selected_dimension = prev_dimension
                    st.rerun()
        
        with col_close:
            if st.button("❌ Close Details", key=f"close_{dimension_name}", use_container_width=True):
                st.session_state.selected_dimension = None
                st.rerun()
        
        with col_next:
            if current_index < len(dimensions_list) - 1:
                next_dimension = dimensions_list[current_index + 1]
                if st.button("Next Dimension ➡️", key=f"next_{dimension_name}", use_container_width=True):
                    st.session_state.selected_dimension = next_dimension
                    st.rerun()
        
        st.markdown('</div>', unsafe_allow_html=True)
        
        st.markdown('</div>', unsafe_allow_html=True)

# ----------------------------- MAIN APP ROUTING -----------------------------
def main():
    # Render sidebar navigation
    render_sidebar()
    
    # Main content container - NOW TRANSPARENT
    st.markdown('<div class="main-content">', unsafe_allow_html=True)
    
    # Run analysis if in progress
    if st.session_state.analysis_in_progress:
        run_analysis(st.session_state.problem)
        st.rerun()
    
    # Page routing
    if st.session_state.current_page == "Home":
        render_page_1()
    elif st.session_state.current_page == "Analysis":
        render_page_2()
    elif st.session_state.current_page == "VUIA":
        render_page_3()
    
    st.markdown('</div>', unsafe_allow_html=True)

if __name__ == "__main__":
    main()
