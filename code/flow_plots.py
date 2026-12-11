"""Flowchart pictures of the three stages, in the style of the ICD-10/medication flowchart.

Each chart is written twice, from one layout:
    <name>.png      rendered with headless Chromium (skipped when no Chromium is found)
    <name>.drawio   editable in draw.io

    stage           numbers from                           output
    loose           loose/flow_numbers_loose.csv  (new)    loose/flowchart_loose.png
    strict          strict/flow_numbers_strict.csv (2010-) strict/flowchart_strict.png
    harmonized      harmonized/flow_numbers_harmonized.csv harmonized/flowchart_harmonized.png

flow_figures.write_flow() draws all three charts, after it writes the numbers. write_figure() draws the harmonized
chart straight from harmonization.log (for use without flow_figures.py).
Standalone: python flow_plots.py <loose|strict|harmonized> <PERIOD> [center name]
"""

from __future__ import annotations

import csv
import html
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from datetime import date, timedelta
from pathlib import Path

CENTER = "Ramathibodi Hospital"    # default; set CENTER_NAME in update_config.py

# Box styles of images/format/flow_diagram.drawio (the ICD-10/medication flowchart).
STYLE = {
    "db": dict(fill="#ffffff", stroke="#000000"),
    "blue": dict(fill="#dae8fc", stroke="#6c8ebf"),
    "green": dict(fill="#d5e8d4", stroke="#82b366"),
    "red": dict(fill="#f8cecc", stroke="#b85450"),
    "yellow": dict(fill="#fff2cc", stroke="#d6b656"),
}


class Chart:
    """Boxes and lines on a canvas of w x h (PNG pixels at scale 1; draw.io uses half of these units)."""

    def __init__(self, w: int, h: int):
        self.w, self.h, self.box, self.edges = w, h, [], []

    def add(self, i, kind, cx, y, w, h, title, sub="", size=12, bold=True):
        self.box.append(dict(id=i, kind=kind, x=cx - w / 2, y=y, w=w, h=h, title=title,
                             sub=sub.split("\n") if sub else [], size=size, bold=bold))

    def line(self, *pts, arrow=True):
        self.edges.append(dict(pts=list(pts), arrow=arrow))


def db_title(center: str) -> str:
    """'<center> Database', wrapped to lines of at most 30 characters so it fits the database box."""
    return "\n".join(textwrap.wrap(f"{center} Database", 30))


def n_text(v: int) -> str:
    return f"(n = {v:,})"


def period_text(period: str) -> str:
    """'2010-202512' -> '(1 Jan 2010 – 31 Dec 2025)'; '202601-202606' -> '(1 Jan 2026 – 30 Jun 2026)'."""
    start, end = period.split("-")
    s = date(int(start[:4]), int(start[4:6]) if len(start) == 6 else 1, 1)
    y, m = int(end[:4]), int(end[4:6]) if len(end) == 6 else 12
    e = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    return f"({s.day} {s:%b %Y} – {e.day} {e:%b %Y})"


# ----------------------------------------------------------------------------- layouts
def loose_chart(n: dict[str, int], period: str, center: str = CENTER) -> Chart:
    c = Chart(1720, 1220)
    c.add("db", "db", 860, 10, 520, 170, db_title(center), period_text(period) + "\nTentative data", 13)
    c.add("dx", "blue", 400, 290, 420, 110, "Dementia ICD-10 candidates", n_text(n["dx_candidates"]))
    c.add("med", "blue", 1320, 290, 420, 110, "Anti-dementia medication candidates", n_text(n["med_candidates"]))
    c.add("x", "red", 1300, 540, 420, 100, "Exclude if:",
          f"- Known dementia case of the\n  previous cohort (n = {n['known_removed']:,})", 11, False)
    for i, (cx, t, k) in enumerate([(400, "ICD Only", "icd_only"), (860, "Both", "both"),
                                    (1320, "Medication Only", "medication_only")]):
        c.add(f"g{i}", "green", cx, 800, 320, 110, t, n_text(n[k]))
    c.add("total", "green", 860, 1060, 520, 130, "Loose New Candidates", n_text(n["subjects"]), 14)
    c.line((600, 95), (400, 95), (400, 290))
    c.line((1120, 95), (1320, 95), (1320, 290))
    c.line((400, 400), (400, 470), (860, 470), (860, 740), (400, 740), (400, 800))
    c.line((1320, 400), (1320, 470), (860, 470), (860, 800))
    c.line((860, 740), (1320, 740), (1320, 800))
    c.line((1090, 590), (860, 590), arrow=False)
    c.line((400, 910), (400, 985), (860, 985), (860, 1060))
    c.line((860, 910), (860, 1060))
    c.line((1320, 910), (1320, 985), (860, 985), (860, 1060))
    return c


