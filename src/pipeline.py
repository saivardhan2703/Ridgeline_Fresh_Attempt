import json
from pathlib import Path

from .extract import extract_rfq
from .master_data import load_master_data
from .match import match_draft
from .schemas import RFQDraft


def run(root: Path = Path(__file__).resolve().parents[1], threshold: float = 0.70) -> list[RFQDraft]:
    products, customers, cross_refs = load_master_data(root)
    output_dir = root / "outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    drafts = []
    supported = {".txt", ".pdf", ".xlsx", ".xls", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
    for path in sorted((root / "rfqs").iterdir()):
        if path.suffix.lower() not in supported:
            continue
        try:
            draft = extract_rfq(path, customers)
            match_draft(draft, products, cross_refs, threshold)
            draft = RFQDraft.model_validate(draft.model_dump())
        except Exception as exc:
            draft = RFQDraft(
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
                    "flags": ["processing_error"],
                    "note": f"{type(exc).__name__}: {exc}",
                }],
            )
        drafts.append(draft)
        (output_dir / f"{path.stem}.json").write_text(
            json.dumps(draft.model_dump(mode="json"), indent=2) + "\n",
            encoding="utf-8",
        )
    return drafts


if __name__ == "__main__":
    for draft in run():
        print(draft.rfq_id, len(draft.lines), sum(line.needs_review for line in draft.lines))
