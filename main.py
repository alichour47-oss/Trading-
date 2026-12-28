import os, json, glob, threading, time, textwrap, certifi
from datetime import datetime
os.environ["SSL_CERT_FILE"] = certifi.where()
import engine as E, ai, learn, arabic_reshaper
from bidi.algorithm import get_display
from kivy.app import App
from kivy.clock import Clock
from kivy.animation import Animation
from kivy.core.window import Window
from kivy.core.audio import SoundLoader
from kivy.core.text import Label as CoreLabel
from kivy.metrics import sp, dp
from kivy.utils import platform, get_color_from_hex as hx
from kivy.graphics import Color, Rectangle, RoundedRectangle, Line
from kivy.uix.widget import Widget
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.stencilview import StencilView
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import ScreenManager, Screen, SlideTransition

BG, CARD, ACC, UP, DN = map(hx, ("#080A14", "#111528", "#7654FF", "#00D69A", "#FF4565"))
FONT, SH, quotes = "DejaVuSans", os.path.join(E.HERE, "shapes.json"), {}
def ar(t): return "\n".join(get_display(arabic_reshaper.reshape(x)) for l in str(t).split("\n") for x in (textwrap.wrap(l, 44) or [""]))
def paint(w, color, r=14):
    with w.canvas.before:
        w.c = Color(*color); q = RoundedRectangle(pos=w.pos, size=w.size, radius=[dp(r)])
    w.bind(pos=lambda *_: setattr(q, "pos", w.pos), size=lambda *_: setattr(q, "size", w.size)); return w
def btn(t, f, color=CARD, **k):
    b = paint(Button(text=ar(t), font_name=FONT, background_normal="", background_down="", background_color=(0, 0, 0, 0), **k), color)
    b.bind(on_release=lambda *_: f()); return b
def tall(t, f, color=CARD): return btn(t, f, color, size_hint_y=None, height=dp(48))
def box(*w, h=None, v=False):
    b = BoxLayout(orientation="vertical" if v else "horizontal", spacing=dp(6))
    if h: b.size_hint_y, b.height = None, dp(h)
    for x in w: b.add_widget(x)
    return b
def stack(*w):
    b = box(*w, v=True); b.size_hint_y = None; b.height = b.minimum_height; b.bind(minimum_height=b.setter("height")); return b
def scroll(*w):
    s = ScrollView(); s.add_widget(stack(*w)); return s
def card(size=14):
    l = paint(Label(font_name=FONT, halign="right", size_hint_y=None, padding=(dp(14), dp(12)), font_size=sp(size)), CARD)
    l.bind(width=lambda w, v: setattr(w, "text_size", (v, None)), texture_size=lambda w, v: setattr(w, "height", v[1])); return l
def write(t, x, y, color=(.6, .65, .8, 1), back=False):
    l = CoreLabel(text=t, font_size=sp(10), font_name=FONT); l.refresh()
    if back: Color(*CARD[:3], .92); Rectangle(pos=(x - dp(3), y), size=(l.texture.size[0] + dp(6), l.texture.size[1]))
    Color(*color); Rectangle(texture=l.texture, pos=(x, y), size=l.texture.size)
class Clip(BoxLayout, StencilView): pass

