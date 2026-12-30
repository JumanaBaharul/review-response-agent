from datetime import datetime
from io import BytesIO
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from backend.domain import Business, Review

INPUT = [
    "Review ID",
    "GBP Location ID",
    "Business Name",
    "Brand Name",
    "Business Category",
    "Review Text",
    "Star Rating",
    "Reviewer Name",
    "Review Date",
]
OUTPUT = "Review ID|Business Name|Review Sentiment|Generated Response|Response Uniqueness Score|Language|Guardrail Status|Approval Status|Publishing Status|Published Date|Error Details".split(
    "|"
)


def parse(data: bytes, b: Business):
    with ZipFile(BytesIO(data)) as z:
        if len(z.infolist()) > 128 or sum(x.file_size for x in z.infolist()) > 8000000:
            raise ValueError()
        for name in z.namelist():
            if any(
                x in name.lower() for x in ("vba", "externallink", "embedding", ".bin")
            ) or (name.endswith(".rels") and b"External" in z.read(name)):
                raise ValueError()
    w = load_workbook(BytesIO(data), read_only=True, keep_links=False)
    sheet = w.worksheets[0]
    sheet.reset_dimensions()
    it = sheet.iter_rows()
    headers = [c.value for c in next(it)]
    if len(set(headers)) != len(headers) or not (set(INPUT) - {"Reviewer Name"}) <= set(
        headers
    ) <= set(INPUT):
        raise ValueError()
    known = {}
    out = []
    seen = set()
    for n, cells in enumerate(it, 2):
        if n > 101:
            raise ValueError()
        row = dict(zip(headers, [c.value for c in cells]))
        if not any(x is not None for x in row.values()):
            continue
        known[str(n)] = dict(
            rid=str(row.get("Review ID") or ""),
            name=str(row.get("Business Name") or ""),
        )
        try:
            if any(row.get(h) is None for h in INPUT if h != "Reviewer Name"):
                raise ValueError()
            if len(cells) > len(headers) or any(
                c.data_type in ("f", "e") for c in cells
            ):
                raise ValueError()
            for h, v in zip(
                INPUT[1:5],
                [b.gbp_location_id, b.business_name, b.brand_name, b.business_category],
            ):
                if row.get(h) is not None and str(row[h]) != v:
                    raise ValueError()
            d = row.get("Review Date")
            if isinstance(d, datetime):
                d = (
                    d.date().isoformat()
                    if not d.time()
                    else d.isoformat(timespec="milliseconds") + "Z"
                )
            rid = row["Review ID"]
            if type(rid) is int:
                rid = str(rid)
            r = Review(
                business=b,
                review_id=rid,
                review_text=row["Review Text"],
                star_rating=row.get("Star Rating"),
                reviewer_name=row.get("Reviewer Name"),
                review_date=d,
                source="excel",
            )
            if rid in seen:
                out.append((n, None, "DUPLICATE"))
            else:
                out.append((n, r, None))
            seen.add(rid)
        except (KeyError, ValueError):
            out.append((n, None, "INVALID_ROW"))
    if not out:
        raise ValueError()
    return headers, out, known


def append(sh, values, row):
    sh.append(values)
    for column in range(1, len(values) + 1):
        cell = sh.cell(row, column)
        if isinstance(cell.value, str):
            cell.data_type = "s"
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        if row == 1:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1849A9")
            sh.column_dimensions[get_column_letter(cell.column)].width = 28


def error_details(item):
    error = item.get("error")
    codes = (error.get("code") if isinstance(error, dict) else error) or item.get("manual_review_reason")
    if not codes:
        return None
    messages = {
        "MODEL_UNCONFIGURED": "Ask an administrator to configure response generation.",
        "INVALID_ROW": "Check the required fields, store, review date and rating (1 to 5).",
        "DUPLICATE": "This review ID appears more than once. Use a unique ID.",
        "REVISION_REQUIRED": "This review ID already has different feedback. Check the original.",
        "STALE_CONFIGURATION": "Generate a new reply using the current settings.",
        "OFF_TOPIC": "Rewrite the reply to address the review.",
        "SENTIMENT": "Check the tone against the original feedback.",
        "REPETITION": "Rewrite the reply to avoid repeating previous wording.",
        "CONTENT_HOLD": "Check the reply for unsupported claims or sensitive information.",
        "LANGUAGE": "Check the selected reply language.",
        "EVIDENCE": "Check the reply against the original review.",
        "INCOMPLETE_REPLY": "Address all parts of the feedback.",
    }
    return " ".join(dict.fromkeys(
        "Specialist approval required." if code.startswith("SPECIALIST") else
        messages.get(code, "Check processing activity in ReplyGuard and retry.")
        for code in codes.split(", ")
    ))


def workbook(items: list[dict]) -> bytes:
    w = Workbook()
    w.properties.title = "ReplyGuard Sandbox"
    a = w.active
    a.title = "Responses"
    append(a, OUTPUT, 1)
    for n, x in enumerate(items, 2):
        append(
            a,
            [
                x.get("review_id"),
                x.get("business_name"),
                x.get("review_sentiment"),
                x.get("generated_response"),
                x.get("uniqueness", {}).get("uniqueness_score"),
                x.get("response_language"),
                x.get("guardrail_status", "Flagged"),
                x.get("approval_status", "Pending"),
                x.get("publishing_status", "Pending"),
                x.get("published_at"),
                error_details(x),
            ],
            n,
        )
        a.row_dimensions[n].height = 84
        a.cell(n, 10).number_format = "yyyy-mm-dd hh:mm:ss"
    a.column_dimensions["D"].width = 60
    a.freeze_panes = "A2"
    a.auto_filter.ref = a.dimensions
    buf = BytesIO()
    w.save(buf)
    return buf.getvalue()
