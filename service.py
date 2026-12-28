import json, os, re, threading, time, certifi
os.environ["SSL_CERT_FILE"] = certifi.where()
import engine as E, ai, learn
from jnius import autoclass as J
S, Str = J("org.kivy.android.PythonService").mService, J("java.lang.String")
NM = S.getSystemService("notification")
# صوت إشعار مريح وخاص بالتطبيق (res/raw/mika_chime.wav)، بس لصوت التنبيهات الحقيقية (صفقة/خبر/رأي الذكاء)
# channel id جديد (signals2) عشان حتى يلي مركّب نسخة قديمة ياخد الصوت الجديد (الصوت ما بينضبط بعد إنشاء القناة)
AA = J("android.media.AudioAttributes")
SND = J("android.net.Uri").parse(f"android.resource://{S.getPackageName()}/raw/mika_chime")
ATT = J("android.media.AudioAttributes$Builder")().setUsage(AA.USAGE_NOTIFICATION).setContentType(AA.CONTENT_TYPE_SONIFICATION).build()
for cid, imp, snd in (("signals2", 4, True), ("live", 2, False)):
    ch = J("android.app.NotificationChannel")(cid, Str("MIKA " + cid), imp)
    if snd: ch.setSound(SND, ATT)
    NM.createNotificationChannel(ch)
ICON = J("android.graphics.BitmapFactory").decodeResource(S.getResources(), S.getApplicationInfo().icon)
PIP = {"GOLD": .1, "EURUSD": .0001}
KEYS = ("fed", "powell", "rate", "inflation", "cpi", "nfp", "payroll", "jobs", "war", "tariff", "gold", "nasdaq", "ecb")
def notify(text, title, nid=None, pct=None):
    i = S.getPackageManager().getLaunchIntentForPackage(S.getPackageName())
    b = J("android.app.Notification$Builder")(S, "signals2" if pct is None else "live")
    b.setSmallIcon(S.getApplicationInfo().icon); b.setLargeIcon(ICON); b.setColor(0xFF7654FF - (1 << 32))
    b.setContentTitle(Str(title)); b.setContentText(Str(text))
    b.setContentIntent(J("android.app.PendingIntent").getActivity(S, 0, i, 67108864))
    if pct is None:
        b.setStyle(J("android.app.Notification$BigTextStyle")().bigText(Str(text))); b.setAutoCancel(True)
    else:
        b.setProgress(100, pct, False); b.setOngoing(True); b.setOnlyAlertOnce(True)
    try: NM.notify(nid or int(time.time() * 10) % 1000000 + 200000, b.build())
    except Exception as ex:  # ما منوقّع الخيط، والسبب بيبين بالتطبيق
        E.live["notify_error"] = E.why(ex)[:120]
        print("notify:", ex)
def opinion(q, title):
    r = ai.run(q, sym="GOLD", model=ai.LITE, also=("NASDAQ",))
    if r["ok"]: notify(r["text"], title)  # الأخطاء ما بتنبعت كإشعار
def vet(s):  # رأي الذكاء بإشارة الاستراتيجية: بينكتب عليها وبيوصلك إشعار
    try: label, reason = ai.vet(s)
    except Exception as ex:
        print("vet:", ex); return
    with E.lock: s["verdict"] = label
    notify(f"{label}\n{reason}", f"رأي الذكاء · {s['symbol']}")
def tg(t):
    head, _, body = t.partition("\n")
    new = head.startswith("فرصة")
    if new and E.db["signals"]:
        why = learn.weak(E.db["signals"][-1])
        if why: body = f"تحذير: ما بنصح فيها، {why}\n{body}"
    notify(body or head, head)
    if new and ai.configured() and E.db["signals"]:
        threading.Thread(target=vet, args=(E.db["signals"][-1],), daemon=True).start()
def live():
    shown = set()
    while True:
        cur = set()
        for s in [x for x in E.db["signals"] if x.get("status") == "open" and E.market_open()]:
            nid = abs(hash(s["key"])) % 100000 + 1000; cur.add(nid)
            try:
                sym, d, e = s["symbol"], s["d"], s["entry"]; url, code, _ = E.SYMBOLS[sym]
                p = E.klines(url, code, "1m", limit=1)[-1]["close"]; m = max(0, int(time.time() - s["created"])) // 60
                pct = int(max(0, min(100, 100 * (p - e) / ((s["tp"] - e) or 1))))
                notify(f"{E.px_(sym, p)}   {(p - e) * d / PIP.get(sym, 1):+.1f} {'pips' if sym in PIP else 'points'} · {pct}% للهدف\nدخول {E.px_(sym, e)} | SL {E.px_(sym, s['stop'])} | TP {E.px_(sym, s['tp'])}",
                       f"{sym} {'BUY' if d == 1 else 'SELL'} · LIVE {m // 60}h {m % 60}m", nid, pct)
            except Exception as ex: print(ex)
        for nid in shown - cur: NM.cancel(nid)
        shown = cur; time.sleep(20)