def strict_chart(n: dict[str, int], period: str, center: str = CENTER) -> Chart:
    c = Chart(1720, 2200)
    c.add("db", "db", 590, 10, 400, 170, db_title(center), period_text(period), 13)
    c.add("dx", "blue", 186, 335, 370, 110, "Subjects identified by ICD-10", n_text(n["dx_candidates"]))
    c.add("med", "blue", 995, 335, 400, 110, "Subjects identified by Medication", n_text(n["med_candidates"]))
    c.add("ach", "blue", 810, 630, 296, 130, "Acetylcholinesterase inhibitors", n_text(n["achei_patients"]), 11, False)
    c.add("mem", "blue", 1217, 630, 296, 130, "Memantine", n_text(n["memantine_patients"]), 11, False)
    c.add("xm", "red", 500, 760, 296, 130, "Exclude if:", f"- MCI (n = {n['excl_mci']:,})", 11, False)
    c.add("xs", "red", 1560, 760, 296, 130, "Exclude if:",
          f"- Schizophrenia (n = {n['excl_schizo']:,})\n- Radiotherapy (n = {n['excl_rt']:,})", 11, False)
    c.add("ach2", "blue", 810, 870, 296, 130, "Acetylcholinesterase inhibitors", n_text(n["achei_left"]), 11, False)
    c.add("mem2", "blue", 1217, 870, 296, 130, "Memantine", n_text(n["memantine_left"]), 11, False)
    c.add("inf", "green", 995, 1150, 296, 110, "Inferred Diagnosis", n_text(n["med_qualifying"]))
    c.add("g0", "green", 180, 1445, 260, 110, "ICD Only", n_text(n["pre_icd_only"]))
    c.add("g1", "green", 550, 1445, 296, 110, "Both", n_text(n["pre_both"]))
    c.add("g2", "green", 995, 1445, 296, 110, "Medication Only", n_text(n["inferred"]))
    c.add("coh", "green", 550, 1740, 480, 130, "Dementia Cohort", n_text(n["subjects"]), 14)
    age = f"- Younger than 18 (n = {n['below_18']:,})"
    if n.get("missing_dob"):
        age += f"\n- Missing date of birth (n = {n['missing_dob']:,})"
    c.add("xa", "red", 1000, 1890, 296, 130, "Exclude if:", age, 11, False)
    c.add("fin", "green", 550, 2040, 480, 130, "Dementia Cohort", n_text(n["cohort"]), 14)
    c.line((390, 93), (186, 93), (186, 335))
    c.line((790, 93), (995, 93), (995, 335))
    c.line((995, 445), (995, 538), (810, 538), (810, 630))
    c.line((995, 445), (995, 538), (1217, 538), (1217, 630))
    c.line((810, 760), (810, 870))
    c.line((1217, 760), (1217, 870))
    c.line((648, 825), (810, 825), arrow=False)
    c.line((1412, 825), (1217, 825), arrow=False)
    c.line((810, 1000), (810, 1075), (995, 1075), (995, 1150))
    c.line((1217, 1000), (1217, 1075), (995, 1075), (995, 1150))
    c.line((180, 445), (180, 1445))
    c.line((180, 445), (180, 1205), (550, 1205), (550, 1445))
    c.line((847, 1205), (550, 1205), (550, 1445))
    c.line((995, 1260), (995, 1445))
    c.line((180, 1555), (180, 1648), (550, 1648), (550, 1740))
    c.line((550, 1555), (550, 1740))
    c.line((995, 1555), (995, 1648), (550, 1648), (550, 1740))
    c.line((550, 1870), (550, 2040))
    c.line((852, 1955), (550, 1955), arrow=False)
    return c


