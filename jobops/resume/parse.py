"""Read a master resume (PDF, Word or text) into a structured profile."""
import re
import zipfile
from pathlib import Path

SECTION = {
    "summary": r"(professional\s+)?summary|profile|objective|about me",
    "experience": r"(professional |work |relevant |employment )?(experience|history)|employment",
    "education": r"education|academic",
    "skills": r"(technical |core |key )?skills|competencies|proficiencies|technologies",
    "certifications": r"certifications?|licen[sc]es?( (and|&) certifications?)?|credentials",
}
DATE = r"((jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)?(19|20)\d{2}"
RANGE = re.compile(DATE + r"\s*(-|–|—|to)\s*(" + DATE + r"|present|current|now)", re.I)
BULLET = re.compile(r"^\s*([•·●▪■◦\-*–]|\d+\.)\s+")


def _looks_like_header(line):
    """Short line of mostly Capitalized words, no sentence ending: a title or company."""
    t = line.strip()
    if not t or len(t) > 90 or t.endswith(".") or BULLET.match(t):
        return False
    w = [x for x in re.findall(r"[A-Za-z][\w&'.-]*", t) if x.lower() not in ("of", "and", "the", "for", "at", "in", "&")]
    return bool(w) and sum(1 for x in w if x[0].isupper()) / len(w) >= 0.6


def extract_text(path: Path) -> str:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf8", "ignore")
        xml = re.sub(r"</w:p>", "\n", xml)
        xml = re.sub(r"<w:tab/>", "\t", xml)
        txt = re.sub(r"<[^>]+>", "", xml)
        import html
        return html.unescape(txt)
    return path.read_text(encoding="utf8", errors="ignore")


def heuristic(text: str) -> dict:
    """Best-effort parse without AI. The person reviews and fixes it in the app."""
    lines = [l.rstrip() for l in text.replace("\r", "").split("\n")]
    lines = [l for l in lines if l.strip()]
    p = {"contact": {}, "summary": "", "experience": [], "education": [], "skills": [], "certifications": [],
         "titles": [], "headline": ""}
    joined = "\n".join(lines)
    m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", joined)
    if m:
        p["contact"]["email"] = m.group(0)
    m = re.search(r"(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}", joined)
    if m:
        p["contact"]["phone"] = re.sub(r"\D", "", m.group(0))[-10:]
    m = re.search(r"linkedin\.com/in/[\w-]+", joined, re.I)
    if m:
        p["contact"]["linkedin"] = "https://www." + m.group(0)
    m = re.search(r"\b([A-Z][a-zA-Z .'-]+),\s*([A-Z]{2})\b(\s+\d{5})?", joined[:600])
    if m:
        p["contact"]["city"], p["contact"]["state"] = m.group(1).strip(), m.group(2)
        if m.group(3):
            p["contact"]["zip"] = m.group(3).strip()
    if lines:
        name = re.split(r"\s{2,}|\s[|·•]\s|[\w.+-]+@|\(?\d{3}\)?[\s.-]\d{3}", lines[0].strip())[0].strip()
        m = re.match(r"([A-Z][a-zA-Z'.-]+(?:\s+[A-Z][a-zA-Z'.-]+){1,2}?)\s+[A-Z][a-zA-Z .'-]+,\s*[A-Z]{2}\b", name)
        if m:
            name = m.group(1)
        if 1 < len(name.split()) <= 4 and not re.search(r"@|\d", name):
            parts = name.title().split() if name.isupper() else name.split()
            p["contact"]["first_name"], p["contact"]["last_name"] = parts[0], " ".join(parts[1:])

    # split into sections
    sec, buf = "header", {}
    for l in lines:
        s = l.strip().rstrip(":")
        if re.fullmatch(r"(?:[A-Z&] ?){3,}", s) and len(s.split()) >= 0.45 * len(s.replace(" ", "")):
            s = s.replace(" ", "")       # "S U M M A R Y" headings
        hit = None
        if len(s) < 45:
            for k, rx in SECTION.items():
                if re.fullmatch(rx, s, re.I):
                    hit = k
                    break
        if hit:
            sec = hit
            continue
        buf.setdefault(sec, []).append(l)

    p["summary"] = " ".join(x.strip() for x in buf.get("summary", []))[:1200]
    for l in buf.get("skills", []):
        for part in re.split(r"[,;|•·]", re.sub(r"^[^:]{0,30}:", "", l)):
            t = BULLET.sub("", part).strip(" .")
            if 1 < len(t) < 40 and t.lower() not in [x.lower() for x in p["skills"]]:
                p["skills"].append(t)
    for l in buf.get("certifications", []):
        t = BULLET.sub("", l).strip()
        if t:
            p["certifications"].append(t)
    for l in buf.get("education", []):
        t = BULLET.sub("", l).strip()
        if re.search(r"bachelor|master|associate|ph\.?d|doctor|b\.?s\.?|b\.?a\.?|m\.?s\.?|mba|diploma|degree", t, re.I):
            yr = re.search(r"(19|20)\d{2}", t)
            p["education"].append({"degree": t[:120], "school": "", "year": yr.group(0) if yr else ""})
        elif p["education"] and not p["education"][-1]["school"]:
            p["education"][-1]["school"] = t[:120]

    exp = [l.strip() for l in buf.get("experience", [])]
    dated = [i for i, l in enumerate(exp) if RANGE.search(l)]
    heads = {}
    for i in dated:
        start = i
        rest = RANGE.sub("", exp[i]).strip(" |,·–-")
        prev = exp[i - 1] if i > 0 else ""
        if (i - 1) not in heads and i - 1 >= 0 and (i - 1) not in dated and _looks_like_header(prev) \
                and (len(rest) < 4 or _looks_like_header(rest)) and not BULLET.match(prev):
            if not (i - 2 >= 0 and exp[i - 2] and not _looks_like_header(exp[i - 2]) and not exp[i - 2].endswith(".") and len(prev) > 60):
                start = i - 1
        heads[start] = i
    cur = None
    skip = set()
    for i, l in enumerate(exp):
        if i in skip:
            continue
        if i in heads:
            date_line = exp[heads[i]]
            text = " | ".join(exp[i:heads[i] + 1])
            skip.update(range(i, heads[i] + 1))
            rng = RANGE.search(date_line)
            cur = {"title": "", "company": "", "location": "", "start": "", "end": "", "bullets": []}
            p["experience"].append(cur)
            parts = re.split(r"\s*(?:-|–|—|to)\s*", rng.group(0), maxsplit=1)
            cur["start"], cur["end"] = parts[0].strip(), parts[-1].strip()
            head = RANGE.sub("", text).strip(" |,·–-")
            bits = [b.strip(" ,") for b in re.split(r"\s+[|·•–—-]\s+|\s+at\s+|\t+", head) if b.strip(" ,")]
            if len(bits) == 1 and "," in bits[0]:
                bits = [b.strip() for b in bits[0].split(",", 1)]
            if bits:
                cur["title"] = bits[0]
            if len(bits) > 1:
                comp = bits[1]
                m = re.match(r"(.+?),\s*([A-Z][a-zA-Z .'-]+,\s*[A-Z]{2})$", comp)
                if m:
                    comp, cur["location"] = m.group(1), m.group(2)
                cur["company"] = comp
            if len(bits) > 2 and not cur["location"]:
                cur["location"] = ", ".join(bits[2:])
            continue
        if cur is None:
            continue
        t = BULLET.sub("", l).strip()
        if cur["bullets"] and not BULLET.match(l) and (t[:1].islower() or not re.search(r"[.!%)0-9a-z]$", cur["bullets"][-1][-1:] or "") and t[:1].islower()):
            cur["bullets"][-1] += " " + t          # wrapped line
        elif t:
            cur["bullets"].append(t)
    p["experience"] = [e for e in p["experience"] if e["title"] or e["bullets"]]
    p["titles"] = list(dict.fromkeys(e["title"] for e in p["experience"] if 2 < len(e["title"]) < 60))[:5]
    p["headline"] = p["titles"][0] if p["titles"] else ""
    years = [int(y) for y in re.findall(r"\b(19[6-9]\d|20[0-4]\d)\b", "\n".join(buf.get("experience", [])))]
    if years:
        import datetime
        last = datetime.date.today().year if re.search(r"present|current", joined, re.I) else max(years)
        p["total_years"] = max(0, min(45, last - min(years)))
    edu = " ".join(e["degree"] for e in p["education"]).lower()
    p["highest_education"] = ("Doctorate" if re.search(r"ph\.?d|doctor", edu) else
                              "Master's" if re.search(r"master|mba|m\.s", edu) else
                              "Bachelor's" if re.search(r"bachelor|b\.s|b\.a", edu) else
                              "Associate's" if "associate" in edu else "")
    return p


