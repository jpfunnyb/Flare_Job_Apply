"""Turn a profile into a one- or two-page PDF in one of four templates.

PDFs are printed by a private headless browser that runs on its own thread, so bots
with visible windows can still make PDFs."""
import html
import queue
import threading

from ..browser import launch_browser

E = lambda s: html.escape(str(s or ""))

BASE_CSS = """
@page { size: Letter; margin: 0.55in 0.6in; }
* { box-sizing: border-box; }
body { margin: 0; color: #1b1f24; font-size: 10.5pt; line-height: 1.35; }
h1, h2, h3, p, ul { margin: 0; }
ul { padding-left: 1.1em; }
li { margin: 1.5pt 0; }
.role { break-inside: avoid; margin-top: 7pt; }
.row { display: flex; justify-content: space-between; gap: 12pt; }
.muted { color: #555; }
"""

STYLES = {
    "ats": BASE_CSS + """
body { font-family: Arial, Helvetica, sans-serif; }
h1 { font-size: 18pt; letter-spacing: .5pt; }
.contact { margin-top: 3pt; font-size: 9.5pt; }
h2 { font-size: 10.5pt; text-transform: uppercase; border-bottom: 1px solid #000; margin-top: 11pt; padding-bottom: 1.5pt; }
.t { font-weight: bold; }
""",
    "classic": BASE_CSS + """
body { font-family: Georgia, 'Times New Roman', serif; }
header { text-align: center; }
h1 { font-size: 21pt; font-weight: 700; }
.contact { margin-top: 3pt; font-size: 9.5pt; color: #444; }
h2 { font-size: 10.5pt; letter-spacing: 1.5pt; text-transform: uppercase; margin-top: 12pt; padding-bottom: 2pt; border-bottom: 1.2pt solid #1b1f24; }
.t { font-weight: bold; }
""",
    "compact": BASE_CSS + """
@page { margin: 0.45in 0.5in; }
body { font-family: Calibri, 'Segoe UI', Arial, sans-serif; font-size: 10pt; line-height: 1.28; }
header { display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2pt solid #2b5bd7; padding-bottom: 3pt; }
h1 { font-size: 17pt; }
.contact { font-size: 9pt; text-align: right; color: #444; }
h2 { font-size: 10pt; color: #2b5bd7; text-transform: uppercase; letter-spacing: .8pt; margin-top: 8pt; }
.role { margin-top: 5pt; }
.t { font-weight: bold; }
""",
    "modern": BASE_CSS + """
@page { margin: 0; }
body { font-family: 'Segoe UI', Arial, sans-serif; }
.wrap { display: flex; min-height: 11in; }
aside { width: 2.35in; background: #1f5f5b; color: #fff; padding: 0.55in 0.3in; }
aside h1 { font-size: 17pt; line-height: 1.15; }
aside .head { color: #cfe8e5; margin-top: 4pt; font-size: 9.5pt; }
aside h2 { font-size: 9pt; letter-spacing: 1pt; text-transform: uppercase; color: #8cc9c4; margin-top: 16pt; margin-bottom: 4pt; }
aside p, aside li { font-size: 9pt; color: #eef7f6; word-break: break-word; }
aside ul { list-style: none; padding: 0; }
main { flex: 1; padding: 0.55in 0.5in 0.5in 0.4in; }
main h2 { font-size: 10.5pt; color: #1f5f5b; text-transform: uppercase; letter-spacing: 1pt; margin-top: 10pt; border-bottom: 1pt solid #cfe0de; padding-bottom: 2pt; }
.t { font-weight: bold; }
""",
}


def _contact_bits(c):
    loc = ", ".join(x for x in (c.get("city"), c.get("state")) if x)
    return [x for x in (loc, c.get("phone"), c.get("email"), c.get("linkedin"), c.get("website")) if x]


def _fmt_phone(p):
    d = "".join(ch for ch in str(p or "") if ch.isdigit())
    return f"({d[-10:-7]}) {d[-7:-4]}-{d[-4:]}" if len(d) >= 10 else (p or "")


