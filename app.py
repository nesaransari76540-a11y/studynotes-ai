
import os
import re
import io
import sqlite3
import hashlib
from datetime import date
from collections import Counter
from urllib.parse import urlparse, parse_qs
from xml.sax.saxutils import escape

from flask import Flask, render_template, request, jsonify, send_file
from youtube_transcript_api import YouTubeTranscriptApi

from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

LIMIT = 10
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "studynotes.db")


# ---------- DATABASE ----------

def get_db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS usage (
            day TEXT NOT NULL,
            client TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(day, client)
        )
    """)
    return con


def client_hash():
    ip = request.remote_addr or "unknown"
    return hashlib.sha256(ip.encode()).hexdigest()


def get_usage():
    con = get_db()
    row = con.execute(
        "SELECT count FROM usage WHERE day=? AND client=?",
        (date.today().isoformat(), client_hash())
    ).fetchone()
    con.close()
    return row[0] if row else 0


def increase_usage():
    con = get_db()
    con.execute("""
        INSERT INTO usage(day, client, count)
        VALUES (?, ?, 1)
        ON CONFLICT(day, client)
        DO UPDATE SET count = count + 1
    """, (date.today().isoformat(), client_hash()))
    con.commit()
    con.close()


# ---------- YOUTUBE LINK ----------

def get_video_id(url):
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()

        if host in ("youtu.be", "www.youtu.be"):
            vid = parsed.path.strip("/").split("/")[0]

        elif host in (
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com"
        ):
            if parsed.path == "/watch":
                vid = parse_qs(parsed.query).get("v", [None])[0]
            else:
                parts = parsed.path.strip("/").split("/")
                if len(parts) >= 2 and parts[0] in (
                    "shorts", "embed", "live"
                ):
                    vid = parts[1]
                else:
                    vid = None
        else:
            return None

        if vid and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            return vid

    except Exception:
        pass

    return None


# ---------- TRANSCRIPT ----------

def get_transcript(video_id, language):
    api = YouTubeTranscriptApi()

    preferred = "hi" if language == "hi" else "en"
    alternate = "en" if preferred == "hi" else "hi"

    try:
        transcript = api.fetch(
            video_id,
            languages=[preferred]
        )
        text = " ".join(
            item.text for item in transcript.snippets
        )
        return text, preferred, False

    except Exception:
        pass

    try:
        transcript = api.fetch(
            video_id,
            languages=[alternate]
        )
        text = " ".join(
            item.text for item in transcript.snippets
        )
        return text, alternate, True

    except Exception as exc:
        raise ValueError(
            "Is video ke captions available nahi hain. "
            "Captions wale YouTube video ka link try karein."
        ) from exc


# ---------- NOTES GENERATOR ----------

STOPWORDS = set("""
the and are was were this that with from have has had
for you your they them their then than into about what
when where which while will would could should there
here also very more most some such only other each
को का की के है हैं था थे और में से पर यह वह एक भी
कि तो तक लिए इस उस इन उन तथा लेकिन क्योंकि अपना
अपने अपनी जो जैसा जैसे द्वारा होता होती होते करने
करता करती करते किया गयी गया गए नहीं
""".split())


def split_sentences(text):
    parts = re.split(r"(?<=[.!?।])\s+", text)
    parts = [p.strip() for p in parts if len(p.strip()) > 25]

    if not parts:
        words = text.split()
        parts = [
            " ".join(words[i:i + 35])
            for i in range(0, len(words), 35)
        ]

    return parts


def get_words(text):
    return re.findall(
        r"[A-Za-z]{3,}|[\u0900-\u097F]{3,}",
        text.lower()
    )


def make_notes(transcript, language, fallback=False):
    sentences = split_sentences(transcript)

    if not sentences:
        raise ValueError("Transcript mein readable text nahi mila.")

    words = [
        word for word in get_words(transcript)
        if word not in STOPWORDS
    ]
    frequencies = Counter(words)
    keywords = [
        word for word, count in frequencies.most_common(15)
    ]

    scored = []

    for index, sentence in enumerate(sentences):
        sentence_words = [
            word for word in get_words(sentence)
            if word not in STOPWORDS
        ]

        score = sum(
            frequencies[word] for word in sentence_words
        )

        if len(sentence_words) > 0:
            score = score / len(sentence_words)

        scored.append((score, index, sentence))

    selected = sorted(
        sorted(scored, reverse=True)[:min(15, len(scored))],
        key=lambda item: item[1]
    )

    important = [item[2] for item in selected]

    if language == "hi":
        title = "YouTube Study Notes"
        heading = "अध्ययन नोट्स"
        summary = "मुख्य बातें"
        keyword_heading = "महत्वपूर्ण शब्द"
        questions_heading = "अभ्यास के प्रश्न"

        questions = [
            "इस पाठ का मुख्य विषय क्या है?",
            "इस पाठ की महत्वपूर्ण बातों को समझाइए।",
            "इस पाठ में दिए गए प्रमुख शब्दों का अर्थ बताइए।",
            "इस विषय का दैनिक जीवन में क्या उपयोग हो सकता है?"
        ]

        notice = (
            "चेतावनी: चुनी गई भाषा के captions नहीं मिले। "
            "ये notes दूसरी उपलब्ध भाषा के transcript पर आधारित हैं।"
            if fallback else ""
        )

    else:
        title = "YouTube Study Notes"
        heading = "STUDY NOTES"
        summary = "KEY POINTS"
        keyword_heading = "IMPORTANT KEYWORDS"
        questions_heading = "REVISION QUESTIONS"

        questions = [
            "What is the main topic of this lesson?",
            "Explain the important points discussed.",
            "Define the important terms in this lesson.",
            "Where can this knowledge be applied?"
        ]

        notice = (
            "Notice: Captions in your selected language were unavailable. "
            "These notes use the available alternate-language transcript."
            if fallback else ""
        )

    lines = [
        heading,
        "=" * 30,
        ""
    ]

    if notice:
        lines.extend([notice, ""])

    lines.extend([summary, ""])

    for sentence in important:
        lines.append("• " + sentence)

    lines.extend([
        "",
        keyword_heading,
        "",
        ", ".join(keywords) if keywords else "No keywords found.",
        "",
        questions_heading,
        ""
    ])

    for number, question in enumerate(questions, 1):
        lines.append(f"{number}. {question}")

    lines.extend([
        "",
        "Source: YouTube video captions.",
        "These notes are automatically organized from the transcript.",
        "Please verify important facts with your textbook."
    ])

    return title, "\n".join(lines)


# ---------- PDF FONT ----------

def find_pdf_font():
    candidates = [candidates = [
    os.path.join(
        os.path.dirname(__file__),
        "fonts",
        "NotoSansDevanagari-Regular.ttf"
    ),
    os.environ.get("STUDYNOTES_FONT", ""),
    "NotoSansDevanagari-Regular.ttf"
    ]
        os.path.join(
            BASE_DIR,
            "fonts",
            "NotoSansDevanagari-Regular.ttf"
        ),
        os.path.join(
            BASE_DIR,
            "NotoSansDevanagari-Regular.ttf"
        ),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]

    for path in candidates:
        if os.path.isfile(path):
            return path

    return None


def create_pdf(title, notes):
    buffer = io.BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=45,
        bottomMargin=45
    )

    styles = getSampleStyleSheet()
    font_path = find_pdf_font()
    font_name = "Helvetica"

    if font_path:
        try:
            if "StudyFont" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(
                    TTFont("StudyFont", font_path)
                )
            font_name = "StudyFont"
        except Exception:
            pass

    title_style = ParagraphStyle(
        "StudyTitle",
        parent=styles["Title"],
        fontName=font_name,
        fontSize=17,
        leading=24,
        textColor=colors.HexColor("#365be8"),
        alignment=TA_CENTER
    )

    body_style = ParagraphStyle(
        "StudyBody",
        parent=styles["BodyText"],
        fontName=font_name,
        fontSize=10,
        leading=16,
        spaceAfter=7
    )

    story = [
        Paragraph(escape(title), title_style),
        Spacer(1, 20)
    ]

    for line in notes.splitlines():
        line = line.strip()

        if not line:
            story.append(Spacer(1, 6))
        else:
            story.append(
                Paragraph(escape(line), body_style)
            )

    doc.build(story)
    buffer.seek(0)
    return buffer


# ---------- WEBSITE ROUTES ----------

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/usage", methods=["GET"])
def usage():
    return jsonify({
        "used": get_usage(),
        "limit": LIMIT
    })


@app.route("/api/generate", methods=["POST"])
def generate():
    data = request.get_json(silent=True) or {}

    url = str(data.get("url", "")).strip()
    language = data.get("language", "hi")

    if language not in ("hi", "en"):
        language = "hi"

    vid = get_video_id(url)

    if not vid:
        return jsonify({
            "error": "Valid YouTube video link paste karein."
        }), 400

    used = get_usage()

    if used >= LIMIT:
        return jsonify({
            "error": "Aaj ki 10 generations ki limit poori ho gayi.",
            "used": used,
            "limit": LIMIT
        }), 429

    try:
        transcript, source_language, fallback = get_transcript(
            vid, language
        )

        if not transcript.strip():
            raise ValueError("Video captions empty hain.")

        transcript = transcript[:100000]

        title, notes = make_notes(
            transcript,
            language,
            fallback
        )

        increase_usage()

        return jsonify({
            "title": title,
            "notes": notes,
            "used": get_usage(),
            "limit": LIMIT,
            "source_language": source_language
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    except Exception:
        app.logger.exception("Notes generation failed")
        return jsonify({
            "error": "Notes nahi ban sake. Captions check karke dobara try karein."
        }), 500


@app.route("/api/pdf", methods=["POST"])
def pdf():
    data = request.get_json(silent=True) or {}

    title = str(data.get("title", "Study Notes"))[:150]
    notes = str(data.get("notes", ""))[:100000]

    if not notes.strip():
        return jsonify({
            "error": "PDF ke liye notes nahi mile."
        }), 400

    try:
        pdf_file = create_pdf(title, notes)

        return send_file(
            pdf_file,
            mimetype="application/pdf",
            as_attachment=True,
            download_name="StudyNotes.pdf"
        )

    except Exception:
        app.logger.exception("PDF creation failed")
        return jsonify({
            "error": "PDF create nahi ho saka."
        }), 500


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
