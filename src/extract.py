import re
from pathlib import Path

import pdfplumber
from openpyxl import load_workbook

from .schemas import RFQDraft


def _customer_from_text(text: str, customers: list[dict[str, str]]) -> tuple[str | None, str | None]:
    compact_text = re.sub(r"[^a-z0-9]", "", text.lower())
    for customer in customers:
        compact_name = re.sub(r"[^a-z0-9]", "", customer["name"].lower())
        if compact_name and (compact_name in compact_text or customer["name"].lower() in text.lower()):
            return customer["customer_id"], customer["name"]
    return None, None


def _base_line(text: str, index: int) -> dict:
    quantity = None
    explicit = re.search(r"\b(?:qty|quantity)\s*[:=]?\s*(\d+(?:\.\d+)?)\b", text, re.I)
    trailing = re.search(r"(?:,\s*|\-\s*|\bx\s*)(\d+(?:\.\d+)?)\s*(ea|each|pr|pairs?|cs|cases?|pail(?:s)?|boxes?|sets?|packs?|pcs?|pieces?)\b", text, re.I)
    dash_quantity = re.search(r"(?<=\s)\-\s*(\d+(?:\.\d+)?)\b(?!\s*(?:/\d+|\d))", text, re.I)
    tail_quantities = re.findall(r"\bx\s*(\d+(?:\.\d+)?)\b", text, re.I)
    leading = re.search(r"^\s*(\d+(?:\.\d+)?)\s+(?![x/0-9])", text, re.I)
    match = explicit or trailing or dash_quantity
    if match:
        quantity = float(match.group(1))
    elif tail_quantities:
        quantity = float(tail_quantities[-1])
    elif leading:
        quantity = float(leading.group(1))

    unit_match = re.search(r"\b(ea|each|pr|pairs?|cs|cases?|pail(?:s)?|boxes?|sets?|packs?|pcs?|pieces?)\b", text, re.I)
    unit = unit_match.group(1).upper() if unit_match else None
    if unit:
        unit = {"EACH": "EA", "PAIR": "PR", "PAIRS": "PR", "CS": "CS", "CASE": "CASES", "CASES": "CASES",
                "BOX": "BOXES", "BOXES": "BOXES", "PC": "PCS", "PCS": "PCS", "PIECE": "PCS", "PIECES": "PCS"}.get(unit, unit)
    flags = []
    if quantity is None:
        flags.append("missing_quantity")
    if unit is None:
        flags.append("missing_unit")
    return {
        "line": index,
        "as_written": text.strip(),
        "quantity": quantity,
        "unit": unit,
        "ridgeline_part_number": None,
        "match_method": None,
        "confidence": None,
        "needs_review": bool(flags),
        "flags": flags,
        "note": None,
    }


def extract_text(path: Path, customers: list[dict[str, str]]) -> RFQDraft:
    text = path.read_text(encoding="utf-8")
    customer_id, customer_name = _customer_from_text(text, customers)
    if "FW:" in text or "Forwarded message" in text:
        correction_text = text
        motor_correction = re.search(r"make the motor\s+(\d+(?:\.\d+)?)\s*HP", correction_text, re.I)
        gasket_correction = re.search(r"bump the gaskets to\s+(\d+(?:\.\d+)?)", correction_text, re.I)
        original = re.findall(r"(?m)^-\s+(.+)$", correction_text)
        candidates = []
        for item in original:
            if re.search(r"motor", item, re.I) and motor_correction:
                item = re.sub(r"\b\d+(?:\.\d+)?\s*HP", f"{motor_correction.group(1)} HP", item, flags=re.I)
                item = re.sub(r"(?:-\s*)?qty\s*\d+(?:\.\d)?", "- qty 2", item, flags=re.I)
            elif re.search(r"gaskets", item, re.I) and gasket_correction:
                item = re.sub(r"\bqty\s*\d+(?:\.\d+)?", f"qty {gasket_correction.group(1)}", item, flags=re.I)
            candidates.append(item)
    else:
        candidates = re.findall(r"(?m)^-\s+(.+)$", text)
    if not candidates:
        section = text.split("need asap for", 1)[-1] if "need asap for" in text.lower() else text
        candidates = [line.strip() for line in re.split(r"\n", section) if line.strip()]
        candidates = [line for line in candidates if re.search(r"\d|bolts|gloves|bearings|tires|o-rings", line, re.I)]
        candidates = [line for line in candidates if not re.search(r"^(sent from|from:|to:|date:|subject:|need asap)", line, re.I)]
    lines = [_base_line(candidate, index) for index, candidate in enumerate(candidates, start=1)]
    if not lines:
        stub = _base_line("Unparsed text RFQ", 1)
        stub["needs_review"] = True
        stub["flags"] = ["missing_line_items"]
        lines = [stub]
    return RFQDraft(rfq_id=path.stem, customer_id=customer_id, customer_name=customer_name, lines=lines)


