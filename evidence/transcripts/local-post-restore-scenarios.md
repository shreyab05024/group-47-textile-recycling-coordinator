# Phase I HTTP transcript — local verification

- Code: B17, public PR head de7b479
- Environment: local Flask process with a fresh synthetic records file
- Run time (UTC): 2026-12-11T08:08:42+00:00
- Interpreter: demo
- Storage: ok

## S1 · Register and classify

- Operator: Register T101, 50 kg, supplier "Demo Mill P808".
- Assistant [clarification]: I have T101, 50 kg, supplier Demo Mill P808. Please add the fibre percentages (or say the composition is unknown).

- Operator: 100% cotton
- Assistant [success]: Batch T101 registered as cotton. Intake weight: 50 kg. Status: available.

## S2 · Block an incompatible mix

- Operator: Can I mix T101 with T102?
- Assistant [failed]: These batches are incompatible under the demo policy: T101 (cotton), T102 (polyester).

## S3 · Use context and approve a simulated lot

- Operator: Can I mix it with T103?
- Assistant [success]: Mix eligible: T101, T103 are available cotton batches.

- Operator: Create an output lot from those two.
- Assistant [pending_approval]: Confirm creation of a simulated output lot from T101, T103? Reply Confirm (or yes) or Cancel (or no).

- Operator: Confirm
- Assistant [simulated]: Simulated output lot LOT-001 recorded from T101, T103. Source batches are now consumed, with their original intake weights preserved.

## S4 · Hold, explain, and release

- Operator: Hold T102 because the label is torn.
- Assistant [success]: Batch T102 is now on hold. Reason: the label is torn

- Operator: Why is T102 on hold?
- Assistant [success]: Batch T102 is on hold. History: available; on hold (the label is torn).

- Operator: Release T102 because the label was replaced.
- Assistant [success]: Batch T102 is now available. Reason: the label was replaced

## S5 · Trace a lot and its sources

- Operator: Where did that lot come from?
- Assistant [success]: LOT-001 traces back to T101 (50 kg received), T103 (30 kg received). Total original input weight: 80 kg.

- Operator: Trace T101
- Assistant [success]: T101 (50 kg received 2026-12-11) was consumed into LOT-001 (simulated, 80 kg total input).

## N1 · Reject an invalid weight

- Operator: Register T110, 100% cotton, -10 kg.
- Assistant [failed]: Enter a finite, positive intake weight in kg.

- Operator: 100% cotton, 10 kg
- Assistant [success]: Batch T110 registered as cotton. Intake weight: 10 kg. Status: available.

## N2 · Reject an unknown batch

- Operator: Can I mix T102 with T999?
- Assistant [failed]: Batch T999 was not found. Please check the ID.

Verified the persisted supplier and simulated lot through the records API.
