# from io import BytesIO
# from datetime import datetime
# import re
# import pandas as pd
# import matplotlib.pyplot as plt
# from reportlab.lib import colors
# from reportlab.lib.pagesizes import A4
# from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
# from reportlab.lib.units import inch
# from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image

# def _safe(s):
#     return re.sub(r"\s+", " ", str(s if s is not None else "")).strip()

# def _distribution(df, col):
#     values = pd.to_numeric(df[col], errors="coerce").dropna()
#     if values.empty:
#         return None
#     buf = BytesIO()
#     fig, ax = plt.subplots(figsize=(6.2, 2.6))
#     ax.hist(values, bins=25)
#     ax.set_title(f"Distribution of {col}")
#     ax.set_xlabel(col)
#     ax.set_ylabel("Frequency")
#     fig.tight_layout()
#     fig.savefig(buf, format="png", dpi=120, bbox_inches="tight")
#     plt.close(fig)
#     buf.seek(0)
#     return buf

# def generate_pdf_report(df, insights="", title="InsightOS Data Analysis Report",
#                         max_numeric_columns=4):
#     """Return a PDF report as bytes; no temporary report file is created."""
#     if df is None or df.empty:
#         raise ValueError("Cannot generate a report from an empty dataset.")
#     output = BytesIO()
#     doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=.55*inch,
#                             leftMargin=.55*inch, topMargin=.6*inch,
#                             bottomMargin=.6*inch, title=title, author="InsightOS")
#     styles = getSampleStyleSheet()
#     styles.add(ParagraphStyle(name="ReportTitle", parent=styles["Title"],
#                                textColor=colors.HexColor("#17324D")))
#     styles.add(ParagraphStyle(name="Section", parent=styles["Heading2"],
#                                textColor=colors.HexColor("#176B87")))
#     story = [Paragraph(_safe(title), styles["ReportTitle"]),
#              Paragraph(f"Generated {datetime.now():%Y-%m-%d %H:%M} | "
#                        f"{len(df):,} rows | {len(df.columns):,} columns",
#                        styles["Normal"]), Spacer(1, 12),
#              Paragraph("1. Dataset overview", styles["Section"])]

#     overview = [["Metric", "Value"],
#                 ["Rows", f"{len(df):,}"],
#                 ["Columns", f"{len(df.columns):,}"],
#                 ["Missing cells", f"{int(df.isna().sum().sum()):,}"],
#                 ["Duplicate rows", f"{int(df.duplicated().sum()):,}"]]
#     table = Table(overview, colWidths=[2.5*inch, 2.2*inch])
#     table.setStyle(TableStyle([
#         ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324D")),
#         ("TEXTCOLOR", (0,0), (-1,0), colors.white),
#         ("GRID", (0,0), (-1,-1), .35, colors.HexColor("#D8E0E8")),
#         ("ROWBACKGROUNDS", (0,1), (-1,-1),
#          [colors.white, colors.HexColor("#F4F7FA")]),
#         ("PADDING", (0,0), (-1,-1), 6)]))
#     story += [table, Spacer(1, 10),
#               Paragraph("2. Column information", styles["Section"])]

#     cols = [["Column", "Type", "Missing", "Unique"]]
#     for col in df.columns[:60]:
#         cols.append([_safe(col), str(df[col].dtype),
#                      f"{int(df[col].isna().sum()):,}",
#                      f"{int(df[col].nunique(dropna=True)):,}"])
#     ct = Table(cols, repeatRows=1,
#                colWidths=[2.1*inch, 1.25*inch, .8*inch, .8*inch])
#     ct.setStyle(TableStyle([
#         ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#176B87")),
#         ("TEXTCOLOR", (0,0), (-1,0), colors.white),
#         ("FONTSIZE", (0,0), (-1,-1), 8),
#         ("GRID", (0,0), (-1,-1), .3, colors.HexColor("#D8E0E8")),
#         ("ROWBACKGROUNDS", (0,1), (-1,-1),
#          [colors.white, colors.HexColor("#F4F7FA")]),
#         ("PADDING", (0,0), (-1,-1), 5)]))
#     story += [ct, Spacer(1, 10)]

