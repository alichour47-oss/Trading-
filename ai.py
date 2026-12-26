import json, os, urllib.error, engine as E
CFG, MEM = os.path.join(E.HERE, "settings.json"), os.path.join(E.HERE, "memory.md")
def load(p, d):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d
def keys(c=None):
    c = c if c is not None else load(CFG, {})
    return [k for k in (c.get("gemini_keys") or ([c["gemini"]] if c.get("gemini") else [])) if k]
def configured(): return bool(keys())
def save_cfg(data):  # كتابة كاملة أو ولا شي، حتى ما حدا يقرا ملف نصه مكتوب
    tmp = f"{CFG}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as h: json.dump(data, h)
    os.replace(tmp, CFG)
def http_why(ex):  # رسالة Gemini نفسها، مش بس الرقم
    try: return f"{ex.code} {json.load(ex)['error']['message'][:200]}"
    except Exception: return f"{ex.code} {ex.reason}"
def market(sym):
    url, code, _ = E.SYMBOLS[sym]; out = {}
    for tf in ("5m", "15m", "1h"):
        try:
            b = E.candles(url, code, tf)
            if len(b) < 20: out[tf] = "بيانات ناقصة (أقل من 20 شمعة)"; continue
            c = [x["close"] for x in b]; d = [y - x for x, y in zip(c[-15:-1], c[-14:])]
            out[tf] = dict(close=c[-20:], ema20=E.fmt(E.ema(c, 20)[-1]), ema50=E.fmt(E.ema(c, 50)[-1]), high=max(x["high"] for x in b[-50:]), low=min(x["low"] for x in b[-50:]),
                           rsi=round(100 * sum(x for x in d if x > 0) / (sum(map(abs, d)) or 1)))
        except Exception as ex: out[tf] = f"تعذّر جلب البيانات: {ex}"
    return out
def ask(task, sym=None):
    c = load(CFG, {})
    ks = keys(c)
    if not ks: return "ما في مفتاح Gemini محفوظ. روح على المزيد، لصق المفتاح بالخانة الأولى واكبس إضافة"
    try:
        sym = sym or next((s for s in E.SYMBOLS if s in task), "GOLD")
        news = [n["title"] for n in E.live["news"][:15]]
        if c.get("finnhub"):
            try: news += [n["headline"] for n in json.loads(E.get("https://finnhub.io/api/v1/news?category=forex&token=" + c["finnhub"]))[:15]]
            except Exception as ex: news.append(f"تعذّر جلب أخبار finnhub: {E.why(ex)}")
        cal = [(e["country"], e["title"], e["date"]) for e in E.live["calendar"] if e["impact"] == "High" and 0 < e["ts"] - E.time.time() < 86400]
        old = [[s.get(k) for k in ("symbol", "side", "session", "status", "r", "mfe")] for s in load(E.DB, {}).get("signals", [])[-30:]]
        past = open(MEM, encoding="utf-8").read()[-2000:] if os.path.exists(MEM) else ""
        q = f"""أنت محلل تداول حذر. استعمل البيانات المرفقة فقط، ولا تخمّن أي رقم مش موجود فيها. جاوب بالعربي بهالترتيب، سطر لكل بند:
تحذير بيانات: إذا أي قسم تحت ناقص أو مكتوب فيه خطأ، صرّح فيه هون وخفّف ثقتك، وما تبني عليه كأنه رقم أكيد
المتابعة: قارن مع آخر تحليل بقسم "ذاكرة" تحت (إذا موجود)، قول إذا الفكرة لسا قائمة أو تغيّرت وليش، عشان يضل التحليل متسلسل مش قطعة لحالها
الأخبار: جيدة / سيئة / محايدة، مع السبب
الاتجاه: 1h ثم 15m ثم 5m
المستويات المهمة
الفخاخ: سحب سيولة، كسر كاذب، خبر قريب
القرار: ادخل / انتظر
الخطة: دخول، SL، TP، متى نأمّن
الثقة من 10، ودرس من الصفقات السابقة
المطلوب: {task}
السوق {sym}: {market(sym)}
أخبار: {news}
أحداث قوية خلال 24 ساعة: {cal}
صفقات سابقة: {old}
ذاكرة: {past}"""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{c.get('model') or 'gemini-3.8-flash'}:generateContent"
        payload = json.dumps({"contents": [{"parts": [{"text": q}]}]}).encode()
        i0, last_err = c.get("gemini_key_i", 0) % len(ks), None
        for step in range(len(ks)):
            i = (i0 + step) % len(ks)
            try:
                req = E.urllib.request.Request(url, payload, {"Content-Type": "application/json", "x-goog-api-key": ks[i]})
                with E.urllib.request.urlopen(req, timeout=60, context=E.SSL_CTX) as r:
                    a = json.load(r)["candidates"][0]["content"]["parts"][0]["text"].replace("*", "")
                if i != c.get("gemini_key_i", 0):  # احفظ آخر مفتاح شغّال عشان المرة الجاية نبلش منه مباشرة
                    save_cfg({**load(CFG, c), "gemini_key_i": i})
                with open(MEM, "a", encoding="utf-8") as f: f.write(f"\n## {E.datetime.now():%F %R} {sym}\n{a}\n")
                return a
            except urllib.error.HTTPError as ex:
                last_err = http_why(ex)
                if ex.code not in (400, 401, 403, 429): return f"Gemini رفض الطلب: {last_err}"  # مش مشكلة مفتاح
            except urllib.error.URLError as ex:
                return f"خطأ اتصال: {E.why(ex)}"  # مشكلة شبكة عامة، تبديل المفتاح ما رح يفيد هون
        return f"كل مفاتيح Gemini ({len(ks)}) وصلت حدها أو مرفوضة. آخر خطأ: {last_err}"
    except Exception as ex: return f"خطأ بالتحليل: {E.why(ex)}"
