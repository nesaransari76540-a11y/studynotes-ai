import os, re, io, json, sqlite3, hashlib
from datetime import date
from flask import Flask, render_template, request, jsonify, send_file
from youtube_transcript_api import YouTubeTranscriptApi
from openai import OpenAI
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
DB = os.getenv("DATABASE_PATH", "studynotes.db")

def db():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS usage (
        day TEXT NOT NULL, client TEXT NOT NULL, count INTEGER NOT NULL,
        PRIMARY KEY(day, client))""")
    con.commit()
    return con

def video_id(url):
    patterns = [r"(?:v=|youtu\\.be/|youtube\\.com/shorts/|youtube\\.com/embed/)([A-Za-z0-9_-]{11})"]
    for p in patterns:
        m = re.search(p, url)
        if m: return m.group(1)
    return None

def get_transcript(vid):
    api = YouTubeTranscriptApi()
    # Prefer manually-created captions, but fall back to generated captions.
    transcript_list = api.list(vid)
    try:
        transcript = transcript_list.find_transcript(["hi", "en"])
    except Exception:
        transcript = next(iter(transcript_list))
    return " ".join(x.text for x in transcript.fetch())

def make_notes(transcript, language):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Server setup incomplete: add OPENAI_API_KEY to the environment.")
    client = OpenAI(api_key=key, base_url=os.getenv("OPENAI_BASE_URL") or None)
    model = os.getenv("AI_MODEL", "gpt-4o-mini")
    lang = "Hindi" if language == "hi" else "English"
    prompt = f"""Create comprehensive, accurate study notes in {lang} from this educational video transcript.
Use clear headings and concise explanations. Include:
1. Topic and short overview
2. Detailed notes in logical sections
3. Important definitions / concepts
4. Formulas or examples if present (do not invent)
5. Key points for revision
6. 8 useful exam-style questions with short answers
Do not claim information that is not supported by the transcript. If transcript is incomplete or unclear, say so.
Use readable plain text with headings. Transcript:
{transcript[:50000]}"""
    result = client.chat.completions.create(
        model=model,
        messages=[{"role":"user","content":prompt}],
        temperature=0.3
    )
    return result.choices[0].message.content.strip()

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/api/usage")
def usage():
    client = hashlib.sha256((request.remote_addr or "unknown").encode()).hexdigest()
    con = db()
    row = con.execute("SELECT count FROM usage WHERE day=? AND client=?", (date.today().isoformat(), client)).fetchone()
    con.close()
    return jsonify({"used": row[0] if row else 0, "limit": 10})

@app.post("/api/generate")
def generate():
    data = request.get_json(force=True)
    url = (data.get("url") or "").strip()
    language = data.get("language", "hi")
    vid = video_id(url)
    if not vid:
        return jsonify(error="Valid YouTube video link paste karein."), 400
    client_id = hashlib.sha256((request.remote_addr or "unknown").encode()).hexdigest()
    today = date.today().isoformat()
    con = db()
    row = con.execute("SELECT count FROM usage WHERE day=? AND client=?", (today, client_id)).fetchone()
    used = row[0] if row else 0
    if used >= 10:
        con.close()
        return jsonify(error="Aaj ki 10 PDF generation limit poori ho gayi. Kal dobara try karein."), 429
    try:
        transcript = get_transcript(vid)
        if not transcript.strip():
            raise RuntimeError("Is video ka transcript available nahi hai.")
        notes = make_notes(transcript, language)
        con.execute("INSERT INTO usage(day,client,count) VALUES(?,?,1) ON CONFLICT(day,client) DO UPDATE SET count=count+1",
                    (today, client_id))
        con.commit()
        return jsonify(title="Your study notes", notes=notes, used=used+1, limit=10, video_id=vid)
    except Exception as e:
        msg = str(e)
        if "transcript" in msg.lower() or "caption" in msg.lower():
            msg = "Is video ke captions/transcript nahi mile. Captions wale educational video ka link try karein."
        return jsonify(error=msg[:500]), 422
    finally:
        con.close()

@app.post("/api/pdf")
def pdf():
    data = request.get_json(force=True)
    notes = (data.get("notes") or "").strip()
    title = (data.get("title") or "Study Notes").strip()[:100]
    if not notes:
        return jsonify(error="No notes to export."), 400
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=48, leftMargin=48, topMargin=48, bottomMargin=48)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="DocTitle", parent=styles["Title"], alignment=TA_CENTER, textColor=colors.HexColor("#2346a8"), spaceAfter=18))
    styles.add(ParagraphStyle(name="NoteBody", parent=styles["BodyText"], leading=16, spaceAfter=8))
    story = [Paragraph(escape_html(title), styles["DocTitle"])]
    for line in notes.splitlines():
        line = line.strip()
        if not line:
            story.append(Spacer(1, 5))
        elif line.startswith("#"):
            story.append(Paragraph(escape_html(line.lstrip("# ").strip()), styles["Heading2"]))
        else:
            story.append(Paragraph(escape_html(line), styles["NoteBody"]))
    doc.build(story)
    buffer.seek(0)
    return send_file(buffer, mimetype="application/pdf", as_attachment=True, download_name="StudyNotes.pdf")

def escape_html(s):
    return s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace('"',"&quot;").replace("\n","<br/>")

if __name__ == "__main__":
    app.run(debug=True, port=int(os.getenv("PORT", 5000)))
