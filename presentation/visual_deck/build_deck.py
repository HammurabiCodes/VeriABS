"""Build the chart-led VeriABS deck as an editable .pptx (native PowerPoint charts).

Numbers are copied exactly from output/revised/*.csv on main (commit c039b0b).
"""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
import sys

FONT = "Arial"
NAVY = RGBColor(0x14, 0x1F, 0x33)
NAVY2 = RGBColor(0x1E, 0x2A, 0x3F)
PAPER = RGBColor(0xF6, 0xF3, 0xEC)
PAPER2 = RGBColor(0xEC, 0xE6, 0xDA)
INK = RGBColor(0x1E, 0x2A, 0x3F)
MUTED = RGBColor(0x5B, 0x65, 0x76)
MUTED_D = RGBColor(0xB8, 0xC2, 0xD3)
WHITE = RGBColor(0xFA, 0xF8, 0xF3)
V1 = RGBColor(0x4C, 0x6A, 0x92)   # slate blue
V2 = RGBColor(0x3E, 0x8A, 0x78)   # teal
V3 = RGBColor(0xC9, 0x8B, 0x3C)   # amber
V3L = RGBColor(0xE8, 0xC9, 0x96)
RED = RGBColor(0xB5, 0x4A, 0x3A)
GRID = RGBColor(0xD9, 0xD3, 0xC6)

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]


def bg(slide, color):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = color


def text(slide, x, y, w, h, s, size=18, bold=False, color=INK, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, italic=False, spacing=1.1):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.02)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = anchor
    lines = s if isinstance(s, list) else [s]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        runs = line if isinstance(line, list) else [(line, {})]
        for r in runs:
            if isinstance(r, str):
                r = (r, {})
            run = p.add_run()
            run.text = r[0]
            fo = run.font
            fo.name = FONT
            fo.size = Pt(r[1].get("size", size))
            fo.bold = r[1].get("bold", bold)
            fo.italic = r[1].get("italic", italic)
            fo.color.rgb = r[1].get("color", color)
    return tb


def box(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08):
    sh = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(1.25)
    sh.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        sh.adjustments[0] = radius
    return sh


def label_in(sh, s, size=16, bold=False, color=WHITE, align=PP_ALIGN.CENTER):
    tf = sh.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.08)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    lines = s if isinstance(s, list) else [s]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        runs = line if isinstance(line, list) else [(line, {})]
        for r in runs:
            if isinstance(r, str):
                r = (r, {})
            run = p.add_run()
            run.text = r[0]
            run.font.name = FONT
            run.font.size = Pt(r[1].get("size", size))
            run.font.bold = r[1].get("bold", bold)
            run.font.color.rgb = r[1].get("color", color)


def arrow(slide, x1, y1, x2, y2, color=MUTED, w=2):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    from lxml import etree
    tail = etree.SubElement(ln, "{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd")
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    return c


def header(slide, eyebrow, title, dark=False, eyebrow_color=None):
    text(slide, 0.7, 0.45, 12, 0.4, eyebrow.upper(), size=13, bold=True,
         color=eyebrow_color or (V3 if dark else V1))
    text(slide, 0.7, 0.8, 12, 1.0, title, size=32, bold=True, color=WHITE if dark else INK)


def foot(slide, s, dark=False, y=6.85):
    text(slide, 0.7, y, 11.9, 0.45, s, size=11, color=MUTED_D if dark else MUTED)


def pagenum(slide, n, dark=False):
    text(slide, 12.2, 7.0, 0.6, 0.3, str(n), size=11, color=MUTED_D if dark else MUTED, align=PP_ALIGN.RIGHT)


def notes(slide, s):
    slide.notes_slide.notes_text_frame.text = s


def style_axis(ax, size=14, color=INK, visible=True, gridlines=False):
    ax.has_major_gridlines = gridlines
    if gridlines:
        ax.major_gridlines.format.line.color.rgb = GRID
    ax.tick_labels.font.size = Pt(size)
    ax.tick_labels.font.name = FONT
    ax.tick_labels.font.color.rgb = color
    ax.format.line.color.rgb = GRID
    if not visible:
        ax.tick_label_position = XL_TICK_LABEL_POSITION.NONE
        ax.format.line.fill.background()


def chart_font(chart, color=INK):
    chart.font.name = FONT
    chart.font.size = Pt(14)
    chart.font.color.rgb = color


slides_n = [0]


def new(color):
    s = prs.slides.add_slide(BLANK)
    bg(s, color)
    slides_n[0] += 1
    return s


# ---------------------------------------------------------------- 1 cover
s = new(NAVY)
box(s, 0, 0, 0.18, 7.5, V3, shape=MSO_SHAPE.RECTANGLE)
text(s, 0.9, 1.0, 11, 0.4, "GENERATIVE AI & TEXTUAL ANALYSIS IN FINANCE  ·  FINAL PROJECT", size=14, bold=True, color=V3)
text(s, 0.9, 1.6, 11, 1.4, "VeriABS", size=88, bold=True, color=WHITE)
text(s, 0.9, 3.2, 8.6, 1.2, "Do retrieval and source verification make AI more reliable at reading auto ABS prospectuses?",
     size=24, color=MUTED_D)
# three version chips with the headline numbers
for i, (c, lab, num) in enumerate([(V1, "V1 Full document", "316/317"), (V2, "V2 Retrieval", "315/317"),
                                   (V3, "V3 Retrieval + verification", "309/317")]):
    b = box(s, 0.9 + i * 3.25, 4.55, 3.05, 1.1, NAVY2, line=c)
    label_in(b, [[(num, {"size": 28, "bold": True, "color": WHITE})], [(lab, {"size": 13, "color": MUTED_D})]])
