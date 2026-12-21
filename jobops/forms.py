"""Site-independent form engine: read every question on the current step, answer it,
then press Next/Review/Submit. Works on plain forms, React selects and Workday-style
pop-up lists."""
import random
import re
import time

from .answers import norm

COLLECT_JS = r"""
(root) => {
  const doc = root.ownerDocument || document;
  const T = el => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const shown = el => {
    if (!el) return false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.display === 'none' || s.visibility === 'hidden') return false;
    }
    return true;
  };
  const sized = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const byIds = ids => ids.split(/\s+/).map(i => T(doc.getElementById(i))).join(' ').trim();
  const labelOf = el => {
    let t = '';
    if (el.id) { const l = doc.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t = T(l); }
    if (!t) { const l = el.closest('label'); if (l) t = T(l); }
    if (!t && el.getAttribute('aria-labelledby')) t = byIds(el.getAttribute('aria-labelledby'));
    if (!t) t = el.getAttribute('aria-label') || '';
    if (!t) {
      const fs = el.closest('[data-automation-id^="formField"], .field, .form-group, .application-question, fieldset');
      if (fs) { const l = fs.querySelector('label, legend, [data-automation-id="formLabel"]'); if (l) t = T(l); }
    }
    if (!t) t = el.getAttribute('placeholder') || '';
    if (!t) {
      let c = el.parentElement;
      for (let i = 0; i < 4 && c; i++, c = c.parentElement) {
        const tt = T(c).replace(T(el), '').trim();
        if (tt && tt.length < 400) { t = tt; break; }
      }
    }
    return t;
  };
  const optionOf = (el, groupEls) => {
    let t = '';
    if (el.id) { const l = doc.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t = T(l); }
    if (!t) { const l = el.closest('label'); if (l) t = T(l); }
    if (!t && el.getAttribute('aria-labelledby')) {
      // when every choice points at the same text, that text is the question (LinkedIn), not this choice
      const lb = byIds(el.getAttribute('aria-labelledby'));
      const same = groupEls.length > 1 && groupEls.every(o => o.getAttribute('aria-labelledby') && byIds(o.getAttribute('aria-labelledby')) === lb);
      if (!same) t = lb;
    }
    if (!t) {   // visible text in the nearest wrapper that holds only this button
      let c = el.parentElement;
      for (let i = 0; i < 5 && c; i++, c = c.parentElement) {
        if (groupEls.some(o => o !== el && c.contains(o))) break;
        const tt = T(c);
        if (tt && tt.length < 200) { t = tt; break; }
      }
    }
    if (!t) t = el.getAttribute('aria-label') || el.value || '';
    return t;
  };
  const groupQuestion = (el, optionTexts) => {
    const fs = el.closest('fieldset');
    if (fs) { const lg = fs.querySelector('legend'); if (lg && T(lg)) return T(lg); }
    const rg = el.closest('[role="radiogroup"],[role="group"]');
    if (rg) {
      if (rg.getAttribute('aria-labelledby')) { const t = byIds(rg.getAttribute('aria-labelledby')); if (t) return t; }
      if (rg.getAttribute('aria-label')) return rg.getAttribute('aria-label');
    }
    const lbq = el.getAttribute('aria-labelledby') ? byIds(el.getAttribute('aria-labelledby')) : '';
    if (lbq && !optionTexts.includes(lbq) && fs) {   // every button points at the question (LinkedIn)
      const same = [...fs.querySelectorAll('input[type=radio],input[type=checkbox]')].every(o => o.getAttribute('aria-labelledby') && byIds(o.getAttribute('aria-labelledby')) === lbq);
      if (same) return lbq;
    }
    const al = el.getAttribute('aria-label');   // every button carries the question (LinkedIn)
    if (al && !optionTexts.includes(al)) {
      const p = (fs || rg || el).previousElementSibling;
      const pt = p ? T(p) : '';
      return pt && pt.replace(/\*\s*$/, '').trim() === al.trim() ? pt : al;
    }
    let c = (fs || rg || el).parentElement;
    for (let i = 0; i < 5 && c; i++, c = c.parentElement) {
      let tt = T(c);
      for (const o of optionTexts) tt = tt.split(o).join(' ');
      tt = tt.replace(/\s+/g, ' ').trim();
      if (tt && tt.length < 400) return tt;
    }
    return '';
  };
  const isReq = (el, label) => el.required || el.getAttribute('aria-required') === 'true' ||
      /\*\s*$/.test(label) || /\(required\)|\brequired\b/i.test(label);

  doc.querySelectorAll('[data-aa]').forEach(e => e.removeAttribute('data-aa'));
  const tok = Math.random().toString(36).slice(2, 8);
  const out = [];
  let n = 0;
  const groups = {};
  for (const el of root.querySelectorAll('input, select, textarea, button[aria-haspopup="listbox"]')) {
    const type = el.tagName === 'BUTTON' ? 'popup' : (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search'].includes(type)) continue;
    if (el.disabled || (el.readOnly && type !== 'file' && el.getAttribute('role') !== 'combobox')) continue;
    const labelEl = el.id ? doc.querySelector(`label[for="${CSS.escape(el.id)}"]`) : el.closest('label');
    if (type === 'radio' || type === 'checkbox') {
      if (!shown(el) && !(labelEl && shown(labelEl))) continue;
    } else if (type !== 'file' && (!shown(el) || !sized(el))) continue;

    if (type === 'radio' || type === 'checkbox') {
      const key = type + ':' + (el.name || ('_' + n));
      if (!groups[key]) groups[key] = { type, els: [] };
      groups[key].els.push(el);
      continue;
    }
    const id = tok + '-' + (n++);
    el.setAttribute('data-aa', id);
    const label = labelOf(el);
    if (type === 'popup') {
      const cur = T(el);
      out.push({ aa: [id], kind: 'popup', label: label.replace(cur, '').trim() || label, options: [],
                 required: isReq(el, label), filled: !!cur && !/^(select|choose|please)/i.test(cur) });
      continue;
    }
    if (type === 'file') {
      out.push({ aa: [id], kind: 'file', label, options: [], required: isReq(el, label), filled: el.files && el.files.length > 0 });
      continue;
    }
    if (el.tagName === 'SELECT') {
      const opts = [...el.options].map(o => T(o) || o.value);
      const cur = el.selectedIndex >= 0 ? (T(el.options[el.selectedIndex]) || '') : '';
      const placeholder = !el.value || /^(select|choose|please|--|—)/i.test(cur);
      out.push({ aa: [id], kind: 'select', label, options: opts, required: isReq(el, label), filled: !placeholder });
      continue;
    }
    const kind = el.tagName === 'TEXTAREA' ? 'textarea' : (type === 'number' || el.getAttribute('inputmode') === 'numeric' ? 'number' : 'text');
    const combo = el.getAttribute('role') === 'combobox' || !!el.getAttribute('aria-autocomplete');
    let filled = (el.value || '').trim() !== '';
    if (combo && !filled) {   // react-select keeps the choice outside the input
      const box = el.closest('[class*="select__control"], [class*="container"], [class*="Select"]');
      const sv = box && box.querySelector('[class*="single-value"], [class*="singleValue"], [class*="multi-value"]');
      if (sv && T(sv)) filled = true;
    }
    out.push({ aa: [id], kind, label, options: [], required: isReq(el, label), filled, combo });
  }
  for (const key in groups) {
    const g = groups[key];
    const ids = [], opts = [];
    for (const el of g.els) { const id = tok + '-' + (n++); el.setAttribute('data-aa', id); ids.push(id); opts.push(g.type === 'radio' || g.els.length > 1 ? optionOf(el, g.els) : labelOf(el)); }
    const first = g.els[0];
    if (g.type === 'checkbox' && g.els.length === 1 && !first.closest('fieldset')) {
      const label = opts[0];
      out.push({ aa: ids, kind: 'checkbox', label, options: [], required: isReq(first, label), filled: first.checked });
      continue;
    }
    const q = groupQuestion(first, opts);
    out.push({ aa: ids, kind: g.type === 'radio' ? 'radio' : 'checkbox_group', label: q, options: opts,
               required: g.els.some(e => e.required || e.getAttribute('aria-required') === 'true') || /\*|required/i.test(q),
               filled: g.els.some(e => e.checked) });
  }
  return out;
}
"""

