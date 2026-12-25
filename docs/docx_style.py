"""大连理工大学本科毕业论文（设计）Word 排版样式引擎。

严格遵循《大连理工大学本科毕业论文（设计）模板》规范：
- 纸张 A4，页边距：上 3.5cm、下 2.5cm、左 2.5cm、右 2.5cm，页眉 2.5cm、页脚 2.0cm
- 中文字体：正文宋体小四、一级/二/三级标题黑体（小三/四号/小四）、封面主标题华文细黑二号
- 西文字体：Times New Roman，代码等宽 Consolas
- 多倍行距 1.25（标题 1.5 倍），正文首行缩进 2 汉字，取消文档网格对齐
- 分节页眉页脚：封面无页眉页脚；声明有页眉无页码；摘要至目录罗马数字页码；引言起阿拉伯数字从 1 连续编排
- 三线表、嵌入型插图与图名不跨页分离、右上角标文献引用、Word 自动目录域
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

CN_TITLE = "面向Python开源项目的混合模糊测试工具"
EN_TITLE = "Design and Implementation of a Hybrid Fuzzing Tool for Open-Source Python Projects"

_CITE_PATTERN = re.compile(r"(\[\d+(?:[-,]\d+)*\])")


def _set_run_fonts(run, cn_font: str = "宋体", en_font: str = "Times New Roman", size_pt: float = 12.0, bold: bool = False, italic: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = en_font
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), en_font)
    rFonts.set(qn("w:hAnsi"), en_font)
    rFonts.set(qn("w:eastAsia"), cn_font)
    rFonts.set(qn("w:cs"), en_font)


def _disable_snap_to_grid(p) -> None:
    pPr = p._p.get_or_add_pPr()
    snap = pPr.find(qn("w:snapToGrid"))
    if snap is None:
        snap = OxmlElement("w:snapToGrid")
        pPr.append(snap)
    snap.set(qn("w:val"), "0")


def _add_field(p, field_code: str, cn_font: str = "宋体", en_font: str = "Times New Roman", size_pt: float = 9.0) -> None:
    run_begin = p.add_run()
    _set_run_fonts(run_begin, cn_font, en_font, size_pt)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    run_begin._r.append(fld_begin)

    run_instr = p.add_run()
    _set_run_fonts(run_instr, cn_font, en_font, size_pt)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_code} "
    run_instr._r.append(instr)

    run_sep = p.add_run()
    _set_run_fonts(run_sep, cn_font, en_font, size_pt)
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    run_sep._r.append(fld_sep)

    run_end = p.add_run()
    _set_run_fonts(run_end, cn_font, en_font, size_pt)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run_end._r.append(fld_end)


def configure_page_setup(section) -> None:
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(3.5)
    section.bottom_margin = Cm(2.5)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)
    section.header_distance = Cm(2.5)
    section.footer_distance = Cm(2.0)


def set_section_header_footer(
    section,
    header_text: str | None = None,
    page_num_fmt: str | None = None,  # None | "upperRoman" | "decimal"
    restart_at_1: bool = False,
) -> None:
    section.header.is_linked_to_previous = False
    section.footer.is_linked_to_previous = False

    # 清空已有页眉页脚
    for p in list(section.header.paragraphs):
        p.text = ""
    for p in list(section.footer.paragraphs):
        p.text = ""

    if header_text:
        hp = section.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _disable_snap_to_grid(hp)
        hr = hp.add_run(header_text)
        _set_run_fonts(hr, cn_font="宋体", en_font="Times New Roman", size_pt=10.5)
        # 页眉下横线
        pPr = hp._p.get_or_add_pPr()
        pBdr = parse_xml(
            f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="4" w:color="000000"/></w:pBdr>'
        )
        pPr.append(pBdr)

    if page_num_fmt:
        sectPr = section._sectPr
        for old in sectPr.findall(qn("w:pgNumType")):
            sectPr.remove(old)
        pg_num = OxmlElement("w:pgNumType")
        pg_num.set(qn("w:fmt"), page_num_fmt)
        if restart_at_1:
            pg_num.set(qn("w:start"), "1")
        sectPr.append(pg_num)

        fp = section.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _disable_snap_to_grid(fp)
        r_l = fp.add_run("-")
        _set_run_fonts(r_l, cn_font="宋体", en_font="Times New Roman", size_pt=9.0)
        _add_field(fp, "PAGE", cn_font="宋体", en_font="Times New Roman", size_pt=9.0)
        r_r = fp.add_run("-")
        _set_run_fonts(r_r, cn_font="宋体", en_font="Times New Roman", size_pt=9.0)


class DUTThesisBuilder:
    """大连理工大学本科毕业论文规范文档构建器（同步维护 Markdown 文本导出）。"""

    def __init__(self) -> None:
        self.doc = Document()
        self.md_lines: list[str] = []
        self._init_styles()
        configure_page_setup(self.doc.sections[0])
        set_section_header_footer(self.doc.sections[0], header_text=None, page_num_fmt=None)
        # 通知 Word 打开文档时自动更新目录与页码域
        settings = self.doc.settings.element
        update_fields = OxmlElement("w:updateFields")
        update_fields.set(qn("w:val"), "true")
        settings.append(update_fields)

    def _init_styles(self) -> None:
        normal = self.doc.styles["Normal"]
        normal.font.name = "Times New Roman"
        normal.font.size = Pt(12)
        rPr = normal.element.get_or_add_rPr()
        rFonts = rPr.find(qn("w:rFonts"))
        if rFonts is None:
            rFonts = OxmlElement("w:rFonts")
            rPr.insert(0, rFonts)
        rFonts.set(qn("w:ascii"), "Times New Roman")
        rFonts.set(qn("w:hAnsi"), "Times New Roman")
        rFonts.set(qn("w:eastAsia"), "宋体")

        # 定制 Heading 1 / 2 / 3，使 Word 自动目录直接识别
        for lvl, size_pt, space_before, space_after in [
            (1, 15.0, 0.0, 11.0),
            (2, 14.0, 7.0, 0.0),
            (3, 12.0, 6.0, 0.0),
        ]:
            st = self.doc.styles[f"Heading {lvl}"]
            st.font.name = "Times New Roman"
            st.font.size = Pt(size_pt)
            st.font.bold = False
            st.font.color.rgb = RGBColor(0, 0, 0)
            st.paragraph_format.line_spacing = 1.5
            st.paragraph_format.space_before = Pt(space_before)
            st.paragraph_format.space_after = Pt(space_after)
            hrPr = st.element.get_or_add_rPr()
            hrFonts = hrPr.find(qn("w:rFonts"))
            if hrFonts is None:
                hrFonts = OxmlElement("w:rFonts")
                hrPr.insert(0, hrFonts)
            hrFonts.set(qn("w:ascii"), "Times New Roman")
            hrFonts.set(qn("w:hAnsi"), "Times New Roman")
            hrFonts.set(qn("w:eastAsia"), "黑体")

    def new_section(self, header_text: str | None = CN_TITLE, page_num_fmt: str | None = None, restart_at_1: bool = False) -> None:
        sec = self.doc.add_section(WD_SECTION.NEW_PAGE)
        configure_page_setup(sec)
        set_section_header_footer(sec, header_text=header_text, page_num_fmt=page_num_fmt, restart_at_1=restart_at_1)

    def add_page_break(self) -> None:
        self.doc.add_page_break()

    def add_blank_line(self, size_pt: float = 12.0) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        r = p.add_run("")
        _set_run_fonts(r, size_pt=size_pt)

    def add_centered_h1(self, text: str, is_english: bool = False, page_break_before: bool = False, in_toc: bool = True) -> None:
        p = self.doc.add_paragraph(style="Heading 1" if in_toc else "Normal")
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(11)
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.page_break_before = page_break_before
        _disable_snap_to_grid(p)
        r = p.add_run(text)
        cn_f = "Times New Roman" if is_english else "黑体"
        _set_run_fonts(r, cn_font=cn_f, en_font="Times New Roman", size_pt=15.0, bold=False)
        self.md_lines.extend(["", f"# {text}", ""])

    def add_chapter(self, number_str: str, title: str, page_break_before: bool = True) -> None:
        full = f"{number_str}  {title}"
        p = self.doc.add_paragraph(style="Heading 1")
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(11)
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.page_break_before = page_break_before
        _disable_snap_to_grid(p)
        r = p.add_run(full)
        _set_run_fonts(r, cn_font="黑体", en_font="Times New Roman", size_pt=15.0, bold=False)
        self.md_lines.extend(["", f"## {full}", ""])

    def add_section_h2(self, number_str: str, title: str) -> None:
        full = f"{number_str}  {title}"
        p = self.doc.add_paragraph(style="Heading 2")
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_before = Pt(7)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.keep_with_next = True
        _disable_snap_to_grid(p)
        r = p.add_run(full)
        _set_run_fonts(r, cn_font="黑体", en_font="Times New Roman", size_pt=14.0, bold=False)
        self.md_lines.extend(["", f"### {full}", ""])

    def add_subsection_h3(self, number_str: str, title: str) -> None:
        full = f"{number_str}  {title}"
        p = self.doc.add_paragraph(style="Heading 3")
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.keep_with_next = True
        _disable_snap_to_grid(p)
        r = p.add_run(full)
        _set_run_fonts(r, cn_font="黑体", en_font="Times New Roman", size_pt=12.0, bold=False)
        self.md_lines.extend(["", f"#### {full}", ""])

    def add_body(self, text: str, indent: bool = True, en_only: bool = False) -> None:
        """添加标准正文段落，自动识别 [1] / [2,3] 参考文献标注并渲染为右上角标。"""
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.line_spacing = 1.25
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.first_line_indent = Pt(24) if indent else Pt(0)
        _disable_snap_to_grid(p)

        cn_font = "Times New Roman" if en_only else "宋体"
        parts = _CITE_PATTERN.split(text)
        for part in parts:
            if not part:
                continue
            r = p.add_run(part)
            _set_run_fonts(r, cn_font=cn_font, en_font="Times New Roman", size_pt=12.0)
            if _CITE_PATTERN.fullmatch(part):
                r.font.superscript = True

        self.md_lines.append(text)
        self.md_lines.append("")

    def add_formula(self, formula_text: str, number_label: str) -> None:
        """添加带右对齐编号的居中公式行（如 (3.1)）。"""
        tbl = self.doc.add_table(rows=1, cols=3)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        # 去除全部边框
        tblPr = tbl._tbl.tblPr
        tblPr.append(
            parse_xml(
                f'<w:tblBorders {nsdecls("w")}>'
                '<w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/>'
                '<w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/>'
                "</w:tblBorders>"
            )
        )
        widths = [Cm(2.0), Cm(11.8), Cm(2.2)]
        for idx, w in enumerate(widths):
            tbl.cell(0, idx).width = w

        p_mid = tbl.cell(0, 1).paragraphs[0]
        p_mid.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_mid.paragraph_format.space_before = Pt(6)
        p_mid.paragraph_format.space_after = Pt(6)
        _disable_snap_to_grid(p_mid)
        rm = p_mid.add_run(formula_text)
        _set_run_fonts(rm, cn_font="宋体", en_font="Times New Roman", size_pt=11.5, italic=True)

        p_right = tbl.cell(0, 2).paragraphs[0]
        p_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p_right.paragraph_format.space_before = Pt(6)
        p_right.paragraph_format.space_after = Pt(6)
        _disable_snap_to_grid(p_right)
        rr = p_right.add_run(f"({number_label})")
        _set_run_fonts(rr, cn_font="宋体", en_font="Times New Roman", size_pt=11.0)

        self.md_lines.extend([f"$$ {formula_text} \\qquad ({number_label}) $$", ""])

    def add_code_block(self, code: str, caption: str | None = None) -> None:
        if caption:
            p_cap = self.doc.add_paragraph()
            p_cap.paragraph_format.first_line_indent = Pt(24)
            p_cap.paragraph_format.space_before = Pt(4)
            p_cap.paragraph_format.space_after = Pt(2)
            p_cap.paragraph_format.keep_with_next = True
            _disable_snap_to_grid(p_cap)
            rc = p_cap.add_run(caption)
            _set_run_fonts(rc, cn_font="黑体", en_font="Times New Roman", size_pt=10.5)

        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1.15
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.left_indent = Pt(14)
        p.paragraph_format.right_indent = Pt(14)
        _disable_snap_to_grid(p)
        pPr = p._p.get_or_add_pPr()
        pPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="F6F8FA"/>'))
        pPr.append(
            parse_xml(
                f'<w:pBdr {nsdecls("w")}>'
                '<w:top w:val="single" w:sz="4" w:space="4" w:color="D0D7DE"/>'
                '<w:left w:val="single" w:sz="4" w:space="6" w:color="D0D7DE"/>'
                '<w:bottom w:val="single" w:sz="4" w:space="4" w:color="D0D7DE"/>'
                '<w:right w:val="single" w:sz="4" w:space="6" w:color="D0D7DE"/>'
                "</w:pBdr>"
            )
        )
        r = p.add_run(code.rstrip("\n"))
        _set_run_fonts(r, cn_font="宋体", en_font="Consolas", size_pt=9.0, color=RGBColor(24, 32, 44))

        self.md_lines.extend(["```python", code.rstrip("\n"), "```", ""])

    def add_figure(self, img_path: Path, fig_num: str, caption: str, width_cm: float = 14.5) -> None:
        # 上空一行效果（段前留白）
        p_img = self.doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(10)
        p_img.paragraph_format.space_after = Pt(4)
        p_img.paragraph_format.first_line_indent = Pt(0)
        p_img.paragraph_format.keep_with_next = True
        _disable_snap_to_grid(p_img)
        run = p_img.add_run()
        run.add_picture(str(img_path), width=Cm(width_cm))

        p_cap = self.doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(0)
        p_cap.paragraph_format.space_after = Pt(10)
        p_cap.paragraph_format.first_line_indent = Pt(0)
        _disable_snap_to_grid(p_cap)
        r_cap = p_cap.add_run(f"图 {fig_num}  {caption}")
        _set_run_fonts(r_cap, cn_font="宋体", en_font="Times New Roman", size_pt=10.5)

        self.md_lines.extend([f"![图 {fig_num}  {caption}](figures/{img_path.name})", "", f"**图 {fig_num}  {caption}**", ""])

    def add_three_line_table(
        self,
        table_num: str,
        caption: str,
        headers: list[str],
        rows: Iterable[list[str]],
        col_widths_cm: list[float] | None = None,
    ) -> None:
        rows_list = list(rows)
        # 表名位于表上方，宋体五号居中，与上文留空
        p_cap = self.doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(10)
        p_cap.paragraph_format.space_after = Pt(4)
        p_cap.paragraph_format.first_line_indent = Pt(0)
        p_cap.paragraph_format.keep_with_next = True
        _disable_snap_to_grid(p_cap)
        rc = p_cap.add_run(f"表 {table_num}  {caption}")
        _set_run_fonts(rc, cn_font="宋体", en_font="Times New Roman", size_pt=10.5)

        table = self.doc.add_table(rows=1 + len(rows_list), cols=len(headers))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        # 标准学术三线表边框：顶 1.5pt(12)，底 1.5pt(12)，竖线与内部横线无，表头底线单独加 0.75pt(6)
        tblPr = table._tbl.tblPr
        tblPr.append(
            parse_xml(
                f'<w:tblBorders {nsdecls("w")}>'
                '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
                '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
                '<w:left w:val="none"/><w:right w:val="none"/>'
                '<w:insideH w:val="none"/><w:insideV w:val="none"/>'
                "</w:tblBorders>"
            )
        )

        # 设置表头行重复与防拆行
        trPr0 = table.rows[0]._tr.get_or_add_trPr()
        trPr0.append(OxmlElement("w:tblHeader"))
        trPr0.append(OxmlElement("w:cantSplit"))

        for col_idx, h_text in enumerate(headers):
            cell = table.cell(0, col_idx)
            if col_widths_cm:
                cell.width = Cm(col_widths_cm[col_idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            tcPr = cell._tc.get_or_add_tcPr()
            tcPr.append(
                parse_xml(
                    f'<w:tcBorders {nsdecls("w")}>'
                    '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
                    "</w:tcBorders>"
                )
            )
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.line_spacing = 1.15
            _disable_snap_to_grid(p)
            r = p.add_run(h_text)
            _set_run_fonts(r, cn_font="宋体", en_font="Times New Roman", size_pt=10.5, bold=True)

        for r_idx, row_vals in enumerate(rows_list, start=1):
            trPr = table.rows[r_idx]._tr.get_or_add_trPr()
            trPr.append(OxmlElement("w:cantSplit"))
            for col_idx, val in enumerate(row_vals):
                cell = table.cell(r_idx, col_idx)
                if col_widths_cm:
                    cell.width = Cm(col_widths_cm[col_idx])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(2.5)
                p.paragraph_format.space_after = Pt(2.5)
                p.paragraph_format.line_spacing = 1.15
                _disable_snap_to_grid(p)
                r = p.add_run(str(val))
                _set_run_fonts(r, cn_font="宋体", en_font="Times New Roman", size_pt=10.0)

        # 表与下文留空
        p_after = self.doc.add_paragraph()
        p_after.paragraph_format.space_before = Pt(0)
        p_after.paragraph_format.space_after = Pt(6)
        p_after.paragraph_format.line_spacing = 1.0

        # 同步 Markdown 表格
        self.md_lines.append(f"**表 {table_num}  {caption}**")
        self.md_lines.append("")
        self.md_lines.append("| " + " | ".join(headers) + " |")
        self.md_lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        for rv in rows_list:
            self.md_lines.append("| " + " | ".join(str(x).replace("\n", " ") for x in rv) + " |")
        self.md_lines.append("")

    def add_toc_page(self) -> None:
        self.add_centered_h1("目录", page_break_before=True, in_toc=False)
        p = self.doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.25
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(6)
        _disable_snap_to_grid(p)
        _add_field(p, 'TOC \\o "1-3" \\h \\z \\u', cn_font="宋体", en_font="Times New Roman", size_pt=12.0)

        p_tip = self.doc.add_paragraph()
        p_tip.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_tip.paragraph_format.space_before = Pt(12)
        _disable_snap_to_grid(p_tip)
        rt = p_tip.add_run("（在 Microsoft Word 或 WPS 中打开本文档时，右键此处选择“更新域 -> 更新整个目录”即可自动刷新精确页码，打印前可删除此行提示）")
        _set_run_fonts(rt, cn_font="宋体", en_font="Times New Roman", size_pt=9.5, color=RGBColor(100, 116, 139))

    def add_reference_item(self, idx: int, text: str) -> None:
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.line_spacing = 1.25
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.left_indent = Pt(22)
        p.paragraph_format.first_line_indent = Pt(-22)
        _disable_snap_to_grid(p)
        r = p.add_run(f"[{idx}] {text}")
        _set_run_fonts(r, cn_font="宋体", en_font="Times New Roman", size_pt=10.5)
        self.md_lines.append(f"[{idx}] {text}")

    def save(self, docx_path: Path, md_path: Path) -> None:
        docx_path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(docx_path))
        md_path.write_text("\n".join(self.md_lines), encoding="utf-8")
