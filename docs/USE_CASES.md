# Phase I acceptance scenarios

The operator at a simulated textile recycling intake desk needs to classify batches, prevent incompatible mixes, record dispositions, and preserve the link between intake and simulated output. A fresh instance seeds T102 (40 kg polyester) and T103 (30 kg cotton). The walkthrough uses T101 as a new cotton batch.

| ID | Example operator input | Expected response and pass condition | Verification |
|---|---|---|---|
| S1 | `Register T101, 50 kg, supplier "Demo Mill P808".` Then `100% cotton`. | Ask for composition only. After the follow-up, save T101 as available cotton at 50 kg with the stated supplier. | Local HTTP transcript on restored candidate and conversation tests. The lab browser walkthrough used a complete cotton intake request. |
| S2 | `Can I mix T101 with T102?` | Reply `failed` for incompatible cotton/polyester and preserve the existing records. | Lab browser screenshot and a scenario test that compares the records before and after. |
| S3 | `Can I mix it with T103?` → `Create an output lot from those two.` → `Confirm`. | Resolve T101 and T103 from context, return `pending_approval` before any write, then save a `simulated` 80 kg lot and consume both sources in the same update. | Lab pending-approval and confirmed-lot screenshots, HTTP transcript, and scenario tests. |
| S4 | `Hold T102 because the label is torn.` → `Why is T102 on hold?` → `Release T102 because the label was replaced.` | Record the hold and reason, recover it in the explanation, and restore T102 to available with both events in its history. | Local HTTP transcript and persisted-history assertions. |
| S5 | `Where did that lot come from?` and `Trace T101`. | Trace LOT-001 to T101 (50 kg) and T103 (30 kg), then trace T101 forward to LOT-001. | Lab reverse-trace screenshot, HTTP transcript, and API/scenario tests. |

## Negative and multi-turn acceptance

- An invalid intake weight returns `failed`, leaves records unchanged, and allows the operator to correct the weight.
- A mix referring to unknown T999 returns `failed` and leaves records unchanged. A normal query still works afterward.
- The conversation suite also checks a supplier-only follow-up, a cancelled intake, cancellation followed by an invalid confirmation, contextual pronouns, and model replies that invent a supplier.
- The fault suite exercises unavailable or invalid model responses, damaged storage, and failed writes. A failed write never produces a success or simulated-success response.

See [the evidence index](../evidence/README.md) for run provenance and [the model notes](MODEL_NOTES.md) for evaluation methods and limitations.