ERRORS_JS = r"""
(root) => {
  const sel = '[role="alert"], .artdeco-inline-feedback--error, [aria-invalid="true"] ~ *, [class*="error-message"], [class*="errorMessage"], [class*="field-error"], [data-testid*="error"], [data-automation-id="errorMessage"]';
  const out = new Set();
  for (const e of root.querySelectorAll(sel)) {
    const s = getComputedStyle(e);
    if (s.display === 'none' || s.visibility === 'hidden') continue;
    const t = (e.innerText || '').replace(/\s+/g, ' ').trim();
    if (t && t.length < 300) out.add(t);
  }
  return [...out];
}
"""

OPTIONS_JS = r"""
() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  return [...document.querySelectorAll('[role="option"], [data-automation-id="promptOption"], [class*="select__option"]')]
    .filter(vis).map(e => (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim()).filter(Boolean).slice(0, 80);
}
"""

CAPTCHA_SEL = ('iframe[src*="captcha"], iframe[src*="hcaptcha"], iframe[src*="challenges.cloudflare"], '
               'iframe[title*="challenge" i], iframe[title*="captcha" i]')

SPEED = {"factor": 1.0}      # tests set this to 0


def pause(a=0.6, b=1.6):
    f = SPEED["factor"]
    if f:
        time.sleep(random.uniform(a, b) * f)


