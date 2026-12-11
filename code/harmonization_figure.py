"""Flowchart of the MRI subtype harmonization, in the style of the ICD-10/medication flowchart.

Reads the FLOWCHART NUMBERS block of <harmonized dir>/harmonization.log and writes:
    <harmonized dir>/flowchart_harmonized.drawio   editable in draw.io
    <harmonized dir>/flowchart_harmonized.png      rendered with headless Chromium (if found)

    python src/identification/harmonization_figure.py <harmonized dir> <PERIOD, e.g. 2010-202512>
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

# Box styles of images/format/flow_diagram.drawio (the ICD-10/medication flowchart).
STYLE = {
    "db": dict(fill="#ffffff", stroke="#000000"),
    "blue": dict(fill="#dae8fc", stroke="#6c8ebf"),
    "green": dict(fill="#d5e8d4", stroke="#82b366"),
    "red": dict(fill="#f8cecc", stroke="#b85450"),
    "yellow": dict(fill="#fff2cc", stroke="#d6b656"),
}
W, H = 1840, 1550
A, B, C = 420, 1100, 1620          # column centres: MRI only, both files, ICD-10/medication only


def read_numbers(log: Path) -> dict[str, int]:
    rows, on = [], False
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("FLOWCHART NUMBERS"):
            on = True
            continue
        if on:
            m = re.match(r"\s+(.+?)\s{2,}([\d,]+)$", line)
            if m:
                rows.append(int(m.group(2).replace(",", "")))
            if "Total dementia" in line:
                break
    keys = ["mri", "cohort", "mri_only", "mo_neg", "mo_pos", "mo_pdd", "mo_keep",
            "both", "b_neg", "b_pos", "b_nodem", "b_dem", "icd_only", "total"]
    if len(rows) != len(keys):
        sys.exit(f"{log}: expected {len(keys)} flowchart lines, found {len(rows)}")
    return dict(zip(keys, rows))


def period_text(period: str) -> str:
    start, end = period.split("-")
    y, m = int(end[:4]), int(end[4:6])
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    return f"(1 Jan {start} – {last.day} {last:%b %Y})"


def layout(n: dict[str, int], period: str):
    f = lambda k: f"{n[k]:,}"
    box = []   # id, kind, cx, y, w, h, title, sub, title size, bold
    def add(i, kind, cx, y, w, h, title, sub="", size=12, bold=True):
        box.append(dict(id=i, kind=kind, x=cx - w / 2, y=y, w=w, h=h, title=title, sub=sub, size=size, bold=bold))
    add("db", "db", 1010, 10, 440, 150, "Ramathibodi Hospital Database", period_text(period), 13)
    add("mri", "blue", 640, 260, 380, 90, "Subjects with a brain MRI", f"(n = {f('mri')})")
    add("coh", "blue", 1380, 260, 440, 90, "Dementia cohort (ICD-10/Medication)", f"(n = {f('cohort')})")
    add("mo", "blue", A, 450, 300, 90, "MRI Only", f"(n = {f('mri_only')})")
    add("both", "blue", B, 450, 380, 90, "Both MRI and ICD-10/Medication", f"(n = {f('both')})")
    add("io", "blue", C, 450, 300, 90, "ICD-10/Medication Only", f"(n = {f('icd_only')})")
    add("mo_x1", "red", 150, 590, 260, 80, "Exclude if:", f"- MRI negative (n = {f('mo_neg')})", 11, False)
    add("mo_pos", "blue", A, 720, 300, 90, "MRI positive", f"(n = {f('mo_pos')})", 11, False)
    add("mo_x2", "red", 150, 880, 260, 80, "Exclude if:", f"- MRI PDD only (n = {f('mo_pdd')})", 11, False)
    add("b_neg", "blue", B - 150, 620, 260, 90, "MRI negative", f"(n = {f('b_neg')})", 11, False)
    add("b_pos", "blue", B + 150, 620, 260, 90, "MRI positive", f"(n = {f('b_pos')})", 11, False)
    add("harm", "yellow", B, 800, 440, 90, "Subtype Harmonization (Approach 1)", f"(n = {f('both')})")
    add("b_x", "red", 740, 990, 300, 80, "Exclude if:", f"- No Dementia (n = {f('b_nodem')})", 11, False)
    add("g_mo", "green", A, 1180, 340, 90, "MRI Only: non-PDD subtypes", f"(n = {f('mo_keep')})")
    add("g_b", "green", B, 1180, 320, 90, "Both: Dementia", f"(n = {f('b_dem')})")
    add("g_io", "green", C, 1180, 300, 90, "ICD-10/Medication Only", f"(n = {f('icd_only')})")
    add("total", "green", B, 1400, 480, 130, "Harmonized Dementia Cohort", f"(n = {f('total')})", 14)

    edges = []  # list of points; arrow at the end unless arrow=False
    def e(pts, arrow=True, dashed=False):
        edges.append(dict(pts=pts, arrow=arrow, dashed=dashed))
    e([(790, 85), (640, 85), (640, 260)])                       # db -> MRI
    e([(1230, 85), (1380, 85), (1380, 260)])                    # db -> cohort
    e([(640, 350), (640, 395), (A, 395), (A, 450)])             # MRI -> MRI only
    e([(640, 350), (640, 395), (B - 60, 395), (B - 60, 450)])   # MRI -> both
    e([(1380, 350), (1380, 395), (B + 60, 395), (B + 60, 450)]) # cohort -> both
    e([(1380, 350), (1380, 395), (C, 395), (C, 450)])           # cohort -> ICD only
    e([(A, 540), (A, 720)])                                     # MRI only -> positive
    e([(280, 630), (A, 630)], arrow=False)                      # exclusion: negative
    e([(A, 810), (A, 1180)])                                    # positive -> non-PDD
    e([(280, 920), (A, 920)], arrow=False)                      # exclusion: PDD only
    e([(B, 540), (B, 580), (B - 150, 580), (B - 150, 620)])     # both -> negative
    e([(B, 540), (B, 580), (B + 150, 580), (B + 150, 620)])     # both -> positive
    e([(B - 150, 710), (B - 150, 755), (B, 755), (B, 800)])     # negative -> harmonization
    e([(B + 150, 710), (B + 150, 755), (B, 755), (B, 800)])     # positive -> harmonization
    e([(B, 890), (B, 1180)])                                    # harmonization -> dementia
    e([(890, 1030), (B, 1030)], arrow=False)                    # exclusion: No Dementia
    e([(C, 540), (C, 1180)])                                    # ICD only -> green
    e([(A, 1270), (A, 1335), (B, 1335), (B, 1400)])             # -> total
    e([(B, 1270), (B, 1400)])
    e([(C, 1270), (C, 1335), (B, 1335), (B, 1400)])
    return box, edges


def rounded_path(pts, r: float = 14) -> str:
    """Polyline with round corners, like the draw.io edges of the ICD-10/medication flowchart."""
    d = [f"M{pts[0][0]},{pts[0][1]}"]
    for (x0, y0), (x1, y1), (x2, y2) in zip(pts, pts[1:], pts[2:]):
        l1, l2 = abs(x1 - x0) + abs(y1 - y0), abs(x2 - x1) + abs(y2 - y1)
        k = min(r, l1 / 2, l2 / 2)
        ax, ay = x1 - k * ((x1 > x0) - (x1 < x0)), y1 - k * ((y1 > y0) - (y1 < y0))
        bx, by = x1 + k * ((x2 > x1) - (x2 < x1)), y1 + k * ((y2 > y1) - (y2 < y1))
        d.append(f"L{ax},{ay} Q{x1},{y1} {bx},{by}")
    d.append(f"L{pts[-1][0]},{pts[-1][1]}")
    return " ".join(d)


def svg(box, edges) -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           'font-family="Helvetica, Arial, sans-serif">',
           '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" '
           'orient="auto"><path d="M0,0 L10,5 L0,10 L3,5 z"/></marker></defs>',
           f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    for ed in edges:
        d = rounded_path(ed["pts"])
        marker = ' marker-end="url(#a)"' if ed["arrow"] else ""
        out.append(f'<path d="{d}" fill="none" stroke="#000" stroke-width="2" stroke-linejoin="round"{marker}/>')
    for b in box:
        s = STYLE[b["kind"]]
        x, y, w, h = b["x"], b["y"], b["w"], b["h"]
        if b["kind"] == "db":
            ry = 22
            out.append(f'<path d="M{x},{y+ry} L{x},{y+h-ry} A{w/2},{ry} 0 0 0 {x+w},{y+h-ry} L{x+w},{y+ry}" '
                       f'fill="#fff" stroke="#000" stroke-width="2"/>')
            out.append(f'<ellipse cx="{x+w/2}" cy="{y+ry}" rx="{w/2}" ry="{ry}" fill="#fff" stroke="#000" stroke-width="2"/>')
        else:
            out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{s["fill"]}" '
                       f'stroke="{s["stroke"]}" stroke-width="2"/>')
        cx, cy = x + w / 2, y + h / 2 + (8 if b["kind"] == "db" else 0)
        fs = b["size"] * 1.8
        out.append(f'<text x="{cx}" y="{cy - fs * 0.25}" text-anchor="middle" font-size="{fs:.0f}" '
                   f'font-weight="{"bold" if b["bold"] else "normal"}">{html.escape(b["title"])}</text>')
        out.append(f'<text x="{cx}" y="{cy + fs * 1.0}" text-anchor="middle" font-size="{fs:.0f}">'
                   f'{html.escape(b["sub"])}</text>')
    out.append("</svg>")
    return "\n".join(out)


def drawio(box, edges) -> str:
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    for b in box:
        k = b["kind"]
        if k == "db":
            style = ("shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=15;"
                     "fillColor=#ffffff;strokeColor=#000000;fontStyle=1;fontSize=13;")
        else:
            style = (f"rounded=1;whiteSpace=wrap;html=1;fillColor={STYLE[k]['fill']};strokeColor={STYLE[k]['stroke']};"
                     f"fontSize={b['size']};" + ("fontStyle=1;" if b["bold"] else ""))
        sub = html.escape(b["sub"])
        value = (f'{html.escape(b["title"])}<div><span style="font-weight: normal;">{sub}</span></div>'
                 if b["bold"] else f"{html.escape(b['title'])}<br>{sub}")
        # draw.io boxes are half the size of the PNG canvas (PNG is drawn at 2x).
        cells.append(f'<mxCell id="{b["id"]}" value="{html.escape(value)}" style="{style}" vertex="1" parent="1">'
                     f'<mxGeometry x="{b["x"]/2}" y="{b["y"]/2}" width="{b["w"]/2}" height="{b["h"]/2}" as="geometry"/></mxCell>')
    for i, ed in enumerate(edges):
        p = [(x / 2, y / 2) for x, y in ed["pts"]]
        style = "edgeStyle=none;rounded=1;html=1;" + ("" if ed["arrow"] else "endArrow=none;endFill=0;")
        mids = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in p[1:-1])
        cells.append(f'<mxCell id="e{i}" style="{style}" edge="1" parent="1"><mxGeometry relative="1" as="geometry">'
                     f'<mxPoint x="{p[0][0]}" y="{p[0][1]}" as="sourcePoint"/>'
                     f'<mxPoint x="{p[-1][0]}" y="{p[-1][1]}" as="targetPoint"/>'
                     + (f'<Array as="points">{mids}</Array>' if mids else "") + "</mxGeometry></mxCell>")
    return ('<mxfile host="Electron"><diagram name="Harmonization" id="harm">'
            f'<mxGraphModel grid="1" gridSize="10" page="1" pageWidth="{W//2}" pageHeight="{H//2}">'
            f'<root>{"".join(cells)}</root></mxGraphModel></diagram></mxfile>\n')


def write_figure(harm_dir: Path, period: str) -> None:
    n = read_numbers(harm_dir / "harmonization.log")
    box, edges = layout(n, period)
    (harm_dir / "flowchart_harmonized.drawio").write_text(drawio(box, edges), encoding="utf-8")
    browser = shutil.which("chromium") or shutil.which("google-chrome") or shutil.which("chrome")
    if not browser:
        print("flowchart: no Chromium found, wrote the .drawio only")
        return
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "f.html"
        page.write_text(f'<html><body style="margin:0">{svg(box, edges)}</body></html>', encoding="utf-8")
        png = harm_dir / "flowchart_harmonized.png"
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                        f"--window-size={W},{H}", f"--screenshot={png}", page.as_uri()],
                       check=True, capture_output=True)
    print(f"flowchart: {harm_dir / 'flowchart_harmonized.png'} and .drawio (total {n['total']:,})")


if __name__ == "__main__":
    write_figure(Path(sys.argv[1]), sys.argv[2])
