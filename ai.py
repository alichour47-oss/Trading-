import http.client, json, os, urllib.error, engine as E
CFG, MEM = os.path.join(E.HERE, "settings.json"), os.path.join(E.HERE, "memory_bq.md")
def load(p, d):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d
def keys(c=None, prov=None):
    """مفاتيح مزود واحد ("gemini" أو "groq")، أو كلن."""
    c = c if c is not None else load(CFG, {})
    got = {"gemini": [k for k in (c.get("gemini_keys") or ([c["gemini"]] if c.get("gemini") else [])) if k],
           "groq": [k for k in c.get("groq_keys") or [] if k]}
    return got[prov] if prov else got["gemini"] + got["groq"]
def configured(): return bool(keys())
def save_cfg(data):  # كتابة كاملة أو ولا شي، حتى ما حدا يقرا ملف نصه مكتوب
    tmp = f"{CFG}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as h: json.dump(data, h)
    os.replace(tmp, CFG)
def http_why(ex):  # رسالة المزود نفسه، مش بس الرقم
    try: return f"{ex.code} {json.load(ex)['error']['message'][:200]}"
    except Exception: return f"{ex.code} {ex.reason}"
MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
LITE = MODELS[2]  # أكبر حصة مجانية: للتحليل التلقائي وكبديل لما غيره يكون مزدحم
GROQ = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
SHORT = {MODELS[0]: "Gemini 3.8 Flash", MODELS[1]: "Gemini 3.6 Flash", LITE: "Gemini Flash-Lite",
         GROQ[0]: "GPT-OSS 120B", GROQ[1]: "Qwen 3.8", GROQ[2]: "GPT-OSS 20B"}
class AIError(Exception): pass
def provider(m): return "groq" if m in GROQ else "gemini"
def chain(first):  # ترتيب المحاولة: النموذج المختار وبعده البدائل
    rest = [*GROQ, LITE, MODELS[1], MODELS[0]] if first in GROQ else [LITE, *GROQ, MODELS[1], MODELS[0]]
    return [first] + [m for m in rest if m != first]
def call(m, key, q):
    head = {"Content-Type": "application/json", "User-Agent": "MikaTrade/1.0"}
    if provider(m) == "groq":
        url, head["Authorization"] = GROQ_URL, "Bearer " + key
        body = {"model": m, "messages": [{"role": "user", "content": q}], "max_completion_tokens": 3000}
        if m.startswith("openai/"): body.update(reasoning_effort="low" if m == GROQ[2] else "medium", include_reasoning=False)
        else: body["reasoning_effort"] = "none"
    else:
        url, head["x-goog-api-key"] = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", key
        body = {"contents": [{"parts": [{"text": q}]}]}
    req = E.urllib.request.Request(url, json.dumps(body).encode(), head)
    with E.urllib.request.urlopen(req, timeout=60, context=E.SSL_CTX) as r: j = json.load(r)
    if provider(m) == "groq": text = (j["choices"][0]["message"]["content"] or "").split("</think>")[-1]
    else: text = "".join(x.get("text", "") for x in j["candidates"][0]["content"]["parts"] if not x.get("thought"))
    if not text.strip(): raise ValueError("رد فاضي")
    return text.replace("*", "").strip()
