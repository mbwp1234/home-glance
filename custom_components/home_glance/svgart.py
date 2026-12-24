"""Turn a small SVG drawing into plain filled/stroked paths a widget can draw. Pure: no Home Assistant imports.

Output: a list of {d, f?, s?, w?, o?}: absolute M/L/Q/C/Z commands, every number divided by the drawing's
width (x) or height (y). Clip paths are ignored, <defs> and animated steam are skipped.
"""

from __future__ import annotations

import math
import re
from typing import Any
import xml.etree.ElementTree as ET

MAX_SVG = 60_000
MAX_SHAPES = 90
MAX_STEPS = 190
K = 0.5522847498  # a quarter circle as one cubic
_NUM = re.compile(r"[-+]?(?:\d+\.\d+|\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_TOKEN = re.compile(r"[MmLlHhVvQqTtCcSsAaZz]|[-+]?(?:\d+\.\d+|\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "T": 2, "C": 6, "S": 4, "A": 7, "Z": 0}

Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1, 0, 0, 1, 0, 0)


def _mul(m: Matrix, n: Matrix) -> Matrix:
    a, b, c, d, e, f = m
    g, h, i, j, k, l = n
    return (a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * l + e, b * k + d * l + f)


def transform(text: str | None) -> Matrix:
    """An SVG transform attribute as one matrix."""
    m = IDENTITY
    for name, raw in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = [float(x) for x in _NUM.findall(raw)]
        if name == "translate" and v:
            m = _mul(m, (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0))
        elif name == "scale" and v:
            m = _mul(m, (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0))
        elif name == "rotate" and v:
            c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            r: Matrix = (c, s, -s, c, 0, 0)
            if len(v) > 2:
                r = _mul(_mul((1, 0, 0, 1, v[1], v[2]), r), (1, 0, 0, 1, -v[1], -v[2]))
            m = _mul(m, r)
        elif name == "matrix" and len(v) == 6:
            m = _mul(m, tuple(v))  # type: ignore[arg-type]
    return m


def _arc(x1, y1, rx, ry, phi, large, sweep, x2, y2) -> list[list[Any]]:
    """An SVG arc as cubics (the endpoint-to-centre conversion of the SVG spec)."""
    rx, ry = abs(rx), abs(ry)
    if not rx or not ry or (x1 == x2 and y1 == y2):
        return [["L", x2, y2]]
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    xp, yp = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = xp * xp / (rx * rx) + yp * yp / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    den = rx * rx * yp * yp + ry * ry * xp * xp
    k = math.sqrt(max(0.0, (rx * rx * ry * ry - den) / den)) * (-1 if bool(large) == bool(sweep) else 1)
    cxp, cyp = k * rx * yp / ry, -k * ry * xp / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2
    t1 = math.atan2((yp - cyp) / ry, (xp - cxp) / rx)
    t2 = math.atan2((-yp - cyp) / ry, (-xp - cxp) / rx)
    dt = t2 - t1
    if sweep and dt < 0:
        dt += 2 * math.pi
    elif not sweep and dt > 0:
        dt -= 2 * math.pi
    n = max(1, math.ceil(abs(dt) / (math.pi / 2) - 1e-9))
    step = dt / n
    h = 4 / 3 * math.tan(step / 4)

    def at(t, ox=0.0, oy=0.0):
        ux, uy = rx * (math.cos(t) + ox), ry * (math.sin(t) + oy)
        return cp * ux - sp * uy + cx, sp * ux + cp * uy + cy

    out = []
    for i in range(n):
        a, b = t1 + i * step, t1 + (i + 1) * step
        p1 = at(a, -h * math.sin(a), h * math.cos(a))
        p2 = at(b, h * math.sin(b), -h * math.cos(b))
        out.append(["C", *p1, *p2, *at(b)])
    return out


def path(d: str) -> list[list[Any]]:
    """Path data as absolute M/L/Q/C/Z."""
    tok = _TOKEN.findall(d)
    out: list[list[Any]] = []
    x = y = sx = sy = 0.0
    i, cmd, last = 0, "", None  # last: the reflected control point for S and T
    while i < len(tok):
        if tok[i].isalpha():
            cmd = tok[i]
            i += 1
        elif not cmd or cmd in "Zz":
            break
        up, rel = cmd.upper(), cmd.islower()
        n = _ARGS[up]
        v: list[float] = []
        if up == "A":  # the two flags may be written without a space
            while len(v) < 7 and i < len(tok):
                t = tok[i]
                if len(v) in (3, 4) and len(t) > 1 and t[0] in "01":
                    v.append(float(t[0]))
                    tok[i] = t[1:]
                    continue
                v.append(float(t))
                i += 1
        else:
            v = [float(t) for t in tok[i:i + n]]
            i += n
        if len(v) < n:
            break
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if up == "Z":
            out.append(["Z"])
            x, y, last = sx, sy, None
        elif up in "ML":
            x, y = v[0] + ox, v[1] + oy
            out.append([up, x, y])
            last = None
            if up == "M":
                sx, sy = x, y
                cmd = "l" if rel else "L"
        elif up in "HV":
            x, y = (v[0] + ox, y) if up == "H" else (x, v[0] + oy)
            out.append(["L", x, y])
            last = None
        elif up == "A":
            ex, ey = v[5] + ox, v[6] + oy
            out += _arc(x, y, *v[:5], ex, ey)
            x, y, last = ex, ey, None
        else:
            p = [c + (oy if j % 2 else ox) for j, c in enumerate(v)]
            if up in "ST":
                want = "C" if up == "S" else "Q"
                r = (2 * x - last[1], 2 * y - last[2]) if last and last[0] == want else (x, y)
                p = [*r, *p]
            kind = "C" if up in "CS" else "Q"
            out.append([kind, *p])
            last = (kind, p[-4], p[-3])
            x, y = p[-2], p[-1]
    return out


