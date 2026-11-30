"""Escena de motion graphics (motor reelkit): primitivas cairo, easings y la estructura común de un
overlay explainer (gancho A -> B -> C, contador 1/3-3/3, paneles por bloque, tarjeta de cierre).

Todo vive en coordenadas 1080x1920. En modo overlay los paneles se dibujan en una tarjeta translúcida
arriba (sobre la pared), escalada OV_K, sin tocar el vídeo base. Colores y fuentes salen del brand kit
(`apply_brand`); los paneles de cada plantilla viven en workflows/reelkit/<plantilla>/panels.py.
"""
# ruff: noqa: E701, E702, E741, E501, F405, B007, B023, B905   (código de dibujo portado del prototipo)
import math
import re

import cairo

W, H = 1080, 1920
# Escala de dibujo: todo se compone en coordenadas 1080x1920 y se rasteriza a W*SCALE x H*SCALE (p. ej. 4/3 para
# entregar a 1440x2560). Vectorial: el texto sale nítido a la resolución de entrega, sin reescalar píxeles.
SCALE = 1.0
OVERLAY = True     # modo overlay: gráficos sobre el video original sin moverlo (se fija desde project.json)
OV_K, OV_TOP = 0.62, 182           # escala y borde superior de la tarjeta (sobrescribibles por proyecto)
SPLIT_Y = 760                      # costura panel / video en modo split
CAPTIONS = False                   # subtítulos quemados (plantilla: captions.burn); off = la base ya los trae
SUB_BAND = (1380, 1560)            # franja de subtítulos del kit (overlay.subtitle_band)
SUB_SIZE, SUB_SIDE = 64, 120       # cuerpo de letra (px) y margen lateral (≥ safe zone derecha)
SUB_MIN_TOP = 1345                 # nada por encima de aquí (borde inferior de face_zone del kit)
_CAP_TAG = re.compile(r"\[(k|c):([^\]]+)\]")



def _hex(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


# Paleta por defecto (brand kit «colombianizando»); apply_brand() la sustituye.
# Nombres de rol: CYAN = acento técnico, YELLOW = acento local/CTA, GREEN/RED = estados.
CYAN, YELLOW, WHITE, MUTED = _hex("#2EE6FF"), _hex("#FFD43B"), _hex("#F5F7FA"), _hex("#8F9BB3")
RED, GREEN, INK, CARD = _hex("#FF5C5F"), _hex("#3DDC97"), _hex("#080D17"), _hex("#121A2B")
F_BLACK, F_XB, F_BOLD, F_MONO = "Inter Black", "Inter ExtraBold", "Inter", "DejaVu Sans Mono"
PALETTE_NAMES = ("CYAN", "YELLOW", "WHITE", "MUTED", "RED", "GREEN", "INK", "CARD",
                 "F_BLACK", "F_XB", "F_BOLD", "F_MONO")
_BRAND_KEYS = {"CYAN": "accent_tech", "YELLOW": "accent_local", "WHITE": "text", "MUTED": "muted",
               "RED": "error", "GREEN": "ok", "INK": "ink", "CARD": "card"}
_FONT_KEYS = {"F_BLACK": "display", "F_XB": "heading", "F_BOLD": "body", "F_MONO": "mono"}


def apply_brand(brand: dict) -> dict:
    """Fija colores y fuentes del brand kit en este módulo. Devuelve {nombre: valor} para inyectarlo
    también en el módulo de paneles de la plantilla (que los importó con `import *`)."""
    g = globals()
    for name, key in _BRAND_KEYS.items():
        if key in brand.get("colors", {}):
            g[name] = _hex(brand["colors"][key])
    for name, key in _FONT_KEYS.items():
        if key in brand.get("fonts", {}):
            g[name] = brand["fonts"][key]
    return {n: g[n] for n in PALETTE_NAMES}


# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def ease_out(x):
    x = clamp(x); return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x); return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2


def back_out(x, s=1.25):
    x = clamp(x); x -= 1; return x * x * ((s + 1) * x + s) + 1


def prog(t, t0, d=0.18):
    """progreso 0..1 de una entrada que arranca en t0 y dura d (por defecto 180 ms)."""
    return clamp((t - t0) / d)


