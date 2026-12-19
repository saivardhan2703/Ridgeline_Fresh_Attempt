import csv
from pathlib import Path


def _read_csv(path: Path, required: set[str]) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name} missing required columns: {', '.join(sorted(missing))}")
        return [{key: (value or "").strip() for key, value in row.items()} for row in reader]


def load_master_data(root: Path) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]]]:
    products = _read_csv(
        root / "products.csv",
        {"part_number", "description", "category", "unit", "status", "replaced_by"},
    )
    customers = _read_csv(root / "customers.csv", {"customer_id", "name", "region", "pricing_tier"})
    cross_refs = _read_csv(
        root / "cross_reference.csv",
        {"competitor", "competitor_part_number", "ridgeline_part_number"},
    )
    return products, customers, cross_refs