class StepResult:
    def __init__(self, status, detail="", questions=None):
        self.status = status          # submitted | practice | unanswered | stuck | blocked | error
        self.detail = detail
        self.questions = questions or []   # [{"label","kind","options"}]


def visible_button(root, pattern):
    rx = re.compile(pattern, re.I)
    for cand in (root.get_by_role("button", name=rx), root.locator('input[type="submit"], input[type="button"]')):
        for i in range(min(cand.count(), 20)):
            b = cand.nth(i)
            try:
                if not (b.is_visible() and b.is_enabled()):
                    continue
                if b.evaluate("e => e.tagName") == "INPUT" and not rx.search(b.get_attribute("value") or ""):
                    continue
                return b
            except Exception:
                continue
    links = root.locator("a").filter(has_text=rx)
    for i in range(min(links.count(), 10)):
        b = links.nth(i)
        try:
            if b.is_visible() and rx.search((b.inner_text() or "").strip()):
                return b
        except Exception:
            continue
    return None


def _read_popup_options(page):
    try:
        return page.evaluate(OPTIONS_JS)
    except Exception:
        return []


def _click_option(page, text):
    for sel in ('[role="option"]', '[data-automation-id="promptOption"]', '[class*="select__option"]'):
        loc = page.locator(sel).filter(has_text=text)
        for i in range(min(loc.count(), 10)):
            o = loc.nth(i)
            try:
                if o.is_visible() and (o.inner_text() or "").strip() == text.strip():
                    o.click(timeout=3000)
                    return True
            except Exception:
                continue
        if loc.count():
            try:
                loc.first.click(timeout=3000)
                return True
            except Exception:
                pass
    return False


