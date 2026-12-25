import os, threading, time, certifi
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
    NM.notify(nid or int(time.time() * 10) % 1000000 + 200000, b.build())
def opinion(q, title): notify(ai.ask(q), title)
def tg(t):
    head, _, body = t.partition("\n")
    new = head.startswith("فرصة")
    if new and E.db["signals"]:
        why = learn.weak(E.db["signals"][-1])
        if why: body = f"تحذير: ما بنصح فيها، {why}\n{body}"
    notify(body or head, head)
    if new and ai.configured():
        threading.Thread(target=opinion, args=(t, "رأي الذكاء"), daemon=True).start()
def live():
    shown = set()
    while True:
        cur = set()
        for s in [x for x in E.db["signals"] if x.get("status") == "open"]:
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
        titles = [n["title"] for n in E.live["news"]]
        if titles:
            fresh = [x for x in titles if seen is not None and x not in seen and any(k in x.lower() for k in KEYS)]
            seen = (seen or set()) | set(titles)
            if fresh:
                body = "\n".join(fresh[:3]); notify(body, "خبر مهم")
                if ai.configured() and time.time() - last_ai > 3600:
                    last_ai = time.time()
                    opinion("خبر جديد، قيّم تأثيره (جيد أو سيئ ولمين) على الذهب وناسداك: " + body, "تحليل الخبر")
        time.sleep(600 if seen else 30)
def sessions():
    last = None
    while True:
        try:
            now = E.session()
            if now and now != last and ai.configured():
                for sym in E.SYMBOLS: notify(ai.ask(f"تحليل بداية جلسة {now} لـ {sym}", sym), f"{sym} · {now}")
                last = now
        except Exception as ex: print(ex)
        time.sleep(60)
def keeper():
    last, n = "", 0
    while True:
        try:
            learn.tune(); st = E.live["status"]
            if st != last and not st.startswith(("متصل", "عم")):
                last = st
                with open(learn.ERR, "a", encoding="utf-8") as f: f.write(f"{time.strftime('%F %R')} {st}\n")
            if n % 10 == 0: learn.report()
        except Exception as ex: print(ex)
        n += 1; time.sleep(60)
if __name__ == "__main__":
    E.tg = tg
    learn.tune()
    for fn in (E.news_loop, news, live, keeper, sessions): threading.Thread(target=fn, daemon=True).start()
    E.worker()
