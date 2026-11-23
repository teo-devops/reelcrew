"""Plantilla reelkit «llm-agent-harness»: LLM -> Agent -> Harness. Un panel por bloque (1/3, 2/3, 3/3).

Cada panel es una función (self, c, t, a): self = Scene (self.cue[nombre] = segundo del cue,
self.tb = inicio de cada bloque), c = contexto cairo en coordenadas del panel (1080 de ancho,
contenido entre y≈300 y y≈790), a = opacidad del panel. Usa las primitivas de kit.gfx.
"""
# ruff: noqa: E701, E702, F403, F405
import math

from studio.gfx.scene import *

def p_llm(self, c, t, a):
    cu = self.cue
    tt = t - self.tb[0]
    text(c, "ENTRA TEXTO  ·  SALE TEXTO", 540, 352, F_MONO, 23, MUTED, a, bold=True, track=2)
    # tarjeta de entrada
    pin = ease_out(prog(t, self.tb[0], 0.2))
    x, y, w, h = 50, 420, 270, 230
    rrect(c, x, y, w, h, 22); rgba(c, CARD, 0.9 * a * pin); c.fill_preserve(); rgba(c, WHITE, 0.25 * a * pin); c.set_line_width(2); c.stroke()
    text(c, "PREGUNTA", x + 24, y + 34, F_MONO, 20, MUTED, a * pin, align="l", bold=True, track=1)
    rv = 0.35 + 0.65 * clamp((t - cu.get("llm_ask", self.tb[0] + 9)) / 0.6)
    rv = max(rv, clamp(tt / 1.2) * 0.6)
    text_lines(c, x + 24, y + 70, w - 48, 5, WHITE, a * pin, reveal=rv)
    # caja LLM
    bx, by, bw, bh = 400, 400, 280, 270
    pb = back_out(prog(t, self.tb[0] + 0.08, 0.22))
    c.save(); c.translate(bx + bw / 2, by + bh / 2); s = 0.7 + 0.3 * pb; c.scale(s, s); c.translate(-(bx + bw / 2), -(by + bh / 2))
    pulse = 0.75 + 0.25 * math.sin(tt * 5.0)
    glow_box(c, bx, by, bw, bh, 30, CYAN, a * clamp(pb * 1.5), glow=1.6 * pulse)
    text(c, "LLM", bx + bw / 2, by + 112, F_BLACK, 78, CYAN, a * clamp(pb * 1.5))
    text(c, "modelo de lenguaje", bx + bw / 2, by + 178, F_BOLD, 24, MUTED, a * clamp(pb * 1.5), bold=True)
    # neuronas
    for i in range(7):
        ang = tt * 1.4 + i * 2 * math.pi / 7
        dot(c, bx + bw / 2 + 95 * math.cos(ang) * 0.9, by + 228 + 12 * math.sin(ang), 3.5, CYAN, 0.6 * a * clamp(pb))
    c.restore()
    # flujo de texto: entrada -> LLM -> salida (solo flechas internas)
    fa = a * ease_out(prog(t, self.tb[0] + 0.25, 0.2))
    arrow(c, 330, 535, 390, 535, WHITE, fa * 0.7, lw=4, head=13)
    arrow(c, 690, 535, 750, 535, WHITE, fa * 0.7, lw=4, head=13)
    for k in range(3):
        ph = ((tt * 0.9 + k / 3) % 1.0)
        if ph < 0.45:
            dot(c, 330 + (390 - 330) * ph / 0.45, 535, 5, YELLOW, fa)
        elif ph > 0.55:
            dot(c, 690 + (750 - 690) * (ph - 0.55) / 0.45, 535, 5, CYAN, fa)
    # tarjeta de salida
    x2 = 760
    rrect(c, x2, y, w, h, 22); rgba(c, CARD, 0.9 * a * pin); c.fill_preserve(); rgba(c, CYAN, 0.45 * a * pin); c.set_line_width(2); c.stroke()
    text(c, "RESPUESTA", x2 + 24, y + 34, F_MONO, 20, CYAN, a * pin, align="l", bold=True, track=1)
    rv2 = clamp((t - cu.get("llm_text", self.tb[0] + 3)) / 1.6)
    det = cu.get("llm_det", 1e9)
    seed = 2 + (int((t - det) / 0.33) if t >= det else 0)
    text_lines(c, x2 + 24, y + 70, w - 48, 5, CYAN, a * pin, reveal=rv2, seed=seed)
    if t >= det:
        pd = ease_out(prog(t, det, 0.18))
        pill(c, "NO DETERMINISTA", x2 + w / 2, y - 2, YELLOW, a * pd, size=19, fam=F_MONO, solid=True)
    # modelos que se mencionan (aparecen al nombrarlos, se van con "Estos son los modelos...")
    names = [("ANTHROPIC", "m_anthropic"), ("OPENAI", "m_openai"), ("DEEPSEEK", "m_deepseek"), ("QWEN", "m_qwen"),
             ("OPUS 5.5", "m_opus"), ("FABLE 5.2", "m_fable"), ("ASTRA", "m_astra"), ("GEMINI", "m_gemini")]
    mo = ease_out(prog(t, cu.get("m_out", 1e9) + 1.2, 0.25))
    for i, (nm, key) in enumerate(names):
        if key not in cu: continue
        p = prog(t, cu[key] - 0.04, 0.16)
        if p <= 0 or mo >= 1: continue
        row, col = divmod(i, 4)
        cx = 160 + col * 253; cy = 702 + row * 54
        s_ = 0.7 + 0.3 * back_out(p)
        c.save(); c.translate(cx, cy); c.scale(s_, s_); c.translate(-cx, -cy)
        colr = YELLOW if key in ("m_deepseek", "m_qwen") else CYAN
        pill(c, nm, cx, cy, colr, a * clamp(2 * p) * (1 - mo), size=23, fam=F_MONO, padx=14)
        c.restore()
    # "encerrado": borde punteado alrededor de todo + etiqueta
    if "llm_locked" in cu:
        pl = ease_out(prog(t, cu["llm_locked"], 0.2))
        if pl > 0:
            c.set_dash([14, 10]); rgba(c, YELLOW, 0.85 * a * pl); c.set_line_width(3)
            m = 18 * (1 - pl)
            rrect(c, 30 - m, 385 - m, 1020 + 2 * m, 300 + 2 * m, 30); c.stroke(); c.set_dash([])
            pill(c, "SIN ACCESO AFUERA", 540, 720, YELLOW, a * pl, size=24, fam=F_MONO, icon=ic_lock)

