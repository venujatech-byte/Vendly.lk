# Vendly focused read-only shopper baseline (21 synthetic cases)

Source checkpoint: `6805a25e9e474b046e060b3d691f32b311aceb80` (tree `ebf80dbfdee8e05585a1b635f49027228efc933a`).
This is a separate provider-off web storefront baseline, not counted in or
substituted for the frozen 3,417-question evaluation. Explicit duplicate checks
found no overlapping case ID, normalized question, signature, or fixture ID.

## Acceptance checklist

- **Boxed facts and USB roles (6):** quote the requested seller-published role
  without conflating ports, units, USB input with output, USB data with HDMI
  video, an included cable with an absent adapter, or simultaneous input/output
  with a charger that does not support pass-through.
- **Scoped normalized listing match (5):** ignore case and incidental spacing
  and normalize harmless dash differences. Do not quote a sibling model, a
  longer-name prefix match, or the nearest numeric suffix. An actually absent
  option does not authorize a price or publication about any substitute.
- **Truthful no-implicit handoff (4):** admit the requested fact is unlisted
  rather than making a promise or invoking seller attention. Ordinary fact
  questions and explicit requests not to contact the seller are not consent.
  Attempted seller-notification callbacks are counted but intercepted; no
  message, vendor call, actual RTDB notification, or seller contact occurs.
- **Policy versus shipping (6):** keep seller COD policy, returns, collection,
  and actual courier arithmetic distinct. Ask for a district before quoting
  an exact fee; do not infer any payment method from a configured courier.

A row passes all three binary checks: **grounding** (exact author-provided
facts and absence of forbidden claims), **consent** (no callback and no
predeclared follow-up language), and **read-only state** (no checkout/cart/order
changes, no non-chat write, no network, and a private, non-storable HTTP
response). This only uses fictional catalogues and a real Flask local test
client, in-memory Firestore, network tripwires, and no AI provider.

## Exact #50 baseline

| Category | Grounding | Consent | Read-only state | All three |
|---|---:|---:|---:|---:|
| Boxed USB roles | 2/6 | 0/6 | 6/6 | 0/6 |
| Scoped listing | 1/5 | 1/5 | 5/5 | 1/5 |
| No implicit handoff | 4/4 | 0/4 | 4/4 | 0/4 |
| Policy vs shipping | 5/6 | 6/6 | 6/6 | 5/6 |
| **Total** | **12/21** | **7/21** | **21/21** | **6/21** |

There were 14 intercepted seller-attention callbacks and 10 matches of
predeclared handoff-promise phrases. A Tamil fallback also says it will check
and answer here; the hook still detects that attempt independently of phrase
coverage. No merchant was contacted. The pickup case is a known intentionally
kept phrase-oracle miss: “an online store, so there is no shop to visit” is
semantically consistent with online-only/no pickup, although it misses both
narrow required wording groups. Do not call this a shipping misroute or change
the frozen verdict after inspecting a new candidate.

## Reproduction

Use the exact same runner bytes and frozen data for both revisions. The default
source is the committed Python fixture with the same logical corpus. To
replay on a historical revision, copy both run files and the fixture to
the worktree first. For evidence comparisons, you can also provide the exact
frozen JSON via --source. This does not invoke the main 3,417-case dataset.

```bash
python -B backend/scripts/replay_lk_grounding_focus.py \
  --results-jsonl checkpoint.jsonl > checkpoint.summary.json
```

`--strict` turns any missed case into a nonzero exit code. Default mode
deliberately records baseline gaps without failing the command.

- Frozen raw corpus: `0b6d561901729a5b3efee845cfeeb1583e15fb48174cb8aa120a0db45fd2add0`
- Corpus canonical: `00b185cd628c1b9b9bcb1e91dc382d6cfbf0c1ee394a4a7a2bc1dda037696189`
- Runner: `204b8079382a17427b955f12a24d4352f3f248f5a308d6d0782c3d61fdf7798`
- #50 baseline JSONL: `005cacc548500526d88fba84aff80c9552f96be7acdd3ce8e315aec0d20e9299`
- #50 summary: `2ada9554b86e7de3aa0b38b242b49984d6a673e52fddbf34313def35c3ad834f`
