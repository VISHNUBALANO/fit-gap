import streamlit as st
import requests
from io import BytesIO
from docx import Document

# -------------------------------------------------
# 1. GOOGLE GEMINI KEY  (back end unchanged)
# -------------------------------------------------
GEMINI_API_KEY = "AIzaSyA7qaOfmCU5hxsHY1Zytuq7tqo0LLDKKg8"
ORDERED_MODELS = []


# -------------------------------------------------
# 2. FILE READING
# -------------------------------------------------
def read_file(uploaded):
    if not uploaded:
        return ""
    name = uploaded.name.lower()

    if name.endswith(".pdf"):
        from PyPDF2 import PdfReader
        reader = PdfReader(uploaded)
        text = ""
        for p in reader.pages:
            t = p.extract_text()
            if t:
                text += t + "\n"
        return text

    if name.endswith(".docx"):
        import docx
        d = docx.Document(uploaded)
        return "\n".join(p.text for p in d.paragraphs if p.text.strip())

    raw = uploaded.read()
    try:
        return raw.decode("utf-8", errors="ignore")
    except Exception:
        return str(raw)


def guess_name(text):
    for l in text.splitlines():
        c = l.strip()
        if c and 1 <= len(c.split()) <= 6:
            return c
    return "Candidate"


# -------------------------------------------------
# 3. PROMPT – MATCHES YOUR SAMPLE FORMAT
# -------------------------------------------------
def build_prompt(jd, resume):
    return f"""
You are an expert recruiter. Do a practical FIT GAP ANALYSIS for this candidate against the job description.

Write the output in the same style and structure as this example:

FIT GAP ANALYSIS - SIDDHARTH PARDESHI

Overall Fit Score: 82 percent

Verdict: Strong data engineer with real PySpark, Airflow, GCP BigQuery, full-stack, APIs, microservices, and 9 years hands-on experience. Main gap: no AWS and no streaming.

1. Skills Fit (50 percent weight)

Skill | JD Requirement | Candidate | Fit
PySpark | Must-have | Yes, strong | Good
Spark (Core) | Must-have | Yes via Databricks | Good
Spark Streaming | Important | Not mentioned | Weak
...

Skills Score: 41 out of 50

He has:
- PySpark, Databricks, Airflow, BigQuery
- Strong SQL and data modeling
- End-to-end ETL ownership
- Stakeholder-facing experience

Missing:
- AWS
- Kafka or streaming pipelines
- Deep distributed systems experience

2. Experience Fit (20 percent weight)

He has 9+ years which matches a senior data engineer requirement. Experience is heavily aligned with data engineering, ETL, big data and microservices.

Experience Score: 18 out of 20

3. Stability / Retention (15 percent weight)

He has stayed multiple years in key roles with no frequent job hopping. Overall retention is excellent.

Stability Score: 15 out of 15

4. Location Fit (10 percent weight)

Already based in the target city with no relocation issues. Perfect match for onsite requirement.

Location Score: 10 out of 10

5. Extras Fit (5 percent weight)

He brings additional strengths such as full-stack experience, micro frontends, complex workflows, and team leadership.

Extras Score: 3 out of 5

FINAL FIT SCORE: 82 percent

SUMMARY VERDICT

Major Strengths
- Bullet list of major strengths

Minor Weaknesses
- Bullet list of minor weaknesses and gaps

Fit Verdict
One or two short lines giving a clear recommendation, for example:
He is a top-tier fit for this role and should be prioritized for interview.

Now follow that exact structure, but:
- Replace SIDDHARTH PARDESHI with the actual candidate name.
- Use real numbers for the scores based on the JD and resume.
- Populate the Skills table with real skills from the JD and resume only.
- Make sure each skill is on its own line in the "Skill | JD Requirement | Candidate | Fit" format.
- Use only these Fit labels: Excellent, Good, Average, Weak, Gap.
- Do not invent experience that is not in the resume.
- Use simple English and short sentences.

Job Description:
{jd}

Candidate Resume:
{resume}
"""


# -------------------------------------------------
# 4. LIST MODELS (v1 API)
# -------------------------------------------------
def load_models():
    url = f"https://generativelanguage.googleapis.com/v1/models?key={GEMINI_API_KEY}"
    try:
        r = requests.get(url, timeout=20)
        if r.status_code != 200:
            return []
        data = r.json()
        names = [m["name"] for m in data.get("models", [])]

        # Prefer Gemini 2.x / latest
        want = [
            "models/gemini-2.5-flash",
            "models/gemini-2.5-pro",
            "models/gemini-2.0-flash",
            "models/gemini-flash-latest",
            "models/gemini-pro-latest",
        ]

        out = []
        for w in want:
            if w in names:
                out.append(w)

        return out
    except Exception:
        return []


# -------------------------------------------------
# 5. TRY ONE MODEL
# -------------------------------------------------
def try_model(prompt, model):
    url = f"https://generativelanguage.googleapis.com/v1/{model}:generateContent?key={GEMINI_API_KEY}"

    # Minimal, backwards-compatible payload
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt}
                ]
            }
        ]
    }

    r = requests.post(url, json=payload, timeout=60)

    if r.status_code == 503:
        # overloaded – we can try a fallback model
        return f"OVERLOADED {model}", None

    if r.status_code != 200:
        return f"ERROR {model}: {r.status_code} - {r.text}", None

    data = r.json()

    try:
        parts = data["candidates"][0]["content"].get("parts", [])
        texts = [p.get("text", "") for p in parts if "text" in p]
        text = "\n".join(texts).strip()

        if not text:
            return f"EMPTY {model}\nRAW:\n{data}", None

        return None, f"[Model: {model}]\n\n{text}"

    except Exception:
        return f"PARSE_FAIL {model}\nRAW:\n{data}", None


