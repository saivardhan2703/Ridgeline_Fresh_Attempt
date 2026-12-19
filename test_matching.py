from src.match import match_draft
from src.schemas import RFQDraft


def draft_for(text: str) -> RFQDraft:
    return RFQDraft.model_validate({
        "rfq_id": "test",
        "lines": [{
            "line": 1,
            "as_written": text,
            "quantity": 1,
            "unit": "EA",
            "ridgeline_part_number": None,
            "match_method": None,
            "confidence": None,
            "needs_review": False,
            "flags": [],
            "note": None,
        }],
    })


def test_exact_ridgeline_part_number():
    draft = draft_for("Use RL100001 bearing")
    match_draft(draft, [{"part_number": "RL100001", "description": "bearing", "status": "active"}], [])
    line = draft.lines[0]
    assert line.ridgeline_part_number == "RL100001"
    assert line.match_method == "ridgeline_part_number"
    assert line.confidence == 1.0


def test_cross_reference():
    draft = draft_for("COMP-123 bearing")
    match_draft(
        draft,
        [{"part_number": "RL100002", "description": "bearing", "status": "active"}],
        [{"competitor_part_number": "COMP-123", "ridgeline_part_number": "RL100002"}],
    )
    assert draft.lines[0].match_method == "cross_reference"
    assert draft.lines[0].ridgeline_part_number == "RL100002"


def test_description_fallback():
    draft = draft_for("deep groove ball bearing rubber sealed")
    match_draft(
        draft,
        [{"part_number": "RL100003", "description": "deep groove ball bearing rubber sealed", "status": "active"}],
        [],
        threshold=0.80,
    )
    assert draft.lines[0].match_method == "description"
    assert draft.lines[0].ridgeline_part_number == "RL100003"


def test_ambiguous_cross_reference():
    draft = draft_for("COMP-456 valve")
    match_draft(
        draft,
        [{"part_number": "RL1", "description": "valve", "status": "active"}],
        [
            {"competitor_part_number": "COMP-456", "ridgeline_part_number": "RL1"},
            {"competitor_part_number": "COMP-456", "ridgeline_part_number": "RL2"},
        ],
    )
    assert "ambiguous_cross_reference" in draft.lines[0].flags
    assert draft.lines[0].needs_review


def test_discontinued_product():
    draft = draft_for("RL100004 replacement candidate")
    match_draft(
        draft,
        [{"part_number": "RL100004", "description": "replacement candidate", "status": "discontinued", "replaced_by": "RL100005"}],
        [],
    )
    assert "discontinued" in draft.lines[0].flags
    assert draft.lines[0].needs_review


def test_incompatible_specification():
    draft = draft_for("6206-2RS bearing")
    match_draft(
        draft,
        [{"part_number": "RL100006", "description": "6201-ZZ bearing", "status": "active"}],
        [],
        threshold=0.0,
    )
    assert "incompatible_specification" in draft.lines[0].flags
    assert draft.lines[0].ridgeline_part_number is None


def test_low_confidence_unmatched():
    draft = draft_for("completely unrelated spacecraft")
    match_draft(
        draft,
        [{"part_number": "RL100007", "description": "hydraulic fitting", "status": "active"}],
        [],
        threshold=0.95,
    )
    assert "low_confidence" in draft.lines[0].flags
    assert "unmatched" in draft.lines[0].flags
    assert draft.lines[0].needs_review