def fill_step(root, page, answerer, job, resume_path, resume_name):
    """Answer every empty question on the current step. Returns unanswered required questions."""
    fields = root.evaluate(COLLECT_JS)
    unanswered = []

    def miss(f, why=""):
        unanswered.append({"label": norm(f["label"]) or "(unlabeled field)", "kind": f["kind"],
                           "options": [o for o in f.get("options", []) if o], "why": why})

    for f in fields:
        label = norm(f["label"])
        kind = f["kind"]
        loc = lambda i=0, f=f: root.locator(f'[data-aa="{f["aa"][i]}"]')

        if kind == "file":
            if f["filled"]:
                continue
            is_resume = re.search(r"resume|cv\b|curriculum", label, re.I) or not label
            is_cover = re.search(r"cover", label, re.I)
            if is_resume and not is_cover:
                try:
                    loc().set_input_files(resume_path)
                    pause()
                except Exception as e:
                    miss(f, f"upload failed: {e}")
            elif f["required"]:
                miss(f, "asks for a file other than your resume")
            continue

        if f["filled"]:
            continue

        if kind == "radio" and any(re.search(r"\.pdf|\.docx?|resume", o, re.I) for o in f["options"]):
            pick = next((i for i, o in enumerate(f["options"]) if resume_name.lower() in o.lower()), 0)
            _check(loc(pick))
            continue

        if kind == "checkbox_group":
            held = [c.lower() for c in answerer.p.get("certifications_held", [])]
            picks = [i for i, o in enumerate(f["options"]) if any(h and h in o.lower() for h in held)]
            mem = answerer.remembered(label)
            if mem:
                wanted = [w.strip().lower() for w in str(mem).split("|")]
                picks = [i for i, o in enumerate(f["options"]) if o.strip().lower() in wanted]
            if picks and (mem or re.search(r"certif|licen", label, re.I)):
                for i in picks:
                    _check(loc(i))
            elif f["required"]:
                miss(f)
            continue

        if kind == "popup" or (f.get("combo") and kind == "text"):
            el = loc()
            opts = []
            try:
                el.click(timeout=4000)
                pause(0.6, 1.0)
                opts = _read_popup_options(page)
            except Exception:
                pass
            if opts and (kind == "popup" or len(opts) <= 60):
                f["options"] = opts
                ans = answerer.answer(label, "popup", opts, job)
                if ans and _click_option(page, ans):
                    pause(0.4, 0.8)
                    continue
                try:
                    page.keyboard.press("Escape")
                except Exception:
                    pass
                if f["required"] or kind == "popup":
                    miss(f)
                continue
            if kind == "popup":
                if f["required"]:
                    miss(f, "couldn't open the list")
                continue
            # type-ahead text box (e.g. city): type, then pick the first suggestion
            ans = answerer.answer(label, "text", [], job)
            if ans is None:
                if f["required"]:
                    miss(f)
                continue
            try:
                el.fill(str(ans))
                pause(1.0, 1.6)
                o = _read_popup_options(page)
                if o:
                    _click_option(page, o[0])
                else:
                    el.press("ArrowDown")
                    el.press("Enter")
            except Exception as e:
                miss(f, f"couldn't fill: {str(e)[:100]}")
            continue

        ans = answerer.answer(label, kind, f["options"], job)
        if ans is None:
            if f["required"] or kind == "radio":
                miss(f)
            continue
        try:
            if kind == "checkbox":
                if ans.lower() == "yes":
                    _check(loc())
            elif kind == "radio":
                _check(loc(f["options"].index(ans)))
            elif kind == "select":
                loc().select_option(label=ans)
            else:
                el = loc()
                el.click()
                el.fill(str(ans))
            pause(0.3, 0.9)
        except Exception as e:
            miss(f, f"couldn't fill: {str(e)[:100]}")
    return unanswered


def _check(el):
    try:
        el.check(force=True, timeout=3000)
    except Exception:
        try:
            el.evaluate("e => { e.click(); }")
        except Exception:
            pass


def _signature(root):
    try:
        fields = root.evaluate(COLLECT_JS)
        return "|".join(norm(f["label"])[:40] for f in fields) + "#" + (root.inner_text() or "")[:200]
    except Exception:
        return ""


def has_captcha(page):
    try:
        for fr in page.locator(CAPTCHA_SEL).all():
            if fr.is_visible():
                return True
    except Exception:
        pass
    return False


def run_flow(page, get_root, answerer, job, resume_path, resume_name, buttons, practice=False,
             before_submit=None, max_steps=16, on_step=None):
    """Walk a multi-step application. `buttons` = dict(submit=regex, review=regex, next=regex)."""
    for step in range(max_steps):
        pause(1.0, 2.0)
        root = get_root()
        if root is None:
            return StepResult("stuck", "application window closed")
        if on_step:
            on_step(step)
        unanswered = fill_step(root, page, answerer, job, resume_path, resume_name)
        if unanswered:
            return StepResult("unanswered", "needs your answer", unanswered)

        submit = visible_button(root, buttons["submit"])
        if submit:
            if before_submit:
                before_submit(root)
            if practice:
                return StepResult("practice", "practice mode: filled everything, didn't press Submit")
            submit.click()
            pause(2.0, 3.0)
            if has_captcha(page):
                return StepResult("blocked", "the site asked for a captcha at submit")
            return StepResult("submitted")

        nxt = visible_button(root, buttons.get("review", r"(?!)")) or visible_button(root, buttons["next"])
        if not nxt:
            if has_captcha(page):
                return StepResult("blocked", "the site showed a captcha")
            return StepResult("stuck", "no Next or Submit button found")
        before = _signature(root)
        nxt.click()
        pause(1.2, 2.2)
        root = get_root()
        if root is None:
            return StepResult("stuck", "application window closed")
        if _signature(root) == before:
            errs = root.evaluate(ERRORS_JS)
            return StepResult("unanswered", "the form rejected an answer",
                              [{"label": e, "kind": "text", "options": [], "why": "form error"} for e in errs]
                              or [{"label": "unknown field", "kind": "text", "options": [], "why": "page didn't advance"}])
    return StepResult("stuck", "too many steps")