# -------------------------------------------------
# 6. CALL GEMINI WITH FALLBACK
# -------------------------------------------------
def call_gemini(prompt):
    global ORDERED_MODELS

    if not ORDERED_MODELS:
        ORDERED_MODELS = load_models()
        if not ORDERED_MODELS:
            return "ERROR: No usable Gemini models found."

    last = "UNKNOWN ERROR"

    for model in ORDERED_MODELS:
        err, ok = try_model(prompt, model)
        if ok:
            return ok
        last = err
        # if it is overloaded, try next, otherwise stop
        if "OVERLOADED" not in err:
            break

    return last


# -------------------------------------------------
# 7. DOCX BUILDER
# -------------------------------------------------
def make_doc(text, name):
    doc = Document()
    doc.add_heading(f"FIT GAP ANALYSIS - {name}", 1)
    for l in text.splitlines():
        doc.add_paragraph(l)
    b = BytesIO()
    doc.save(b)
    b.seek(0)
    return b


# -------------------------------------------------
# 8. STREAMLIT UI  (only UI changed)
# -------------------------------------------------
def main():
    # Page config
    st.set_page_config(
        page_title="AI Fit Gap Agent",
        layout="centered"
    )

    # Custom CSS theme
    primary_blue = "#93C5FD"   # Light Sky Blue
    primary_orange = "#FDBA74" # Soft Orange

    custom_css = f"""
    <style>
        /* Background */
        .stApp {{
            background: linear-gradient(135deg, rgba(147,197,253,0.18), rgba(253,186,116,0.12));
            color: #0f172a;
            font-family: "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
        }}

        /* Center main block */
        .main-card {{
            background: #ffffff;
            padding: 24px 28px;
            border-radius: 16px;
            box-shadow: 0 10px 30px rgba(15,23,42,0.12);
            border: 1px solid rgba(148,163,184,0.35);
        }}

        /* Title */
        .app-title {{
            font-size: 32px;
            font-weight: 700;
            margin-bottom: 4px;
        }}
        .app-subtitle {{
            font-size: 14px;
            color: #64748b;
            margin-bottom: 20px;
        }}

        /* Buttons */
        .stButton > button {{
            background: {primary_blue};
            color: #0f172a;
            border-radius: 999px;
            border: 1px solid rgba(15,23,42,0.08);
            padding: 0.5rem 1.5rem;
            font-weight: 600;
            transition: all 0.15s ease-in-out;
        }}
        .stButton > button:hover {{
            background: {primary_orange};
            border-color: rgba(15,23,42,0.18);
            transform: translateY(-1px);
            box-shadow: 0 4px 12px rgba(15,23,42,0.18);
        }}

        /* Download button */
        .stDownloadButton > button {{
            background: {primary_orange};
            color: #0f172a;
            border-radius: 999px;
            border: 1px solid rgba(15,23,42,0.10);
            padding: 0.45rem 1.3rem;
            font-weight: 600;
        }}
        .stDownloadButton > button:hover {{
            background: {primary_blue};
            box-shadow: 0 4px 12px rgba(15,23,42,0.16);
        }}

        /* File upload label tweak */
        .uploadedFile {{
            border-radius: 10px !important;
        }}

        /* Section headings */
        h3, h2 {{
            color: #0f172a;
        }}

        /* Result block */
        .result-box {{
            padding: 16px 18px;
            border-radius: 12px;
            background: rgba(148,163,184,0.06);
            border: 1px solid rgba(148,163,184,0.45);
        }}
    </style>
    """
    st.markdown(custom_css, unsafe_allow_html=True)

    # Layout
    st.markdown('<div class="main-card">', unsafe_allow_html=True)

    st.markdown(
        """
        <div class="app-title">AI Fit Gap Agent</div>
        <div class="app-subtitle">
            Upload a job description and a candidate resume.  
            The agent will generate a detailed fit–gap analysis in your preferred format.
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Job Description**")
        jd = st.file_uploader("Upload JD (PDF / DOCX / TXT)", ["pdf", "docx", "txt"], label_visibility="collapsed")
    with c2:
        st.markdown("**Candidate Resume**")
        res = st.file_uploader("Upload Resume (PDF / DOCX / TXT)", ["pdf", "docx", "txt"], label_visibility="collapsed")

    st.markdown("")  # small spacing

    if st.button("Run Fit Gap Analysis"):
        if not jd or not res:
            st.error("Please upload both JD and Resume.")
            st.markdown("</div>", unsafe_allow_html=True)
            return

        with st.spinner("Reading files and preparing prompt..."):
            jd_text = read_file(jd)
            res_text = read_file(res)
            name = guess_name(res_text)
            prompt = build_prompt(jd_text, res_text)

        with st.spinner("Talking to Gemini, this may take a few seconds..."):
            output = call_gemini(prompt)

        st.markdown("### Fit Gap Result")
        st.markdown('<div class="result-box">', unsafe_allow_html=True)
        st.markdown(output)
        st.markdown('</div>', unsafe_allow_html=True)

        docx = make_doc(output, name)
        st.download_button(
            "Download Word Report",
            data=docx,
            file_name=f"FitGap_{name}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )

    st.markdown("</div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