text(s, 0.9, 5.75, 11, 0.4, "Fields right out of 317 disclosed, 27 holdout deals (revised scoring)", size=12, color=MUTED_D, italic=True)
text(s, 0.9, 6.55, 11.5, 0.5, "Zaina Tamimi  ·  MS in Business Analytics, Fintech track  ·  Rutgers University  ·  December 9, 2026",
     size=15, color=WHITE)
notes(s, "Good [morning/afternoon]. My project is VeriABS, short for Verified AI for Asset-Backed Securities. I tested whether two popular controls, retrieval and source-quote verification, make a large language model more accurate when it pulls key numbers out of auto loan ABS prospectuses. I spent six years in credit underwriting, so this is a problem I know from the analyst side. The three numbers on screen are the punchline: how many of 317 disclosed fields each version got right. I'll explain how I got there.")

# ---------------------------------------------------------------- 2 problem: 200 pages, 12 numbers
s = new(PAPER)
header(s, "The problem", "Key numbers are buried in 200-page filings")
# page grid 20 x 10 = 200 pages, 12 highlighted
hi = {7, 18, 33, 46, 59, 61, 88, 104, 121, 137, 160, 183}
gx, gy, cw, ch, gap = 0.75, 2.05, 0.27, 0.36, 0.06
for k in range(200):
    r, c = divmod(k, 20)
    col = V3 if k in hi else RGBColor(0xD6, 0xDD, 0xE8)
    box(s, gx + c * (cw + gap), gy + r * (ch + gap), cw, ch, col, shape=MSO_SHAPE.RECTANGLE)
text(s, 0.75, 6.3, 6.6, 0.4, [[("■ ", {"color": RGBColor(0xD6, 0xDD, 0xE8)}), ("one page   ", {}),
                               ("■ ", {"color": V3}), ("a page holding one of the 12 key numbers (illustrative)", {})]],
     size=13, color=MUTED)
# stats column
for i, (big, lab) in enumerate([("~600,000", "characters in a typical 2025 auto ABS prospectus (Form 424B5), about 120k to 500k AI tokens"),
                                ("12", "key terms an analyst needs: FICO, APR, terms, reserve account, overcollateralization"),
                                ("1", "confident wrong number can cost more in credit work than a slow answer")]):
    y = 2.0 + i * 1.5
    text(s, 7.75, y, 5.0, 0.7, big, size=40, bold=True, color=[V1, V3, RED][i])
    text(s, 7.75, y + 0.72, 5.0, 0.7, lab, size=15, color=INK)
notes(s, "Each auto ABS deal comes with a prospectus that runs to hundreds of pages. The grid is the picture: two hundred pages, and an analyst needs maybe a dozen numbers scattered across tables, summaries and glossaries, like the weighted average FICO, the reserve account and the overcollateralization. Language models can read these documents, but the worry everyone has is hallucination: a confident number that is not in the filing.")
pagenum(s, 2)

# ---------------------------------------------------------------- 3 question
s = new(PAPER2)
header(s, "Research question", "Do two popular controls make AI more reliable?")
for i, (c, tag, h, t) in enumerate([
        (V2, "H1  ·  RETRIEVAL", "Finding the right sections first improves accuracy",
         "Test: accuracy of V2 (retrieved sections) vs. V1 (full document)"),
        (V3, "H2  ·  VERIFICATION", "Requiring a checked source quote reduces hallucination",
         "Test: hallucination rate of V3 (quote + checks) vs. V2")]):
    x = 0.7 + i * 6.1
    b = box(s, x, 2.1, 5.8, 3.4, WHITE)
    box(s, x, 2.1, 5.8, 0.14, c, shape=MSO_SHAPE.RECTANGLE)
    # icon circle
    ic = box(s, x + 0.4, 2.55, 0.9, 0.9, c, shape=MSO_SHAPE.OVAL)
    label_in(ic, "H1" if i == 0 else "H2", size=20, bold=True)
    text(s, x + 1.5, 2.6, 4.1, 0.4, tag, size=13, bold=True, color=c)
    text(s, x + 0.4, 3.65, 5.1, 1.0, h, size=24, bold=True)
    text(s, x + 0.4, 4.75, 5.1, 0.6, t, size=15, color=MUTED)
b = box(s, 0.7, 5.85, 11.9, 0.8, NAVY)
label_in(b, "A “no difference” result is still a finding: it would mean the extra steps aren’t worth their cost.", size=17)
notes(s, "Two hypotheses. H1: retrieval, meaning I first find the relevant sections and only send those, improves accuracy. H2: verification, meaning the model must give a verbatim source quote that gets checked, reduces hallucination. I decided up front that a null result counts, because that tells a firm the extra engineering isn’t worth it.")
pagenum(s, 3)