def llm(build, model=None):
    """(الرد، النموذج يلي جاوب). build(small) بيرجع نص الطلب: small لـ Groq لأنو حده 8 آلاف توكن بالدقيقة.
    المفتاح التاني لأي مزود ما منلمسه إلا إذا كل النماذج على المفتاح الأول وقفت."""
    c = load(CFG, {})
    ks = {p: keys(c, p) for p in ("gemini", "groq")}
    models = [m for m in chain(model or c.get("model") or MODELS[0]) if ks[provider(m)]]
    bad, down, broken, last = set(), set(), set(), "ما في مفتاح"  # مفاتيح مرفوضة، مزود ما بيوصله النت، نماذج معطلة
    for rank in range(max(map(len, ks.values()))):
        for m in models:
            p = provider(m)
            if rank >= len(ks[p]) or p in down or m in broken or ks[p][rank] in bad: continue
            key, q = ks[p][rank], build(p == "groq")
            for attempt in (1, 2, 3):
                try:
                    return call(m, key, q), m
                except urllib.error.HTTPError as ex:
                    last = f"{SHORT.get(m, m)}: {http_why(ex)}"
                    if ex.code in (401, 403) or (ex.code == 400 and "api key" in last.lower()): bad.add(key)
                    elif ex.code in (404, 498, 500, 502, 503, 504): broken.add(m)  # المشكلة بالنموذج
                    break
                except (OSError, http.client.HTTPException) as ex:
                    last = E.why(ex)
                    if attempt == 3: down.add(p)
                    else: E.time.sleep(2 * attempt)
                except (KeyError, IndexError, TypeError, ValueError):
                    last = f"{SHORT.get(m, m)}: رد فاضي من النموذج"; broken.add(m)
                    break
    if down and all(provider(m) in down for m in models): raise AIError(f"خطأ اتصال: {last}")
    raise AIError(f"ولا نموذج جاوب (مزدحمين أو الحصة خالصة أو المفتاح مرفوض). آخر خطأ: {last}")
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
    try: conf = int(float(str(j.get("confidence", 0)).split("/")[0]))
    except (TypeError, ValueError): conf = 0
    try:
        d = 1 if dec == "buy" else -1
        entry, sl, tps = float(j["entry"]), float(j["sl"]), [float(x) for x in j["tps"]][:3]
    except (KeyError, TypeError, ValueError): return None, why
    levels = [entry] + tps
    ok = tps and (entry - sl) * d > 0 and all((b - a) * d > 0 for a, b in zip(levels, tps)) \
        and abs(entry - price) <= .02 * price and all(abs(x - price) <= .06 * price for x in [sl] + tps)
    return ({"decision": dec, "confidence": conf, "entry": round(entry, 5), "sl": round(sl, 5), "tps": [round(x, 5) for x in tps]} if ok else None), why
def show_plan(p):
    if p["decision"] == "wait": return "القرار: انتظر، ما في دخول هلق"
    lines = [f"القرار: {'شراء' if p['decision'] == 'buy' else 'بيع'}" + (f" · ثقة {p['confidence']}/10" if p.get("confidence") else ""), f"دخول {E.fmt(p['entry'])}", f"SL {E.fmt(p['sl'])}"]
    return "\n".join(lines + [f"TP{i + 1} {E.fmt(x)}" for i, x in enumerate(p["tps"])])
def trim(data, n):  # آخر n شمعة من كل فريم
    return {tf: dict(v, candles_ohlc=v["candles_ohlc"][-n:]) if isinstance(v, dict) else v for tf, v in data.items()}
def market(sym, tfs=("5m", "15m", "1h")):
    url, code, _ = E.SYMBOLS[sym]; out = {}
    for tf in tfs:
        try:
            b = E.candles(url, code, tf)
            if len(b) < 20: out[tf] = "بيانات ناقصة (أقل من 20 شمعة)"; continue
            c = [x["close"] for x in b]; d = [y - x for x, y in zip(c[-15:-1], c[-14:])]
            out[tf] = dict(candles_ohlc=[[E.fmt(x[k]) for k in ("open", "high", "low", "close")] for x in b[-40:]], ema20=E.fmt(E.ema(c, 20)[-1]), ema50=E.fmt(E.ema(c, 50)[-1]), high=max(x["high"] for x in b[-50:]), low=min(x["low"] for x in b[-50:]),
                           rsi=round(100 * sum(x for x in d if x > 0) / (sum(map(abs, d)) or 1)))
        except Exception as ex: out[tf] = f"تعذّر جلب البيانات: {ex}"
    return out
