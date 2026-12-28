import json, os, urllib.error, engine as E
CFG, MEM = os.path.join(E.HERE, "settings.json"), os.path.join(E.HERE, "memory_bq.md")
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
def save_plan(name, p):
    data = {**load(E.AIP, {}), name: p}
    tmp = f"{E.AIP}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as h: json.dump(data, h)
    os.replace(tmp, E.AIP)
def parse_plan(text, price):
    """(الخطة أو None إذا أرقامها مش منطقية، نص التحليل). بيرمي ValueError إذا الرد مش JSON."""
    j = json.loads(text[text.index("{"):text.rindex("}") + 1], strict=False)
    why, dec = str(j.get("analysis", "")).strip(), str(j.get("decision", "")).strip().lower()
    if dec not in ("buy", "sell"): return {"decision": "wait"}, why
    try:
        d = 1 if dec == "buy" else -1
        entry, sl, tps = float(j["entry"]), float(j["sl"]), [float(x) for x in j["tps"]][:3]
    except (KeyError, TypeError, ValueError): return None, why
    levels = [entry] + tps
    ok = tps and (entry - sl) * d > 0 and all((b - a) * d > 0 for a, b in zip(levels, tps)) \
        and abs(entry - price) <= .02 * price and all(abs(x - price) <= .06 * price for x in [sl] + tps)
    return ({"decision": dec, "entry": round(entry, 5), "sl": round(sl, 5), "tps": [round(x, 5) for x in tps]} if ok else None), why
def show_plan(p):
    if p["decision"] == "wait": return "القرار: انتظر، ما في دخول هلق"
    lines = [f"القرار: {'شراء' if p['decision'] == 'buy' else 'بيع'}", f"دخول {E.fmt(p['entry'])}", f"SL {E.fmt(p['sl'])}"]
    return "\n".join(lines + [f"TP{i + 1} {E.fmt(x)}" for i, x in enumerate(p["tps"])])
def market(sym):
    url, code, _ = E.SYMBOLS[sym]; out = {}
    for tf in ("5m", "15m", "1h"):
        try:
            b = E.candles(url, code, tf)
            if len(b) < 20: out[tf] = "بيانات ناقصة (أقل من 20 شمعة)"; continue
            c = [x["close"] for x in b]; d = [y - x for x, y in zip(c[-15:-1], c[-14:])]
            out[tf] = dict(candles_ohlc=[[x["open"], x["high"], x["low"], x["close"]] for x in b[-40:]], ema20=E.fmt(E.ema(c, 20)[-1]), ema50=E.fmt(E.ema(c, 50)[-1]), high=max(x["high"] for x in b[-50:]), low=min(x["low"] for x in b[-50:]),
                           rsi=round(100 * sum(x for x in d if x > 0) / (sum(map(abs, d)) or 1)))
        except Exception as ex: out[tf] = f"تعذّر جلب البيانات: {ex}"
    return out