def _experience(p):
    out = []
    for e in p.get("experience", []):
        dates = " – ".join(x for x in (e.get("start"), e.get("end")) if x)
        where = ", ".join(x for x in (e.get("company"), e.get("location")) if x)
        bl = "".join(f"<li>{E(b['text'] if isinstance(b, dict) else b)}</li>" for b in e.get("bullets", []))
        out.append(f"""<div class="role"><div class="row"><span><span class="t">{E(e.get('title'))}</span>{' · ' + E(where) if where else ''}</span>
<span class="muted">{E(dates)}</span></div>{'<ul>' + bl + '</ul>' if bl else ''}</div>""")
    return "".join(out)


def _education(p):
    return "".join(f"""<div class="row"><span><span class="t">{E(d.get('degree'))}</span>{' · ' + E(d.get('school')) if d.get('school') else ''}</span>
<span class="muted">{E(d.get('year'))}</span></div>""" for d in p.get("education", []))


def build_html(p, template="ats"):
    c = dict(p.get("contact", {}))
    c["phone"] = _fmt_phone(c.get("phone"))
    name = f"{c.get('first_name', '')} {c.get('last_name', '')}".strip() or "Your Name"
    css = STYLES.get(template, STYLES["ats"])
    skills = ", ".join(p.get("skills", []))
    certs = p.get("certifications", [])
    if template == "modern":
        side = f"""<aside><h1>{E(name)}</h1><div class="head">{E(p.get('headline'))}</div>
<h2>Contact</h2><ul>{''.join(f'<li>{E(x)}</li>' for x in _contact_bits(c))}</ul>
{'<h2>Skills</h2><ul>' + ''.join(f'<li>{E(s)}</li>' for s in p.get('skills', [])[:18]) + '</ul>' if p.get('skills') else ''}
{'<h2>Certifications</h2><ul>' + ''.join(f'<li>{E(s)}</li>' for s in certs) + '</ul>' if certs else ''}</aside>"""
        main = f"""<main>{'<h2>Summary</h2><p>' + E(p.get('summary')) + '</p>' if p.get('summary') else ''}
<h2>Experience</h2>{_experience(p)}
{'<h2>Education</h2>' + _education(p) if p.get('education') else ''}</main>"""
        body = f'<div class="wrap">{side}{main}</div>'
    else:
        if template == "ats":
            name_html = E(name.upper())
        else:
            name_html = E(name)
        contact = " · ".join(E(x) for x in _contact_bits(c))
        head = f'<header><h1>{name_html}</h1><div class="contact">{contact}</div></header>'
        body = f"""{head}
{'<h2>Summary</h2><p>' + E(p.get('summary')) + '</p>' if p.get('summary') else ''}
{'<h2>Skills</h2><p>' + E(skills) + '</p>' if skills else ''}
<h2>Experience</h2>{_experience(p)}
{'<h2>Education</h2>' + _education(p) if p.get('education') else ''}
{'<h2>Certifications</h2><p>' + E(', '.join(certs)) + '</p>' if certs else ''}"""
    return f'<!doctype html><html><head><meta charset="utf-8"><title>{E(name)} resume</title><style>{css}</style></head><body>{body}</body></html>'


class Renderer:
    """Owns a headless browser on one thread; call pdf(html) from any thread."""

    def __init__(self):
        self.q = queue.Queue()
        self.t = None
        self.lock = threading.Lock()

    def _run(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = launch_browser(pw, headless=True)
            while True:
                item = self.q.get()
                if item is None:
                    break
                html_doc, done = item
                try:
                    page = browser.new_page()
                    page.set_content(html_doc, wait_until="load")
                    done["pdf"] = page.pdf(format="Letter", print_background=True,
                                           prefer_css_page_size=True)
                    page.close()
                except Exception as e:
                    done["error"] = e
                done["event"].set()
            browser.close()

    def pdf(self, html_doc, timeout=60):
        with self.lock:
            if not self.t or not self.t.is_alive():
                self.t = threading.Thread(target=self._run, daemon=True, name="pdf-renderer")
                self.t.start()
        done = {"event": threading.Event()}
        self.q.put((html_doc, done))
        if not done["event"].wait(timeout):
            raise TimeoutError("PDF rendering timed out")
        if "error" in done:
            raise done["error"]
        return done["pdf"]

    def stop(self):
        if self.t and self.t.is_alive():
            self.q.put(None)


RENDERER = Renderer()


def render_pdf(profile, template, out_path):
    data = RENDERER.pdf(build_html(profile, template))
    with open(out_path, "wb") as f:
        f.write(data)
    return out_path
