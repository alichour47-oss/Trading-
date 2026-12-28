# Mika_INVESTING للموبايل (Termux). التشغيل: python mika_gui.py
import csv, http.client, json, queue, shutil, ssl, textwrap, os, subprocess, threading, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, date, timedelta
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

RR = 2  # هدف الإشارات القديمة المحفوظة
MIN_SCORE = 35  # أقل قوة بتوصلك. خليها 0 إذا بدك كل الفرص حتى الضعيفة كتير
MIN_SL = 0.8  # أقل مسافة للوقف (مضروبة بمتوسط حركة الشمعة) حتى ما ينضرب من السبريد
# rr الهدف | be متى نأمّن | part كم نسكّر وقتها | step رفع الوقف | ttl عمر الأمر | risk مخاطرة مقترحة
PLANS = {
    "قوية": dict(rr=3.0, be=1.0, part=0.5, step=0.5, ttl=1.0, risk="1%"),
    "جيدة": dict(rr=2.0, be=1.0, part=0.5, step=0.5, ttl=1.0, risk="0.5%"),
    "سريعة": dict(rr=1.2, be=0.7, part=0.0, step=0.0, ttl=0.5, risk="0.25%"),
}
# أسعار biquote.io (من MT5): دهب سبوت وUSTEC (ناسداك 100) وEURUSD، بلا مفتاح
BQ = "https://biquote.io/api"
SYMBOLS = {"GOLD": (BQ, "XAUUSD", ["USD"]), "NASDAQ": (BQ, "USTEC", ["USD"]),
           "EURUSD": (BQ, "EURUSD", ["EUR", "USD"])}
SOURCE_ID = "bq"  # بينكتب على كل إشارة: أسعار المصادر القديمة ما بتنقاس على الجديد
CALENDAR = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FEEDS = ["https://news.google.com/rss/search?q=gold+price+OR+nasdaq&hl=en-US&gl=US&ceid=US:en", "https://www.fxstreet.com/rss/news", "https://www.cnbc.com/id/100003114/device/rss/rss.html"]
SRC = os.path.dirname(os.path.abspath(__file__))
HERE = os.environ.get("ANDROID_PRIVATE", SRC)
DB, CSV = os.path.join(HERE, "mika_data.json"), os.path.join(HERE, "mika_signals.csv")

alerts = queue.Queue()
outbox = queue.Queue()
lock = threading.RLock()
db = {"signals": [], "days": {}, "goal": {"month": 0, "big": 0}, "scale": {}, "draw": {}}
OFF = [0]  # فرق ساعة التلفون عن ساعة السيرفر
TZ, NY = ZoneInfo("Asia/Beirut"), ZoneInfo("America/New_York")
HOLIDAYS = ("12-25", "01-01")
def market_open(ts=None):
    """مسكر من الجمعة 17:00 للأحد 18:00 (نيويورك)، واستراحة يومية 17:00-18:00، والميلاد ورأس السنة."""
    t = datetime.fromtimestamp(time.time() + OFF[0] if ts is None else ts, NY)
    d, h = t.weekday(), t.hour
    if f"{t:%m-%d}" in HOLIDAYS or d == 5 or (d == 4 and h >= 17) or (d == 6 and h < 18):
        return False
    return h != 17

# إشارات تجربة قديمة (24 الشهر) كانت تنشحن مع التطبيق وتبين كأنها صفقات جديدة: منمحيها
SEEDS = {"GOLD:-1:1798116180", "GOLD:-1:1798122540", "NASDAQ:1:1798116300", "GOLD:-1:1798127220"}
HUNT = os.path.join(HERE, "hunt.json")  # آخر فحص تلقائي للذكاء
ALIVE = os.path.join(HERE, "alive.json")  # نبضة الخدمة يلي بالخلفية
PING = os.path.join(HERE, "test_note")  # طلب إشعار تجربة من التطبيق
AIP = os.path.join(HERE, "ai_plan.json")  # آخر خطة للذكاء لكل سوق
def real(signals):  # ومنمحي كمان أي إشارة انعملت والسوق مسكر
    return [s for s in signals if s.get("key") not in SEEDS and ("created" not in s or market_open(s["created"]))
            and (s.get("status") not in ("pending", "open") or s.get("src") == SOURCE_ID)]
def read_json(path):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}
def load_signals(): return real(read_json(DB).get("signals", []))
if os.path.exists(DB):
    with open(DB, encoding="utf-8") as f:
        db.update(json.load(f))
    db["signals"] = real(db["signals"])
    db["scale"] = {}  # معايرة كانت لأسعار المصدر القديم