def harmonized_chart(n: dict[str, int], period: str, center: str = CENTER) -> Chart:
    A, B, C = 420, 1100, 1620          # columns: MRI only, both files, ICD-10/medication only
    c = Chart(1840, 1550)
    c.add("db", "db", 1010, 10, 440, 150, db_title(center), period_text(period), 13)
    c.add("mri", "blue", 640, 260, 380, 90, "Subjects with a brain MRI", n_text(n["mri"]))
    c.add("coh", "blue", 1380, 260, 440, 90, "Dementia cohort (ICD-10/Medication)", n_text(n["cohort"]))
    c.add("mo", "blue", A, 450, 300, 90, "MRI Only", n_text(n["mri_only"]))
    c.add("both", "blue", B, 450, 380, 90, "Both MRI and ICD-10/Medication", n_text(n["both"]))
    c.add("io", "blue", C, 450, 300, 90, "ICD-10/Medication Only", n_text(n["icd_only"]))
    c.add("mo_x1", "red", 150, 590, 260, 80, "Exclude if:", f"- MRI negative (n = {n['mo_neg']:,})", 11, False)
    c.add("mo_pos", "blue", A, 720, 300, 90, "MRI positive", n_text(n["mo_pos"]), 11, False)
    c.add("mo_x2", "red", 150, 880, 260, 80, "Exclude if:", f"- MRI PDD only (n = {n['mo_pdd']:,})", 11, False)
    c.add("b_neg", "blue", B - 150, 620, 260, 90, "MRI negative", n_text(n["b_neg"]), 11, False)
    c.add("b_pos", "blue", B + 150, 620, 260, 90, "MRI positive", n_text(n["b_pos"]), 11, False)
    c.add("harm", "yellow", B, 800, 440, 90, "Subtype Harmonization (Approach 1)", n_text(n["both"]))
    c.add("b_x", "red", 740, 990, 300, 80, "Exclude if:", f"- No Dementia (n = {n['b_nodem']:,})", 11, False)
    c.add("g_mo", "green", A, 1180, 340, 90, "MRI Only: non-PDD subtypes", n_text(n["mo_keep"]))
    c.add("g_b", "green", B, 1180, 320, 90, "Both: Dementia", n_text(n["b_dem"]))
    c.add("g_io", "green", C, 1180, 300, 90, "ICD-10/Medication Only", n_text(n["icd_only"]))
    c.add("total", "green", B, 1400, 480, 130, "Harmonized Dementia Cohort", n_text(n["total"]), 14)
    c.line((790, 85), (640, 85), (640, 260))
    c.line((1230, 85), (1380, 85), (1380, 260))
    c.line((640, 350), (640, 395), (A, 395), (A, 450))
    c.line((640, 350), (640, 395), (B - 60, 395), (B - 60, 450))
    c.line((1380, 350), (1380, 395), (B + 60, 395), (B + 60, 450))
    c.line((1380, 350), (1380, 395), (C, 395), (C, 450))
    c.line((A, 540), (A, 720))
    c.line((280, 630), (A, 630), arrow=False)
    c.line((A, 810), (A, 1180))
    c.line((280, 920), (A, 920), arrow=False)
    c.line((B, 540), (B, 580), (B - 150, 580), (B - 150, 620))
    c.line((B, 540), (B, 580), (B + 150, 580), (B + 150, 620))
    c.line((B - 150, 710), (B - 150, 755), (B, 755), (B, 800))
    c.line((B + 150, 710), (B + 150, 755), (B, 755), (B, 800))
    c.line((B, 890), (B, 1180))
    c.line((890, 1030), (B, 1030), arrow=False)
    c.line((C, 540), (C, 1180))
    c.line((A, 1270), (A, 1335), (B, 1335), (B, 1400))
    c.line((B, 1270), (B, 1400))
    c.line((C, 1270), (C, 1335), (B, 1335), (B, 1400))
    return c