def strong(p):  # شرط خطة الذكاء التلقائية: ثقة 7 وفوق، وأول هدف مش أقل من المخاطرة
    d = 1 if p["decision"] == "buy" else -1
    return p.get("confidence", 0) >= 7 and (p["tps"][0] - p["entry"]) * d >= (p["entry"] - p["sl"]) * d * .999
def finish_plan(text, sym, price, open_, auto=False):
    """بيحوّل رد الذكاء لنص مقروء، وبيحفظ الخطة للشاشة والمتابعة. بيرجع (النص، الخطة المحفوظة أو None)."""
    try: p, why = parse_plan(text, price or 0)
    except ValueError: return text + "\n\n(ما قدرت أقرا أرقام الخطة من الرد، ما رسمت شي)", None
    if not open_: return f"السوق مسكر هلق: تحليل تحضيري بلا دخول\n\n{why}", None
    if p is None: return f"أرقام الذكاء مش منطقية، ما رسمتها. جرّب حلّل كمان مرة\n\n{why}", None
    if auto and (p["decision"] == "wait" or not strong(p)):  # التلقائي ما بيسجّل إلا الفرص الواضحة
        head = "القرار: انتظر، ما في دخول هلق" if p["decision"] == "wait" else f"فرصة ضعيفة (ثقة {p['confidence']}/10)، ما بتابعها ولا بدخلها"
        return f"{head}\n\n{why}", None
    now = int((E.time.time() + E.OFF[0]) // 60 * 60)
    plan = dict(p, src=E.SOURCE_ID, id=f"{sym}:AI:{E.time.time():.0f}", price=price, created=now)
    save_plan(sym, plan)
    return f"{show_plan(p)}\n\n{why}", plan if p["decision"] != "wait" else None
RULES = """حلّل متل متداول SMC خبير: اتجاه 1h، سحب السيولة، كسر الهيكل، FVG، وشمعة التأكيد.
دوّر عالفخاخ: كسر كاذب، دخول قبل التأكيد، مقاومة أو دعم قريب بيوقّف السعر، خبر قوي قريب."""
def run(task, sym=None, plan=False, model=None, auto=False, also=()):
    """{"ok", "text", "plan"}: ok=False يعني ما في تحليل (نص الخطأ بـ text)."""
    c = load(CFG, {})
    fail = lambda t: {"ok": False, "text": t, "plan": None}
    if not keys(c): return fail("ما في مفتاح ذكاء محفوظ. روح على المزيد، لصق مفتاح Gemini أو Groq واكبس إضافة")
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
        extra = {x: market(x) for x in also if x != sym}
        more = lambda small: "".join(f"\nبيانات {x} (نفس الترتيب): {trim(d, 16) if small else d}" for x, d in extra.items())
        name = " و ".join([sym, *extra])
        if open_: open_ = E.tradable(E.quotes().get(sym))  # الموقع نفسه: هالرمز فاتح هلق؟
        bars = E.cache.get((E.SYMBOLS[sym][1], "5m"))
        price = bars[-1]["close"] if bars else None
        if plan and price is None: return fail("ما قدرت أجيب أسعار السوق، تأكد من النت وجرّب كمان مرة")
        if plan:
            how = f"""جاوب بـ JSON فقط، بدون أي كلام قبله أو بعده، بهالشكل بالظبط:
{{"decision": "buy أو sell أو wait", "confidence": 0, "entry": 0, "sl": 0, "tps": [0, 0, 0], "analysis": "نص"}}
confidence: من 1 لـ 10، ولا تعطي 7 وفوق إلا إذا التأكيد موجود فعلاً بالشمعات.
analysis: بالعربي، سطر لكل بند: الاتجاه (1h ثم 15m ثم 5m)، المستويات المهمة، الفخاخ، سبب القرار.
سعر {sym} هلق {price}. من هدف لتلاتة، مرتبين من الأقرب للأبعد. للشراء sl تحت entry والأهداف فوقه، وللبيع العكس.
إذا ما في فرصة واضحة أو شفت فخ: decision = wait و entry = 0 و sl = 0 و tps = [] واكتب ليش."""
        else:
            how = """جاوب بالعربي، سطر لكل بند:
تحذير بيانات: بس إذا في قسم ناقص أو فيه خطأ
الأخبار: جيدة / سيئة / محايدة، مع السبب
الاتجاه: 1h ثم 15m ثم 5m
المستويات المهمة والفخاخ
رأيك: ادخل / انتظر، وليش
الثقة من 10"""
        build = lambda small: f"""أنت محلل تداول حذر. استعمل البيانات المرفقة فقط، ولا تخمّن أي رقم مش موجود فيها.
{RULES}
{how}
المطلوب: {task}
السوق {name}{"" if open_ else " (مسكر هلق: ما تعطي قرار دخول، بس تحضير للفتحة)"}
بيانات {sym} (كل شمعة [فتح، أعلى، أدنى، إغلاق]): {trim(data, 16 if extra else 24) if small else data}{more(small)}
أخبار: {news[:6] if small else news}
أحداث قوية خلال 24 ساعة: {cal[:6] if small else cal}
إشارات سابقة: {old[-8:] if small else old}
آخر تحليلاتك: {past[-400:] if small else past}"""
        a, used = llm(build, model)
        saved = None
        if plan: a, saved = finish_plan(a, sym, price, open_, auto)
        wanted = model or c.get("model") or MODELS[0]
        if used != wanted and keys(c, provider(wanted)):
            a += f"\n(جاوب {SHORT.get(used, used)} لأنو {SHORT.get(wanted, wanted)} مزدحم أو خالصة حصته)"
        with open(MEM, "a", encoding="utf-8") as f: f.write(f"\n## {E.datetime.now(E.TZ):%F %R} {name}\n{a}\n")
        return {"ok": True, "text": a, "plan": saved}
    except AIError as ex: return fail(str(ex))
    except Exception as ex: return fail(f"خطأ بالتحليل: {E.why(ex)}")
def ask(task, sym=None, plan=False): return run(task, sym, plan)["text"]
VERDICTS = {"confirmed": "مؤكدة", "caution": "ناقصها تأكيد", "trap": "انتبه، فخ محتمل"}
def vet(s):
    """رأي الذكاء بإشارة من استراتيجية: (حكم قصير، السبب). بيرمي إذا ما قدر."""
    data = market(s["symbol"], ("1m", "5m", "15m", "1h"))
    cal = [(e["country"], e["title"], e["date"]) for e in E.live["calendar"] if e["impact"] == "High" and 0 < e["ts"] - E.time.time() < 14400]
    build = lambda small: f"""أنت محلل تداول حذر. استعمل البيانات المرفقة فقط.
{RULES}
استراتيجية طلّعت هالإشارة، افحصها وقول إذا بتستاهل:
{s['symbol']} {s['side']} دخول {s['entry']} SL {s['sl']} TP {s['tp']}
الاستراتيجية: {s.get('grade')}. سببها: {s.get('reason')}
جاوب بـ JSON فقط: {{"verdict": "confirmed أو caution أو trap", "confidence": 0, "reason": "سطرين بالعربي: شو مأكدها وشو ناقص أو وين الفخ"}}
بيانات السوق (كل شمعة [فتح، أعلى، أدنى، إغلاق]): {trim(data, 20) if small else data}
أخبار: {[n['title'] for n in E.live['news'][:4 if small else 8]]}
أحداث قوية خلال 4 ساعات: {cal}"""
    a, used = llm(build)
    j = json.loads(a[a.index("{"):a.rindex("}") + 1], strict=False)
    return f"{VERDICTS[str(j['verdict']).strip().lower()]} · ثقة {int(float(str(j.get('confidence', 0)).split('/')[0]))}/10", f"{str(j.get('reason', '')).strip()}\n({SHORT.get(used, used)})"
