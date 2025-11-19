import streamlit as st
import requests
from io import BytesIO
from docx import Document

# -------------------------------------------------
# 1. GOOGLE GEMINI KEY
# -------------------------------------------------
GEMINI_API_KEY = st.secrets["AIzaSyA7qaOfmCU5hxsHY1Zytuq7tqo0LLDKKg8"] 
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
        # if it's overloaded, try next; otherwise stop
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
# 8. STREAMLIT UI
# -------------------------------------------------
def main():
    st.title("Recruiter Fit Gap Analysis (Gemini 2.x)")

    c1, c2 = st.columns(2)
    with c1:
        jd = st.file_uploader("Job Description", ["pdf", "docx", "txt"])
    with c2:
        res = st.file_uploader("Candidate Resume", ["pdf", "docx", "txt"])

    if st.button("Analyse"):
        if not jd or not res:
            st.error("Please upload both JD and Resume.")
            return

        with st.spinner("Reading files..."):
            jd_text = read_file(jd)
            res_text = read_file(res)
            name = guess_name(res_text)
            prompt = build_prompt(jd_text, res_text)

        with st.spinner("Talking to Gemini…"):
            output = call_gemini(prompt)

        st.subheader("FIT GAP RESULT")
        # Use markdown so headings and table render cleanly
        st.markdown(output)

        docx = make_doc(output, name)
        st.download_button(
            "Download Word File",
            data=docx,
            file_name=f"FitGap_{name}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )


if __name__ == "__main__":
    main()
