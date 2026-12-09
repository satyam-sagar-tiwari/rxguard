import json
from datetime import datetime
import streamlit as st
from PIL import Image
from google import genai
from google.genai import types

st.set_page_config(page_title="RxGuard AI", page_icon="💊", layout="centered")

# ---------- Small built-in knowledge base (demo). Extend with openFDA/DrugBank later ----------
DRUGS = {
    "warfarin": {"max": 10}, "aspirin": {"max": 4000}, "ibuprofen": {"max": 2400, "kg": 40},
    "diclofenac": {"max": 150}, "paracetamol": {"max": 4000, "kg": 75}, "amoxicillin": {"max": 3000},
    "ampicillin": {"max": 4000}, "ciprofloxacin": {"max": 1500}, "metformin": {"max": 2550},
    "simvastatin": {"max": 40}, "clarithromycin": {"max": 1000}, "sildenafil": {"max": 100},
    "nitroglycerin": {"max": None}, "lisinopril": {"max": 80}, "spironolactone": {"max": 200},
    "tramadol": {"max": 400}, "sertraline": {"max": 200}, "cotrimoxazole": {"max": None},
    "antacid": {"max": None}, "azithromycin": {"max": 500}, "cetirizine": {"max": 10},
    "pantoprazole": {"max": 80}, "amlodipine": {"max": 10}, "atorvastatin": {"max": 80},
}
INTERACTIONS = [
    ("warfarin", "aspirin", "R", "Bleeding ka bahut zyada risk."),
    ("warfarin", "ibuprofen", "R", "Bleeding ka risk badhta hai."),
    ("warfarin", "diclofenac", "R", "Bleeding ka risk badhta hai."),
    ("sildenafil", "nitroglycerin", "R", "BP bahut gir sakta hai. Avoid karo."),
    ("clarithromycin", "simvastatin", "R", "Muscle damage (rhabdomyolysis) ka risk."),
    ("tramadol", "sertraline", "R", "Serotonin syndrome aur seizure ka risk."),
    ("aspirin", "ibuprofen", "Y", "Dono NSAID: stomach bleeding aur duplication."),
    ("ibuprofen", "diclofenac", "Y", "Do NSAID saath mein: duplication."),
    ("aspirin", "diclofenac", "Y", "Do NSAID saath mein: duplication."),
    ("lisinopril", "spironolactone", "Y", "Potassium badh sakta hai. Monitoring chahiye."),
    ("lisinopril", "ibuprofen", "Y", "Kidney par asar, BP control kam ho sakta hai."),
    ("ciprofloxacin", "antacid", "Y", "Absorption kam hota hai. 2 ghante ka gap rakho."),
    ("warfarin", "paracetamol", "Y", "Zyada dose par INR badh sakta hai."),
    ("simvastatin", "amlodipine", "Y", "Simvastatin ka dose limit karna pad sakta hai (max 20 mg)."),
]
ALLERGY_CLASSES = {
    "Penicillin": ["amoxicillin", "ampicillin"],
    "NSAID": ["aspirin", "ibuprofen", "diclofenac"],
    "Sulfa": ["cotrimoxazole"],
    "Macrolide": ["clarithromycin", "azithromycin"],
}
ICON = {"R": "🔴", "Y": "🟡", "G": "🟢"}

# ---------- Sidebar: API key + model ----------
with st.sidebar:
    st.header("Settings")
    default_key = st.secrets.get("GEMINI_API_KEY", "") if hasattr(st, "secrets") else ""
    api_key = st.text_input("Gemini API key", value=default_key, type="password",
                            help="Free key: aistudio.google.com/apikey")
    model = st.text_input("Model", value="gemini-3.5-flash-lite",
                          help="Agar model purana ho gaya ho to AI Studio se naya naam daalo.")
    st.caption("Prototype only. Final decision hamesha pharmacist/doctor ka.")

st.title("💊 RxGuard AI")
st.caption("Smart Prescription Safety Checker")

PROMPT = """You are a pharmacy assistant. Read this prescription image carefully.
Return ONLY JSON in this exact shape:
{"patient_age": number or null, "patient_weight_kg": number or null,
 "medicines": [{"written_name": str, "generic_name": str (lowercase generic, e.g. "paracetamol" for Crocin),
                "dose_mg": number or null, "times_per_day": number or null, "confidence": "high"|"medium"|"low"}]}
If handwriting is unclear, give your best guess and mark confidence low. Do not invent medicines."""