live = {"prices": {}, "candles": {}, "calendar": [], "news": [], "status": "عم يبلّش..."}

def save():
    with lock:
        with open(DB + ".tmp", "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False)
        os.replace(DB + ".tmp", DB)
        cols = "when symbol side grade score entry sl stop tp session reason status r mfe mae note taken".split()
        try:
            with open(CSV, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, cols, extrasaction="ignore")
                w.writeheader()
                w.writerows(db["signals"])
        except PermissionError:
            pass  # الملف مفتوح بالإكسل

def ssl_context():  # شهادات certifi + شهادات أندرويد نفسه، والتحقق بيضل شغّال
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception as e:
        print("certifi:", e)
    end = "-----END CERTIFICATE-----"
    dirs = ("/apex/com.android.conscrypt/cacerts", "/system/etc/security/cacerts")
    d = next((x for x in dirs if os.path.isdir(x)), None)
    for name in os.listdir(d) if d else ():
        try:
            with open(os.path.join(d, name), encoding="ascii", errors="ignore") as f:
                pem = f.read()
            ctx.load_verify_locations(cadata=pem[pem.index("-----BEGIN"):pem.index(end) + len(end)])
        except (OSError, ValueError):
            pass
    return ctx

SSL_CTX = ssl_context()

def why(e):  # سبب الخطأ بالحرف
    r = getattr(e, "reason", e)
    return getattr(r, "verify_message", None) or str(r)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in (1, 2, 3):  # انقطاع لحظي بالنت: منعيد قبل ما نقول خطأ
        try:
            with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as r:
                return r.read()
        except urllib.error.HTTPError: raise
        except (OSError, http.client.HTTPException):
            if attempt == 3: raise
            time.sleep(attempt)

def run(*cmd):
    try: subprocess.run(cmd, timeout=10)
    except Exception as e: print(cmd[0], e)

def tg(text):  # إشعار على التلفون
    print(text)
    alerts.put(text)
    outbox.put(text)

def notify_loop():  # الإشعارات بخيط لحالها حتى ما تعلّق الشاشة
    while True:
        text = outbox.get()
        run("termux-notification", "-t", "Mika_INVESTING", "-c", text, "--sound", "--priority", "max", "--vibrate", "500,300,500")

def news_loop():
    next_cal, next_rss, warned = 0, 0, set()
    while True:
        now = time.time()
        if now >= next_cal:
            try:
                events = json.loads(get(CALENDAR))
                for e in events:
                    e["ts"] = datetime.fromisoformat(e["date"]).timestamp()
                live["calendar"], next_cal = events, now + 3600
            except Exception as ex:
                print("Calendar:", ex)
                next_cal = now + 600
        if now >= next_rss:
            items = []
            for url in FEEDS:
                try:
                    for i in ET.fromstring(get(url)).findall(".//item")[:12]:
                        items.append({"title": i.findtext("title", ""), "link": i.findtext("link", "")})
                except Exception as ex:
                    print("News:", ex)
            live["news"], next_rss = items, now + 600
        for e in live["calendar"]:
            key = e["title"] + e["date"] + e["country"]
            if e["impact"] == "High" and 0 < e["ts"] - now <= 1800 and key not in warned:
                warned.add(key)
                tg(f"تنبيه: خبر قوي بعد {int((e['ts'] - now) / 60)} دقيقة: {e['country']} {e['title']}")
        time.sleep(60)

def near(cur):
    return any(e["impact"] == "High" and e["country"] in cur and abs(e["ts"] - time.time()) < 1800
               for e in live["calendar"])

def session(ts=None):
    t = datetime.fromtimestamp(ts or time.time() + OFF[0], NY)
    m = t.hour * 60 + t.minute
    if t.weekday() < 5 and 120 <= m < 300: return "London"
    if t.weekday() < 5 and 420 <= m < 660: return "New York"

def next_open():
    t = int((time.time() + OFF[0]) // 3600 + 1) * 3600
    while not market_open(t): t += 3600
    return datetime.fromtimestamp(t, TZ)

def next_session():  # أول وقت جاي بتقدر تدخل فيه الاستراتيجيات (بتوقيت بيروت)
    t = int((time.time() + OFF[0]) // 3600 + 1) * 3600
    while not (session(t) and market_open(t)): t += 3600
    return datetime.fromtimestamp(t, TZ)

def ai_signal(name, p):  # خطة الذكاء بشكل إشارة، حتى تنتابع وتنرسم متل غيرها
    d = 1 if p["decision"] == "buy" else -1
    entry, sl, tps = p["entry"], p["sl"], p["tps"]
    risk = abs(entry - sl)
    now_in = abs(p["price"] - entry) <= 0.1 * risk
    s = dict(key=p["id"], src=SOURCE_ID, when=datetime.fromtimestamp(p["created"], TZ).strftime("%Y-%m-%d %H:%M"), symbol=name, d=d,
             side="شراء BUY" if d == 1 else "بيع SELL", grade="AI", entry=entry, sl=sl, stop=sl, tp=tps[-1], tps=tps,
             hit=0, rr=round(abs(tps[-1] - entry) / risk, 2), be=0, part=0, step=0, secured=False, peak=0, session="",
             status="open" if now_in else "pending", r=0, mfe=0, mae=0, note="", taken=False,
             created=p["created"], last=p["created"], ttl=14400, reason="تحليل الذكاء")
    if p.get("confidence"): s["verdict"] = f"ثقة {p['confidence']}/10"
    if not now_in:
        s["cross"] = "up" if entry > p["price"] else "down"  # من وين لازم يجي السعر للدخول
    return s

def ingest_ai():  # خطط الذكاء المكتوبة: منتابعها، وأحدث وحدة بتحل محل القديمة
    for name, p in read_json(AIP).items():
        if p.get("src") != SOURCE_ID or any(s["key"] == p["id"] for s in db["signals"]) or time.time() + OFF[0] - p["created"] > 14400:
            continue
        mine = [s for s in db["signals"] if s.get("grade") == "AI" and s["symbol"] == name and s["status"] in ("pending", "open")]
        with lock:
            for s in mine:
                if s["status"] == "pending" or p["decision"] != "wait":
                    s.update(status="expired", note="انعمل تحليل أحدث")
            if p["decision"] != "wait":
                db["signals"].append(ai_signal(name, p))

def targets(s):  # أهداف أي إشارة بالترتيب
    if s.get("tps"): return s["tps"]
    risk = abs(s["entry"] - s["sl"])
    first = [round(s["entry"] + s["be"] * risk * s["d"], 5)] if s.get("part") else []
    return first + [s["tp"]]

def shown_plan(sym):  # للشاشة: أحدث إشارة شغّالة، أو يلي خلصت من أقل من ساعتين
    sigs = [s for s in load_signals() if s["symbol"] == sym]
    p = read_json(AIP).get(sym)
    if p and p.get("src") == SOURCE_ID and not any(s["key"] == p["id"] for s in sigs):  # لسا الخدمة ما استلمتها
        sigs = [s for s in sigs if not (s.get("grade") == "AI" and s["status"] == "pending")]
        if p["decision"] != "wait" and time.time() - p["created"] < 14400:
            sigs.append(ai_signal(sym, p))
    live_ = [s for s in sigs if s["status"] in ("pending", "open")]
    done = [s for s in sigs if s["status"] in ("win", "loss", "be") and time.time() - s.get("last", 0) < 7200]
    return max(live_ or done, key=lambda s: s["created"], default=None)

def progress(s, price):  # وين صرنا
    if s["status"] == "pending": return f"ناطر يوصل الدخول {fmt(s['entry'])}"
    if s["status"] != "open": return ST.get(s["status"], s["status"])
    d, entry, stop, tps = s["d"], s["entry"], s.get("stop", s["sl"]), targets(s)
    if not price: return "داخلين"
    hit = max(s.get("hit", 0), 1 if s.get("secured") and len(tps) > 1 else 0)
    done = f"وصل TP{hit} · " if hit else ""
    goal = tps[min(hit, len(tps) - 1)]
    move = (price - entry) * d
    if move >= 0:
        return f"{done}{int(min(100, 100 * move / (abs(goal - entry) or 1)))}% عالطريق لـ TP{min(hit, len(tps) - 1) + 1}"
    return f"{done}{int(min(100, 100 * -move / (abs(entry - stop) or 1)))}% عالطريق للـ SL"

def pivots(x, fn):  # قمم وقيعان مؤكدة بشمعتين من كل جهة
    return [i for i in range(2, len(x) - 2) if x[i] == fn(x[i - 2:i + 3])]

def bias(r):  # فريم {tf}، اتجاه {htf} حسب آخر كسر هيكل
    hs, ls, d = pivots(r["high"], max), pivots(r["low"], min), 0
    for i, c in enumerate(r["close"]):
        h = [j for j in hs if j + 2 < i]
        l = [j for j in ls if j + 2 < i]
        if h and c > r["high"][h[-1]]: d = 1
        elif l and c < r["low"][l[-1]]: d = -1
    return d

def flip(r, d):  # للبيع منقلب الأسعار، وبيصير نفس منطق الشراء
    if d == 1:
        return r["open"], r["high"], r["low"], r["close"]
    return ([-x for x in r["open"]], [-x for x in r["low"]], [-x for x in r["high"]], [-x for x in r["close"]])

def setup(r, d):
    """سحب سيولة ثم كسر هيكل (MSS) ثم فجوة FVG."""
    O, H, L, C = flip(r, d)
    n = len(C)
    if n < 60:
        return None
    atr = sum(h - l for h, l in zip(H[-14:], L[-14:])) / 14
    gap = L[-1] - H[-3]
    if atr <= 0 or gap < 0.1 * atr:
        return None
    highs, lows = pivots(H, max), pivots(L, min)
    for s in range(n - 3, n - 15, -1):
        old = [i for i in lows if s - 40 < i < s - 2]
        top = [i for i in highs if i < s]
        if not old or not top:
            continue
        pool, level = L[old[-1]], H[top[-1]]
        swept = L[s] < pool < C[s] and L[s] == min(L[s:])
        fresh = max(C[-2], C[-1]) > level and all(x <= level for x in C[s:-2])
        if swept and fresh:
            base = sum(h - l for h, l in zip(H[s - 14:s], L[s - 14:s])) / 14 or atr  # الحركة قبل السحب
            entry = (H[-3] + L[-1]) / 2
            sl = min(L[s] - 0.1 * atr, entry - MIN_SL * atr)
            return dict(entry=entry * d, sl=sl * d, pool=pool * d, level=level * d, time=int(r["time"][s]),
                        gap=gap / base, body=max(C[i] - O[i] for i in range(s, n)) / base,
                        reject=(C[s] - L[s]) / ((H[s] - L[s]) or 1))

def open_setup(r, d, t0):
    """شمعة 9:30: كسر طرف أول شمعة 5 دقايق مع FVG، رجعة للفجوة، ثم ابتلاعية.
    بترجع إشارة بس إذا الابتلاعية هي آخر شمعة مسكرة."""
    O, H, L, C = flip(r, d)
    T, n = r["time"], len(C)
    box = [i for i in range(n) if t0 <= T[i] < t0 + 300]
    if len(box) < 5:
        return None
    level = max(H[i] for i in box)
    for b in range(max(box[-1] + 1, 15), n - 3):
        a, c = b - 1, b + 1
        atr = sum(H[i] - L[i] for i in range(b - 14, b)) / 14
        # الكسر لازم يترك فجوة بين ذيول a و c، مش بس ذيل أو إغلاق
        if not (O[b] <= level < C[b] and L[c] - H[a] >= 0.1 * atr > 0):
            continue
        for i in range(c + 1, n):
            if C[i] < H[a] or L[i] <= L[a]:
                break  # الفجوة انكسرت
            j = i - 1
            engulf = C[j] < O[j] and C[i] > O[i] and C[i] > H[j] and O[i] <= C[j] + 0.1 * atr
            if j > c and engulf and min(L[i], L[j]) <= L[c]:  # الابتلاعية وقت الرجعة للفجوة
                if i == n - 1:
                    return dict(entry=C[i] * d, sl=L[a] * d, level=level * d, time=T[i])
                break  # الدخول صار من قبل، ما منلحقه
    return None

def part_of(v, full, half):
    return 1 if v >= full else 0.5 if v >= half else 0

def rate(big, d, hit):
    """قوة الإشارة من 100 حسب الشروط المتحققة (مش نسبة نجاح)."""
    _, H, L, C = flip(big, d)
    entry = hit["entry"] * d
    risk = abs(hit["entry"] - hit["sl"])
    hi, lo = max(H[-50:]), min(L[-50:])
    pos = (entry - lo) / ((hi - lo) or 1)
    e50, e200 = ema(C, 50), ema(C, 200)
    # أقرب قمة بالفريم الكبير لسا ما انكسرت = حيط ممكن يوقّف السعر
    walls = [H[i] for i in pivots(H, max) if H[i] > entry and H[i] >= max(H[i:])]
    room = (min(walls) - entry) / risk if walls else 10
    checks = [
        ("اندفاع الكسر", 25, part_of(hit["body"], 1.2, 0.8)),
        ("مساحة للهدف", 20, part_of(room, 2, 1.3)),
        ("رفض السيولة", 20, part_of(hit["reject"], 0.6, 0.4)),
        ("مكان الدخول", 15, 1 if pos <= 0.5 else 0.5 if pos <= 0.65 else 0),
        ("حجم الفجوة", 10, part_of(hit["gap"], 0.5, 0.25)),
        ("زخم الفريم الكبير", 10, ((e50[-1] > e50[-10]) + (e50[-1] > e200[-1])) / 2),
    ]
    score = round(sum(points * got for _, points, got in checks))
    return score, [n for n, _, g in checks if g == 1], [n for n, _, g in checks if g == 0], room

def plan_trade(entry, sl, d, score, room):  # بيحدد الهدف وطريقة التأمين حسب القوة
    grade = "قوية" if score >= 75 else "جيدة" if score >= 50 else "سريعة"
    rr = max(1.0, min(PLANS[grade]["rr"], room * 0.95))  # الهدف قبل الحيط
    if rr < 1.5:
        grade, rr = "سريعة", min(rr, PLANS["سريعة"]["rr"])
    p, risk = PLANS[grade], abs(entry - sl)
    return dict(grade=grade, score=score, rr=round(rr, 2), tp=round(entry + rr * risk * d, 5),
                be=p["be"], part=p["part"] if rr > p["be"] else 0, step=p["step"],
                stop=sl, secured=False, peak=0)

def px_(name, v):  # سعر الإشارة بعد مطابقته مع وسيطك
    return fmt(v * db["scale"].get(name, 1))

def finish(s, status, r, note, cur):
    if near(cur):
        note += " (كان في خبر قوي وقتها)"
    r = round(r, 2)
    s.update(status=status, r=r, note=note)
    head = {"win": "الإشارة سكّرت بربح", "loss": "الإشارة ضربت SL", "be": "الإشارة رجعت للدخول"}.get(status, "الإشارة انلغت")
    tg(f"{head} | {s['symbol']} {s['side']}\n{note}")

def secure(s, d, risk):  # تأمين الربح ورفع الوقف درجة درجة
    be, step = s.get("be", 0), s.get("step", 0)
    if not be or s["peak"] < be:
        return
    lock = int((s["peak"] - be) / step + 1e-9) * step if step else 0
    stop = s["entry"] + lock * risk * d
    first = not s["secured"]
    if not first and (stop - s["stop"]) * d <= risk * 1e-6:
        return
    s.update(secured=True, stop=round(stop, 5))
    name = s["symbol"]
    if first:
        half = "سكّر نص الصفقة و" if s["part"] else ""
        where = "للدخول" if not lock else "لـ"
        tg(f"أمّن ربحك | {name} {s['side']}\nوصل +{be:g}R: {half}انقل SL {where} {px_(name, stop)}")
    else:
        tg(f"ارفع الوقف | {name} {s['side']}\nSL الجديد {px_(name, stop)} (ضمنت +{lock:g}R عالباقي)")

def track(s, cur, bars):
    d, risk = s["d"], abs(s["entry"] - s["sl"])
    rr = s.get("rr", RR)
    for b in bars:
        s["last"] = b["time"]
        if not market_open(b["time"]):
            continue  # حركة وقت السوق مسكر ما بتنحسب
        hi, lo = b["high"], b["low"]
        worst, best, filled = (lo, hi, lo <= s["entry"]) if d == 1 else (hi, lo, hi >= s["entry"])
        if "cross" in s:
            filled = hi >= s["entry"] if s["cross"] == "up" else lo <= s["entry"]
        new = False
        if s["status"] == "pending":
            if filled:
                s["status"], new = "open", True
                tg(f"السعر وصل الدخول | {s['symbol']} {s['side']}\nدخول {px_(s['symbol'], s['entry'])} | SL {px_(s['symbol'], s['sl'])}")
            elif "cross" in s and (worst - s["sl"]) * d <= 0:
                return finish(s, "missed", 0, "ضرب SL قبل ما يوصل الدخول", cur)
            elif (best - s["entry"]) * d >= min(rr, 2) * risk:
                return finish(s, "missed", 0, "راح للهدف بدون ما يرجع للدخول", cur)
            elif s["last"] - s["created"] > s.get("ttl", 7200):
                return finish(s, "expired", 0, "ما تفعّلت بوقتها", cur)
            else:
                continue
        s["mae"] = round(max(s["mae"], (s["entry"] - worst) * d / risk), 2)
        if not new:
            s["peak"] = max(s.get("peak", 0), (best - s["entry"]) * d / risk)
            s["mfe"] = round(max(s["mfe"], s["peak"]), 2)
        stop = s.get("stop", s["sl"])
        part = s.get("part", 0) if s.get("secured") else 0  # النص اللي تسكّر
        # الوقف أول شي: إذا الشمعة لمست الاتنين منحسبها عالأسوأ
        if (worst - stop) * d <= 0:
            locked = (stop - s["entry"]) * d / risk
            r = round(part * s.get("be", 0) + (1 - part) * locked, 2)
            if r > 0:
                return finish(s, "win", r, "انضرب وقف التأمين وطلعت بربح", cur)
            if r == 0:
                return finish(s, "be", 0, "رجع للدخول، طلعت بلا خسارة", cur)
            note = ("انعكس فوراً: يمكن الاتجاه غلط أو سحب السيولة ما كان خالص" if s["mfe"] < 0.3 else
                    "تحرك شوي لصالحك وبعدين ضرب SL")
            return finish(s, "loss", r, note, cur)
        tps = s.get("tps", [])
        while not new and s.get("hit", 0) < len(tps) - 1 and (best - tps[s.get("hit", 0)]) * d >= 0:
            s["hit"] = s.get("hit", 0) + 1
            tg(f"وصل TP{s['hit']} | {s['symbol']} {s['side']}\n{px_(s['symbol'], tps[s['hit'] - 1])} (فيك تنقل SL للدخول)")
        if not new and (best - s["tp"]) * d >= 0:
            part = s.get("part", 0)
            return finish(s, "win", part * s.get("be", 0) + (1 - part) * rr, "وصل الهدف", cur)
        if not new:
            secure(s, d, risk)  # الوقف الجديد بينحسب من الشمعة الجاية

def klines(url, sym, tf, limit=500, since=0):
    q = urllib.parse.urlencode(dict(interval=tf, limit=limit))
    out = []
    for b in json.loads(get(f"{url}/{sym}/ohlc?{q}"))["bars"]:
        t = int(datetime.fromisoformat(b["openTime"].replace("Z", "+00:00")).timestamp())
        if t >= since:
            out.append(dict(time=t, open=float(b["open"]), high=float(b["high"]), low=float(b["low"]),
                            close=float(b["close"]), end=t + SECS[tf] - 0.001))
    return sorted(out, key=lambda b: b["time"])  # الموقع بيرجع الأحدث أولاً

def quotes():
    """آخر سعر لكل سوق بطلب واحد: {"GOLD": {"mid", "marketState", "stale", ...}}"""
    q = "&".join(f"symbols={sym}" for _, sym, _ in SYMBOLS.values())
    data = json.loads(get(f"{BQ}/latest?{q}"))
    if isinstance(data, list): data = {x["symbol"]: x for x in data}
    got = {name: data[sym] for name, (_, sym, _) in SYMBOLS.items() if sym in data}
    if not got: raise ValueError("رد غير متوقع من موقع الأسعار")
    return got

def tradable(q):  # الموقع نفسه بيقول إذا سوق هالرمز فاتح والسعر طازة
    return bool(q) and q.get("marketState") == "open" and not q.get("stale")

def missed_bars(url, sym, since):
    """الشمعات من آخر متابعة. الموقع بيحفظ 300 شمعة دقيقة، فإذا الانقطاع أطول مناخد فريم أكبر."""
    gap = time.time() + OFF[0] - since
    tf = "1m" if gap < 17000 else "5m" if gap < 80000 else "15m"
    return klines(url, sym, tf, limit=min(int(gap // SECS[tf]) + 3, 1000), since=since)

def sync_clock():  # فرق ساعة التلفون من ترويسة Date
    req = urllib.request.Request(f"{BQ}/latest?symbols=XAUUSD", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as r:
        OFF[0] = parsedate_to_datetime(r.headers["Date"]).timestamp() - time.time()

cache = {}
def candles(url, sym, tf):  # أول مرة 200 شمعة، بعدين بس الجديد (توفير إنترنت)
    old = cache.get((sym, tf), [])
    new = klines(url, sym, tf, limit=3 if old else 500)
    if old and new[0]["time"] > old[-1]["time"]:
        old, new = [], klines(url, sym, tf, limit=500)
    cache[sym, tf] = ([b for b in old if b["time"] < new[0]["time"]] + new)[-500:]
    return cache[sym, tf]

def closed(bars):
    c = [b for b in bars if b["end"] < time.time() + OFF[0]]
    return {k: [b[k] for b in c] for k in ("time", "open", "high", "low", "close")}

def open_candle_scan(name, url, sym, cur):
    """صفقة وحدة باليوم لكل سوق، من 9:35 لـ 11:00 نيويورك. الهدف 3 لواحد وبلا تأمين."""
    now = time.time() + OFF[0]
    t = datetime.fromtimestamp(now, NY)
    t0 = int(t.replace(hour=9, minute=30, second=0, microsecond=0).timestamp())
    if t.weekday() >= 5 or not t0 + 300 <= now < t0 + 5400:
        return False
    key = f"{name}:930:{t:%Y-%m-%d}"
    if near(cur) or any(s["key"] == key or (s["symbol"] == name and s["status"] == "open" and s.get("grade") != "AI") for s in db["signals"]):
        return False
    r = closed(candles(url, sym, "1m"))
    if not r["time"] or now - r["time"][-1] > 180:  # ما منلحق إشارة قديمة
        return False
    found = next(((d, h) for d in (1, -1) for h in [open_setup(r, d, t0)] if h), None)
    if not found:
        return False
    d, hit = found
    entry, sl, level = (round(hit[x], 5) for x in ("entry", "sl", "level"))
    risk = abs(entry - sl)
    if not risk:
        return False
    f = lambda v: px_(name, v)
    side = "شراء BUY" if d == 1 else "بيع SELL"
    s = dict(key=key, src=SOURCE_ID, when=datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), symbol=name, d=d, side=side, grade="شمعة 9:30",
             entry=entry, sl=sl, stop=sl, tp=round(entry + 3 * risk * d, 5), rr=3.0, be=0, part=0, step=0,
             secured=False, peak=0, session="New York", status="open", r=0, mfe=0, mae=0, note="", taken=False,
             created=int(now), last=hit["time"], ttl=0,
             reason=f"شمعة 9:30: كسر {'القمة' if d == 1 else 'القاع'} عند {f(level)} مع FVG، رجعة للفجوة وشمعة ابتلاعية")
    with lock:
        db["signals"].append(s)
    tg("\n".join([f"فرصة شمعة 9:30 | {name} {side}", f"دخول {f(entry)} | SL {f(sl)}",
                   f"TP {f(s['tp'])} (3 لواحد)", "مخاطرة مقترحة 1%", s["reason"]]))
    return True

def scan_once():
    if not market_open():  # لا إشارات ولا متابعة ولا إشعارات
        live["status"] = "متصل، السوق مسكر"
        return
    ingest_ai()
    ses, errors = session(), []
    ticks = quotes()
    for name, (url, sym, cur) in SYMBOLS.items():
        if not tradable(ticks.get(name)):
            errors.append(f"{name}: السوق مسكر أو السعر واقف")
            continue
        try:
            tf, htf, ttl = STRAT[name]
            m5, h1 = candles(url, sym, tf), candles(url, sym, htf)
            price = m5[-1]["close"]
            live["prices"][name] = {"bid": price}
            live["candles"][name] = [[b["open"], b["high"], b["low"], b["close"]] for b in m5[-60:]]
            active = [s for s in db["signals"] if s["symbol"] == name and s["status"] in ("pending", "open")]
            for s in active:
                bars = missed_bars(url, sym, s["last"] + 60)
                with lock:
                    track(s, cur, [b for b in bars if b["end"] < time.time() + OFF[0]])
            if open_candle_scan(name, url, sym, cur) or any(s.get("grade") != "AI" for s in active) or not ses or near(cur):
                continue
            d = trend(h1)
            bars = closed(m5)
            hit = setup(bars, d) if d else None
            if not hit:
                continue
            score, good, bad, room = rate(closed(h1), d, hit)
            if score < MIN_SCORE:
                continue
            entry, sl, pool, level = (round(hit[x], 5) for x in ("entry", "sl", "pool", "level"))
            key, now = f"{name}:{d}:{hit['time']}", int((time.time() + OFF[0]) // 60 * 60)  # ساعة السيرفر
            if (price - entry) * d <= 0 or entry == sl or any(s["key"] == key for s in db["signals"]):
                continue
            side = "شراء BUY" if d == 1 else "بيع SELL"
            f = lambda v: px_(name, v)
            plan = plan_trade(entry, sl, d, score, room)
            grade, info = plan["grade"], PLANS[plan["grade"]]
            life = int(ttl * info["ttl"])
            s = dict(plan, key=key, src=SOURCE_ID, when=datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), symbol=name, d=d, side=side,
                     entry=entry, sl=sl, session=ses, status="pending", r=0, mfe=0, mae=0, note="",
                     taken=False, created=now, last=now, ttl=life,
                     reason=f"اتجاه {htf} {'صاعد' if d == 1 else 'هابط'}، سحب سيولة عند {f(pool)}، كسر هيكل عند {f(level)}، دخول بنص الـFVG")
            with lock:
                db["signals"].append(s)
            risk = abs(entry - sl)
            msg = [f"فرصة {grade} {score}/100 | {name} {side}", f"دخول {f(entry)} | SL {f(sl)}"]
            if s["part"]:
                msg.append(f"TP1 {f(entry + s['be'] * risk * d)} سكّر النص | TP2 {f(s['tp'])}")
            else:
                msg.append(f"TP {f(s['tp'])}" + (" (دخول سريع، لا تطمع)" if grade == "سريعة" else ""))
            msg.append(f"مخاطرة مقترحة {info['risk']} | صالحة {life // 60} دقيقة")
            if good: msg.append("القوي: " + "، ".join(good))
            if bad: msg.append("الناقص: " + "، ".join(bad))
            tg("\n".join(msg))
        except Exception as e:
            errors.append(f"{name}: {e}")
    live["status"] = ("; ".join(errors) or "متصل") + (f"، جلسة {ses}" if ses else "، برّا أوقات الدخول") + \
        ("" if live["calendar"] else "، تنبيه: تقويم الأخبار مش محمّل")

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    def ar(t): return "\n".join(get_display(arabic_reshaper.reshape(l)) for l in str(t).split("\n"))
except ImportError:
    def ar(t): return str(t)

BG, CARD, GOLD, GREEN, RED, FG = "#131722", "#1e222d", "#d9a441", "#26a69a", "#ef5350", "#d1d4dc"
GRID, MUTED = "#2a2e39", "#787b86"
ST = {"pending": "ناطرة الدخول", "open": "مفتوحة", "win": "ربح", "loss": "خسارة", "be": "تعادل", "missed": "فاتت", "expired": "انتهت"}

def fmt(v): return round(v, 5 if v < 10 else 2)

def num(e):
    try: return float(e.get().replace(",", "."))
    except ValueError: return None

def goal_info():
    today = date.today()
    iso = today.isoformat()
    ms = sum(v for k, v in db["days"].items() if k.startswith(iso[:7]))
    d, left = today + timedelta(days=1 if iso in db["days"] else 0), 0
    while d.month == today.month:
        left += d.weekday() < 5
        d += timedelta(days=1)
    rest = max(0, db["goal"]["month"] - ms)
    return ms, sum(db["days"].values()), rest, left, rest / left if left else rest

STRAT = {"GOLD": ("1m", "15m", 1800), "NASDAQ": ("15m", "1h", 21600), "EURUSD": ("15m", "1h", 21600)}
SECS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
ZONES = (("Asia", 1200, 1440, "#7e57c2"), ("London", 120, 300, "#2962ff"), ("New York", 420, 660, "#ff9800"))
view = {"sym": "GOLD", "tf": "1m"}

def zone(ts):
    t = datetime.fromtimestamp(ts, NY)
    m = t.hour * 60 + t.minute
    if (t + timedelta(hours=4)).weekday() < 5:
        return next((z for z in ZONES if z[1] <= m < z[2]), None)

def ema(v, n):
    out = [v[0]]
    for x in v[1:]:
        out.append(out[-1] + 2 / (n + 1) * (x - out[-1]))
    return out

def trend(bars):  # هيكل السوق + متوسط 50 لازم يتفقوا
    c = closed(bars)
    d = bias(c)
    return d if (c["close"][-1] - ema(c["close"], 50)[-1]) * d > 0 else 0

def feed():  # سعر الشارت كل ثانية
    while True:
        if live.get("paused"):  # التطبيق بالخلفية: ما منصرف نت عالشاشة
            time.sleep(1); continue
        try:
            n, tf = view["sym"], view["tf"]
            url, sym, _ = SYMBOLS[n]
            bars = candles(url, sym, tf)
            live["chart"] = (n, tf, bars)
            live["prices"][n] = {"bid": bars[-1]["close"]}
            extra = next((t for t in SECS if (sym, t) not in cache), None)
            if extra: candles(url, sym, extra)
        except Exception as e:
            live["status"] = f"خطأ: {e}"
        time.sleep(1)

def worker():
    try:
        sync_clock()
    except Exception as e:
        print(e)
    while True:
        try:
            scan_once()
            save()
        except Exception as e:
            live["status"] = f"خطأ: {e}"
            print(live["status"])
        time.sleep(5)