def finish_plan(text, sym, price, open_):  # بيحوّل رد الذكاء لخطة على الشاشة ونص مقروء
    try: p, why = parse_plan(text, price or 0)
    except ValueError: return text + "\n\n(ما قدرت أقرا أرقام الخطة من الرد، ما رسمت شي)"
    if not open_: return f"السوق مسكر هلق: تحليل تحضيري بلا دخول\n\n{why}"
    if p is None: return f"أرقام الذكاء مش منطقية، ما رسمتها. جرّب حلّل كمان مرة\n\n{why}"
    now = int((E.time.time() + E.OFF[0]) // 60 * 60)
    save_plan(sym, dict(p, src=E.SOURCE_ID, id=f"{sym}:AI:{E.time.time():.0f}", price=price, created=now))
    return f"{show_plan(p)}\n\n{why}"
def ask(task, sym=None, plan=False):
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
        old = [[s.get(k) for k in ("symbol", "side", "session", "status", "r", "mfe")] for s in E.load_signals()[-30:]]
        past = open(MEM, encoding="utf-8").read()[-2000:] if os.path.exists(MEM) else ""
        data, open_ = market(sym), E.market_open()
        if open_: open_ = E.tradable(E.quotes().get(sym))  # الموقع نفسه: هالرمز فاتح هلق؟
        bars = E.cache.get((E.SYMBOLS[sym][1], "5m"))
        price = bars[-1]["close"] if bars else None
        if plan and price is None: return "ما قدرت أجيب أسعار السوق، تأكد من النت وجرّب كمان مرة"
        if plan:
            how = f"""جاوب بـ JSON فقط، بدون أي كلام قبله أو بعده، بهالشكل بالظبط:
{{"decision": "buy أو sell أو wait", "entry": 0, "sl": 0, "tps": [0, 0, 0], "analysis": "نص"}}
analysis: بالعربي، سطر لكل بند: الاتجاه (1h ثم 15m ثم 5m)، المستويات المهمة، الفخاخ، سبب القرار، الثقة من 10.
سعر {sym} هلق {price}. من هدف لتلاتة، مرتبين من الأقرب للأبعد. للشراء sl تحت entry والأهداف فوقه، وللبيع العكس.
إذا ما في فرصة واضحة: decision = wait و entry = 0 و sl = 0 و tps = []."""
        else:
            how = """جاوب بالعربي، سطر لكل بند:
تحذير بيانات: بس إذا في قسم ناقص أو فيه خطأ
الأخبار: جيدة / سيئة / محايدة، مع السبب
الاتجاه: 1h ثم 15m ثم 5m
المستويات المهمة والفخاخ
رأيك: ادخل / انتظر، وليش
الثقة من 10"""
        q = f"""أنت محلل تداول حذر. استعمل البيانات المرفقة فقط، ولا تخمّن أي رقم مش موجود فيها.
{how}
المطلوب: {task}
السوق {sym}{"" if open_ else " (مسكر هلق: ما تعطي قرار دخول، بس تحضير للفتحة)"}
بيانات السوق (كل شمعة [فتح، أعلى، أدنى، إغلاق]): {data}
أخبار: {news}
أحداث قوية خلال 24 ساعة: {cal}
إشارات سابقة: {old}
آخر تحليلاتك: {past}"""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{c.get('model') or 'gemini-3.8-flash'}:generateContent"
        payload = json.dumps({"contents": [{"parts": [{"text": q}]}]}).encode()
        i0, last_err = c.get("gemini_key_i", 0) % len(ks), None
        for step in range(len(ks)):
            i = (i0 + step) % len(ks)
            try:
                req = E.urllib.request.Request(url, payload, {"Content-Type": "application/json", "x-goog-api-key": ks[i]})
                with E.urllib.request.urlopen(req, timeout=60, context=E.SSL_CTX) as r:
                    parts = json.load(r)["candidates"][0]["content"]["parts"]
                a = "".join(x.get("text", "") for x in parts if not x.get("thought")).replace("*", "")
                if i != c.get("gemini_key_i", 0):  # احفظ آخر مفتاح شغّال عشان المرة الجاية نبلش منه مباشرة
                    save_cfg({**load(CFG, c), "gemini_key_i": i})
                if plan: a = finish_plan(a, sym, price, open_)
                with open(MEM, "a", encoding="utf-8") as f: f.write(f"\n## {E.datetime.now():%F %R} {sym}\n{a}\n")
                return a
            except urllib.error.HTTPError as ex:
                last_err = http_why(ex)
                if ex.code not in (400, 401, 403, 429): return f"Gemini رفض الطلب: {last_err}"  # مش مشكلة مفتاح
            except urllib.error.URLError as ex:
                return f"خطأ اتصال: {E.why(ex)}"  # مشكلة شبكة عامة، تبديل المفتاح ما رح يفيد هون
        return f"كل مفاتيح Gemini ({len(ks)}) وصلت حدها أو مرفوضة. آخر خطأ: {last_err}"
    except Exception as ex: return f"خطأ بالتحليل: {E.why(ex)}"
