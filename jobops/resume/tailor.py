"""Build a job-specific copy of the master resume.

The one rule that matters: nothing may appear that isn't in the master. The AI can only
point at existing bullets by id; any reworded text that introduces a new number, tool or
proper noun is thrown away and the original bullet is used instead.
"""
import copy
import re

STOP = set("""a an and are as at be by for from has have in into is it its of on or our that the their this to
was were will with you your we us they them who what when where which while within without over under per
able ability work working experience years year strong excellent skills team teams including include etc""".split())


def words(t):
    return [w for w in re.findall(r"[a-z][a-z0-9+#./-]{1,}", (t or "").lower()) if w not in STOP]


def _vocab(text):
    return set(words(text))


def _distinctive(text):
    """Tokens a faithful rewrite must not invent: numbers, money, %, acronyms, Capitalized names, tools."""
    toks = set()
    for m in re.finditer(r"\$?\d[\d,.]*%?[kKmM]?", text or ""):
        toks.add(m.group(0).lower().rstrip(".,"))
    for m in re.finditer(r"\b[A-Z][A-Za-z0-9+#.&-]*[A-Z0-9+#][A-Za-z0-9+#.&-]*\b|\b[A-Z][a-z]+(?:[A-Z][a-z]+)+\b", text or ""):
        toks.add(m.group(0).lower())
    return toks


def _corpus(master):
    parts = [master.get("summary", ""), master.get("headline", "")]
    for e in master.get("experience", []):
        parts += [e.get("title", ""), e.get("company", ""), e.get("location", "")]
        parts += [b["text"] for b in e.get("bullets", [])]
    parts += master.get("skills", []) + master.get("certifications", [])
    parts += [f"{d.get('degree', '')} {d.get('school', '')}" for d in master.get("education", [])]
    return " ".join(parts)


def faithful(new, original, corpus_tokens):
    """True if `new` adds no distinctive token absent from the original bullet or the master."""
    allowed = _distinctive(original) | corpus_tokens
    for t in _distinctive(new):
        if t in allowed:
            continue
        if re.match(r"\$?\d", t):           # numbers must match exactly
            return False
        if not any(len(a) > 3 and len(t) > 3 and (t in a or a in t) for a in allowed):
            return False
    return len(new) <= max(260, int(len(original) * 1.6))


def relevance(text, job_words):
    w = words(text)
    return sum(1 for x in w if x in job_words) / (1 + len(w) ** 0.5)


def offline(master, job):
    """No AI: reorder bullets and skills by overlap with the posting, drop the weakest."""
    jw = _vocab((job.get("title") or "") + " " + (job.get("description") or ""))
    out = copy.deepcopy(master)
    notes = []
    for idx, e in enumerate(out.get("experience", [])):
        bl = e.get("bullets", [])
        if len(bl) < 2:
            continue
        ranked = sorted(bl, key=lambda b: -relevance(b["text"], jw))
        keep = 6 if idx == 0 else 4 if idx < 3 else 3
        keep = max(2, min(keep, len(ranked)))
        top = ranked[0]
        if top is not bl[0] and relevance(top["text"], jw) > relevance(bl[0]["text"], jw):
            notes.append(f"Moved “{_short(top['text'])}” to the top of {e.get('title') or 'a role'}")
        for b in ranked[keep:]:
            notes.append(f"Dropped “{_short(b['text'])}” (not relevant here)")
        e["bullets"] = ranked[:keep]
    sk = out.get("skills", [])
    hits = [s for s in sk if _vocab(s) & jw]
    if hits:
        out["skills"] = hits + [s for s in sk if s not in hits]
        notes.append("Put matching skills first: " + ", ".join(hits[:4]))
    return out, notes


def with_ai(master, job, ai):
    data = ai.tailor(master, job)
    corpus = _distinctive(_corpus(master))
    by_id = {e["id"]: e for e in master.get("experience", [])}
    out = copy.deepcopy(master)
    notes = [n for n in (data.get("notes") or []) if isinstance(n, str)][:8]
    rejected = 0
    new_exp = []
    seen = set()
    for te in data.get("experience") or []:
        src = by_id.get(te.get("id"))
        if not src or src["id"] in seen:
            continue
        seen.add(src["id"])
        b_by_id = {b["id"]: b for b in src.get("bullets", [])}
        bl = []
        for tb in te.get("bullets") or []:
            ob = b_by_id.get(tb.get("id"))
            if not ob:
                rejected += 1
                continue
            text = (tb.get("text") or "").strip()
            if not text or not faithful(text, ob["text"], corpus):
                if text and text != ob["text"]:
                    rejected += 1
                text = ob["text"]
            bl.append({"id": ob["id"], "text": text})
        if len(bl) < min(2, len(src.get("bullets", []))):
            bl = copy.deepcopy(src["bullets"])
        e = copy.deepcopy(src)
        e["bullets"] = bl
        new_exp.append(e)
    # roles the AI left out are kept as-is: never hide work history
    for e in master.get("experience", []):
        if e["id"] not in seen:
            new_exp.append(copy.deepcopy(e))
    order = {e["id"]: i for i, e in enumerate(master.get("experience", []))}
    out["experience"] = sorted(new_exp, key=lambda e: order.get(e["id"], 99))
    lower = {s.lower(): s for s in master.get("skills", [])}
    sk = [lower[s.lower()] for s in (data.get("skills") or []) if isinstance(s, str) and s.lower() in lower]
    out["skills"] = list(dict.fromkeys(sk + master.get("skills", [])))
    summ = (data.get("summary") or "").strip()
    if summ and faithful(summ, master.get("summary", ""), corpus):
        out["summary"] = summ
    if rejected:
        notes.append(f"Kept original wording on {rejected} bullet(s) where the rewrite added new facts")
    return out, notes


def tailor(master, job, ai=None):
    """Returns (tailored_profile, notes, method)."""
    if not master.get("experience"):
        return copy.deepcopy(master), [], "none"
    if ai is not None and ai.enabled:
        try:
            out, notes = with_ai(master, job, ai)
            return out, notes, "ai"
        except Exception as e:
            out, notes = offline(master, job)
            return out, notes + [f"AI tailoring failed ({str(e)[:60]}); used keyword tailoring"], "offline"
    out, notes = offline(master, job)
    return out, notes, "offline"


def _short(t, n=48):
    t = t.strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"