# ---------------------------------------------------------------- primitivas
def rrect(c, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()


def rgba(c, col, a=1.0):
    c.set_source_rgba(col[0], col[1], col[2], a)


def font(c, fam, size, bold=False):
    c.select_font_face(fam, cairo.FONT_SLANT_NORMAL,
                       cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    c.set_font_size(size)


def text(c, s, x, y, fam=None, size=40, col=None, a=1.0, align="c", bold=False, track=0):
    fam = fam or F_XB; col = col or WHITE
    font(c, fam, size, bold)
    ext = c.text_extents(s)
    w = ext.x_advance + track * (len(s) - 1)
    fe = c.font_extents()
    yb = y + (fe[0] - fe[1]) / 2           # centrado vertical por métricas
    x0 = x - w / 2 if align == "c" else (x - w if align == "r" else x)
    rgba(c, col, a)
    if track == 0:
        c.move_to(x0, yb); c.show_text(s)
    else:
        xx = x0
        for ch in s:
            c.move_to(xx, yb); c.show_text(ch); xx += c.text_extents(ch).x_advance + track
    return w


def text_w(c, s, fam, size, bold=False, track=0):
    font(c, fam, size, bold); return c.text_extents(s).x_advance + track * (len(s) - 1)


def glow_box(c, x, y, w, h, r, col, a=1.0, fill=None, lw=3.0, glow=1.0):
    fill = fill or CARD
    for k in range(5, 0, -1):          # halo suave
        rrect(c, x - k * 3, y - k * 3, w + k * 6, h + k * 6, r + k * 3)
        rgba(c, col, 0.035 * a * glow); c.fill()
    rrect(c, x, y, w, h, r); rgba(c, fill, 0.92 * a); c.fill_preserve()
    rgba(c, col, a); c.set_line_width(lw); c.stroke()


def pill(c, label, cx, cy, col, a=1.0, size=34, solid=False, fam=None, padx=26, h=None, icon=None):
    fam = fam or F_BLACK
    tw = text_w(c, label, fam, size)
    iw = 0 if icon is None else size * 1.15
    w = tw + iw + padx * 2; h = h or size * 1.75
    x, y = cx - w / 2, cy - h / 2
    rrect(c, x, y, w, h, h / 2)
    if solid:
        rgba(c, col, a); c.fill()
        tc = INK
    else:
        rgba(c, CARD, 0.88 * a); c.fill_preserve(); rgba(c, col, a); c.set_line_width(3); c.stroke()
        tc = col
    if icon:
        icon(c, x + padx + size * 0.45, cy, size * 0.9, tc, a)
    text(c, label, x + padx + iw + tw / 2, cy, fam, size, tc, a)
    return w


def arrow(c, x0, y0, x1, y1, col, a=1.0, lw=4, head=16, frac=1.0, dash=None):
    xe, ye = x0 + (x1 - x0) * frac, y0 + (y1 - y0) * frac
    rgba(c, col, a); c.set_line_width(lw); c.set_line_cap(cairo.LINE_CAP_ROUND)
    if dash: c.set_dash(dash)
    c.move_to(x0, y0); c.line_to(xe, ye); c.stroke(); c.set_dash([])
    if frac > 0.6:
        ang = math.atan2(y1 - y0, x1 - x0)
        c.move_to(xe, ye)
        c.line_to(xe - head * math.cos(ang - 0.5), ye - head * math.sin(ang - 0.5))
        c.line_to(xe - head * math.cos(ang + 0.5), ye - head * math.sin(ang + 0.5))
        c.close_path(); c.fill()


def dot(c, x, y, r, col, a=1.0):
    for k in (3, 2):
        c.arc(x, y, r * k, 0, 2 * math.pi); rgba(c, col, 0.10 * a); c.fill()
    c.arc(x, y, r, 0, 2 * math.pi); rgba(c, col, a); c.fill()


def text_lines(c, x, y, w, n, col, a, reveal=1.0, gap=22, hgt=10, seed=0):
    widths = [0.92, 0.70, 0.84, 0.55, 0.78]
    for i in range(n):
        fr = clamp(reveal * n - i)
        if fr <= 0: break
        ww = w * widths[(i + seed) % 5] * ease_out(fr)
        rrect(c, x, y + i * gap, ww, hgt, hgt / 2); rgba(c, col, 0.85 * a); c.fill()


# iconos simples ------------------------------------------------------------
def ic_lock(c, x, y, s, col, a):
    rgba(c, col, a); c.set_line_width(s * 0.12)
    c.arc(x, y - s * 0.12, s * 0.22, math.pi, 0); c.stroke()
    rrect(c, x - s * 0.33, y - s * 0.12, s * 0.66, s * 0.48, s * 0.08); c.fill()


def ic_gauge(c, x, y, s, col, a):
    rgba(c, col, a); c.set_line_width(s * 0.11)
    c.arc(x, y + s * 0.15, s * 0.38, math.pi, 2 * math.pi); c.stroke()
    c.move_to(x, y + s * 0.15); c.line_to(x + s * 0.24, y - s * 0.12); c.stroke()


def ic_eye(c, x, y, s, col, a):
    rgba(c, col, a); c.set_line_width(s * 0.10)
    c.save(); c.translate(x, y); c.scale(1, 0.55); c.arc(0, 0, s * 0.42, 0, 2 * math.pi); c.restore(); c.stroke()
    c.arc(x, y, s * 0.13, 0, 2 * math.pi); c.fill()


def ic_bookmark(c, x, y, s, col, a):
    rgba(c, col, a)
    c.move_to(x - s * 0.28, y - s * 0.4); c.line_to(x + s * 0.28, y - s * 0.4)
    c.line_to(x + s * 0.28, y + s * 0.42); c.line_to(x, y + s * 0.18)
    c.line_to(x - s * 0.28, y + s * 0.42); c.close_path(); c.fill()


def ic_plus(c, x, y, s, col, a):
    rgba(c, col, a); c.set_line_width(s * 0.14); c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.move_to(x - s * .3, y); c.line_to(x + s * .3, y); c.move_to(x, y - s * .3); c.line_to(x, y + s * .3); c.stroke()


def hud_corners(c, x, y, w, h, col, a=1.0, L=46, lw=5, grow=1.0):
    L = L * ease_out(grow)
    rgba(c, col, a); c.set_line_width(lw); c.set_line_cap(cairo.LINE_CAP_SQUARE)
    for (px, py, sx, sy) in [(x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)]:
        c.move_to(px + sx * L, py); c.line_to(px, py); c.line_to(px, py + sy * L); c.stroke()


# ---------------------------------------------------------------- escena
class Scene:
    def __init__(self, tl, project, panels):
        """tl = timeline.json; project = project.json; panels = {clave_bloque: función de panel del episodio}."""
        self.tl, self.pj, self.PANELS = tl, project, panels
        s = tl["segs"]
        self.blocks = project["blocks"]                       # [{"key","label"}, ...] (3 bloques)
        self.tb = [s[b["key"]][0] for b in self.blocks]
        self.t_close = s["close"][0]
        self.t_llm = self.tb[0]                               # alias histórico: inicio del bloque 1
        self.cue = {k: v[0] for k, v in tl["cues"].items()}
        self.cue_end = {k: v[1] for k, v in tl["cues"].items()}
        self.T = tl["duration"]

    # ---- layout: 0 = full frame, 1 = split (panel arriba, video abajo)
    def split(self, t):
        a = ease_out(prog(t, self.t_llm - 0.10, 0.20))
        return a

    def zoom(self, t):
        """micro-zoom del gancho + leve punch al remate."""
        z = 1.0 + 0.06 * ease_in_out(clamp(t / max(0.5, self.t_llm)))
        ch = self.cue.get("chuzo")
        if ch is not None:
            z += 0.035 * ease_out(prog(t, ch, 0.15))
        return z

    def segment(self, t):
        if t < self.tb[0] - 0.1: return "hook"
        for i, b in enumerate(self.blocks):
            nxt = self.tb[i + 1] if i + 1 < len(self.tb) else self.t_close
            if t < nxt - 0.1: return b["key"]
        return "close"

    # ------------------------------------------------------------ dibujo
    def draw(self, t):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, round(W * SCALE), round(H * SCALE))
        c = cairo.Context(surf)
        c.scale(SCALE, SCALE)
        sp = self.split(t)
        if sp < 1:
            self.hook(c, t, 1 - sp)
        if sp > 0 and OVERLAY:
            # tarjeta translúcida arriba (sobre la pared, encima de la gorra); el video no se toca
            P = cairo.ImageSurface(cairo.FORMAT_ARGB32, round(W * SCALE), round(820 * SCALE))
            cp = cairo.Context(P)
            cp.scale(SCALE, SCALE)
            self.counter(cp, t)
            self.panels(cp, t)
            P.flush()
            k, top = OV_K, OV_TOP
            x0, x1 = 540 - 522 * k, 540 + 522 * k
            y0, y1 = top + (192 - 195) * k - 6, top + (752 - 195) * k + 8
            rrect(c, x0, y0, x1 - x0, y1 - y0, 26); rgba(c, INK, 0.74 * sp); c.fill_preserve()
            rgba(c, CYAN, 0.30 * sp); c.set_line_width(1.5); c.stroke()
            c.save(); c.translate(540 - 540 * k, top - 195 * k); c.scale(k / SCALE, k / SCALE)
            c.set_source_surface(P, 0, 0); c.paint_with_alpha(sp); c.restore()
        elif sp > 0:
            self.seam(c, sp)
            self.counter(c, t)
            self.panels(c, t)
        if CAPTIONS:
            self.captions(c, t)
        surf.flush()
        return surf

    # ------------------------------------------------------------ subtítulos quemados
    def captions(self, c, t):
        """Golpe de subtítulo activo en la franja del kit (SUB_BAND). `[k:..]` = término técnico (CYAN),
        `[c:..]` = expresión local (YELLOW). Contorno INK para leerse sobre cualquier fondo. Solo si la base
        no trae subtítulos quemados (la plantilla lo activa con `captions: {burn: true}`)."""
        ch = next((x for x in self.tl.get("chunks", []) if x["show"] <= t < x["hide"]), None)
        if ch is None:
            return
        a = ease_out(prog(t, ch["show"], 0.12)) * (1 - ease_out(prog(t, ch["hide"] - 0.08, 0.08)))
        if a <= 0:
            return
        # carácter a carácter con su color; una "palabra" puede mezclar colores ("[k:HARNESS]." -> HARNESS + ".")
        chars: list[tuple[str, tuple]] = []
        pos = 0
        for m in _CAP_TAG.finditer(ch["text"]):
            chars += [(x, WHITE) for x in ch["text"][pos:m.start()]]
            col = CYAN if m.group(1) == "k" else YELLOW
            chars += [(x, col) for x in m.group(2)]
            pos = m.end()
        chars += [(x, WHITE) for x in ch["text"][pos:]]
        words: list[list[tuple[str, tuple]]] = [[]]
        for x, col in chars:
            if x.isspace():
                if words[-1]:
                    words.append([])
            elif words[-1] and words[-1][-1][1] == col:
                words[-1][-1] = (words[-1][-1][0] + x, col)
            else:
                words[-1].append((x, col))
        words = [w for w in words if w]
        size, max_w = SUB_SIZE, W - 2 * SUB_SIDE
        while True:   # ≤ 2 líneas: si no cabe, baja el cuerpo
            lines, cur, cur_w = [], [], 0.0
            space = text_w(c, " ", F_BLACK, size)
            for parts in words:
                ww = sum(text_w(c, s, F_BLACK, size) for s, _ in parts)
                if cur and cur_w + space + ww > max_w:
                    lines.append((cur, cur_w)); cur, cur_w = [], 0.0
                cur_w += (space if cur else 0) + ww
                cur.append((parts, ww))
            if cur:
                lines.append((cur, cur_w))
            lh = size * 1.18
            block = (len(lines) - 1) * lh + size * 1.1        # alto del bloque, contorno incluido
            room = SUB_BAND[1] - max(SUB_MIN_TOP, 0)           # del borde inferior de la banda a la cara
            if (len(lines) <= 2 and block <= room) or size <= 40:
                break
            size -= 4
        lh = size * 1.18
        block = (len(lines) - 1) * lh + size * 1.1
        if block <= SUB_BAND[1] - SUB_BAND[0]:                 # cabe en la banda: centrado
            y0 = (SUB_BAND[0] + SUB_BAND[1]) / 2 - lh * (len(lines) - 1) / 2
        else:                                                  # no cabe: apoyado en el borde inferior, crece hacia arriba
            y0 = SUB_BAND[1] - block + size * 0.55
        sc_ = 0.92 + 0.08 * back_out(prog(t, ch["show"], 0.18))
        c.save(); c.translate(W / 2, y0); c.scale(sc_, sc_); c.translate(-W / 2, -y0)
        font(c, F_BLACK, size)
        fe = c.font_extents()
        for i, (ln, lw) in enumerate(lines):
            x, yb = W / 2 - lw / 2, y0 + i * lh + (fe[0] - fe[1]) / 2
            for parts, ww in ln:
                xx = x
                for s, col in parts:
                    font(c, F_BLACK, size)
                    c.move_to(xx, yb); c.text_path(s)
                    rgba(c, INK, 0.9 * a); c.set_line_width(size * 0.16); c.set_line_join(cairo.LINE_JOIN_ROUND)
                    c.stroke_preserve(); rgba(c, col, a); c.fill()
                    xx += text_w(c, s, F_BLACK, size)
                x += ww + text_w(c, " ", F_BLACK, size)
        c.restore()

    def panels(self, c, t):
        if True:
            # cross-slide entre paneles: el saliente se va a la izquierda, el entrante entra por la derecha
            seq = []
            for i, b in enumerate(self.blocks):
                nxt = self.tb[i + 1] if i + 1 < len(self.tb) else self.t_close
                f = self.PANELS[b["key"]]
                seq.append((b["key"], self.tb[i], nxt, (lambda f: lambda c, t, a: f(self, c, t, a))(f)))
            seq.append(("close", self.t_close, self.T + 5, self.p_close))
            for name, t0, t1, fn in seq:
                inn = ease_out(prog(t, t0 - 0.12, 0.20))
                out = ease_out(prog(t, t1 - 0.12, 0.18))
                if inn <= 0 or out >= 1: continue
                a = inn * (1 - out)
                dx = (1 - inn) * 90 - out * 90
                c.save(); c.translate(dx, -38)
                c.rectangle(-dx, 262 + 38, W, SPLIT_Y - 264); c.clip()
                fn(c, t, a)
                c.restore()

    def seam(self, c, sp):
        y = SPLIT_Y
        g = cairo.LinearGradient(0, y - 3, W, y - 3)
        g.add_color_stop_rgba(0, *CYAN, 0); g.add_color_stop_rgba(0.5, *CYAN, 0.9 * sp); g.add_color_stop_rgba(1, *CYAN, 0)
        c.set_source(g); c.rectangle(0, y - 2, W, 4); c.fill()

    # ------------------------------------------------------------ contador 1/3
    def counter(self, c, t):
        n = len(self.blocks)
        steps = [(self.tb[i], f"{i + 1}/{n}", b["label"]) for i, b in enumerate(self.blocks)]
        cy = 230
        a_all = ease_out(prog(t, self.t_llm - 0.05, 0.18)) * (1 - ease_out(prog(t, self.t_close - 0.1, 0.18)))
        if a_all <= 0: return
        # pastilla base
        sc = 0.85 + 0.15 * back_out(prog(t, self.t_llm - 0.05, 0.2))
        c.save(); c.translate(540, cy); c.scale(sc, sc); c.translate(-540, -cy)
        w, h = 330, 64
        rrect(c, 540 - w / 2, cy - h / 2, w, h, h / 2); rgba(c, INK, 0.78 * a_all); c.fill_preserve()
        rgba(c, CYAN, 0.55 * a_all); c.set_line_width(2); c.stroke()
        c.rectangle(540 - w / 2, cy - h / 2, w, h); c.clip()
        for i, (t0, num, lab) in enumerate(steps):
            t1 = steps[i + 1][0] if i + 1 < len(steps) else 1e9
            pin = ease_out(prog(t, t0 - 0.1, 0.18)) if i > 0 else 1.0
            pout = ease_out(prog(t, t1 - 0.1, 0.18))
            if pin <= 0 or pout >= 1: continue
            dy = (1 - pin) * 50 - pout * 50
            a = a_all * pin * (1 - pout)
            text(c, num, 540 - 78, cy + dy, F_BLACK, 34, YELLOW, a)
            rgba(c, MUTED, 0.6 * a); c.rectangle(540 - 36, cy - 16 + dy, 2, 32); c.fill()
            text(c, lab, 540 + 62, cy + dy, F_MONO, 26, CYAN, a, bold=True, track=2)
        c.restore()
        # barra de progreso de 3 pasos
        for i, (t0, _, _) in enumerate(steps):
            on = ease_out(prog(t, t0 - 0.1, 0.18))
            x = 540 - 60 + i * 44
            rrect(c, x, cy + 46, 32, 6, 3)
            rgba(c, CYAN if on > 0.5 else MUTED, (0.35 + 0.65 * on) * a_all); c.fill()

    # ------------------------------------------------------------ gancho
    def hook(self, c, t, a):
        a *= 1 - ease_out(prog(t, self.t_llm - 0.25, 0.16))
        if a <= 0: return
        # etiqueta de la serie
        ap = ease_out(prog(t, 0.0, 0.18))
        y0 = 250 - 30 * (1 - ap)
        tag = self.pj["hook"]["series"]
        tw = text_w(c, tag, F_MONO, 21, True, 1.5)
        rrect(c, 540 - tw / 2 - 20, y0 - 22, tw + 40, 44, 22); rgba(c, INK, 0.72 * a * ap); c.fill()
        text(c, tag, 540, y0, F_MONO, 21, YELLOW, a * ap, bold=True, track=1.5)
        # tres nodos conectados LLM → AGENT → HARNESS
        cy = 335
        hn = self.pj["hook"]["nodes"]                          # [[etiqueta, cue], ...] hasta 3
        xs = {1: [540], 2: [330, 750], 3: [220, 540, 860]}[len(hn)]
        nodes = [(lab, xs[i], self.cue.get(cue, 0.1 + 1.1 * i)) for i, (lab, cue) in enumerate(hn)]
        # backdrop
        bd = ease_out(prog(t, 0.0, 0.2))
        rrect(c, 70, cy - 52, 940, 104, 52); rgba(c, INK, 0.62 * a * bd); c.fill()
        for i, (lab, x, t0) in enumerate(nodes):
            t0 = max(0.0, t0 - 0.05)
            p = prog(t, t0, 0.2)
            if p <= 0: continue
            if i > 0:
                px = nodes[i - 1][1]
                arrow(c, px + 95, cy, x - 105, cy, CYAN, a * 0.9, lw=4, head=14, frac=ease_out(prog(t, t0 - 0.05, 0.18)))
            s = 0.6 + 0.4 * back_out(p)
            c.save(); c.translate(x, cy); c.scale(s, s); c.translate(-x, -cy)
            col = CYAN
            pill(c, lab, x, cy, col, a * clamp(p * 2), size=32, solid=(i == sum(1 for n in nodes if t >= n[2] - 0.05) - 1))
            c.restore()

    # ------------------------------------------------------------ 1/3 LLM
    def p_close(self, c, t, a):
        cu = self.cue
        cc = self.pj["close_card"]
        items = [(k, v, x) for (k, v), x in zip(cc["items"], (190, 540, 890))]
        ts = cu.get("sum", self.t_close)
        cue_times = [ts, ts + 0.45, cu.get("cta", ts + 1.6) - 0.6]
        if "sum" in self.cue_end:
            cue_times = [ts, (ts + self.cue_end["sum"]) / 2, self.cue_end["sum"] + 0.05]
        text(c, cc["title"], 540, 352, F_MONO, 23, YELLOW, a, bold=True, track=3)
        for i, (k, v, x) in enumerate(items):
            p = prog(t, cue_times[i] - 0.05, 0.2)
            if p <= 0: continue
            s = 0.7 + 0.3 * back_out(p); al = a * clamp(2 * p)
            if i > 0:
                arrow(c, items[i - 1][2] + 128, 470, x - 128, 470, CYAN, al * 0.8, lw=4, head=13)
            c.save(); c.translate(x, 470); c.scale(s, s); c.translate(-x, -470)
            glow_box(c, x - 118, 400, 236, 140, 24, CYAN, al, glow=1.0)
            text(c, v, x, 450, F_BLACK, 34, WHITE, al)
            text(c, k, x, 500, F_MONO, 22, CYAN, al, bold=True, track=2)
            c.restore()
        tc = cu.get("cta", ts + 2)
        p = prog(t, tc, 0.2)
        if p > 0:
            s = 0.7 + 0.3 * back_out(p)
            c.save(); c.translate(540, 650); c.scale(s, s); c.translate(-540, -650)
            pill(c, cc["cta"][0], 380, 650, YELLOW, a * clamp(2 * p), size=34, solid=True, icon=ic_bookmark)
            pill(c, cc["cta"][1], 720, 650, WHITE, a * clamp(2 * p), size=34, icon=ic_plus)
            c.restore()