def news():
    seen, last_ai = None, 0
    while True:
        # أخبار أسهم الشركات (NASDAQ: XYZ) مش أخبار الذهب ولا المؤشر
        titles = [n["title"] for n in E.live["news"] if not re.search(r"\b(NASDAQ|NYSE|TSX|ASX|OTC)\s*:", n["title"])]
        if titles:
            fresh = [x for x in titles if seen is not None and x not in seen and any(k in x.lower() for k in KEYS)]
            seen = (seen or set()) | set(titles)
            if fresh:
                body = "\n".join(fresh[:3])
                if E.market_open() and ai.configured() and time.time() - last_ai > 3600:
                    last_ai = time.time()
                    opinion("خبر جديد، قيّم تأثيره (جيد أو سيئ ولمين) على الذهب وناسداك: " + body, "تحليل الخبر")
        time.sleep(600 if seen else 30)
def busy(sym):  # في إشارة أو خطة شغّالة على هالسوق
    g = E.shown_plan(sym)
    return bool(g and g["status"] in ("pending", "open")) or any(s["symbol"] == sym and s["status"] in ("pending", "open") for s in E.db["signals"])
def keep(st):
    tmp = E.HUNT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, E.HUNT)
def hunt(st, retry):
    """جولة تحليل تلقائي: تقرير بأول الجلسة، وبعدها كل ربع ساعة وما بينبّه إلا إذا في فرصة واضحة."""
    ses = E.session()
    if not (ses and E.market_open() and ai.configured()): return
    now = time.time() + E.OFF[0]
    slot, day, ticks = int(now // 900), time.strftime("%F", time.gmtime(now)), E.quotes()
    for sym in E.SYMBOLS:
        tag = f"{day} {ses} {sym}"
        first = tag not in st.setdefault("report", [])
        free = not busy(sym) and not E.near(E.SYMBOLS[sym][2])
        if not E.tradable(ticks.get(sym)) or not (first or free) or st.setdefault("slot", {}).get(sym) == slot or time.time() < retry.get(sym, 0):
            continue
        r = ai.run(f"تحليل {'بداية' if first else 'خلال'} جلسة {ses} لـ {sym}", sym, plan=free, model=ai.LITE, auto=True)
        clock = E.datetime.now(E.TZ).strftime("%H:%M")
        if not r["ok"]:  # خطأ مؤقت: منعيد بعد 3 دقايق بلا إشعار، والسبب بيبين بالرئيسية
            retry[sym], st["error"] = time.time() + 180, f"{clock} {r['text'][:160]}"
            keep(st)
            continue
        st.pop("error", None)
        st["slot"][sym] = slot
        p, result = r["plan"], "انتظر"
        if p:
            s = E.ai_signal(sym, p)
            when = "دخول فوري بالسعر الحالي" if s["status"] == "open" else "ناطر السعر يوصل الدخول وبنبهك"
            notify(f"{r['text']}\n{when}\nإشارة بس، ما انفتحت صفقة بحسابك", f"فرصة من الذكاء · {sym}")
            result = f"{'شراء' if p['decision'] == 'buy' else 'بيع'} {p['confidence']}/10"
        elif first:
            notify(r["text"], f"{sym} · جلسة {ses}")
        if first: st["report"] = st["report"][-30:] + [tag]
        st.setdefault("last", {})[sym] = [clock, result if free else "في إشارة شغّالة"]
        keep(st)
def hunter():
    st, retry = E.read_json(E.HUNT), {}
    while True:
        try: hunt(st, retry)
        except Exception as ex: print("hunt:", ex)
        time.sleep(20)
def heart():  # نبضة للتطبيق كل 15 ثانية، وإشعار التجربة لما ينطلب
    beat = 0
    while True:
        try:
            if os.path.exists(E.PING):
                os.remove(E.PING)
                notify("إذا شايف هالإشعار، التنبيهات شغّالة تمام", "تجربة MIKA Trade")
                beat = 0
            if time.time() - beat >= 15:
                allowed = True
                try:
                    ch = NM.getNotificationChannel("signals2")
                    allowed = bool(NM.areNotificationsEnabled()) and (ch is None or ch.getImportance() > 0)
                except Exception as ex: print("notify check:", ex)
                tmp = E.ALIVE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({"ts": time.time(), "allowed": allowed, "status": E.live.get("status", ""), "error": E.live.get("notify_error", "")}, f, ensure_ascii=False)
                os.replace(tmp, E.ALIVE)
                beat = time.time()
        except Exception as ex: print("heart:", ex)
        time.sleep(2)
def keeper():
    last, n = "", 0
    while True:
        try:
            learn.tune(); st = E.live["status"]
            if st != last and not st.startswith(("متصل", "عم")):
                last = st
                with open(learn.ERR, "a", encoding="utf-8") as f: f.write(f"{time.strftime('%F %R')} {st}\n")
        except Exception as ex: print(ex)
        n += 1; time.sleep(60)
if __name__ == "__main__":
    E.tg = tg
    try:  # بدون هيدا بينام التلفون لما تطفي الشاشة وبتتأخر المراقبة
        wake = S.getSystemService("power").newWakeLock(1, "mika:monitor")  # 1 = PARTIAL_WAKE_LOCK
        wake.acquire()
    except Exception as ex: print("wakelock:", ex)
    learn.tune()
    for fn in (E.news_loop, news, live, keeper, hunter, heart): threading.Thread(target=fn, daemon=True).start()
    E.worker()