# ---------------------------------------------------------------- 4 data
s = new(PAPER)
header(s, "Data", "30 auto ABS deals; key checked against the filings")
# donut: credit tier
cd = CategoryChartData()
cd.categories = ["Prime", "Subprime", "Near-prime"]
cd.add_series("Deals", (16, 13, 1))
gf = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(0.5), Inches(1.9), Inches(4.4), Inches(4.2), cd)
ch = gf.chart
ch.has_title = False
chart_font(ch)
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.BOTTOM
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(14)
pl = ch.plots[0]
pl.has_data_labels = True
pl.data_labels.show_value = True
pl.data_labels.font.size = Pt(18)
pl.data_labels.font.bold = True
pl.data_labels.font.color.rgb = WHITE
for idx, c in enumerate([V1, V3, V2]):
    pt = pl.series[0].points[idx]
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = c
text(s, 0.5, 1.75, 4.4, 0.4, "30 deals by credit tier", size=15, bold=True, align=PP_ALIGN.CENTER)
# split bar: 3 dev vs 27 holdout
text(s, 5.3, 1.85, 7.3, 0.4, "Split: tune on 3, test on 27", size=15, bold=True)
b = box(s, 5.3, 2.3, 7.3 * 3 / 30, 0.7, V3, shape=MSO_SHAPE.RECTANGLE)
label_in(b, "3", size=18, bold=True)
b = box(s, 5.3 + 7.3 * 3 / 30, 2.3, 7.3 * 27 / 30, 0.7, V1, shape=MSO_SHAPE.RECTANGLE)
label_in(b, "27 holdout deals", size=18, bold=True)
text(s, 5.3, 3.05, 7.3, 0.4, "Development: CarMax, Santander, Honda", size=12, color=MUTED)
for i, (big, lab) in enumerate([("15", "sponsors, Toyota and Honda to Exeter and Bridgecrest"),
                                ("12", "fields per deal: 8 pool statistics, 4 structural terms"),
                                ("360", "answer-key rows, each with a value, and a page and quote where available"),
                                ("52", "sampled audit rows marked reviewed, no value changes, no separate log")]):
    x = 5.3 + (i % 2) * 3.7
    y = 3.65 + (i // 2) * 1.45
    text(s, x, y, 3.5, 0.6, big, size=36, bold=True, color=V1)
    text(s, x, y + 0.65, 3.5, 0.7, lab, size=13)
foot(s, "Source: public SEC EDGAR filings (Form 424B5). First 10 deals checked in full by hand. Key frozen before the holdout run; 7 labels corrected afterwards, each logged and disclosed.")
notes(s, "Thirty deals, as Professor Zhang required, from fifteen sponsors, from Toyota and Honda to Exeter and Bridgecrest. The donut shows the credit mix: sixteen prime, thirteen subprime and one near-prime. The bar shows the split: three development deals for tuning, twenty-seven holdout deals for the real test. Twelve fields each. I built the answer key with a page number and the exact quote where available, checked the first ten deals by hand, and audited a random 25 percent of the rest: all 52 sampled rows were marked reviewed with no recorded value changes, though no separate audit log was kept. I froze the key before the holdout run. After the run I corrected seven labels where the key did not match what the filing states; each one is logged with its page and reason, and I report the original scores next to the revised ones.")
pagenum(s, 4)

# ---------------------------------------------------------------- 5 pipeline
s = new(PAPER2)
header(s, "Method", "Three versions, same model, only the method changes")
lanes = [
    (V1, "V1  BASELINE", [("Prospectus", "whole document"), ("Gemini", "1 call · all 12 fields")]),
    (V2, "V2  RETRIEVAL", [("Prospectus", "split into sections"), ("Keyword search", "top 7 sections per group"),
                          ("Gemini", "2 calls · 8 + 4 fields")]),
    (V3, "V3  + VERIFICATION", [("Retrieval", "as in V2"), ("Gemini + quote", "must quote its source"),
                               ("Code check", "quote in filing, holds the number?"), ("Model check", "does it fit the field?")]),
]
for li, (c, name, steps) in enumerate(lanes):
    y = 1.95 + li * 1.45
    tagb = box(s, 0.7, y, 2.0, 1.05, c)
    label_in(tagb, name, size=14, bold=True)
    x = 3.0
    w = (7.9 - 0.3 * len(steps)) / len(steps) if len(steps) == 4 else 2.05
    for si, (t1, t2) in enumerate(steps):
        b = box(s, x, y, w, 1.05, WHITE, line=c)
        label_in(b, [[(t1, {"size": 15, "bold": True, "color": INK})], [(t2, {"size": 11, "color": MUTED})]])
        arrow(s, x + w + 0.03, y + 0.525, x + w + 0.27, y + 0.525, color=c)
        x += w + 0.3
    out = box(s, x, y, 12.63 - x, 1.05, c)
    label_in(out, "Answers" if li < 2 else "Accept · Flag · Withhold", size=13, bold=True)
b = box(s, 0.7, 6.4, 11.93, 0.55, NAVY)
label_in(b, "All versions: gemini-3.5-flash  ·  temperature 0  ·  structured JSON output  ·  every response saved and logged", size=14)
notes(s, "This is the pipeline. Same model, same temperature, same output format. V1 sends the whole document in one call. V2 uses simple keyword retrieval, which I chose over embeddings because it’s transparent and free, and it splits the fields into two calls, eight collateral and four structural, so V1 versus V2 changes two things at once. V3 adds verification in two steps: an objective code check that the quote really is in the filing and holds the number, and a model check that the quote fits the field. If either fails, the answer is withheld and flagged for a human.")
pagenum(s, 5)

# ---------------------------------------------------------------- 6 research design timeline
s = new(PAPER)
header(s, "Research design", "Tune on 3 deals, freeze, then test on 27")
steps = [(V3, "Develop", "3 deals", "Fix parser, retrieval 5 → 7 sections, prompt v1"),
         (V3, "Tune", "82% → 100%", "V2 and V3 on the dev deals, before → after tuning"),
         (NAVY, "Freeze", "Dec 7", "Prompts and retrieval locked before the first holdout call"),
         (V1, "Test", "27 deals", "324 field slots, 317 disclosed in the filings"),
         (RED, "Revise (post-hoc)", "7 labels", "Scoring rules and 7 key labels revised after the run, logged")]
box(s, 0.9, 3.05, 11.5, 0.08, GRID, shape=MSO_SHAPE.RECTANGLE)
for i, (c, t, big, d) in enumerate(steps):
    x = 0.7 + i * 2.42
    dot = box(s, x + 0.85, 2.75, 0.68, 0.68, c, shape=MSO_SHAPE.OVAL)
    label_in(dot, str(i + 1), size=16, bold=True)
    text(s, x, 3.6, 2.3, 0.4, t, size=15, bold=True, color=c, align=PP_ALIGN.CENTER)
    text(s, x, 3.98, 2.3, 0.6, big, size=26, bold=True, align=PP_ALIGN.CENTER)
    text(s, x, 4.6, 2.3, 1.0, d, size=12, color=MUTED, align=PP_ALIGN.CENTER)
text(s, 0.7, 5.75, 11.9, 0.4, "How each answer is scored", size=14, bold=True)
for i, (c, t, d) in enumerate([(V2, "Correct", "the value or rule the filing states"),
                               (V3, "Missed · Withheld", "NOT_FOUND although stated · gate removed it"),
                               (V1, "Wrong value", "a real filing number, wrong field"),
                               (RED, "Hallucination", "a number nowhere in the filing")]):
    x = 0.7 + i * 3.0
    box(s, x, 6.2, 0.22, 0.22, c, shape=MSO_SHAPE.OVAL)
    text(s, x + 0.32, 6.13, 2.65, 0.7, [[(t, {"bold": True})], [(d, {"size": 11, "color": MUTED})]], size=13)
notes(s, "This is the part I’m most careful about. Read the timeline left to right. I tuned everything on three development deals, where V2 and V3 went from 82 to 100 percent, then froze the prompts and settings on December 7 before touching the 27 holdout deals. That avoids overfitting, the same idea as a train and test split. One honest caveat, the red step: I revised the scoring rules and seven key labels after the holdout run, so those results are post-hoc, and the original scores are kept for comparison. Accuracy counts only fields the filing actually states, so a correct NOT_FOUND is never penalized.")
pagenum(s, 6)

# ---------------------------------------------------------------- 7 headline chart
s = new(NAVY)
header(s, "Headline result  ·  27 holdout deals  ·  revised scoring (post-hoc)",
       "Full document ≈ retrieval; the gate costs accuracy", dark=True)
cd = CategoryChartData()
cats = ["V1 Full document", "V2 Retrieval", "V3 before verification", "V3 after verification"]
cd.categories = cats
cd.add_series("Fields right out of 317", (316, 315, 315, 309))
gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.6), Inches(1.95), Inches(7.4), Inches(4.3), cd)
ch = gf.chart
ch.has_title = False
chart_font(ch, WHITE)
ch.has_legend = False
pl = ch.plots[0]
pl.gap_width = 45
pl.has_data_labels = True
dl = pl.data_labels
dl.number_format = '0"/317"'
dl.number_format_is_linked = False
dl.position = XL_LABEL_POSITION.INSIDE_END
dl.font.size = Pt(18)
dl.font.bold = True
dl.font.color.rgb = WHITE
for idx, c in enumerate([V1, V2, V3L, V3]):
    pt = pl.series[0].points[idx]
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = c
ca = ch.category_axis
ca.reverse_order = True
style_axis(ca, 15, WHITE)
va = ch.value_axis
va.minimum_scale = 0
va.maximum_scale = 317
style_axis(va, 12, MUTED_D, visible=False)
text(s, 0.7, 6.2, 7.3, 0.4, "Bars start at zero: the versions differ by at most 7 of 317 fields.", size=12, italic=True, color=MUTED_D)
# right: accuracy % and misses
rows = [("V1", "99.7%", "0", "0"), ("V2", "99.4%", "0", "2"), ("V3 before gate", "99.4%", "0", "2"), ("V3 after gate", "97.5%", "0", "2 + 6")]
text(s, 8.4, 2.0, 4.3, 0.4, [[("Accuracy   ", {"bold": True}), ("Halluc.   ", {"bold": True}), ("Missed + withheld", {"bold": True})]],
     size=12, color=MUTED_D)