# ----------------------------------------------------------------------------- numbers
def csv_numbers(path: Path, column: str) -> dict[str, int]:
    with path.open(newline="", encoding="utf-8") as fh:
        return {r["key"]: int(r[column]) for r in csv.DictReader(fh) if r[column] not in ("", None)}


def log_numbers(log: Path) -> dict[str, int]:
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


# ----------------------------------------------------------------------------- output
def rounded_path(pts, r: float = 14) -> str:
    """Polyline with round corners, like the draw.io edges of the ICD-10/medication flowchart."""
    d = [f"M{pts[0][0]},{pts[0][1]}"]
    for (x0, y0), (x1, y1), (x2, y2) in zip(pts, pts[1:], pts[2:]):
        k = min(r, (abs(x1 - x0) + abs(y1 - y0)) / 2, (abs(x2 - x1) + abs(y2 - y1)) / 2)
        ax, ay = x1 - k * ((x1 > x0) - (x1 < x0)), y1 - k * ((y1 > y0) - (y1 < y0))
        bx, by = x1 + k * ((x2 > x1) - (x2 < x1)), y1 + k * ((y2 > y1) - (y2 < y1))
        d.append(f"L{ax},{ay} Q{x1},{y1} {bx},{by}")
    d.append(f"L{pts[-1][0]},{pts[-1][1]}")
    return " ".join(d)


def svg(c: Chart) -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{c.w}" height="{c.h}" viewBox="0 0 {c.w} {c.h}" '
           'font-family="Helvetica, Arial, sans-serif">',
           '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" '
           'orient="auto"><path d="M0,0 L10,5 L0,10 L3,5 z"/></marker></defs>',
           f'<rect width="{c.w}" height="{c.h}" fill="#ffffff"/>']
    for ed in c.edges:
        marker = ' marker-end="url(#a)"' if ed["arrow"] else ""
        out.append(f'<path d="{rounded_path(ed["pts"])}" fill="none" stroke="#000" stroke-width="2"{marker}/>')
    for b in c.box:
        s = STYLE[b["kind"]]
        x, y, w, h = b["x"], b["y"], b["w"], b["h"]
        if b["kind"] == "db":
            ry = 22
            out.append(f'<path d="M{x},{y+ry} L{x},{y+h-ry} A{w/2},{ry} 0 0 0 {x+w},{y+h-ry} L{x+w},{y+ry}" '
                       'fill="#fff" stroke="#000" stroke-width="2"/>')
            out.append(f'<ellipse cx="{x+w/2}" cy="{y+ry}" rx="{w/2}" ry="{ry}" fill="#fff" stroke="#000" stroke-width="2"/>')
        else:
            out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{s["fill"]}" '
                       f'stroke="{s["stroke"]}" stroke-width="2"/>')
        fs = b["size"] * 1.8
        lines = [(t, b["bold"]) for t in b["title"].split("\n")] + [(t, False) for t in b["sub"]]
        step = fs * 1.25
        top = y + h / 2 + (10 if b["kind"] == "db" else 0) - step * (len(lines) - 1) / 2 + fs * 0.35
        for k, (t, bold) in enumerate(lines):
            out.append(f'<text x="{x + w / 2}" y="{top + k * step:.1f}" text-anchor="middle" font-size="{fs:.0f}" '
                       f'font-weight="{"bold" if bold else "normal"}">{html.escape(t)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def drawio(c: Chart) -> str:
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    for b in c.box:
        k = b["kind"]
        if k == "db":
            style = ("shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=15;"
                     "fillColor=#ffffff;strokeColor=#000000;fontStyle=1;fontSize=13;")
        else:
            style = (f"rounded=1;whiteSpace=wrap;html=1;fillColor={STYLE[k]['fill']};strokeColor={STYLE[k]['stroke']};"
                     f"fontSize={b['size']};" + ("fontStyle=1;" if b["bold"] else ""))
        sub = "<br>".join(html.escape(t) for t in b["sub"])
        title = "<br>".join(html.escape(t) for t in b["title"].split("\n"))
        value = (f'{title}<div><span style="font-weight: normal;">{sub}</span></div>'
                 if b["bold"] else f"{title}<br>{sub}")
        cells.append(f'<mxCell id="{b["id"]}" value="{html.escape(value)}" style="{style}" vertex="1" parent="1">'
                     f'<mxGeometry x="{b["x"]/2}" y="{b["y"]/2}" width="{b["w"]/2}" height="{b["h"]/2}" as="geometry"/></mxCell>')
    for i, ed in enumerate(c.edges):
        p = [(x / 2, y / 2) for x, y in ed["pts"]]
        style = "edgeStyle=none;rounded=1;html=1;" + ("" if ed["arrow"] else "endArrow=none;endFill=0;")
        mids = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in p[1:-1])
        cells.append(f'<mxCell id="e{i}" style="{style}" edge="1" parent="1"><mxGeometry relative="1" as="geometry">'
                     f'<mxPoint x="{p[0][0]}" y="{p[0][1]}" as="sourcePoint"/>'
                     f'<mxPoint x="{p[-1][0]}" y="{p[-1][1]}" as="targetPoint"/>'
                     + (f'<Array as="points">{mids}</Array>' if mids else "") + "</mxGeometry></mxCell>")
    return ('<mxfile host="Electron"><diagram name="Flowchart" id="flow">'
            f'<mxGraphModel grid="1" gridSize="10" page="1" pageWidth="{c.w//2}" pageHeight="{c.h//2}">'
            f'<root>{"".join(cells)}</root></mxGraphModel></diagram></mxfile>\n')