def extract(image, key, model_name):
    client = genai.Client(api_key=key)
    resp = client.models.generate_content(
        model=model_name, contents=[PROMPT, image],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return json.loads(resp.text)

# ---------- Helpers ----------
def valid(v, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None

ss = st.session_state
ss.setdefault("ocr", {})
ss.setdefault("ver", 0)
ss.setdefault("rows", [{"medicine": "", "dose_mg": None, "times_per_day": None,
                        "ocr_confidence": "", "verified": True}])
ss.setdefault("result", None)

# ---------- Step 1: photo ----------
st.subheader("1. Prescription photo")
src = st.radio("Source", ["Upload", "Camera"], horizontal=True, label_visibility="collapsed")
file = st.file_uploader("Photo", type=["jpg", "jpeg", "png"]) if src == "Upload" else st.camera_input("Photo lo")

if file and st.button("🔍 Prescription padho (AI OCR)", type="primary"):
    if not api_key:
        st.error("Sidebar mein Gemini API key daalo.")
    else:
        with st.spinner("Padh raha hu..."):
            try:
                data = extract(Image.open(file), api_key, model)
                ss["ocr"] = data
                ss["ver"] += 1  # new table + new inputs for every new OCR run
                ss["result"] = None
                ss["rows"] = [{
                    "medicine": m.get("generic_name") or m.get("written_name", ""),
                    "dose_mg": m.get("dose_mg"), "times_per_day": m.get("times_per_day"),
                    "ocr_confidence": m.get("confidence", "low"),
                    "verified": m.get("confidence") == "high",
                } for m in data.get("medicines", [])] or ss["rows"]
            except Exception as e:
                st.error(f"OCR fail hua: {e}")
if file:
    st.image(file, width=260)

ocr = ss["ocr"]
v = ss["ver"]

# ---------- Step 2: patient (validated) ----------
st.subheader("2. Patient")
ocr_age = valid(ocr.get("patient_age"), 0, 120)
ocr_wt = valid(ocr.get("patient_weight_kg"), 1, 250)
if ocr and (ocr_age is None or ocr_wt is None):
    st.warning("Prescription se age/weight clear nahi mila ya galat laga. Khud bharo.")
c1, c2 = st.columns(2)
age = c1.number_input("Age (saal)", 0.0, 120.0, ocr_age, step=1.0, key=f"age{v}", placeholder="zaroori")
weight = c2.number_input("Weight (kg)", 1.0, 250.0, ocr_wt, step=0.5, key=f"wt{v}", placeholder="zaroori")
if age is not None and weight is not None:
    if age >= 18 and weight < 30:
        st.warning("Adult ke liye weight bahut kam lag raha hai. Dobara check karo.")
    if age < 12 and weight > 80:
        st.warning("Bachche ke liye weight bahut zyada lag raha hai. Dobara check karo.")
    if age < 2:
        st.warning("Infant/toddler: dose hamesha doctor/label ke hisaab se manually verify karo.")
allergies = st.multiselect("Allergies", list(ALLERGY_CLASSES))

# ---------- Step 3: medicines ----------
st.subheader("3. Dawaiyan: OCR verify karo")
st.caption("Low-confidence dawai tab tak check mein nahi jayegi jab tak tum 'verified' tick na karo.")
meds = st.data_editor(
    ss["rows"], num_rows="dynamic", use_container_width=True, key=f"meds{v}",
    column_config={
        "verified": st.column_config.CheckboxColumn("verified"),
        "ocr_confidence": st.column_config.TextColumn("ocr_confidence", disabled=True),
    },
)

# ---------- Safety engine ----------
def check(meds, age, weight, allergies):
    alerts, unknown, missing = [], [], []
    clean = []
    for m in meds:
        n = str(m.get("medicine") or "").strip().lower()
        if n:
            clean.append({"n": n, "d": valid(m.get("dose_mg"), 0.0001, 100000),
                          "f": valid(m.get("times_per_day"), 0.0001, 24)})
    names = [m["n"] for m in clean]
    for cls in allergies:
        for n in names:
            if n in ALLERGY_CLASSES[cls]:
                alerts.append(("R", f"Allergy alert: {n}", f"Patient ko {cls} allergy hai. Ye dawai nahi deni chahiye."))
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            for a, b, lvl, msg in INTERACTIONS:
                if {a, b} == {names[i], names[j]}:
                    alerts.append((lvl, f"Interaction: {a} + {b}", msg))
    for m in clean:
        if m["n"] not in DRUGS:
            unknown.append(m["n"])
            continue
        if not m["d"] or not m["f"]:
            missing.append(m["n"])
            continue
        info = DRUGS[m["n"]]
        day, lim, note = m["d"] * m["f"], info["max"], "adult limit"
        if age < 12 and info.get("kg"):
            lim, note = info["kg"] * weight, f"bachche ki limit ({info['kg']} mg/kg/din)"
        if not lim:
            continue
        if day > lim:
            alerts.append(("R", f"Overdose: {m['n']}", f"{day:g} mg/din likha hai, {note} {lim:g} mg/din hai."))
        elif day > 0.85 * lim:
            alerts.append(("Y", f"Limit ke kareeb: {m['n']}", f"{day:g} mg/din, {note} {lim:g} mg/din hai."))
    if age >= 65:
        alerts.append(("Y", "Buzurg patient (65+)", "Dose aur interactions ko extra dhyan se review karo."))
    return alerts, unknown, missing

def report_text(r):
    L = ["RxGuard AI: Safety Report (prototype)", f"Time: {r['time']}",
         f"Patient: age {r['age']:g}, weight {r['weight']:g} kg, allergies: {', '.join(r['allergies']) or 'none'}",
         "", "Medicines:"]
    for m in r["meds"]:
        L.append(f"- {m.get('medicine')} | {m.get('dose_mg')} mg x {m.get('times_per_day')}/day | "
                 f"OCR: {m.get('ocr_confidence') or 'manual'} | verified: {m.get('verified')}")
    L += ["", f"Result: {r['title']}", ""]
    L += [f"[{a[0]}] {a[1]}: {a[2]}" for a in r["alerts"]] or ["No alerts from built-in database."]
    if r["unknown"]:
        L.append("NOT CHECKED (not in database): " + ", ".join(r["unknown"]))
    if r["missing"]:
        L.append("DOSE CHECK SKIPPED (dose/frequency missing): " + ", ".join(r["missing"]))
    L += ["", "Limits: small demo database; dose limits are general, not patient-specific.",
          "Absence of an alert is NOT proof of safety. Final decision: pharmacist/doctor."]
    return "\n".join(L)

# ---------- Step 4: run ----------
st.subheader("4. Safety result")
if st.button("✅ Safety check karo"):
    rows = [dict(m) for m in meds if str(m.get("medicine") or "").strip()]
    blockers = []
    if not rows:
        blockers.append("Kam se kam ek dawai daalo.")
    if age is None or weight is None:
        blockers.append("Age aur weight dono zaroori hain.")
    pending = [m["medicine"] for m in rows if m.get("ocr_confidence") == "low" and not m.get("verified")]
    if pending:
        blockers.append("Low-confidence dawaiyan verify karo (original prescription se milao, phir 'verified' tick): "
                        + ", ".join(pending))
    if blockers:
        ss["result"] = {"blockers": blockers}
    else:
        alerts, unknown, missing = check(rows, age, weight, allergies)
        lvl = "R" if any(a[0] == "R" for a in alerts) else "Y" if (any(a[0] == "Y" for a in alerts) or unknown or missing) else "G"
        title = {"R": "RED: Dispense se pehle doctor se confirm karo",
                 "Y": "YELLOW: Pharmacist review chahiye" + (" (check adhura hai)" if unknown or missing else ""),
                 "G": "No known alerts detected (limited database)"}[lvl]
        ss["result"] = {"lvl": lvl, "title": title, "alerts": alerts, "unknown": unknown, "missing": missing,
                        "age": age, "weight": weight, "allergies": allergies, "meds": rows,
                        "medium": [m["medicine"] for m in rows if m.get("ocr_confidence") == "medium"],
                        "time": datetime.now().strftime("%Y-%m-%d %H:%M")}

r = ss["result"]
if r:
    if "blockers" in r:
        for b in r["blockers"]:
            st.error("⛔ " + b)
    else:
        {"R": st.error, "Y": st.warning, "G": st.success}[r["lvl"]](f"{ICON[r['lvl']]} {r['title']}")
        for lvl, t, msg in sorted(r["alerts"], key=lambda a: "RYG".index(a[0])):
            st.markdown(f"{ICON[lvl]} **{t}**  \n{msg}")
        if r["missing"]:
            st.warning("Dose/frequency missing, dose check nahi hua: " + ", ".join(r["missing"]))
        if r["unknown"]:
            st.info("Database mein nahi hain, bilkul check nahi hui: " + ", ".join(r["unknown"]))
        if r["medium"]:
            st.info("Medium-confidence OCR, original se dobara milao: " + ", ".join(r["medium"]))
        st.caption("Koi alert na milna safe hone ka proof nahi hai. Database chhota hai, aur dose limits general hain, "
                   "patient-specific nahi. Final decision pharmacist/doctor ka.")
        r["title_txt"] = r["title"]
        st.download_button("⬇️ Report download karo (.txt)", report_text(r),
                           file_name="rxguard_report.txt", mime="text/plain")