for i, (v, a, h, m) in enumerate(rows):
    y = 2.45 + i * 0.85
    c = [V1, V2, V3L, V3][i]
    box(s, 8.4, y, 0.12, 0.65, c, shape=MSO_SHAPE.RECTANGLE)
    text(s, 8.65, y - 0.02, 1.6, 0.7, [[(v, {"size": 12, "color": MUTED_D})], [(a, {"size": 22, "bold": True})]], color=WHITE)
    text(s, 10.25, y + 0.2, 0.8, 0.5, h, size=20, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    text(s, 11.1, y + 0.2, 1.5, 0.5, m, size=20, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
foot(s, "Disclosure: rescored after the run on the same saved answers; all of the gain comes from answer-key corrections made after the run. Reserve floors scored alike in every deal (earlier Carvana label: V1 315). Original scorer: 312, 311, 305 of 320.",
     dark=True, y=6.6)
notes(s, "This bar chart is the headline. Each bar is how many of the 317 disclosed fields a version got right, and the bars start at zero so the gaps are not exaggerated. On 27 holdout deals, full-document extraction got 316 of 317 right and retrieval 315 under the revised scoring. V3 also had 315 right before verification; the gate then withheld six answers that matched the key, leaving 309. Neither hypothesis is supported in this sample. This rescoring was done after the holdout run, on the same saved answers. Hallucination here means a number that appears nowhere in the filing, and the scorer found none in any version. The original scorer gave 312, 311 and 305 out of 320: the ranking is the same. All of the gain comes from correcting the answer key after seeing the outputs; the model’s answers did not change. One of those decisions, scoring every “at least” reserve floor alike, is what puts V1 one answer ahead of V2.")
pagenum(s, 7, dark=True)

# ---------------------------------------------------------------- 8 zero hallucinations statement
s = new(V2)
text(s, 0.9, 0.9, 11.5, 0.4, "THE NUMBER EVERYONE WORRIES ABOUT", size=14, bold=True, color=WHITE)
text(s, 0.9, 1.4, 5.0, 3.6, "0", size=260, bold=True, color=WHITE)
text(s, 5.6, 2.2, 7.0, 1.6, "numeric hallucinations in any version", size=40, bold=True, color=WHITE)
text(s, 5.6, 3.85, 6.9, 1.6, "Across all 972 holdout answers (27 deals × 12 fields × 3 versions), the scorer found no number that is absent from the filing.",
     size=20, color=WHITE)
b = box(s, 0.9, 5.65, 11.6, 1.0, RGBColor(0x2F, 0x6E, 0x60))
label_in(b, "Caveat: this is the filing-wide rule, a low bar. A real filing number in the wrong field still counts as a “wrong value”, not a hallucination.",
         size=15)
notes(s, "Here is the number everyone worries about with generative AI: zero. Across all 972 holdout answers, no version returned a number that appears nowhere in the filing. I want to be precise about what that means. The test is filing-wide: every number in an answer must appear somewhere in the filing. That is a low bar, because a real number in the wrong field passes it, and that case is scored separately as a wrong value. It also means H2 can’t be confirmed: there was no hallucination for verification to reduce.")
pagenum(s, 8)

# ---------------------------------------------------------------- 9 cost chart
s = new(PAPER)
header(s, "H1  ·  Retrieval", "Retrieval: same accuracy, about 5× fewer tokens")
cd = CategoryChartData()
cd.categories = ["V1 Full document", "V2 Retrieval", "V3 Retrieval + verification"]
cd.add_series("Extraction input", (5645815 / 1e6, 1049020 / 1e6, 1051774 / 1e6))
cd.add_series("Extraction output + thinking", (84280 / 1e6, 97299 / 1e6, 142251 / 1e6))
cd.add_series("Verifier calls", (0, 0, 183261 / 1e6))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(0.6), Inches(1.85), Inches(7.6), Inches(4.75), cd)
ch = gf.chart
ch.has_title = False
chart_font(ch)
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.BOTTOM
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(13)
pl = ch.plots[0]
pl.gap_width = 70
for ser, c in zip(pl.series, [V1, V3L, V3]):
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = c
style_axis(ch.category_axis, 14)
va = ch.value_axis
va.minimum_scale = 0
va.maximum_scale = 6.5
va.major_unit = 1
va.tick_labels.number_format = '0"M"'
va.tick_labels.number_format_is_linked = False
style_axis(va, 12, MUTED, gridlines=True)
# totals above bars
for i, (t, acc) in enumerate([("5.73M", "316/317"), ("1.15M", "315/317"), ("1.38M", "309/317")]):
    pass
text(s, 0.75, 1.7, 7.4, 0.4, "Total tokens, 27 holdout deals:  V1 5.73M  ·  V2 1.15M  ·  V3 1.38M", size=13, bold=True, color=INK)
# callout
text(s, 8.6, 1.95, 4.1, 1.2, "81.4%", size=72, bold=True, color=V2)
text(s, 8.6, 3.2, 4.1, 0.9, "fewer extraction input tokens for V2 than V1", size=20, bold=True)
text(s, 8.6, 4.15, 4.1, 0.9, [[("Accuracy barely moved: ", {"bold": True}), ("316/317 → 315/317", {})]], size=16)
text(s, 8.6, 4.95, 4.1, 1.6, "V1 and V2 also differ in grouping (one 12-field call vs two calls of 8 and 4 fields), so this compares two designs. Latency and dollar cost were not measured.",
     size=12, color=MUTED)
notes(s, "H1 is not supported: retrieval didn’t make the model more accurate. But look at the size of the bars. Each bar stacks the tokens a version used: the blue part is the text we send in, the light part is what the model writes and thinks, and the dark amber on V3 is the extra verifier calls. V2 sent 81.4 percent fewer extraction input tokens than V1. Two honest caveats. V1 and V2 differ in two ways at once, the text and the grouping of fields. And these are token counts from Gemini’s own usage records, including the verifier calls and thinking tokens that the first run log left out; I didn’t measure time or dollar cost.")
pagenum(s, 9)

# ---------------------------------------------------------------- 10 verification gate
s = new(PAPER2)
header(s, "H2  ·  Verification", "The gate removed six correct answers")
# waterfall-ish: 315 -> -6 -> 309 as stacked columns with invisible base
cd = CategoryChartData()
cd.categories = ["Right before the gate", "Withheld by the gate", "Right after the gate"]
cd.add_series("base", (0, 309, 0))
cd.add_series("value", (315, 6, 309))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(0.6), Inches(1.9), Inches(6.4), Inches(4.4), cd)
ch = gf.chart
ch.has_title = False
chart_font(ch)
ch.has_legend = False
pl = ch.plots[0]
pl.gap_width = 55
base, val = pl.series
base.format.fill.background()
val.format.fill.solid()
val.format.fill.fore_color.rgb = V3L
for idx, c in enumerate([V3L, RED, V3]):
    p = val.points[idx]
    p.format.fill.solid()
    p.format.fill.fore_color.rgb = c
