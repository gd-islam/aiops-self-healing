#!/usr/bin/env python3
"""Export docs/REPORT.md (or another docs/*.md) to docs/<NAME>.html and docs/<NAME>.pdf.
Usage:  python3 tools/export-report.py [REPORT|CONTRIBUTIONS]
Needs: python3-markdown-it (markdown -> HTML) and LibreOffice (HTML -> PDF, headless).
Every [EDIT: ...] is highlighted in yellow so nothing left to rewrite slips into the PDF;
the script also lists them and warns while any are left."""
import html, os, re, subprocess, sys
from markdown_it import MarkdownIt

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.normpath(f"{HERE}/../docs")
NAME = sys.argv[1] if len(sys.argv) > 1 else "REPORT"
src = open(f"{DOCS}/{NAME}.md", encoding="utf-8").read()

EDIT = re.compile(r"\[EDIT:\s*(.*?)\]", re.S)
left = EDIT.findall(src)
src = EDIT.sub(lambda m: f'<span style="background:#ffeb3b">[EDIT: {html.escape(m.group(1))}]</span>', src)

body = MarkdownIt("commonmark", {"html": True}).enable("table").render(src)
# LibreOffice ignores most table CSS: give tables HTML attributes, drop the decorative rules
body = body.replace("<table>", '<table border="1" cellspacing="0" cellpadding="2" width="100%">').replace("<hr />", "")
# LibreOffice also ignores class-based page breaks: put the break on the next element itself
body = re.sub(r'<div class="pagebreak"></div>\s*<(h[12])>', r'<\1 style="page-break-before: always">', body)
css = """
@page { size: A4; margin: 1.5cm 1.5cm; }
body { font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 9.5pt; line-height: 1.2; }
h1 { font-size: 20pt; margin-top: 4cm; }
h2 { font-size: 13pt; border-bottom: 1px solid #888; margin: 12pt 0 4pt; }
h3 { font-size: 11pt; margin: 8pt 0 2pt; }
p { margin: 3pt 0; }
ul { margin: 2pt 0; }
table { border-collapse: collapse; margin: 4pt 0; font-size: 8pt; }
th, td { border: 1px solid #999; padding: 2pt 4pt; vertical-align: top; }
th { background: #e8e8e8; }
pre { background: #f4f4f4; border: 1px solid #ddd; padding: 3pt; font-size: 7pt; margin: 3pt 0; white-space: pre-wrap; }
code { font-family: 'DejaVu Sans Mono', monospace; font-size: 8.5pt; }
mark { background: #ffeb3b; }
.pagebreak { page-break-after: always; }
"""
out_html = f"{DOCS}/{NAME}.html"
with open(out_html, "w", encoding="utf-8") as f:
    f.write(f'<!doctype html><html><head><meta charset="utf-8"><title>AIOps report</title>'
            f"<style>{css}</style></head><body>{body}</body></html>")

subprocess.run(["soffice", "--headless", "--convert-to", "pdf:writer_web_pdf_Export",
                "--outdir", DOCS, out_html], check=True, stdout=subprocess.DEVNULL)
print(f"wrote {DOCS}/{NAME}.html and {DOCS}/{NAME}.pdf")
if left:
    print(f"\nWARNING ({NAME}): {len(left)} [EDIT: ...] spot(s) still to rewrite (yellow in the PDF):", file=sys.stderr)
    for t in left:
        print("  -", " ".join(t.split())[:70], file=sys.stderr)
