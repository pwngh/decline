"""@filename:    examples/python/nacha_ach.py
@description: Nacha ACH return code and type-99 addenda reader.

Reads decoded ACH returns or 94-character return addenda locally
with the Decline catalog. Requires Python 3.11+.
"""

# ------------------------------------------------------------------------
# Nacha ACH return addenda
#
# Record type     Position 01      7
# Addenda type    Positions 02–03  99
# Return reason   Positions 04–06  R01, R09, or another return code
# Reference       https://www.nacha.org/system/files/2023-08/NACHA_ISO20022_Guide_camt.053_returns%2008-09-23.pdf#page=48
# ------------------------------------------------------------------------

# ------------------------------------------------------------------------
# Offline test values
#
# Decoded return   {"returnCode": "R01"}
# Addenda prefix   799R01  Supply the entire 94-character record to the reader.
# ------------------------------------------------------------------------

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, TypedDict

from decline import decline


if TYPE_CHECKING:
    from decline._types import LookupResult


class ReturnReviewResult(TypedDict):
    result: LookupResult
    review_reinitiation: bool


class ReturnEntry(TypedDict):
    returnCode: str


@dataclass(frozen=True, slots=True)
class ReviewContext:
    sec: str
    original_settlement: date
    proposed_settlement: date
    previous_reinitiations: int
    authorized_debit: bool


# [START return_entry]
def return_entry(entry: ReturnEntry | str, context: ReviewContext | None = None) -> ReturnReviewResult:
    """Read a return and identify candidates for merchant review.

    Args:
        entry: Decoded returnCode or a raw type-99 addenda record.
        context: Independently established facts about the original debit.
    Returns:
        Complete catalog result and an eligibility-review flag. No payment is scheduled.
    """
    result = decline.nacha.return_entry(entry)
    review = False
    if (isinstance(context, ReviewContext) and result.get("code") in ("R01", "R09")
            and context.sec in ("PPD", "WEB", "TEL", "CCD") and context.authorized_debit is True
            and type(context.previous_reinitiations) is int and 0 <= context.previous_reinitiations < 2
            and type(context.original_settlement) is date and type(context.proposed_settlement) is date):
        days = (context.proposed_settlement - context.original_settlement).days
        review = 0 <= days <= 180
    return {"result": result, "review_reinitiation": review}
# [END return_entry]