val_dl = val.data_labels
val.data_labels.show_value = True
val_dl.font.size = Pt(18)
val_dl.font.bold = True
val_dl.position = XL_LABEL_POSITION.INSIDE_END
val_dl.font.color.rgb = WHITE
va = ch.value_axis
va.minimum_scale = 280
va.maximum_scale = 320
va.major_unit = 10
style_axis(va, 12, MUTED, gridlines=True)
style_axis(ch.category_axis, 13)
text(s, 0.7, 6.3, 6.3, 0.4, "Axis starts at 280 to make the 6-answer drop visible.", size=11, italic=True, color=MUTED)
# donut of gate decisions
cd = CategoryChartData()
cd.categories = ["Accepted", "Flagged, kept for review", "Withheld", "No candidate"]
cd.add_series("Answers", (215, 94, 6, 9))
gf = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(7.2), Inches(1.95), Inches(3.2), Inches(3.2), cd)
ch = gf.chart
ch.has_title = False
chart_font(ch)
ch.has_legend = False
pl = ch.plots[0]
for idx, c in enumerate([V2, V3L, RED, GRID]):
    p = pl.series[0].points[idx]
    p.format.fill.solid()
    p.format.fill.fore_color.rgb = c
text(s, 10.5, 2.05, 2.3, 3.0, [[("66%", {"size": 26, "bold": True, "color": V2})], [("accepted (215)", {"size": 13})],
                               [("29%", {"size": 26, "bold": True, "color": V3})], [("flagged, kept (94)", {"size": 13})],
                               [("2%", {"size": 26, "bold": True, "color": RED})], [("withheld (6)", {"size": 13})]])
