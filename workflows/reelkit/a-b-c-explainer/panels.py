"""Plantilla reelkit «a-b-c-explainer»: tres conceptos de menos a más, sin código por episodio.

Cada bloque (b1, b2, b3) muestra: una cabecera corta (mono), el concepto en grande dentro de una caja
con glow y hasta 4 puntos que entran cuando se dice su palabra (cue). Lo ya mostrado se queda.
Parámetros: blocks[i] = {key, label, start, title, subtitle?, points: [{text, cue, tone?}]}
tone: tech (acento técnico, por defecto) | local (acento local) | ok | error
"""
# ruff: noqa: E701, E702, F403, F405
from studio.gfx.scene import *

_TONES = {"tech": lambda: CYAN, "local": lambda: YELLOW, "ok": lambda: GREEN, "error": lambda: RED}


def _panel(self, c, t, a, i):
    b = self.pj["blocks"][i]
    t0 = self.tb[i]
    head = b.get("subtitle", "")
    if head:
        hs = 32 if len(head) <= 34 else max(24, int(32 * 34 / len(head)))
        text(c, head.upper(), 540, 352, F_MONO, hs, MUTED, a, bold=True, track=2)
    p = back_out(prog(t, t0 + 0.05, 0.22))
    al = a * clamp(p * 1.5)
    s = 0.7 + 0.3 * p
    c.save(); c.translate(540, 470); c.scale(s, s); c.translate(-540, -470)
    glow_box(c, 190, 400, 700, 140, 30, CYAN, al, glow=1.2)
    size = 64 if len(b["title"]) <= 14 else int(64 * 14 / len(b["title"]))
    text(c, b["title"], 540, 470, F_BLACK, max(size, 34), CYAN, al)
    c.restore()
    points = b.get("points", [])[:4]
    for j, pt in enumerate(points):
        tc = self.cue.get(pt.get("cue", ""), t0 + 1.0 + 0.8 * j)
        q = prog(t, tc - 0.04, 0.18)
        if q <= 0: continue
        col = _TONES.get(pt.get("tone", "tech"), _TONES["tech"])()
        # legible en móvil: la tarjeta se ve a escala ~0.6, así que el cuerpo es grande y se ajusta al hueco
        cx = 290 if j % 2 == 0 else 790
        cy = 612 + (j // 2) * 78
        room = 470
        if len(points) <= 2:
            cx, cy, room = 540, 612 + j * 78, 900
        label = pt["text"]
        fs = 44
        while fs > 30 and text_w(c, label, F_XB, fs) + 2 * 16 > room:
            fs -= 2
        s2 = 0.6 + 0.4 * back_out(q)
        c.save(); c.translate(cx, cy); c.scale(s2, s2); c.translate(-cx, -cy)
        pill(c, label, cx, cy, col, a * clamp(2 * q), size=fs, fam=F_XB, padx=16,
             solid=pt.get("tone") in ("local",))
        c.restore()


def p_b1(self, c, t, a): _panel(self, c, t, a, 0)
def p_b2(self, c, t, a): _panel(self, c, t, a, 1)
def p_b3(self, c, t, a): _panel(self, c, t, a, 2)


PANELS = {"b1": p_b1, "b2": p_b2, "b3": p_b3}
