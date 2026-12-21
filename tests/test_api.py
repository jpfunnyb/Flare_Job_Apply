"""Smoke-test the dashboard API on a running instance: python tests/test_api.py 8771"""
import json, sys, urllib.request, re
port = sys.argv[1] if len(sys.argv) > 1 else "8771"
B = f"http://127.0.0.1:{port}"
html = urllib.request.urlopen(B + "/").read().decode()
TOK = re.search(r'jobops-token" content="([^"]+)"', html).group(1)
ok = True
def call(path, method="GET", body=None, raw=None, headers=None):
    h = {"X-Flare-Token": TOK}; h.update(headers or {})
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if body is not None: h["Content-Type"] = "application/json"
    req = urllib.request.Request(B + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            ct = r.headers.get("Content-Type", ""); d = r.read()
            return r.status, (json.loads(d) if "json" in ct else d)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n + ("" if c else f" -> {info}"))
s, d = call("/api/settings"); check("settings hide key", s == 200 and "ai_key" not in d and "ai_key_set" in d, d)
s, d = call("/api/settings", "PUT", {"bots": 99, "daily_cap": 0, "ai_key": "", "nonsense": 1}); check("settings clamp", d["bots"] == 8 and d["daily_cap"] == 1, d)
call("/api/settings", "PUT", {"bots": 2, "daily_cap": 40})
s, d = call("/api/profile", "PUT", {"contact": {"city": "Mesa"}, "experience": [{"title": "Clerk", "bullets": ["Filed papers", "Answered phones"]}]})
check("profile save assigns ids", d["experience"][0]["bullets"][0]["id"] == "e1b1" and d["contact"]["city"] == "Mesa", d["experience"])
pdf = open("/tmp/r_modern.pdf", "rb").read()
s, d = call("/api/resume", "POST", raw=pdf, headers={"X-Filename": "My%20Resume.pdf"}); check("resume upload", s == 200 and d["profile"]["contact"]["first_name"] == "Jordan", d)
s, d = call("/api/resume", "POST", raw=b"hello", headers={"X-Filename": "x.exe"}); check("rejects .exe", s == 400)
s, d = call("/api/resume/preview?template=modern&sample=1"); check("preview pdf", s == 200 and d[:4] == b"%PDF")
s, d = call("/api/answers", "PUT", {"text": "Are you willing to travel?", "value": "Yes"}); check("add answer", s == 200)
s, d = call("/api/answers"); check("answer stored", any(a["key"] == "are you willing to travel" for a in d), d)
s, d = call("/api/answers", "DELETE", {"key": "are you willing to travel"}); s, d = call("/api/answers"); check("answer deleted", not any(a["key"] == "are you willing to travel" for a in d))
s, d = call("/api/companies", "POST", {"url": "https://example.com/about-us"}); check("non-job link refused", s == 400, d)
s, d = call("/api/jobs", "POST", {"url": "https://careers.example.com/jobs/12345-office-manager"}); check("job link queued", s == 200 and d["job_id"], d)
jid = d.get("job_id")
s, d = call(f"/api/jobs/{jid}"); check("job detail", d["status"] == "queued" and d["approved"] == 1, d)
s, d = call(f"/api/jobs/{jid}/action", "POST", {"action": "skip"}); check("skip job", d["status"] == "skipped")
s, d = call("/api/jobs?status=skipped"); check("filter jobs", any(j["id"] == jid for j in d))
s, d = call("/api/system"); check("system scan", d["recommended"] >= 1 and "data_folder" in d, d)
s, d = call("/api/engine", "POST", {"action": "bogus"}); check("bad engine action", s == 400)
s, d = call(f"/api/jobs/{jid}/file?kind=resume"); check("missing file 404", s == 404)
s, d = call("/api/questions"); check("questions list", s == 200)
req = urllib.request.Request(B + "/api/state", headers={"X-Flare-Token": "wrong"})
try: urllib.request.urlopen(req); check("bad token refused", False)
except urllib.error.HTTPError as e: check("bad token refused", e.code == 401)
s, d = call("/static/../server.py"); check("no path escape", s in (401, 404), s)
print("ALL PASS" if ok else "SOME FAILED")