def _ellipse(cx, cy, rx, ry) -> list[list[Any]]:
    a, b = rx * K, ry * K
    return [["M", cx + rx, cy], ["C", cx + rx, cy + b, cx + a, cy + ry, cx, cy + ry], ["C", cx - a, cy + ry, cx - rx, cy + b, cx - rx, cy],
            ["C", cx - rx, cy - b, cx - a, cy - ry, cx, cy - ry], ["C", cx + a, cy - ry, cx + rx, cy - b, cx + rx, cy], ["Z"]]


def _rect(x, y, w, h, r) -> list[list[Any]]:
    r = min(r, w / 2, h / 2)
    if r <= 0:
        return [["M", x, y], ["L", x + w, y], ["L", x + w, y + h], ["L", x, y + h], ["Z"]]
    k = r * (1 - K)
    return [["M", x + r, y], ["L", x + w - r, y], ["C", x + w - k, y, x + w, y + k, x + w, y + r], ["L", x + w, y + h - r],
            ["C", x + w, y + h - k, x + w - k, y + h, x + w - r, y + h], ["L", x + r, y + h], ["C", x + k, y + h, x, y + h - k, x, y + h - r],
            ["L", x, y + r], ["C", x, y + k, x + k, y, x + r, y], ["Z"]]


def _geometry(tag: str, a: dict[str, str]) -> list[list[Any]] | None:
    f = lambda k, d=0.0: float(_NUM.findall(a.get(k, "") or "")[0]) if _NUM.findall(a.get(k, "") or "") else d  # noqa: E731
    if tag == "path":
        return path(a.get("d", ""))
    if tag == "circle":
        return _ellipse(f("cx"), f("cy"), f("r"), f("r"))
    if tag == "ellipse":
        return _ellipse(f("cx"), f("cy"), f("rx"), f("ry"))
    if tag == "rect":
        return _rect(f("x"), f("y"), f("width"), f("height"), f("rx", f("ry")))
    if tag == "line":
        return [["M", f("x1"), f("y1")], ["L", f("x2"), f("y2")]]
    return None


def _color(raw: str | None, colors: dict[str, str]) -> str | None:
    """A plain hex color, or None for "none" and for what a widget could not read."""
    if raw is None or raw == "none":
        return None
    var = re.match(r"var\(--([a-z0-9-]+)", raw)
    if var:
        return colors.get(var.group(1), colors.get("*"))
    raw = {"white": "#ffffff", "black": "#000000"}.get(raw.strip().lower(), raw.strip())
    return raw if re.fullmatch(r"#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?", raw) else colors.get("*")


def shapes(svg: Any, colors: dict[str, str]) -> list[dict[str, Any]] | None:
    """The drawing as shapes, back to front. None when it is no drawing this can read."""
    if not isinstance(svg, str) or not svg.lstrip().startswith("<svg") or len(svg) > MAX_SVG or "<!" in svg:
        return None
    try:
        root = ET.fromstring(svg)
        box = [float(x) for x in _NUM.findall(root.get("viewBox", ""))]
    except (ET.ParseError, ValueError):
        return None
    if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
        return None
    bx, by, bw, bh = box
    out: list[dict[str, Any]] = []

    def walk(node, m: Matrix, style: dict[str, str], alpha: float) -> None:
        for el in node:
            tag = str(el.tag).rsplit("}", 1)[-1]
            if tag in ("defs", "clipPath", "title", "style") or "steam" in (el.get("class") or ""):
                continue
            here = _mul(m, transform(el.get("transform")))
            st = {**style, **{k: el.get(k) for k in ("fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity") if el.get(k) is not None}}
            al = alpha * float(el.get("opacity") or 1)
            if tag == "g":
                walk(el, here, st, al)
                continue
            if el.get("clip-path"):  # a shade inside a clip would spill over
                continue
            geo = _geometry(tag, dict(el.attrib))
            if not geo:
                continue
            fill, line = _color(st.get("fill", "#000000"), colors), _color(st.get("stroke"), colors)
            a, b, c, d, e, f = here
            pts = []
            for seg in geo:
                row: list[Any] = [seg[0]]
                for j in range(1, len(seg), 2):
                    px, py = seg[j], seg[j + 1]
                    row += [round((a * px + c * py + e - bx) / bw, 4), round((b * px + d * py + f - by) / bh, 4)]
                pts.append(row)
            scale = math.sqrt(abs(a * d - b * c))
            for color, key, extra, share in ((fill, "f", {}, "fill-opacity"), (line, "s", {"w": round(float(st.get("stroke-width") or 1) * scale / bw, 4)}, "stroke-opacity")):
                if not color:
                    continue
                shape = {key: color, **extra}
                op = round(al * float(st.get(share) or 1), 2)
                if op <= 0:
                    continue
                if op < 1:
                    shape["o"] = op
                prev = out[-1] if out else None
                # the same paint twice in a row is one shape, but not when it is see-through or would overlap a cut-out
                if prev and "o" not in shape and {k: v for k, v in prev.items() if k != "d"} == shape and len(prev["d"]) + len(pts) <= MAX_STEPS:
                    prev["d"] = prev["d"] + pts
                else:
                    out.append({**shape, "d": pts})

    try:
        walk(root, IDENTITY, {}, 1.0)
    except (ValueError, IndexError, ZeroDivisionError):
        return None
    out = [s for s in out if len(s["d"]) <= MAX_STEPS]
    return out if 0 < len(out) <= MAX_SHAPES else None