class Chart(Widget):
    n, off, tool, sel, drag, ema, fresh = 70, 0, None, None, None, True, False
    def __init__(s):
        super().__init__(); s.bars, s.sig, s.shapes = [], [], ai.load(SH, {})
    def my(s): return s.shapes.setdefault(E.view["sym"], [])
    def keep(s):
        with open(SH, "w") as f: json.dump(s.shapes, f)
        s.draw()
    def draw(s):
        s.canvas.clear(); end = len(s.bars) - s.off; a = max(0, end - s.n); v = s.bars[a:end]
        with s.canvas:
            Color(*CARD); RoundedRectangle(pos=s.pos, size=s.size, radius=[dp(14)])
            if len(v) < 2: return write("Loading...", s.center_x, s.center_y)
            lv = [x for g in s.sig for x in [g["entry"], g.get("stop", g["sl"])] + E.targets(g)]
            lo, hi = min([b["low"] for b in v] + lv), max([b["high"] for b in v] + lv); mid, half = (hi + lo) / 2, max(hi - lo, (hi + lo) / 2 * .001) * .58; lo, hi = mid - half, mid + half  # سوق واقف ما يبين جبال
            t0, step, w, h = v[0]["time"], v[-1]["time"] - v[-2]["time"], s.width / (s.n + 9), s.height
            s.X = lambda t: s.x + (t - t0) / step * w
            s.Y = lambda p: s.y + (p - lo) / (hi - lo) * h
            s.T = lambda x: t0 + (x - s.x) / w * step
            s.P = lambda y: lo + (y - s.y) / h * (hi - lo)
            for k in range(1, 6):
                p = lo + (hi - lo) * k / 6; Color(1, 1, 1, .06); Line(points=[s.x, s.Y(p), s.right, s.Y(p)]); write(f"{E.fmt(p)}", s.right - dp(52), s.Y(p))
            for b in v:
                x = s.X(b["time"]) + w / 2; Color(*(UP if b["close"] >= b["open"] else DN))
                Line(points=[x, s.Y(b["low"]), x, s.Y(b["high"])])
                Rectangle(pos=(x - w * .35, s.Y(min(b["open"], b["close"]))), size=(w * .7, max(1, abs(s.Y(b["close"]) - s.Y(b["open"])))))
            if s.ema:
                for per, col in ((20, ACC), (50, (1, .75, .2, 1))):
                    m = E.ema([b["close"] for b in s.bars], per)[a:end]
                    Color(*col); Line(points=[c for b, val in zip(v, m) for c in (s.X(b["time"]) + w / 2, s.Y(val))], width=1.3)
            tags = []
            for g in s.sig:
                e, sl, tps = g["entry"], g.get("stop", g["sl"]), E.targets(g)
                x0 = max(s.x, min(s.X(g["created"]), s.x + s.width * .6))
                for far, col in ((sl, DN), (tps[-1], UP)):
                    Color(*col[:3], .13); Rectangle(pos=(x0, min(s.Y(e), s.Y(far))), size=(s.right - x0, abs(s.Y(e) - s.Y(far))))
                for name, p, col in [(ar("دخول"), e, ACC), ("SL", sl, DN)] + [(f"TP{i + 1}", t, UP) for i, t in enumerate(tps)]:
                    Color(*col); Line(points=[s.x, s.Y(p), s.right, s.Y(p)], width=1.2); tags.append((f"{E.fmt(p)}  {name}", s.Y(p) + 2, col))
            for i, (k, t1, p1, t2, p2) in enumerate(s.my()):
                x1, y1, x2, y2 = s.X(t1), s.Y(p1), s.X(t2), s.Y(p2); Color(*ACC)
                if k == "h": Line(points=[s.x, y1, s.right, y1], width=1.5); write(f"{E.fmt(p1)}", s.x + 6, y1, (1, 1, 1, 1))
                elif k == "t": Line(points=[x1, y1, x2, y2], width=1.5)
                elif k == "b":
                    Line(rectangle=(x1, y1, x2 - x1, y2 - y1)); Color(*ACC[:3], .18); Rectangle(pos=(min(x1, x2), min(y1, y2)), size=(abs(x2 - x1), abs(y2 - y1)))
                else:
                    for r in (0, .236, .382, .5, .618, .786, 1):
                        y = y2 + (y1 - y2) * r; Color(*ACC); Line(points=[x1, y, x2, y]); write(str(r), max(x1, x2) + 4, y - dp(6))
                if i == s.sel:
                    Color(1, .8, .2)
                    for x, y in ((x1, y1), (x2, y2)): Line(circle=(x, y, dp(8)), width=2)
            for text, y, col in tags: write(text, s.x + 8, y, col, True)
    def hit(s, q, x, y):
        k, t1, p1, t2, p2 = q; x1, y1, x2, y2 = s.X(t1), s.Y(p1), s.X(t2), s.Y(p2)
        if k == "h": return abs(y - y1) < dp(14)
        if k == "t":
            dx, dy = x2 - x1, y2 - y1; u = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / ((dx * dx + dy * dy) or 1)))
            return abs(x - x1 - u * dx) + abs(y - y1 - u * dy) < dp(18)
        return min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2)
    def on_touch_down(s, t):
        if not s.collide_point(*t.pos) or len(s.bars) < 2: return False
        s.last = s.start = t.pos; s.fresh = bool(s.tool)
        if s.tool:
            s.my().append([s.tool, s.T(t.x), s.P(t.y), s.T(t.x), s.P(t.y)]); s.sel, s.drag, s.tool = len(s.my()) - 1, 2, None
        else:
            q = s.my()[s.sel] if s.sel is not None and s.sel < len(s.my()) else None
            s.drag = next((j for j in (1, 2) if q and abs(t.x - s.X(q[2 * j - 1])) < dp(20) and abs(t.y - s.Y(q[2 * j])) < dp(20)), None)
            if not s.drag:
                s.sel = next((i for i, q in enumerate(s.my()) if s.hit(q, *t.pos)), None); s.drag = "pan" if s.sel is None else "move"
        s.draw(); return True
    def on_touch_move(s, t):
        if not s.drag: return False
        if s.drag == "pan":
            k = int((t.x - s.last[0]) / (s.width / s.n))
            if k: s.off = max(0, min(len(s.bars) - s.n, s.off + k)); s.last = t.pos
        elif s.drag == "move":
            q = s.my()[s.sel]; a, b = s.T(t.x) - s.T(s.last[0]), s.P(t.y) - s.P(s.last[1])
            q[1:] = [q[1] + a, q[2] + b, q[3] + a, q[4] + b]; s.last = t.pos
        else: s.my()[s.sel][2 * s.drag - 1:2 * s.drag + 1] = [s.T(t.x), s.P(t.y)]
        s.draw(); return True
    def on_touch_up(s, t):
        if not s.drag: return False
        if s.fresh and abs(t.x - s.start[0]) + abs(t.y - s.start[1]) < dp(8):
            s.my()[s.sel][3:] = [s.T(t.x + dp(110)), s.P(t.y + dp(70))]
        s.drag = None; s.keep(); return True
    def delete(s):
        if s.sel is not None and s.sel < len(s.my()): s.my().pop(s.sel); s.sel = None; s.keep()
    def zoom(s, k): s.n = max(20, min(200, int(s.n * k))); s.draw()