#     numeric = df.select_dtypes(include="number").columns.tolist()
#     if numeric:
#         story.append(Paragraph("3. Descriptive statistics", styles["Section"]))
#         stats = df[numeric].describe().round(3).T
#         rows = [["Column", "Count", "Mean", "Std", "Min", "Median", "Max"]]
#         for col, row in stats.head(30).iterrows():
#             rows.append([_safe(col), f"{row['count']:,.0f}",
#                          f"{row['mean']:,.3f}", f"{row['std']:,.3f}",
#                          f"{row['min']:,.3f}", f"{row['50%']:,.3f}",
#                          f"{row['max']:,.3f}"])
#         st = Table(rows, repeatRows=1,
#                    colWidths=[1.35*inch, .65*inch, .8*inch, .8*inch,
#                               .8*inch, .8*inch, .8*inch])
#         st.setStyle(TableStyle([
#             ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17324D")),
#             ("TEXTCOLOR", (0,0), (-1,0), colors.white),
#             ("FONTSIZE", (0,0), (-1,-1), 7),
#             ("GRID", (0,0), (-1,-1), .3, colors.HexColor("#D8E0E8")),
#             ("PADDING", (0,0), (-1,-1), 4)]))
#         story += [st, Spacer(1, 8),
#                   Paragraph("4. Numeric distributions", styles["Section"])]
#         for col in numeric[:max_numeric_columns]:
#             chart = _distribution(df, col)
#             if chart:
#                 story += [Paragraph(_safe(col), styles["Heading3"]),
#                           Image(chart, width=6.2*inch, height=2.6*inch),
#                           Spacer(1, 5)]

#     if insights and str(insights).strip():
#         story.append(Paragraph("5. AI-generated insights", styles["Section"]))
#         for line in str(insights).splitlines():
#             line = _safe(line)
#             if line:
#                 line = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
#                 story += [Paragraph(line, styles["BodyText"]), Spacer(1, 4)]
#     story += [Spacer(1, 10),
#               Paragraph("Generated by InsightOS. Descriptive statistics do not establish causation.",
#                         styles["Italic"])]
#     doc.build(story)
#     output.seek(0)
#     return output.getvalue()


#### Updated Code - 1

from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, LongTable, TableStyle, Image, PageBreak


def _text(value, limit=500):
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    if isinstance(value, (np.integer, np.floating)):
        value = value.item()
    value = str(value).replace("\r", " ").replace("\n", " ")
    value = re.sub(r"\s+", " ", value).strip()
    for old, new in {
        "\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'",
        "\u201c": '"', "\u201d": '"', "\u2022": "-", "\u2026": "..."
    }.items():
        value = value.replace(old, new)
    return value if len(value) <= limit else value[:limit - 3] + "..."


def _p(value, style):
    return Paragraph(escape(_text(value)), style)


def _fmt(value):
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    if isinstance(value, (float, np.floating)):
        return "{:,.3f}".format(float(value))
    if isinstance(value, (int, np.integer)):
        return "{:,}".format(int(value))
    return _text(value, 100)