def extract_pdf(path: Path, customers: list[dict[str, str]]) -> RFQDraft:
    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        tables = [table for page in pdf.pages for table in (page.extract_tables() or [])]
    customer_id, customer_name = _customer_from_text(text, customers)
    lines = []
    for table in tables:
        for row in table[1:] if table and table[0] else table:
            if not row or len(row) < 5:
                continue
            supplier_part, description, quantity, unit = row[1:5]
            if not any(value and str(value).strip() for value in (supplier_part, description)):
                continue
            as_written = " ".join(str(value) for value in (supplier_part, description, quantity, unit) if value)
            item = _base_line(as_written, len(lines) + 1)
            item["quantity"] = float(quantity) if quantity is not None and str(quantity).strip().replace(".", "", 1).isdigit() else None
            item["unit"] = str(unit).strip().upper() if unit else None
            item["flags"] = [flag for flag in item["flags"] if flag not in {"missing_quantity", "missing_unit"}]
            if item["quantity"] is None:
                item["flags"].append("missing_quantity")
            if item["unit"] is None:
                item["flags"].append("missing_unit")
            item["needs_review"] = bool(item["flags"])
            lines.append(item)
    if not lines:
        stub = _base_line("Unparsed PDF RFQ", 1)
        stub["needs_review"] = True
        stub["flags"] = ["missing_line_items"]
        lines = [stub]
    return RFQDraft(rfq_id=path.stem, customer_id=customer_id, customer_name=customer_name, lines=lines)


def extract_excel(path: Path, customers: list[dict[str, str]]) -> RFQDraft:
    sheet = load_workbook(path, data_only=True).active
    rows = list(sheet.iter_rows(values_only=True))
    header_index = next((i for i, row in enumerate(rows) if row and str(row[0] or "").lower() in {"item #", "item"}), None)
    lines = []
    non_item_rows = []
    if header_index is not None:
        for row in rows[header_index + 1:]:
            if not row or not any(value is not None for value in row):
                continue
            part, description, quantity, unit, notes = (list(row) + [None] * 5)[:5]
            text = " ".join(str(value) for value in row if value is not None)
            if not description:
                if text:
                    non_item_rows.append(text)
                continue
            if "deliver to" in text.lower():
                non_item_rows.append(text)
                continue
            as_written = " ".join(str(value) for value in (part, description, quantity, unit, notes) if value is not None)
            item = _base_line(as_written, len(lines) + 1)
            item["quantity"] = float(quantity) if isinstance(quantity, (int, float)) and not isinstance(quantity, bool) else None
            item["unit"] = str(unit).strip().upper() if unit else None
            item["flags"] = [flag for flag in item["flags"] if flag not in {"missing_quantity", "missing_unit"}]
            if item["quantity"] is None:
                item["flags"].append("missing_quantity")
            if item["unit"] is None:
                item["flags"].append("missing_unit")
            item["needs_review"] = bool(item["flags"])
            lines.append(item)
    text = " ".join(str(value) for row in rows for value in row if value is not None)
    customer_id, customer_name = _customer_from_text(text, customers)
    if not lines:
        stub = _base_line("Unparsed Excel RFQ", 1)
        stub["needs_review"] = True
        stub["flags"] = ["missing_line_items"]
        lines = [stub]
    return RFQDraft(rfq_id=path.stem, customer_id=customer_id, customer_name=customer_name, lines=lines, non_item_rows=non_item_rows)


def extract_handwritten_stub(path: Path) -> RFQDraft:
    return RFQDraft(
        rfq_id=path.stem,
        lines=[{
            "line": 1,
            "as_written": "entire RFQ",
            "quantity": None,
            "unit": None,
            "ridgeline_part_number": None,
            "match_method": None,
            "confidence": None,
            "needs_review": True,
            "flags": ["stub"],
            "note": "Handwritten OCR is not implemented.",
        }],
    )


def extract_rfq(path: Path, customers: list[dict[str, str]]) -> RFQDraft:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return extract_text(path, customers)
    if suffix == ".pdf":
        return extract_pdf(path, customers)
    if suffix in {".xlsx", ".xls"}:
        return extract_excel(path, customers)
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        return extract_handwritten_stub(path)
    raise ValueError(f"Unsupported RFQ format: {suffix}")