# ------------------------------------------------------------ 2/3 AGENT
def p_agent(self, c, t, a):
    cu = self.cue
    tt = t - self.tb[1]
    fw0 = cu.get("fw_langgraph", 1e9)
    hx = ease_out(prog(t, fw0 - 0.1, 0.18))
    if hx < 1:
        text(c, "META + MEMORIA + TOOLS  →  BUCLE", 540, 352, F_MONO, 23, MUTED, a * (1 - hx), bold=True, track=1)
    for i, (nm, key) in enumerate([("LANGGRAPH", "fw_langgraph"), ("GOOGLE", "fw_google"), ("ANTHROPIC", "fw_anthropic")]):
        if key not in cu: continue
        p = prog(t, cu[key] - 0.04, 0.16)
        if p <= 0: continue
        cx = 290 + i * 250
        s_ = 0.7 + 0.3 * back_out(p)
        c.save(); c.translate(cx, 352); c.scale(s_, s_); c.translate(-cx, -352)
        pill(c, nm, cx, 352, WHITE, a * clamp(2 * p), size=22, fam=F_MONO, padx=16)
        c.restore()
    # núcleo agente
    bx, by, bw, bh = 50, 390, 380, 330
    pb = back_out(prog(t, self.tb[1] + 0.05, 0.22))
    glow_box(c, bx, by, bw, bh, 30, CYAN, a * clamp(pb * 1.5), glow=1.2)
    text(c, "AGENT", bx + bw / 2, by + 46, F_BLACK, 40, CYAN, a * clamp(pb * 1.5), track=2)
    # LLM dentro
    rrect(c, bx + 30, by + 84, bw - 60, 62, 16); rgba(c, CYAN, 0.16 * a); c.fill()
    text(c, "LLM", bx + bw / 2, by + 115, F_BLACK, 34, WHITE, a)
    chips = [("META", "meta", YELLOW), ("MEMORIA", "memoria", WHITE), ("TOOLS", "memoria", CYAN)]
    for i, (lab, key, col) in enumerate(chips):
        t0 = cu.get({"TOOLS": "tools"}.get(lab, key), self.tb[1] + 3 + i)
        p = prog(t, t0, 0.18)
        if p <= 0: continue
        cy = by + 182 + i * 50
        s = 0.6 + 0.4 * back_out(p)
        c.save(); c.translate(bx + bw / 2, cy); c.scale(s, s); c.translate(-(bx + bw / 2), -cy)
        rrect(c, bx + 50, cy - 20, bw - 100, 40, 20); rgba(c, col, 0.14 * a * clamp(2 * p)); c.fill_preserve()
        rgba(c, col, 0.9 * a * clamp(2 * p)); c.set_line_width(2); c.stroke()
        text(c, "+ " + lab, bx + bw / 2, cy, F_MONO, 22, col, a * clamp(2 * p), bold=True, track=1)
        c.restore()
    # entorno
    wx, wy, ww, wh = 650, 390, 380, 330
    tw0 = cu.get("world", self.tb[1] + 5)
    pw = ease_out(prog(t, tw0 - 0.1, 0.2))
    if pw > 0:
        rrect(c, wx, wy, ww, wh, 30); rgba(c, CARD, 0.9 * a * pw); c.fill_preserve()
        rgba(c, WHITE, 0.35 * a * pw); c.set_line_width(2); c.stroke()
        text(c, "ENTORNO", wx + ww / 2, wy + 46, F_BLACK, 36, WHITE, a * pw, track=2)
        items = ["DATOS", "APIs", "ACCIONES"]
        for i, it in enumerate(items):
            p = ease_out(prog(t, tw0 + i * 0.45, 0.18))
            cy = wy + 120 + i * 62
            rrect(c, wx + 40, cy - 24, ww - 80, 48, 12); rgba(c, WHITE, 0.07 * a * p); c.fill()
            text(c, it, wx + 70, cy, F_MONO, 24, WHITE, a * p, align="l", bold=True, track=1)
            # check de respuesta leída
            dot(c, wx + ww - 70, cy, 6, GREEN, a * p * (0.4 + 0.6 * (math.sin(tt * 3 + i) > 0)))
    # bucle acción / resultado
    tl0 = cu.get("loop", self.tb[1] + 8)
    pa = ease_out(prog(t, min(tl0, tw0) - 0.1, 0.2))
    if pa > 0:
        arrow(c, 440, 480, 640, 480, YELLOW, a * pa, lw=5, head=16)
        arrow(c, 640, 630, 440, 630, CYAN, a * pa, lw=5, head=16)
        text(c, "ACCIÓN", 540, 450, F_MONO, 20, YELLOW, a * pa, bold=True, track=1)
        text(c, "RESULTADO", 540, 662, F_MONO, 20, CYAN, a * pa, bold=True, track=1)
        per = 1.4
        ph = ((t - tl0) % per) / per if t >= tl0 else ((t - tw0) % per) / per
        if ph < 0.5:
            dot(c, 440 + 200 * ease_in_out(ph / 0.5), 480, 7, YELLOW, a * pa)
        else:
            dot(c, 640 - 200 * ease_in_out((ph - 0.5) / 0.5), 630, 7, CYAN, a * pa)
    # contador de pasos del plan
    if t >= tl0:
        pl = ease_out(prog(t, tl0, 0.18))
        n = 1 + int((t - tl0) / 1.4)
        states = [("same", "¿MISMO RESULTADO?", YELLOW), ("detok", "PROGRAMACIÓN DETERMINISTA ✓", GREEN),
                  ("err", "ERROR = TIEMPO + $", RED), ("misma", "MISMA MANERA, CADA VEZ ✓", GREEN)]
        lab, col = f"PASO {n}", WHITE
        for k_, l_, c_ in states:
            if t >= cu.get(k_, 1e9): lab, col = l_, c_
        # bucle circular
        c.set_line_width(4); rgba(c, col, 0.8 * a * pl)
        ang = (t - tl0) * 4.5
        c.arc(540, 555, 34, ang, ang + 4.6); c.stroke()
        pill(c, lab, 540, 750, col, a * pl, size=24, fam=F_MONO)