def parse(path: Path, ai=None) -> tuple[dict, str, str]:
    """Returns (profile, raw_text, method)."""
    text = extract_text(path)
    if len(text.strip()) < 80:
        raise ValueError("Couldn't read text from that file. If it's a scanned image, export it as a text PDF or Word file.")
    if ai is not None and ai.enabled:
        try:
            data = ai.parse_resume(text)
            if isinstance(data, dict) and data.get("experience") is not None:
                return data, text, "ai"
        except Exception:
            pass
    return heuristic(text), text, "basic"


def profile_text(p: dict) -> str:
    """Compact plain-text version of a profile for AI prompts."""
    c = p.get("contact", {})
    out = [f"{p.get('headline', '')}".strip(), f"Location: {c.get('city', '')} {c.get('state', '')}".strip()]
    if p.get("summary"):
        out.append("Summary: " + p["summary"])
    for e in p.get("experience", []):
        out.append(f"\n{e.get('title', '')} — {e.get('company', '')} ({e.get('start', '')}–{e.get('end', '')})")
        out += ["- " + (b["text"] if isinstance(b, dict) else b) for b in e.get("bullets", [])]
    if p.get("education"):
        out.append("\nEducation: " + "; ".join(f"{d.get('degree', '')} {d.get('school', '')} {d.get('year', '')}".strip() for d in p["education"]))
    if p.get("skills"):
        out.append("Skills: " + ", ".join(p["skills"]))
    if p.get("certifications"):
        out.append("Certifications/licenses: " + ", ".join(p["certifications"]))
    if p.get("clearance"):
        out.append("Security clearance: " + p["clearance"])
    out.append(f"Total years of experience: {p.get('total_years', 0)}")
    return "\n".join(x for x in out if x)