def _table(rows, styles, widths=None):
    if not rows:
        return None
    data = []
    for i, row in enumerate(rows):
        style = styles["th"] if i == 0 else styles["td"]
        data.append([Paragraph(escape(_text(v, 180)), style) for v in row])
    cls = LongTable if len(data) > 12 else Table
    table = cls(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#F3F6FA")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D9E0E8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def _df_table(frame, styles, max_rows=20, max_cols=8):
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return None
    view = frame.iloc[:max_rows, :max_cols]
    rows = [[str(c) for c in view.columns]]
    rows += [[_fmt(v) for v in row] for row in view.itertuples(index=False, name=None)]
    width = (A4[0] - 36 * mm) / max(1, len(view.columns))
    return _table(rows, styles, [width] * len(view.columns))


def _chart_image(df, missing=True):
    if missing:
        values = df.isna().sum()
        values = values[values > 0].sort_values().tail(12)
        title, xlabel = "Missing Values by Column", "Missing cells"
    else:
        cols = df.select_dtypes(include=np.number).columns
        values = None
        for col in cols:
            candidate = pd.to_numeric(df[col], errors="coerce").dropna()
            if len(candidate) >= 2:
                values, title, xlabel = candidate, "Distribution of " + str(col), str(col)
                break
        if values is None:
            return None

    if missing and values.empty:
        return None

    out = BytesIO()
    fig, ax = plt.subplots(figsize=(8, 3.2))
    if missing:
        values.plot(kind="barh", ax=ax)
        ax.set_xlabel(xlabel)
    else:
        ax.hist(values, bins=min(30, max(8, int(np.sqrt(len(values))))), edgecolor="white")
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Frequency")
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(out, format="png", dpi=140, bbox_inches="tight")
    plt.close(fig)
    out.seek(0)
    return out


def _insight_content(story, insights, styles):
    if not insights:
        story.append(_p("No AI-generated insights were available.", styles["body"]))
        return
    for raw in str(insights).splitlines():
        line = raw.strip()
        if not line:
            story.append(Spacer(1, 3))
        elif line.startswith("#"):
            story.append(Paragraph(escape(_text(line.lstrip("#").strip(), 150)), styles["h2"]))
        elif line.startswith(("- ", "* ", "• ")):
            story.append(Paragraph("- " + escape(_text(line[2:], 500)), styles["body"]))
        else:
            line = line.replace("**", "").replace("__", "").replace("*", "")
            story.append(Paragraph(escape(_text(line, 700)), styles["body"]))


def _footer(canvas, doc):
    canvas.saveState()
    w, _ = A4
    canvas.setStrokeColor(colors.HexColor("#D9E0E8"))
    canvas.line(18 * mm, 15 * mm, w - 18 * mm, 15 * mm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#667085"))
    canvas.drawString(18 * mm, 10 * mm, "InsightOS | AI Data Analyst")
    canvas.drawRightString(w - 18 * mm, 10 * mm, "Page {}".format(doc.page))
    canvas.restoreState()


def create_pdf_report(df, dataset_name="Uploaded dataset", question=None,
                      results=None, insights=None):
    """Return a complete PDF report as bytes."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError("A non-empty pandas DataFrame is required.")

    results = results or []
    output = BytesIO()
    doc = SimpleDocTemplate(
        output, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=22 * mm,
        title="InsightOS Analysis Report", author="InsightOS"
    )
    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("CoverTitle", parent=base["Title"],
            fontName="Helvetica-Bold", fontSize=26, leading=31,
            textColor=colors.HexColor("#183153"), alignment=1, spaceAfter=8),
        "subtitle": ParagraphStyle("CoverSub", parent=base["Normal"],
            fontSize=10, leading=14, textColor=colors.HexColor("#667085"), alignment=1),
        "h1": ParagraphStyle("Section", parent=base["Heading1"],
            fontName="Helvetica-Bold", fontSize=15, leading=19,
            textColor=colors.HexColor("#183153"), spaceBefore=13, spaceAfter=7),
        "h2": ParagraphStyle("SubSection", parent=base["Heading2"],
            fontName="Helvetica-Bold", fontSize=10.5, leading=14,
            textColor=colors.HexColor("#344054"), spaceBefore=7, spaceAfter=4),
        "body": ParagraphStyle("ReportBody", parent=base["BodyText"],
            fontName="Helvetica", fontSize=9, leading=13,
            textColor=colors.HexColor("#344054"), spaceAfter=5),
        "small": ParagraphStyle("ReportSmall", parent=base["BodyText"],
            fontSize=8, leading=11, textColor=colors.HexColor("#667085")),
        "th": ParagraphStyle("TableHead", parent=base["Normal"],
            fontName="Helvetica-Bold", fontSize=7.5, leading=9, textColor=colors.white),
        "td": ParagraphStyle("TableCell", parent=base["Normal"],
            fontSize=7.5, leading=9, textColor=colors.HexColor("#344054")),
    }

    story = [
        Spacer(1, 24 * mm),
        Paragraph("InsightOS", styles["title"]),
        Paragraph("AI DATA ANALYSIS REPORT", styles["subtitle"]),
        Spacer(1, 12 * mm),
        _p(dataset_name, styles["h1"]),
        Paragraph("Generated on " + datetime.now().strftime("%B %d, %Y at %I:%M %p"),
                  styles["subtitle"]),
        Spacer(1, 12 * mm),
    ]

    snapshot = [
        ["REPORT SNAPSHOT", "VALUE"],
        ["Total records", "{:,}".format(len(df))],
        ["Total columns", "{:,}".format(len(df.columns))],
        ["Duplicate rows", "{:,}".format(int(df.duplicated().sum()))],
        ["Missing cells", "{:,}".format(int(df.isna().sum().sum()))],
        ["Numeric columns", "{:,}".format(len(df.select_dtypes(include=np.number).columns))],
    ]
    story.append(_table(snapshot, styles, [75 * mm, 75 * mm]))
    if question:
        story += [Spacer(1, 12 * mm), _p("ANALYSIS REQUEST", styles["h2"]),
                  _p(question, styles["body"])]
    story.append(PageBreak())

    story += [
        _p("1. Dataset Overview", styles["h1"]),
        _p("The dataset contains {:,} rows and {:,} columns.".format(len(df), len(df.columns)),
           styles["body"])
    ]
    schema = [["Column", "Data Type", "Non-null", "Missing", "Distinct"]]
    for col in df.columns[:50]:
        s = df[col]
        schema.append([str(col), str(s.dtype), str(int(s.notna().sum())),
                       str(int(s.isna().sum())), str(int(s.nunique(dropna=True)))])
    story.append(_table(schema, styles, [47 * mm, 30 * mm, 27 * mm, 25 * mm, 25 * mm]))
    if len(df.columns) > 50:
        story.append(_p("Schema display is limited to the first 50 columns.", styles["small"]))

    story.append(_p("2. Data Quality Assessment", styles["h1"]))
    quality = [
        ["Measure", "Result"],
        ["Missing cells", "{:,}".format(int(df.isna().sum().sum()))],
        ["Columns with missing values", str(int((df.isna().sum() > 0).sum()))],
        ["Duplicate rows", "{:,}".format(int(df.duplicated().sum()))],
        ["Completely empty rows", "{:,}".format(int(df.isna().all(axis=1).sum()))],
    ]
    story.append(_table(quality, styles, [90 * mm, 60 * mm]))

    missing = df.isna().sum()
    missing = missing[missing > 0].sort_values(ascending=False)
    if not missing.empty:
        rows = [["Column", "Missing cells", "Missing %"]]
        for col, count in missing.head(30).items():
            rows.append([str(col), str(int(count)),
                         "{:.2f}%".format(100 * float(count) / max(1, len(df)))])
        story += [Spacer(1, 6), _p("Columns with missing values", styles["h2"]),
                  _table(rows, styles, [75 * mm, 35 * mm, 35 * mm])]
        chart = _chart_image(df, missing=True)
        if chart:
            story.append(Spacer(1, 7))
            story.append(Image(chart, width=155 * mm, height=62 * mm))
    else:
        story.append(_p("No missing values were found.", styles["body"]))

    story.append(_p("3. Numerical Summary", styles["h1"]))
    numeric = df.select_dtypes(include=np.number).columns.tolist()
    if numeric:
        summary = df[numeric].describe().T.reset_index().rename(columns={"index": "Column"}).round(3)
        story.append(_df_table(summary, styles, max_rows=25, max_cols=8))
        if len(numeric) > 25:
            story.append(_p("Numerical summary is limited to 25 columns.", styles["small"]))
        chart = _chart_image(df, missing=False)
        if chart:
            story += [Spacer(1, 7), Image(chart, width=155 * mm, height=62 * mm)]
    else:
        story.append(_p("No numeric columns were detected.", styles["body"]))

    story.append(_p("4. Analytical Results", styles["h1"]))
    if not results:
        story.append(_p("No question-based analytical results were included.", styles["body"]))

    for index, item in enumerate(results, start=1):
        story.append(_p("{}. {}".format(index, item.get("title", "Analysis")), styles["h2"]))
        story.append(_p("Analysis type: " + str(item.get("operation", "Not specified")),
                        styles["small"]))
        result = item.get("result")
        if isinstance(result, pd.DataFrame):
            table = _df_table(result, styles, max_rows=20, max_cols=8)
            story.append(table if table else _p("No tabular result returned.", styles["body"]))
            if len(result) > 20 or len(result.columns) > 8:
                story.append(_p("Result preview limited to 20 rows and 8 columns.", styles["small"]))
        elif isinstance(result, pd.Series):
            series_frame = result.to_frame().reset_index()
            story.append(_df_table(series_frame, styles, max_rows=20, max_cols=5))
        elif isinstance(result, dict):
            rows = [["Metric", "Value"]]
            rows += [[str(k), _fmt(v)] for k, v in list(result.items())[:30]]
            story.append(_table(rows, styles, [65 * mm, 85 * mm]))
        else:
            story.append(_p(_fmt(result), styles["body"]))
        story.append(Spacer(1, 5))

    story.append(_p("5. InsightOS AI-Generated Insights", styles["h1"]))
    _insight_content(story, insights, styles)
    story += [
        Spacer(1, 10),
        _p("Report Notes", styles["h2"]),
        _p("This report summarizes the uploaded dataset and analysis outputs generated "
           "during this InsightOS session. Findings depend on source-data quality, "
           "completeness, and representativeness. Statistical associations should not "
           "automatically be interpreted as causal relationships.", styles["small"])
    ]

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return output.getvalue()