text(s, 7.2, 5.2, 5.5, 0.4, "V3 gate decisions, 324 holdout field slots (9 had no answer)", size=12, color=MUTED)
b = box(s, 7.2, 5.65, 5.45, 0.95, NAVY)
label_in(b, [[("6 of 6", {"size": 22, "bold": True, "color": V3})],
             [("withheld answers matched the key. 5 rejected by the model check, 1 quote not in the filing.", {"size": 12})]])
notes(s, "H2 can’t be confirmed, because there was no hallucination to reduce. The left chart is a waterfall: before its gate, V3 had 315 answers right, exactly like V2, so asking for a quote cost nothing. The red step is the gate withholding six answers, and all six were right, leaving 309. Note the axis starts at 280 so the drop is visible. The donut shows what the gate did with every answer: two thirds accepted, 29 percent flagged but kept for review, 2 percent withheld. The six: three times it read “not less than 1 percent” as not a value, twice the quote was a table row without its header, and once the quote was stitched from two places, so it was not a real quote even though the number was right. The verifier was also inconsistent: it accepted the same “not less than” sentence for Bridgecrest, flagged it for two Santander deals and rejected it for Drive. The scorer’s hallucination test is filing-wide, which is a low bar. 292 of the 309 answers V3 kept pass a stricter quote check for number, field and date cues.")
pagenum(s, 10)

# ---------------------------------------------------------------- 11 per-field heatmap
s = new(PAPER)
header(s, "Where the errors are  ·  revised scoring", "Structural terms were hard to score, not hard to read")
fields = [  # name, disclosed, V1, V2, V3 (right out of disclosed)
    ("Initial pool balance", 27, 27, 27, 27),
    ("Number of receivables", 27, 27, 27, 27),
    ("Average principal balance", 27, 27, 27, 27),
    ("Weighted average APR", 27, 27, 27, 27),
    ("Weighted average original term", 27, 27, 27, 27),
    ("Weighted average remaining term", 27, 27, 27, 27),
    ("Weighted average FICO", 27, 26, 27, 27),
    ("Share of new vehicles", 26, 26, 26, 24),
    ("Initial overcollateralization", 24, 24, 23, 23),
    ("Target overcollateralization (mostly formulas)", 24, 24, 24, 24),
    ("Initial reserve account", 27, 27, 27, 24),
    ("Required reserve account", 27, 27, 26, 25),
]
rows, cols = len(fields) + 1, 4
tbl = s.shapes.add_table(rows, cols, Inches(0.7), Inches(1.8), Inches(8.2), Inches(4.9)).table
tbl.columns[0].width = Inches(4.3)
for j in range(1, 4):
    tbl.columns[j].width = Inches(1.3)


def cell(c, s_, fill, color=INK, bold=False, size=13, align=PP_ALIGN.CENTER):
    c.fill.solid()
    c.fill.fore_color.rgb = fill
    c.margin_top = c.margin_bottom = Inches(0.02)
    c.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = c.text_frame
    tf.text = ""
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = s_
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color


for j, (h, c) in enumerate([("Field (right / disclosed)", NAVY), ("V1", V1), ("V2", V2), ("V3", V3)]):
    cell(tbl.cell(0, j), h, c, WHITE, True, 13, PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER)