def write_chart(c: Chart, out: Path) -> None:
    """Write out.drawio and out.png (PNG at 2x, needs Chromium)."""
    out.with_suffix(".drawio").write_text(drawio(c), encoding="utf-8")
    browser = shutil.which("chromium") or shutil.which("google-chrome") or shutil.which("chrome")
    if not browser:
        print(f"flowchart: no Chromium found, wrote {out.with_suffix('.drawio')} only")
        return
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "f.html"
        page.write_text(f'<html><body style="margin:0">{svg(c)}</body></html>', encoding="utf-8")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=2", f"--window-size={c.w},{c.h}",
                        f"--screenshot={out.with_suffix('.png')}", page.as_uri()], check=True, capture_output=True)
    print(f"flowchart: {out.with_suffix('.png')} (+ .drawio)")


def draw_flow(stage: str, stage_dir: Path, period: str, center: str = CENTER) -> None:
    """Chart of one stage from the flow_numbers csv that flow_figures.write_flow() just wrote.

    period: the window shown on the database box, e.g. '202601-202606' (loose chunk) or '2010-202606' (cohort).
    """
    column = "new" if stage == "loose" else "combined"
    n = csv_numbers(stage_dir / f"flow_numbers_{stage}.csv", column)
    chart = {"loose": loose_chart, "strict": strict_chart, "harmonized": harmonized_chart}[stage]
    write_chart(chart(n, period, center), stage_dir / f"flowchart_{stage}")


def write_figure(harm_dir: Path, period: str, center: str = CENTER) -> None:
    """Harmonized chart straight from harmonization.log (without flow_figures.py)."""
    write_chart(harmonized_chart(log_numbers(harm_dir / "harmonization.log"), period, center),
                harm_dir / "flowchart_harmonized")


if __name__ == "__main__":
    stage, period = sys.argv[1], sys.argv[2]
    root = Path(__file__).resolve().parents[2] / "data" / "identification" / period
    shown = period if stage == "loose" else f"2010-{period.split('-')[-1]}"
    draw_flow(stage, root / stage, shown, sys.argv[3] if len(sys.argv) > 3 else CENTER)
