from typing import Annotated, TypedDict


def merge(left: dict, right: dict) -> dict:
    return {**left, **right}


class RunState(TypedDict):
    """IDs only; the data lives in the application tables."""

    run_id: str
    request_id: str
    document_ids: list[str]
    extractions: Annotated[dict[str, str | None], merge]  # document id -> extraction id
    review_resolved: bool
    ranking_id: str | None
    recommendation_id: str | None
    approval_id: str | None
