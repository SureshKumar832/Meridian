"""Markdown assembly and pure-Python PDF export using ReportLab."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas.research import ReportSection

_INLINE_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_INLINE_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_INLINE_ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")


def assemble_markdown_report(
    *,
    title: str,
    query: str,
    scope: str | None,
    depth: str,
    sections: list[ReportSection],
    references: list[dict],
    generated_at: datetime | None = None,
) -> str:
    """Combine generated report sections and verified references into Markdown."""
    ts = (generated_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [
        f"# {title}",
        "",
        f"> **Research Question:** {query}",
    ]
    if scope:
        lines.append(f"> **Scope:** {scope}")
    lines.extend(
        [
            f"> **Research Depth:** {depth.capitalize()}  |  **Generated:** {ts}  |  **Sources:** {len(references)}",
            "",
            "---",
            "",
        ]
    )

    for section in sections:
        heading = section.heading.strip()
        body = section.markdown.strip()
        lines.append(f"## {heading}")
        lines.append("")
        lines.append(body)
        lines.append("")

    if references:
        lines.append("## References")
        lines.append("")
        for ref in references:
            code = ref.get("source_code", "S?")
            rtitle = ref.get("title", "Untitled Source")
            url = ref.get("url", "")
            domain = ref.get("domain", "")
            tier = ref.get("source_tier", "secondary")
            pub_date = ref.get("published_date") or "Undated"
            status = ref.get("verification_status", "pending").replace("_", " ").capitalize()
            if url:
                lines.append(
                    f"- **[{code}]** [{rtitle}]({url}) — *{domain}* ({tier}, {pub_date}, Status: {status})"
                )
            else:
                lines.append(
                    f"- **[{code}]** {rtitle} — *{domain}* ({tier}, {pub_date}, Status: {status})"
                )
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _md_inline_to_rml(text: str) -> str:
    """Convert basic inline Markdown (bold, italic, code, links) to ReportLab XML."""
    safe = escape(text)
    safe = _INLINE_CODE_RE.sub(r'<font face="Courier" size="8.5">\1</font>', safe)
    safe = _INLINE_LINK_RE.sub(
        r'<link href="\2" color="#0E5A8A"><u>\1</u></link>', safe
    )
    safe = _INLINE_BOLD_RE.sub(r"<b>\1</b>", safe)
    safe = _INLINE_ITALIC_RE.sub(r"<i>\1</i>", safe)
    return safe


def _add_page_number(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#64748B"))
    canvas.drawString(2 * cm, 1.2 * cm, "Autonomous Research Analyst Report")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {doc.page}")
    canvas.restoreState()


def generate_pdf_bytes(
    *,
    title: str,
    query: str,
    markdown_content: str,
    references: list[dict],
) -> bytes:
    """Render the Markdown research report into a clean, styled PDF document."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2.0 * cm,
        rightMargin=2.0 * cm,
        topMargin=2.0 * cm,
        bottomMargin=2.0 * cm,
        title=title,
        author="Autonomous Research Analyst",
    )

    styles = getSampleStyleSheet()
    navy = colors.HexColor("#0F172A")
    slate = colors.HexColor("#334155")
    accent = colors.HexColor("#0E5A8A")
    muted = colors.HexColor("#64748B")

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=25,
        textColor=navy,
        alignment=TA_LEFT,
        spaceAfter=8,
    )
    meta_style = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=muted,
        spaceAfter=4,
    )
    h2_style = ParagraphStyle(
        "H2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=17,
        textColor=accent,
        spaceBefore=14,
        spaceAfter=6,
    )
    h3_style = ParagraphStyle(
        "H3",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=navy,
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=14,
        textColor=slate,
        spaceAfter=6,
    )
    bullet_style = ParagraphStyle(
        "BulletItem",
        parent=body_style,
        fontSize=9.2,
        leading=13,
        spaceAfter=2,
    )
    ref_style = ParagraphStyle(
        "Reference",
        parent=body_style,
        fontSize=8.5,
        leading=12,
        spaceAfter=4,
    )

    story: list = [
        Paragraph(_md_inline_to_rml(title), title_style),
        Paragraph(f"<b>Research Question:</b> {_md_inline_to_rml(query)}", meta_style),
        Paragraph(
            f"Generated {datetime.now(timezone.utc).strftime('%B %d, %Y at %H:%M UTC')}  •  "
            f"{len(references)} verified/catalogued sources",
            meta_style,
        ),
        HRFlowable(width="100%", thickness=1.5, color=accent, spaceBefore=6, spaceAfter=12),
    ]

    lines = markdown_content.splitlines()
    bullet_buf: list[str] = []
    table_buf: list[list[str]] = []
    skip_refs_section = False

    def flush_bullets() -> None:
        if bullet_buf:
            items = [
                ListItem(Paragraph(_md_inline_to_rml(item), bullet_style), leftIndent=12)
                for item in bullet_buf
            ]
            story.append(ListFlowable(items, bulletType="bullet", start="•", leftIndent=14))
            story.append(Spacer(1, 4))
            bullet_buf.clear()

    def flush_table() -> None:
        if not table_buf:
            return
        rows = []
        for r_idx, row in enumerate(table_buf):
            if r_idx == 1 and all(set(c.strip()) <= {"-", ":", " "} for c in row):
                continue
            style = ParagraphStyle(
                "TblHdr" if r_idx == 0 else "TblCell",
                parent=body_style,
                fontName="Helvetica-Bold" if r_idx == 0 else "Helvetica",
                fontSize=8.3,
                leading=11,
                textColor=colors.white if r_idx == 0 else slate,
                spaceAfter=0,
            )
            rows.append([Paragraph(_md_inline_to_rml(c.strip()), style) for c in row])
        if rows:
            ncols = max(len(r) for r in rows)
            norm_rows = [r + [Paragraph("", body_style)] * (ncols - len(r)) for r in rows]
            col_w = (A4[0] - 4 * cm) / max(1, ncols)
            tbl = Table(norm_rows, colWidths=[col_w] * ncols, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), navy),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(Spacer(1, 4))
            story.append(tbl)
            story.append(Spacer(1, 8))
        table_buf.clear()

    for raw in lines:
        line = raw.strip()
        if not line:
            flush_bullets()
            flush_table()
            continue

        if line.startswith("# ") and not line.startswith("## "):
            # Skip duplicate top H1 title already rendered above
            continue
        if line.startswith("> "):
            continue
        if line == "---":
            flush_bullets()
            flush_table()
            continue

        if line.startswith("## "):
            flush_bullets()
            flush_table()
            heading = line[3:].strip()
            if heading.lower() == "references":
                skip_refs_section = True
                continue
            skip_refs_section = False
            story.append(Paragraph(_md_inline_to_rml(heading), h2_style))
            continue

        if skip_refs_section:
            continue

        if line.startswith("### "):
            flush_bullets()
            flush_table()
            story.append(Paragraph(_md_inline_to_rml(line[4:].strip()), h3_style))
            continue

        if line.startswith("|") and line.endswith("|"):
            flush_bullets()
            cells = [c for c in line.strip("|").split("|")]
            table_buf.append(cells)
            continue
        else:
            flush_table()

        if line.startswith(("- ", "* ")) or re.match(r"^\d+\.\s+", line):
            item_text = re.sub(r"^(?:[-*]|\d+\.)\s+", "", line)
            bullet_buf.append(item_text)
            continue
        else:
            flush_bullets()

        story.append(Paragraph(_md_inline_to_rml(line), body_style))

    flush_bullets()
    flush_table()

    # Always append clean clickable references section
    if references:
        story.append(Spacer(1, 6))
        story.append(HRFlowable(width="100%", thickness=0.75, color=colors.HexColor("#CBD5E1")))
        story.append(Paragraph("References", h2_style))
        for ref in references:
            code = escape(str(ref.get("source_code", "S?")))
            rtitle = escape(str(ref.get("title", "Untitled Source")))
            url = str(ref.get("url", ""))
            domain = escape(str(ref.get("domain", "")))
            tier = escape(str(ref.get("source_tier", "secondary")))
            pub_date = escape(str(ref.get("published_date") or "Undated"))
            status = escape(str(ref.get("verification_status", "pending")).replace("_", " ").capitalize())
            if url.startswith(("http://", "https://")):
                safe_url = escape(url, {'"': "&quot;"})
                text = (
                    f'<b>[{code}]</b> <link href="{safe_url}" color="#0E5A8A"><u>{rtitle}</u></link> '
                    f"— <i>{domain}</i> ({tier}, {pub_date}, {status})"
                )
            else:
                text = f"<b>[{code}]</b> {rtitle} — <i>{domain}</i> ({tier}, {pub_date}, {status})"
            story.append(Paragraph(text, ref_style))

    doc.build(story, onFirstPage=_add_page_number, onLaterPages=_add_page_number)
    return buffer.getvalue()