# ------------------------------------------------------------ 3/3 HARNESS
def p_harness(self, c, t, a):
    cu = self.cue
    tt = t - self.tb[2]
    fx, fy, fw, fh = 110, 380, 860, 330
    # agente compacto (dentro)
    pin = ease_out(prog(t, self.tb[2], 0.2))
    glow_box(c, 220, 430, 260, 120, 24, CYAN, a * pin, glow=0.9)
    text(c, "AGENT", 350, 490, F_BLACK, 42, CYAN, a * pin, track=2)
    rrect(c, 640, 445, 220, 90, 20); rgba(c, CARD, 0.9 * a * pin); c.fill_preserve(); rgba(c, WHITE, 0.3 * a * pin); c.set_line_width(2); c.stroke()
    text(c, "TOOLS", 750, 490, F_BLACK, 32, WHITE, a * pin, track=2)
    arrow(c, 490, 472, 630, 472, YELLOW, a * pin * 0.8, lw=4, head=12)
    arrow(c, 630, 510, 490, 510, CYAN, a * pin * 0.8, lw=4, head=12)
    # marco / arnés
    tf = cu.get("frame", self.tb[2] + 1.2)
    pf = prog(t, tf, 0.2)
    if pf > 0:
        m = 30 * (1 - ease_out(pf))
        rrect(c, fx - m, fy - m, fw + 2 * m, fh + 2 * m, 26)
        rgba(c, CYAN, 0.05 * a * pf); c.fill()
        iso = "ctrl" in cu and t >= cu["ctrl"]
        c.set_dash([6, 8]); rgba(c, CYAN, (0.35 if not iso else 0.7) * a * ease_out(pf)); c.set_line_width(2)
        rrect(c, fx - m, fy - m, fw + 2 * m, fh + 2 * m, 26); c.stroke(); c.set_dash([])
        hud_corners(c, fx - m - 8, fy - m - 8, fw + 2 * m + 16, fh + 2 * m + 16, CYAN, a, grow=pf)
        if iso:
            pi_ = ease_out(prog(t, cu["ctrl"], 0.18))
            text(c, "SANDBOX", fx + fw - 24, fy + fh - 28, F_MONO, 18, CYAN, a * pi_, align="r", bold=True, track=2)
        # pulso en "arnés"
        if "box" in cu:
            pa = prog(t, cu["box"], 0.5)
            if 0 < pa < 1:
                g = 22 * ease_out(pa)
                rrect(c, fx - g, fy - g, fw + 2 * g, fh + 2 * g, 26 + g); rgba(c, YELLOW, 0.8 * (1 - pa) * a); c.set_line_width(4); c.stroke()
    # etiquetas
    tags = [("PERMISOS", "perm", 300, fy, ic_lock), ("LÍMITES", "lim", 780, fy, ic_gauge),
            ("CONTROL", "ctrl", 540, fy + fh, ic_eye)]
    for lab, key, x, y, ic in tags:
        t0 = cu.get(key, 1e9)
        p = prog(t, t0, 0.18)
        if p <= 0: continue
        s = 0.6 + 0.4 * back_out(p)
        c.save(); c.translate(x, y); c.scale(s, s); c.translate(-x, -y)
        pill(c, lab, x, y, CYAN, a * clamp(2 * p), size=28, solid=True, icon=ic)
        c.restore()
    # registro HUD (aislamiento / validaciones / trazas / límite)
    log = []
    def at(k, d=0.0): return k in cu and t >= cu[k] + d
    if at("medir"): log.append(("> métricas: on", WHITE))
    if at("medir", 0.45): log.append(("> control: on", WHITE))
    if at("ver"): log.append((f"> traza #{42 + int(max(0, t - cu['ver']) * 3):04d}", MUTED))
    if at("perm"): log.append(("> guardrails: activos", GREEN))
    if at("lim"): log.append(("> rm -rf /datos  ✕ BLOQUEADO", RED))
    if at("ctrl"): log.append(("> entorno: sandbox ✓", GREEN))
    for i, (s, col) in enumerate(log[-3:]):
        text(c, s, 170, 598 + i * 30, F_MONO, 21, col, a, align="l", bold=True)
    if "lim" in cu and t >= cu["lim"]:
        pd = prog(t, cu["lim"], 0.35)
        if pd < 1:   # destello rojo breve en el marco
            rrect(c, fx, fy, fw, fh, 26); rgba(c, RED, 0.6 * (1 - pd) * a); c.set_line_width(5); c.stroke()

# ------------------------------------------------------------ cierre

PANELS = {"llm": p_llm, "agent": p_agent, "harness": p_harness}
