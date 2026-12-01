from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter


ROOT = Path(__file__).resolve().parent
XLSX_PATH = ROOT / "ملف_لاصقات_مكاتيب_العرس_1800.xlsx"
HTML_PATH = ROOT / "طباعة_لاصقات_مكاتيب_العرس.html"


def build_workbook() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "إدخال البيانات"
    ws.sheet_view.rightToLeft = True

    max_guests = 1800
    data_start_row = 4
    data_end_row = data_start_row + max_guests - 1
    print_rows = (max_guests + 2) // 3

    headers = ["المنطقة", "الاسم الثلاثي", "النقوط", "تم التسليم", "ملاحظات", "نص اللاصقة"]
    rows = [
        ["رام الله", "أحمد محمد خليل", "", "", "", "=B4"],
        ["نابلس", "سامر علي حسن", "", "", "", "=B5"],
        ["الخليل", "ليلى محمود عوض", "", "", "", "=B6"],
    ]

    ws.merge_cells("A1:F1")
    title = ws["A1"]
    title.value = "جدول توزيع مكاتيب العرس"
    title.fill = PatternFill("solid", fgColor="17365D")
    title.font = Font(name="Arial", color="FFFFFF", bold=True, size=18)
    title.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 34

    ws.merge_cells("A2:F2")
    subtitle = ws["A2"]
    subtitle.value = "اكتب البيانات هنا، واستخدم الفلتر من رؤوس الأعمدة للبحث والفرز."
    subtitle.fill = PatternFill("solid", fgColor="D9EAF7")
    subtitle.font = Font(name="Arial", color="17365D", bold=True, size=11)
    subtitle.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 24

    ws.append(headers)
    for row in rows:
        ws.append(row)
    for row_number in range(7, data_end_row + 1):
        ws.append(["", "", "", "", "", f"=B{row_number}"])

    header_fill = PatternFill("solid", fgColor="244062")
    header_font = Font(color="FFFFFF", bold=True, size=12)
    thin = Side(style="thin", color="D9E2F3")
    medium = Side(style="medium", color="8EA9DB")
    body_font = Font(name="Arial", size=11)

    for cell in ws[3]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(top=medium, bottom=medium)
    ws.row_dimensions[3].height = 26

    for row in ws.iter_rows(min_row=data_start_row, max_row=data_end_row, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.alignment = Alignment(horizontal="right", vertical="center")
            cell.border = Border(bottom=thin)
            cell.font = body_font
            if cell.row % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F8FBFD")

    widths = [18, 32, 14, 14, 24, 32]
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width

    ws.freeze_panes = "A4"
    ws.auto_filter.ref = f"A3:F{data_end_row}"
    table = Table(displayName="WeddingNames", ref=f"A3:F{data_end_row}")
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    ws.add_table(table)
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.25
    ws.page_margins.right = 0.25
    ws.page_margins.top = 0.35
    ws.page_margins.bottom = 0.35

    region_validation = DataValidation(
        type="list",
        formula1='"رام الله,نابلس,الخليل,القدس,بيت لحم,جنين,طولكرم,قلقيلية,سلفيت,أريحا,غزة"',
        allow_blank=True,
    )
    delivered_validation = DataValidation(type="list", formula1='"نعم,لا"', allow_blank=True)
    ws.add_data_validation(region_validation)
    ws.add_data_validation(delivered_validation)
    region_validation.add(f"A{data_start_row}:A{data_end_row}")
    delivered_validation.add(f"D{data_start_row}:D{data_end_row}")

    guide = wb.create_sheet("تعليمات")
    guide.sheet_view.rightToLeft = True
    guide.column_dimensions["A"].width = 90
    guide["A1"] = "طريقة الاستخدام"
    guide["A1"].font = Font(name="Arial", size=16, bold=True, color="244062")
    instructions = [
        "1. اكتب أو الصق الأسماء في صفحة إدخال البيانات داخل عمود الاسم الثلاثي.",
        "2. استخدم الأسهم في رأس الجدول لعمل فلتر حسب المنطقة أو النقوط أو حالة التسليم.",
        "3. صفحة طباعة اللاصقات تطبع الاسم الثلاثي فقط بدون المنطقة أو النقوط.",
        "4. اكتب نعم في عمود تم التسليم عندما يتم توزيع المكتوب.",
        "5. صفحة ملخص المناطق تعرض لكل منطقة عدد المكاتيب، كم تم توزيعه، وكم بقي.",
        "6. القالب يدعم حتى 1800 مدعو ومضبوط على ورقة A4 فيها 30 لاصقة: 3 أعمدة × 10 صفوف.",
        "7. إذا كان ورق اللاصقات عندك بعدد مختلف، أخبرني العدد أو المقاس لأعدله بدقة.",
    ]
    for index, text in enumerate(instructions, start=3):
        guide[f"A{index}"] = text
        guide[f"A{index}"].font = Font(name="Arial", size=12)
        guide[f"A{index}"].alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
        guide.row_dimensions[index].height = 26

    summary = wb.create_sheet("ملخص المناطق")
    summary.sheet_view.rightToLeft = True
    summary.merge_cells("A1:D1")
    summary["A1"] = "ملخص توزيع المكاتيب حسب المنطقة"
    summary["A1"].fill = PatternFill("solid", fgColor="17365D")
    summary["A1"].font = Font(name="Arial", color="FFFFFF", bold=True, size=16)
    summary["A1"].alignment = Alignment(horizontal="center", vertical="center")
    summary.row_dimensions[1].height = 32

    summary_headers = ["المنطقة", "عدد المكاتيب", "تم التوزيع", "المتبقي"]
    for col, value in enumerate(summary_headers, start=1):
        cell = summary.cell(row=3, column=col)
        cell.value = value
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(top=medium, bottom=medium)

    regions = ["رام الله", "نابلس", "الخليل", "القدس", "بيت لحم", "جنين", "طولكرم", "قلقيلية", "سلفيت", "أريحا", "غزة"]
    for index, region in enumerate(regions, start=4):
        summary.cell(row=index, column=1).value = region
        summary.cell(row=index, column=2).value = f'=COUNTIF(\'إدخال البيانات\'!$A$4:$A${data_end_row},A{index})'
        summary.cell(row=index, column=3).value = f'=COUNTIFS(\'إدخال البيانات\'!$A$4:$A${data_end_row},A{index},\'إدخال البيانات\'!$D$4:$D${data_end_row},"نعم")'
        summary.cell(row=index, column=4).value = f"=B{index}-C{index}"

    total_row = len(regions) + 5
    summary.cell(row=total_row, column=1).value = "المجموع"
    summary.cell(row=total_row, column=2).value = f"=SUM(B4:B{total_row - 2})"
    summary.cell(row=total_row, column=3).value = f"=SUM(C4:C{total_row - 2})"
    summary.cell(row=total_row, column=4).value = f"=SUM(D4:D{total_row - 2})"

    for row in summary.iter_rows(min_row=4, max_row=total_row, min_col=1, max_col=4):
        for cell in row:
            cell.font = body_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = Border(bottom=thin)
            if cell.row % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F8FBFD")

    for cell in summary[total_row]:
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.font = Font(name="Arial", bold=True, color="17365D", size=12)

    for index, width in enumerate([20, 16, 16, 16], start=1):
        summary.column_dimensions[get_column_letter(index)].width = width

    labels = wb.create_sheet("طباعة اللاصقات")
    labels.sheet_view.rightToLeft = True
    labels.page_setup.paperSize = labels.PAPERSIZE_A4
    labels.page_setup.orientation = "portrait"
    labels.page_margins.left = 0.25
    labels.page_margins.right = 0.25
    labels.page_margins.top = 0.35
    labels.page_margins.bottom = 0.35
    labels.page_margins.header = 0
    labels.page_margins.footer = 0

    label_border = Border(
        left=Side(style="dashed", color="BFBFBF"),
        right=Side(style="dashed", color="BFBFBF"),
        top=Side(style="dashed", color="BFBFBF"),
        bottom=Side(style="dashed", color="BFBFBF"),
    )
    label_font = Font(name="Arial", size=18, bold=True)

    for col in range(1, 4):
        labels.column_dimensions[get_column_letter(col)].width = 24

    data_row = 4
    for row in range(1, print_rows + 1):
        labels.row_dimensions[row].height = 55
        for col in range(1, 4):
            cell = labels.cell(row=row, column=col)
            cell.value = f'=IF(\'إدخال البيانات\'!B{data_row}<>"",\'إدخال البيانات\'!B{data_row},"")'
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.font = label_font
            cell.border = label_border
            data_row += 1

    labels.print_area = f"A1:C{print_rows}"
    labels.sheet_properties.pageSetUpPr.fitToPage = True
    labels.page_setup.fitToWidth = 1
    labels.page_setup.fitToHeight = 0

    wb.save(XLSX_PATH)


def build_html() -> None:
    html = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8">
  <title>طباعة لاصقات المكاتيب</title>
  <style>
    @page {
      size: A4;
      margin: 8mm;
    }

    * {
      box-sizing: border-box;
    }

    body {
      margin: 0;
      font-family: Arial, "Tahoma", sans-serif;
      color: #111;
      background: #fff;
    }

    .sheet {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      grid-auto-rows: 27mm;
      gap: 2mm;
      width: 194mm;
      min-height: 281mm;
      padding: 0;
    }

    .label {
      display: flex;
      align-items: center;
      justify-content: center;
      border: 1px dashed #bbb;
      padding: 2mm;
      text-align: center;
      font-size: 18pt;
      font-weight: 700;
      line-height: 1.25;
      overflow-wrap: anywhere;
    }

    @media print {
      .label {
        border-color: transparent;
      }
    }
  </style>
</head>
<body>
  <main class="sheet">
    <div class="label">أحمد محمد خليل</div>
    <div class="label">سامر علي حسن</div>
    <div class="label">ليلى محمود عوض</div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
    <div class="label"></div>
  </main>
</body>
</html>
"""
    HTML_PATH.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    build_workbook()
    build_html()
    print(XLSX_PATH.name.encode("unicode_escape").decode("ascii"))
    print(HTML_PATH.name.encode("unicode_escape").decode("ascii"))