def prices():  # سعر كل الأسواق كل ثانية، بطلب واحد
    while True:
        if E.live.get("paused"):
            time.sleep(1); continue
        try:
            got = E.quotes()
            for n in E.SYMBOLS:
                q = got.get(n)
                quotes[n] = (q["mid"], q.get("dayDiffPercent") or 0) if q else None
                if q: E.live["prices"][n] = {"bid": q["mid"]}
            E.live["closed"] = [n for n in E.SYMBOLS if not E.tradable(got.get(n))]
            E.live["net_error"] = ""
        except Exception as ex:
            for n in E.SYMBOLS: quotes[n] = None
            E.live["net_error"] = E.why(ex)
        time.sleep(1)

SOURCE = {"AI": "الذكاء", "شمعة 9:30": "شمعة 9:30"}
DAYS = "الإثنين الثلاثاء الأربعاء الخميس الجمعة السبت الأحد".split()
def source(g): return SOURCE.get(g.get("grade"), "استراتيجيتك")

class Mika(App):
    title, snd, mt, busy = "MIKA Trade", None, 0, None
    born, pinged = 0, 0
    def build(s):
        Window.clearcolor = BG
        Window.softinput_mode = "below_target"
        sm = s.sm = ScreenManager(transition=SlideTransition(duration=.25)); nav = box(h=50); s.nav = {}
        def tab(name, title, w):
            x = Screen(name=name); x.add_widget(w); sm.add_widget(x); s.nav[name] = btn(title, lambda: s.go(name), font_size=sp(11)); nav.add_widget(s.nav[name])
        s.home, s.pos, s.journal = card(16), card(), card(12)
        tab("home", "الرئيسية", box(scroll(s.home, s.pos, s.journal), tall("جرّب الإشعار", s.test_note), tall("افتح الشارت", lambda: s.go("trade")), tall("حلّل بالذكاء", lambda: (s.go("trade"), s.analyze()), ACC), v=True))
        s.mk = {n: tall(n, lambda n=n: s.sym(n)) for n in E.SYMBOLS}
        s.src = card(11)
        tab("markets", "الأسواق", scroll(*s.mk.values(), s.src))
        c = s.chart = Chart(); clip = Clip(); clip.add_widget(c)
        s.head = Label(font_name=FONT, font_size=sp(19), bold=True, size_hint_y=None, height=dp(34))
        s.plan = Label(font_name=FONT, font_size=sp(13), color=(.75, .78, .9, 1), size_hint_y=None, height=dp(24))
        tfs = box(*[btn(t, lambda t=t: s.tf(t)) for t in ("1m", "5m", "15m", "1h", "4h")], btn("EMA", lambda: (setattr(c, "ema", not c.ema), c.draw())), btn("+", lambda: c.zoom(.8)), btn("−", lambda: c.zoom(1.25)), h=34)
        tools = box(*[btn(n, lambda k=k: setattr(c, "tool", k)) for k, n in (("h", "خط"), ("t", "ترند"), ("b", "مربع"), ("f", "فيبو"))], btn("امسح", c.delete, DN), h=44)
        tab("trade", "الشارت", box(s.head, s.plan, tfs, clip, tools, tall("حلّل بالذكاء وارسم الخطة", s.analyze, ACC), v=True))
        s.out = card()
        tab("analytics", "الذكاء", box(scroll(s.out), tall("حلّل بالذكاء", s.analyze, ACC), v=True))
        cf = ai.load(ai.CFG, {})
        model_sel, mbtns, model_lbl = {"v": cf.get("model") or ai.MODELS[0]}, {}, card(11)
        def pick_model(m):
            model_sel["v"] = m
            for k, b in mbtns.items(): b.c.rgba = ACC if k == m else CARD
            model_lbl.text = ar(f"المساعد المختار: {ai.SHORT.get(m, m)}\nإذا وقف أو خلص حدو بينط لغيرو لحالو")
        def model_row(names):
            for m, lbl in names: mbtns[m] = tall(lbl, lambda m=m: (pick_model(m), store()))
            return box(*[mbtns[m] for m, _ in names], h=48)
        gem_row = model_row(list(zip(ai.MODELS, ("3.8 Flash", "3.6 Flash", "Flash-Lite"))))
        groq_row = model_row(list(zip(ai.GROQ, ("GPT-OSS 120B", "Qwen 3.8", "GPT-OSS 20B"))))
        pick_model(model_sel["v"])
        model_title, groq_title = card(11), card(11)
        model_title.text = ar("اختار المساعد (بيفحص الإشارات وزر التحليل). التحليل التلقائي بيمشي على Flash-Lite\nمن Gemini")
        groq_title.text = ar("من Groq")
        saved = {p: ai.keys(cf, p) for p in ("gemini", "groq")}
        keys_box, keys_title = stack(), card(11)
        def refresh_keys():
            keys_box.clear_widgets()
            keys_title.text = ar(f"المفاتيح المحفوظة: {sum(map(len, saved.values()))}\n(إذا واحد خلص حدو بينتقل لغيرو)" if any(saved.values()) else "ما في ولا مفتاح ذكاء محفوظ\nلصق المفتاح تحت واكبس إضافة")
            for prov, name in (("gemini", "Gemini"), ("groq", "Groq")):
                for idx, k in enumerate(saved[prov]):
                    row = card(11); row.text = ar(f"{name} {idx + 1}: ····{k[-4:]}")
                    rm = btn("حذف", (lambda p=prov, i=idx: (saved[p].pop(i), refresh_keys(), store())), DN, size_hint_x=None, width=dp(64), size_hint_y=None, height=dp(44))
                    keys_box.add_widget(box(row, rm, h=44))
        def add_key():
            # كذا مفتاح بلصقة وحدة، ونوعه بيبان من أوله
            vals = new_key_in.text.replace("gsk_", " gsk_").replace("AIza", " AIza").replace(",", " ").split()
            for v in vals:
                p = "groq" if v.startswith("gsk_") else "gemini"
                if v not in saved[p]: saved[p].append(v)
            if vals:
                new_key_in.text = ""; refresh_keys(); store()
        new_key_in = TextInput(hint_text=ar("لصق مفتاح Gemini أو Groq"), font_name=FONT, padding=[dp(12), dp(13)], multiline=False, password=True, size_hint_y=None, height=dp(46), background_normal="", background_active="", background_color=CARD, foreground_color=(1, 1, 1, 1))
        new_key_in.bind(focus=lambda w, on: None if on else add_key())  # كبس برّا الخانة = حفظ
        add_row = box(new_key_in, btn("إضافة", add_key, ACC, size_hint_x=None, width=dp(72), size_hint_y=None, height=dp(46)), h=46)
        refresh_keys()
        f = {"finnhub": TextInput(text=cf.get("finnhub", ""), hint_text="finnhub", padding=[dp(12), dp(13)], multiline=False, password=True, size_hint_y=None, height=dp(46), background_normal="", background_active="", background_color=CARD, foreground_color=(1, 1, 1, 1))}
        def store():
            ai.save_cfg({**{k: v.text.strip() for k, v in f.items()}, "model": model_sel["v"], "gemini_keys": saved["gemini"], "groq_keys": saved["groq"]})
        fh_title = card(11); fh_title.text = ar("مفتاح finnhub (اختياري، مش مفتاح ذكاء)")
        s.songs, s.cal, s.now = stack(), card(12), card(12)
        s.now.text = ar("الموسيقى واقفة")
        tab("more", "المزيد", scroll(tall("حمّل موسيقى الموبايل", s.music, ACC), s.now, tall("وقّف الموسيقى", s.hush), s.songs, s.cal, model_title, gem_row, groq_title, groq_row, model_lbl, keys_title, keys_box, add_row, fh_title, f["finnhub"], tall("حفظ المفاتيح", lambda: (add_key(), store())), tall("طفّي كل شي واطلع", s.quit_all, DN)))
        root = FloatLayout(); main = box(sm, nav, v=True); main.padding = dp(8); root.add_widget(main)
        splash = paint(FloatLayout(), BG, 0)
        mark = Image(source=os.path.join(E.SRC, "icon.png"), size_hint=(None, None), size=(dp(108), dp(108)), pos_hint={"center_x": .5, "center_y": .58}, opacity=0)
        name = Label(text="MIKA Trade", font_name=FONT, font_size=sp(26), bold=True, color=ACC, size_hint=(None, None), size=(dp(220), dp(30)), pos_hint={"center_x": .5, "center_y": .42}, opacity=0)
        splash.add_widget(mark); splash.add_widget(name); root.add_widget(splash)
        a = (Animation(opacity=1, size=(dp(108), dp(108)), d=.5) + Animation(d=.5) + Animation(opacity=0, d=.35))
        a.bind(on_complete=lambda *_: root.remove_widget(splash)); mark.size = (dp(72), dp(72)); a.start(mark)
        (Animation(opacity=1, d=.5, t="out_quad") + Animation(d=.5) + Animation(opacity=0, d=.35)).start(name)
        s.go("home"); return root
    def go(s, n):
        s.sm.current = n
        for k, b in s.nav.items(): b.c.rgba = ACC if k == n else CARD
        Clock.schedule_once(s.tick, .3)
    def sym(s, n): E.view["sym"] = n; s.reset(); s.go("trade")
    def tf(s, t): E.view["tf"] = t; s.reset()
    def reset(s):
        c, sym, tf = s.chart, E.view["sym"], E.view["tf"]
        c.off, c.sel, c.bars = 0, None, E.cache.get((E.SYMBOLS[sym][1], tf), [])  # يلي محمّل من قبل بيبين دغري
        s.title_line(sym, c.bars); s.refresh_plan(); c.draw()
    def title_line(s, sym, bars):
        state = (E.session() or "") if E.market_open() else ar("السوق مسكر")
        s.head.text = f"{sym}  {E.fmt(bars[-1]['close']) if bars else '...'}  {state}"
    def refresh_plan(s):
        c, sym = s.chart, E.view["sym"]
        g = E.shown_plan(sym)
        c.sig = [g] if g else []
        price = c.bars[-1]["close"] if c.bars else None
        last = E.read_json(E.AIP).get(sym)
        if s.busy == sym: text = "الذكاء عم يحلّل..."
        elif g: text = f"{source(g)} · {'شراء' if g['d'] == 1 else 'بيع'} · " + (E.progress(g, price) if E.market_open() else "السوق مسكر") + (f"\nالذكاء: {g['verdict']}" if g.get("verdict") else "")
        elif last and last["decision"] == "wait" and time.time() - last["created"] < 3600: text = "الذكاء: انتظر، ما في دخول هلق"
        else: text = "ما في خطة على هالسوق" if E.market_open() else "السوق مسكر، ما في إشارات"
        s.plan.text = ar(text)
    def chart_tick(s, *_):
        c, d = s.chart, E.live.get("chart")
        if d and d[:2] == (E.view["sym"], E.view["tf"]) and not c.drag and d[2] is not c.bars:
            c.bars = d[2]; s.title_line(d[0], d[2]); s.refresh_plan(); c.draw()
    def test_note(s):  # بيطلب من الخدمة (مش من الشاشة) تبعت إشعار: هيك منتأكد إنها هي شغّالة
        open(E.PING, "w").close()
        s.pinged = time.time()
        s.service("start")  # إذا التلفون كان موقّفها منرجّعها
        s.tick()
    def watch(s):  # سطر حالة المراقبة بالرئيسية
        beat, now = E.read_json(E.ALIVE), time.time()
        if now - beat.get("ts", 0) < 60:
            lines = ["المراقبة بالخلفية: شغّالة"]
            if not beat.get("allowed", True): lines.append("الإشعارات مطفية! افتح إعدادات التلفون، التطبيقات، MIKA Trade، الإشعارات، وشغّلها كلها")
            if beat.get("error"): lines.append(f"خطأ بالإشعارات: {beat['error']}")
            if E.market_open() and not beat.get("status", "متصل").startswith("متصل"): lines.append(beat["status"][:160])
        elif now - s.born < 25: lines = ["المراقبة بالخلفية: عم تشتغل..."]
        else: lines = ["المراقبة بالخلفية مش عم ترد! سكّر التطبيق وافتحو من جديد"]
        if E.market_open() and not E.session():
            t = E.next_session()
            lines.append(f"برّا أوقات الدخول، فطبيعي ما يوصلك إشعار صفقة.\nبتبلّش {DAYS[t.weekday()]} الساعة {t:%H:%M}")
        if s.pinged:
            if not os.path.exists(E.PING): lines.append("إشعار التجربة انبعت. إذا ما وصلك، في شي بالتلفون عم يمنعو")
            elif now - s.pinged > 10: lines.append("الخدمة ما ردّت على التجربة")
            else: lines.append("عم ابعت إشعار تجربة...")
            if now - s.pinged > 60: s.pinged = 0
        return "\n".join(lines)
    def on_start(s):
        s.born = time.time()
        if platform == "android":
            from android.permissions import request_permissions
            request_permissions(["android.permission.POST_NOTIFICATIONS"], lambda *_: s.service("start"))
        for fn in (E.feed, E.news_loop, prices): threading.Thread(target=fn, daemon=True).start()
        Clock.schedule_interval(s.tick, 1)
        Clock.schedule_interval(s.chart_tick, .4)
    def tick(s, *_):
        sig = E.load_signals()
        openp = [g for g in sig if g.get("status") in ("open", "pending")]
        closed = [g for g in sig if g.get("status") in ("win", "loss", "be")]
        if E.market_open():
            state = "السوق مفتوح" + (f" · جلسة {E.session()}" if E.session() else "")
        else:
            t = E.next_open()
            state = f"السوق مسكر\nبيفتح {DAYS[t.weekday()]} {t:%H:%M} بتوقيت بيروت\nلحد وقتها ما في إشارات"
        ready = "في مفتاح ذكاء محفوظ" if ai.configured() else "ما في مفتاح ذكاء: حطه من المزيد"
        hunted = E.read_json(E.HUNT)
        checked = hunted.get("last", {})
        auto = "الذكاء بيحلّل لحالو بجلسات لندن ونيويورك" + "".join(f"\n{n} {checked[n][0]}: {checked[n][1]}" for n in E.SYMBOLS if n in checked)
        if hunted.get("error") and E.market_open() and E.session(): auto += f"\nآخر فحص ما مشي، رح يعيد لحالو: {hunted['error']}"
        s.home.text = ar(f"{state}\n{s.watch()}\n{ready}\n{auto}")
        def price(g): return E.live["prices"].get(g["symbol"], {}).get("bid") or (quotes.get(g["symbol"]) or [None])[0]
        s.pos.text = ar("إشارات شغّالة\n" + ("\n\n".join(
            f"{g['symbol']} · {'شراء' if g['d'] == 1 else 'بيع'} · {source(g)}\nدخول {E.fmt(g['entry'])} | SL {E.fmt(g.get('stop', g['sl']))}\n"
            + " | ".join(f"TP{i + 1} {E.fmt(t)}" for i, t in enumerate(E.targets(g))) + "\n" + (E.progress(g, price(g)) if E.market_open() else "السوق مسكر") + (f"\nالذكاء: {g['verdict']}" if g.get("verdict") else "")
            for g in openp) or "ما في إشارة هلق"))
        s.journal.text = ar("آخر الإشارات يلي خلصت\n" + ("\n".join(
            f"{g['when'][5:]} {g['symbol']} {'شراء' if g['d'] == 1 else 'بيع'}: {E.ST[g['status']]}" for g in closed[::-1][:8]) or "لسا ما في"))
        if os.path.exists(ai.MEM) and os.path.getmtime(ai.MEM) != s.mt:
            s.mt = os.path.getmtime(ai.MEM); parts = [x.strip() for x in learn.tail(ai.MEM, 6000).split("\n## ") if x.strip()]
            s.out.text = ar("\n\n".join(x.removeprefix("## ") for x in parts[-3:][::-1]))
        soon = "\n".join(f"{e['date'][5:16]} {e['country']} {e['title']}" for e in E.live["calendar"] if e["impact"] == "High" and e["ts"] > time.time())
        s.cal.text = ar("أخبار اقتصادية قوية جاية\n" + (soon[:500] or ("ما في أخبار قوية باقية هالأسبوع" if E.live["calendar"] else "لسا ما تحمّل التقويم")))
        for n, b in s.mk.items():
            q = quotes.get(n); b.text = ar(f"{n}    {E.fmt(q[0])}    {q[1]:+.2f}%" if q else f"{n}    غير متوفر"); b.color = (UP if q[1] >= 0 else DN) if q else (1, 1, 1, .5)
        err = E.live.get("net_error")
        shut = E.live.get("closed") if E.market_open() else None
        s.src.text = ar("المصدر: biquote (أسعار MT5): XAUUSD و USTEC و EURUSD" + (f"\nمسكر أو واقف هلق: {' '.join(shut)}" if shut else "") + (f"\nسبب الخطأ: {err}" if err else ""))
        c = s.chart
        s.chart_tick(); s.refresh_plan()
        if not c.drag: c.draw()
    def analyze(s):
        if s.busy: return
        sym = s.busy = E.view["sym"]
        s.out.text = ar(f"عم حلّل {sym}..."); s.refresh_plan()
        def work():
            a = ai.ask(f"حلل {sym}", sym, plan=True)
            def done(*_):
                s.busy = None; s.out.text = ar(a); s.refresh_plan(); s.chart.draw()
                s.go("trade" if a.startswith(("القرار: شراء", "القرار: بيع")) else "analytics")  # خطة: عالشارت، غيرها: السبب
            Clock.schedule_once(done)
        threading.Thread(target=work, daemon=True).start()
    def music(s):
        def fill(*_):
            s.songs.clear_widgets()
            found = [p for d in ("Music", "Download") for p in glob.glob(f"/storage/emulated/0/{d}/**/*.*", recursive=True) if p.lower().endswith((".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wav"))]
            for p in sorted(found, key=os.path.getmtime, reverse=True)[:60]: s.songs.add_widget(tall(os.path.basename(p)[:30], lambda p=p: s.play(p)))
            if not found: s.songs.add_widget(tall("ما لقيت أغاني بمجلد Music أو Download", fill))
        if platform == "android":
            from android.permissions import request_permissions
            request_permissions(["android.permission.READ_MEDIA_AUDIO", "android.permission.READ_EXTERNAL_STORAGE"], lambda *_: Clock.schedule_once(fill))
        else: fill()
    def play(s, p):
        s.hush()
        try:
            if platform == "android":  # مشغّل Kivy هون ما بيعرف غير wav
                from jnius import autoclass
                m = autoclass("android.media.MediaPlayer")()
                m.setDataSource(p); m.setLooping(True); m.prepare(); m.start()
            else:
                m = SoundLoader.load(p); m.loop = True; m.play()
            s.snd = m; s.now.text = ar(f"عم يشتغل: {os.path.basename(p)}")
        except Exception as ex:
            s.now.text = ar(f"ما اشتغل الملف: {os.path.basename(p)}\n{ex}")
    def hush(s):
        m, s.snd = s.snd, None
        if m:
            m.stop()
            if platform == "android": m.release()
        s.now.text = ar("الموسيقى واقفة")
    def service(s, op):
        if platform == "android":
            from jnius import autoclass
            S, act = autoclass("org.mika.mika.ServiceMonitor"), autoclass("org.kivy.android.PythonActivity").mActivity
            S.start(act, "") if op == "start" else S.stop(act)
    def quit_all(s): s.hush(); s.service("stop"); s.stop()
    def on_pause(s):
        E.live["paused"] = True
        return True
    def on_resume(s):
        E.live["paused"] = False
        s.service("start")  # إذا التلفون وقّف المراقبة وإنت برّا، منرجّعها
Mika().run()
