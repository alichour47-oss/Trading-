import os, time, engine as E, ai
ERR = os.path.join(E.HERE, "errors.log")
BE0 = {k: p["be"] for k, p in E.PLANS.items()}
STATUS = """v4. موجود: شارت ورسم، موسيقى، إشعارات، خدمة بالخلفية، تحليل Gemini، تنبيه أخبار، تعلّم من النتائج.
ناقص: الإنكليزي، الوضع الفاتح، بحث الأسواق، مؤشرات أكتر، تنبيهات أسعار، حاسبة، NewsAPI، Alpha Vantage.
لسا ما تجرّب على الموبايل: APK، اللمس، الإشعارات، الموسيقى، Gemini."""
def signals(): return ai.load(E.DB, {}).get("signals", [])
def done(): return [s for s in signals() if s.get("status") in ("win", "loss")]
def keys(s): return (f"{s['symbol']} {s.get('session')}", f"{s['symbol']} {s.get('grade')}")
def groups(d):
    g = {}
    for s in d:
        for k in keys(s): g.setdefault(k, []).append(s.get("r", 0))
    return g
def weak(s):
    g = groups(done())
    for k in keys(s):
        r = g.get(k, [])[-20:]
        if len(r) >= 10 and sum(r) < 0: return f"{k}: آخر {len(r)} صفقات {sum(r):+.1f}R"
def reason(s):
    m = s.get("mfe", 0)
    return "مشي لصالحك ورجع، التأمين تأخر" if m >= .6 else "راح عكسك دغري، اتجاه أو توقيت غلط" if m < .25 else "ما كمّل، الزخم ضعيف"
def tune():
    lost = [s for s in done() if s["status"] == "loss" and s.get("be", 1)][-20:]
    early = len(lost) >= 10 and sum(s.get("mfe", 0) >= .6 for s in lost) >= .4 * len(lost)
    for k, p in E.PLANS.items(): p["be"] = min(BE0[k], .6) if early else BE0[k]
    return "صرت أمّن أبكر (0.6R) لأنه خسارات كتير مشيت لصالحك ورجعت" if early else "التأمين متل ما هو"
def summary():
    d = done(); out = [f"تعلّم من {len(d)} صفقة مسكرة", tune()]
    for k, r in groups(d).items():
        state = "بدها 10 صفقات لنحكم" if len(r) < 10 else "ماشي حالها، ما منلمسها" if sum(r[-20:]) >= 0 else "ضعيفة، بحذّرك منها"
        out += ["", k, f"ربح {sum(x > 0 for x in r)} من {len(r)}، {state}"]
    return "\n".join(out + ["", "أسباب آخر الخسارات:"] + [f"{s['when']} {s['symbol']}\n{reason(s)}" for s in d if s["status"] == "loss"][-10:])
def tail(p, n=5000):
    if not os.path.exists(p): return "-"
    with open(p, encoding="utf-8-sig", errors="replace") as f: return f.read()[-n:]
def report():
    c = ai.load(ai.CFG, {})
    t = (f"# تقرير MIKA {time.strftime('%F %R')}\n## التطوير\n{STATUS}\n## الذكاء\nالنموذج: {c.get('model') or 'gemini-3.8-flash'} | مفتاح Gemini: {'محطوط' if ai.configured() else 'ناقص'}\n"
         f"## الاستراتيجية\nMIN_SCORE={E.MIN_SCORE}\nPLANS={E.PLANS}\n## الأداء والأسباب\n{summary()}\n## الأخطاء\n{tail(ERR)}\n## آخر التحليلات\n{tail(ai.MEM)}\n## الصفقات\n{tail(E.CSV)}\n")
    for p in (os.path.join(E.HERE, "report.md"), "/storage/emulated/0/Download/mika_report.md"):
        try:
            with open(p, "w", encoding="utf-8") as f: f.write(t)
        except OSError: pass
    return t