for i, (name, d, a, b_, c_) in enumerate(fields, start=1):
    cell(tbl.cell(i, 0), name, WHITE, INK, False, 12, PP_ALIGN.LEFT)
    for j, v in enumerate([a, b_, c_], start=1):
        miss = d - v
        fill = RGBColor(0xDC, 0xEB, 0xE6) if miss == 0 else (RGBColor(0xF3, 0xDC, 0xB8) if miss == 1 else RGBColor(0xE9, 0xB4, 0x8A))
        cell(tbl.cell(i, j), f"{v}/{d}", fill, INK, miss > 0, 13)
for i in range(rows):
    tbl.rows[i].height = Inches(0.37)
# legend + takeaway
text(s, 9.3, 1.85, 3.4, 0.4, "How to read it", size=15, bold=True)
for i, (c, t) in enumerate([(RGBColor(0xDC, 0xEB, 0xE6), "every disclosed value right"),
                            (RGBColor(0xF3, 0xDC, 0xB8), "1 miss"),
                            (RGBColor(0xE9, 0xB4, 0x8A), "2 or more misses")]):
    box(s, 9.3, 2.35 + i * 0.45, 0.35, 0.3, c, shape=MSO_SHAPE.RECTANGLE)
    text(s, 9.75, 2.3 + i * 0.45, 3.0, 0.4, t, size=13)
text(s, 9.3, 3.85, 3.4, 2.8, [[("7 of 12 fields", {"bold": True, "size": 22, "color": V2})],
                              [("are perfect in all three versions.", {"size": 15})],
                              [("", {"size": 8})],
                              [("V3’s misses cluster in the reserve and new-vehicle fields: mostly the gate, not the reading.", {"size": 15})]])
notes(s, "This is a heat map: rows are the twelve fields, columns are the three versions, and each cell shows how many disclosed values were right. Green means perfect, the warmer the colour the more misses. Seven of the twelve fields are perfect in every version. This slide changed the most. In the first scoring, reserves and overcollateralization looked hard. When I checked those labels against the filings, most of the “errors” were the model reporting the filing’s own rule, like Toyota’s “lesser of” reserve, or a percentage the filing never states. With the revised rules, all three versions are close to perfect on them. The warm cells in the V3 column are mostly the verification gate withholding correct answers. The structural terms still need an analyst, but because they are rules with dates and inputs, not because the model misreads them.")
pagenum(s, 11)

# ---------------------------------------------------------------- 12 errors before/after
s = new(PAPER2)
header(s, "Error analysis  ·  original vs revised scoring", "From 32 errors to 11 in 972 answers")
cd = CategoryChartData()
cd.categories = ["Original scoring", "Revised scoring"]
cd.add_series("Missed or withheld", (19, 10))
cd.add_series("Formula given as answer", (11, None))
cd.add_series("Wrong value", (2, 1))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, Inches(0.6), Inches(1.85), Inches(5.6), Inches(4.6), cd)
ch = gf.chart
ch.has_title = False
chart_font(ch)
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.BOTTOM
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(12)
pl = ch.plots[0]
pl.gap_width = 60
pl.has_data_labels = True
pl.data_labels.font.size = Pt(15)
pl.data_labels.font.bold = True
pl.data_labels.font.color.rgb = WHITE
for ser, c in zip(pl.series, [V3, V1, RED]):
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = c
va = ch.value_axis
va.minimum_scale = 0
va.maximum_scale = 35
va.major_unit = 5
style_axis(va, 12, MUTED, gridlines=True)
style_axis(ch.category_axis, 14)
text(s, 0.75, 1.75, 5.4, 0.4, "32 → 11", size=20, bold=True, align=PP_ALIGN.CENTER)
# right: the 11 as icon squares
text(s, 6.7, 1.9, 6.0, 0.4, "The 11 errors that remain", size=16, bold=True)
sq = [(V3, 6), (RGBColor(0x9A, 0x6A, 0x2E), 4), (RED, 1)]
k = 0
for c, n in sq:
    for _ in range(n):
        box(s, 6.7 + k * 0.53, 2.4, 0.45, 0.45, c, radius=0.15)
        k += 1
items = [(V3, "Withheld · 6", "V3 found the right value, but its verifier rejected it. All six were correct."),
         (RGBColor(0x9A, 0x6A, 0x2E), "Missed · 4", "V2 and V3 missed World Omni’s explicit “0.00%” overcollateralization and Honda 2025-2’s payment-date reserve."),
         (RED, "Wrong value · 1", "V1 gave Exeter Select’s credit bureau score (669) instead of its FICO (645). Both are in the filing.")]
for i, (c, t, d) in enumerate(items):
    y = 3.1 + i * 0.95
    box(s, 6.7, y + 0.08, 0.12, 0.7, c, shape=MSO_SHAPE.RECTANGLE)
    text(s, 6.95, y, 5.7, 0.9, [[(t, {"bold": True, "size": 15, "color": c})], [(d, {"size": 12})]])
b = box(s, 6.7, 6.0, 5.95, 0.75, NAVY)
label_in(b, "Disclosure: the other 21 went away because the answer key was corrected after the run (7 labels and its evidence log). No model answer changed.",
         size=12)
notes(s, "This stacked bar compares the two scorings. Each bar is all errors across the 972 holdout answers, split by type. Under the original scoring there were 32; under the revised scoring there are 11. All 21 that disappeared did so because I corrected the answer key after seeing the outputs, not because any answer changed. The blue block, eleven “formula” errors, was the model correctly quoting rules like Toyota’s “lesser of” reserve, so the answer key now records the rule, its date and its inputs. None of the eleven remaining errors is a number absent from the filing. Six are the verifier withholding correct answers. Four are misses: an explicit zero and a reserve definition that mixes two dates. One is the full-document version picking the credit bureau score instead of FICO.")
pagenum(s, 12)

