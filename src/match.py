import re

from rapidfuzz import fuzz


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _add_flag(line, flag: str) -> None:
    if flag not in line.flags:
        line.flags.append(flag)


def _is_blocked(product: dict[str, str]) -> bool:
    return str(product.get("status", "")).strip().lower() not in {"", "active"}


def _explicit_specs(text: str) -> set[str]:
    specs = set(re.findall(r"\b\d{3,6}(?:-?(?:2rs|zz|rs|be)\b)?", text.lower()))
    specs.update(re.findall(r"\b\d+(?:\.\d+)?hp\b", text.lower()))
    specs.update(re.findall(r"\b\d+(?:/\d+)?(?:\s*(?:inch|in))?\b", text.lower()))
    return {spec for spec in specs if len(spec) >= 2}


def match_draft(draft, products: list[dict[str, str]], cross_refs: list[dict[str, str]], threshold: float = 0.80):
    for line in draft.lines:
        text_normalized = normalize(line.as_written)
        cross_matches = [
            row for row in cross_refs
            if normalize(row["competitor_part_number"]) in text_normalized
        ]
        targets = {row["ridgeline_part_number"].strip() for row in cross_matches if row["ridgeline_part_number"].strip()}

        if len(targets) > 1:
            line.ridgeline_part_number = None
            line.match_method = None
            line.confidence = None
            line.needs_review = True
            _add_flag(line, "ambiguous_cross_reference")
            continue

        cross = cross_matches[0] if len(cross_matches) == 1 else None
        if cross:
            target = next((row for row in products if row["part_number"].strip() == cross["ridgeline_part_number"].strip()), None)
            line.ridgeline_part_number = cross["ridgeline_part_number"].strip()
            line.match_method = "cross_reference"
            line.confidence = 1.0
            if target and _is_blocked(target):
                line.needs_review = True
                _add_flag(line, "discontinued")
            continue

        ridgeline_matches = [
            row for row in products
            if re.search(rf"\b{re.escape(row['part_number'])}\b", line.as_written, re.I)
        ]
        if len(ridgeline_matches) > 1:
            line.ridgeline_part_number = None
            line.match_method = None
            line.confidence = None
            line.needs_review = True
            _add_flag(line, "ambiguous_part_number")
            continue
        if ridgeline_matches:
            product = ridgeline_matches[0]
            line.ridgeline_part_number = product["part_number"]
            line.match_method = "ridgeline_part_number"
            line.confidence = 1.0
            if _is_blocked(product):
                line.needs_review = True
                _add_flag(line, "discontinued")
            continue

        candidates = [
            (fuzz.token_set_ratio(normalize(line.as_written), normalize(row["description"])) / 100.0, row)
            for row in products
        ]
        score, product = max(candidates, key=lambda item: item[0])
        if score >= threshold:
            line_specs = _explicit_specs(line.as_written)
            product_text = normalize(product["description"])
            if line_specs and any(spec.replace(" ", "") not in product_text.replace(" ", "") for spec in line_specs):
                line.ridgeline_part_number = None
                line.match_method = None
                line.confidence = score
                line.needs_review = True
                _add_flag(line, "incompatible_specification")
                _add_flag(line, "unmatched")
                continue
            line.ridgeline_part_number = product["part_number"]
            line.match_method = "description"
            line.confidence = score
            if _is_blocked(product):
                line.needs_review = True
                _add_flag(line, "discontinued")
        else:
            line.ridgeline_part_number = None
            line.match_method = None
            line.confidence = score
            line.needs_review = True
            _add_flag(line, "low_confidence")

        if line.ridgeline_part_number is None:
            line.needs_review = True
            _add_flag(line, "unmatched")
    return draft
