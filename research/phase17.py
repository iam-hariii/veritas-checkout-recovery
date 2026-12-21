"""Advisory only. No checkout, approval or authority operations."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Recommendation:
    action: str
    reason: str
    wait_score: int | None = None
    split_score: int | None = None


def recommend(*, eligible, held, eligible_value, held_value,
              preference="ask", window_s=10, clearance_bp=None,
              split_cost=0, current=False):
    """Money is in minor units of one currency. Scores use minor units x 10,000.

    clearance_bp is an external estimate of the chance ALL held lines clear
    within window_s, conditional on the current lines staying eligible.
    The caller must invalidate the quote on cart, gate or forecast changes.
    """
    if current is not True:
        return Recommendation("refresh", "Check current availability first.")
    if preference not in ("ask","flexible","together","no_wait"):
        raise ValueError("Unknown customer preference")
    for n in (eligible,held,eligible_value,held_value,window_s,split_cost):
        if type(n) is not int or n < 0:
            raise ValueError("Expected nonnegative integer inputs")
    if clearance_bp is not None and (type(clearance_bp) is not int or not 0 <= clearance_bp <= 10000):
        raise ValueError("Invalid clearance estimate")
    if (not held and held_value) or (not eligible and eligible_value):
        raise ValueError("Value without an item")
    if not eligible:
        return Recommendation("hold", "No eligible items.")
    if not held:
        return Recommendation("full", "All items currently eligible.")
    if preference == "ask":
        return Recommendation("choice", "Ask whether to wait or buy eligible items separately.")
    if preference == "together":
        return Recommendation("wait" if window_s else "hold", "Keep this cart together.")
    if preference == "no_wait" or not window_s:
        return Recommendation("split", "Offer eligible items only. Keep the other items in the cart.")
    if clearance_bp is None or eligible_value + held_value == 0:
        return Recommendation("choice", "Insufficient information to rank options.")
    wait = clearance_bp * (eligible_value + held_value)
    split = 10000 * (eligible_value - split_cost)
    if wait >= split:
        return Recommendation("wait", f"Prefer keeping the cart together for up to {window_s}s.",wait,split)
    return Recommendation("split", "Offer eligible items separately and retain the rest.",wait,split)