# ---------------------------------------------------------------- 13 limits
s = new(PAPER)
header(s, "Limitations", "What this study can and can’t tell us")
lim = [(V1, "Scope", "30 auto ABS prospectuses (424B5) from 2025. The development issuers also appear in the holdout. 10-D and ABS-EE data are future work."),
       (V2, "One model, two changes per step", "gemini-3.5-flash only. V1→V2 changes text and field grouping; V2→V3 adds quotes and a gate."),
       (V3, "Answer key", "154 rows unchecked; 52 sampled rows marked reviewed, no value changes, no audit log. 7 labels fixed post-run where models disagreed; accuracy may be optimistic."),
       (RED, "Measurement", "Tokens recovered from saved responses; latency, dollar cost and analyst time were not measured.")]
for i, (c, t, d) in enumerate(lim):
    x = 0.7 + (i % 2) * 6.05
    y = 1.95 + (i // 2) * 2.4
    box(s, x, y, 5.85, 2.15, WHITE)
    ic = box(s, x + 0.3, y + 0.3, 0.7, 0.7, c, shape=MSO_SHAPE.OVAL)
    label_in(ic, str(i + 1), size=18, bold=True)
    text(s, x + 1.2, y + 0.38, 4.5, 0.5, t, size=20, bold=True)
    text(s, x + 0.3, y + 1.1, 5.35, 1.0, d, size=14, color=MUTED)
notes(s, "A few honest limits. One asset class, one model, and the holdout shares issuers with the tuning deals. Each comparison changes two things at once. The answer key on the added deals was audited by sampling: 52 sampled rows were marked reviewed, with no recorded value changes and no separate audit log. I corrected seven labels after seeing the results, which I disclose and log, but I only re-checked labels where a model disagreed with the key, so the revised accuracy may be optimistic. And I measured tokens, not time or dollars.")
pagenum(s, 13)

# ---------------------------------------------------------------- 14 takeaways
s = new(NAVY)
header(s, "Takeaways", "What this means for an ABS desk, within this sample", dark=True)
tk = [(V1, "316/317", "Accuracy", "Full-document reading is already reliable", "After post-hoc key corrections; no number absent from the filing."),
      (V2, "81.4%", "Cost", "Use retrieval to scale", "Fewer extraction input tokens for nearly the same accuracy."),
      (V3, "6 of 6", "Review", "Use quotes to audit, not to filter", "Withheld answers were correct. Quotes should speed review (untested).")]
for i, (c, big, tag, h, d) in enumerate(tk):
    x = 0.7 + i * 4.05
    box(s, x, 1.95, 3.85, 3.9, NAVY2)
    box(s, x, 1.95, 3.85, 0.12, c, shape=MSO_SHAPE.RECTANGLE)
    text(s, x + 0.3, 2.25, 3.3, 0.4, tag.upper(), size=13, bold=True, color=c)
    text(s, x + 0.3, 2.65, 3.3, 1.0, big, size=48, bold=True, color=WHITE)
    text(s, x + 0.3, 3.7, 3.3, 1.0, h, size=19, bold=True, color=WHITE)
    text(s, x + 0.3, 4.75, 3.3, 1.0, d, size=13, color=MUTED_D)
b = box(s, 0.7, 6.1, 11.95, 0.7, V3)
label_in(b, "Record structural terms as rule, date and inputs, and put human review there.", size=18, bold=True, color=NAVY)
notes(s, "So what would I tell an ABS team? First, on these prospectuses a current model reading the whole filing is already very accurate. Second, retrieval gets almost the same accuracy for about a fifth of the tokens. Third, keep the quotes for review, though I haven’t measured the time saved, but don’t let a model throw answers away. And treat reserve and overcollateralization terms as rules with a date and inputs. These are new deals from issuers the prompts already saw, so unseen issuers are an open question.")
pagenum(s, 14, dark=True)

# ---------------------------------------------------------------- 15 thanks
s = new(PAPER2)
box(s, 0, 0, 0.18, 7.5, V3, shape=MSO_SHAPE.RECTANGLE)
text(s, 0.9, 1.4, 11, 0.4, "THANK YOU", size=15, bold=True, color=V1)
text(s, 0.9, 1.9, 11, 1.4, "Questions?", size=80, bold=True)
text(s, 0.9, 3.5, 11, 0.6, "Code, answer key and results: github.com/HammurabiCodes/VeriABS (access on request)", size=20)
text(s, 0.9, 4.45, 11, 0.9, "Results website with a deal-by-deal explorer: available on request. Public SEC EDGAR data only; not investment advice.",
     size=16, color=MUTED)
text(s, 0.9, 6.4, 11, 0.5, "Zaina Tamimi  ·  Rutgers MSBA, Fintech track", size=15)
notes(s, "Thank you. Every score can be recomputed from the saved model responses with no new AI calls: the code, the answer key with its correction log and the results are in a private GitHub repository, available on request, along with a results website that lets you open any deal and compare the answer key with all three versions field by field. Happy to take questions.")

out = sys.argv[1] if len(sys.argv) > 1 else "VeriABS_Visual_Deck.pptx"
prs.save(out)
print("saved", out, len(prs.slides), "slides")
