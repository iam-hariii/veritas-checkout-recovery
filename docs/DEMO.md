# Three-minute Veritas demo

Open [the replay](../demo/index.html) from an extracted copy of the repository. No service, login or internet access is required. If presenting from GitHub, download the HTML file and open it in a browser. The page embeds its data. It never submits an order.

## 0:00–0:30 · Set the stakes

“A buyer has two items in a cart. One is restricted. They agree to buy the other now. While checkout runs, that item’s approval changes too. We need to protect the buyer’s cart, avoid an unsafe sale and still recover a valid purchase when possible.”

Point to the counters. Each path gets 26 carts. The totals span both runs and stay fixed when switching scenarios.

## 0:30–1:20 · Recover a purchase

Choose **Run 1 → Release during checkout**. Item B moves from revision 8 to 10. Explain that Saleor returned an order before the surrounding transaction committed. A competing block invalidated the original permission, so both paths rolled back.

Point to the right panel. The new release allows a fresh offer. The buyer confirms again. B commits exactly once and A remains in the source cart. The attempted replay is rejected.

## 1:20–2:00 · Show when stopping is correct

Choose **Block during checkout**. There is no eligible replacement. Neither path commits. Then select **Buyer declines**. The listing can be eligible and the purchase can still be wrong. Both items stay in the cart.

## 2:00–2:30 · Demonstrate the concurrency test

Choose **Two confirmations race**. Two workers tried to replace the same ticket. Only one replacement was issued. Switch to **Run 2** to see the selected item swap. The observed outcome is unchanged.

## 2:30–3:00 · Close with the decision

“Six more orders completed, and every previously successful case stayed successful. Both paths still rolled back four interrupted purchases. No restricted or duplicate order appeared in these records. The buyer decisions were scripted, so I can’t infer live demand or revenue.”

Show [the architecture](architecture.svg) if asked why rollback works. A real payment provider needs a separate recovery design.

## Verify before presenting

Run these from the repository root.

```bash
python -B demo.py --check --case double
python -B research/verify_rc.py
```

To rebuild the page from the audited inputs after editing [the template](../demo/template.html), run `python -B demo.py`. For an optional browser test, run `python -B demo/check_browser.py "/path/to/chrome"` with a local Chrome or Edge executable. The test checks both run selectors, all outcomes, remaining quantities, navigation and horizontal fit at widths of 390 and 1280 pixels.

If a browser is unavailable, use the [preview](replay.png) and the terminal replay. A failed audit means stop and check the inputs.
