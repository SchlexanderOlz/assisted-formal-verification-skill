# Example: one real run

The output of one full run of `/lean-proof:verify --unit cancellationFee` (steps 0–14) on the
eval fixture [`booking-core`](../../eval/fixtures/booking-core/workspace): a small, made-up
TypeScript booking backend with planted bugs, a vault of dated decisions, docs, terms and a
snapshot of the booking page. Nothing was edited after the run.

| File | What it is |
|---|---|
| [`review.md`](review.md) | The review the owner gets: their next steps first, then what is proven in plain words, the run's own summary, the sources it used and every finding. |
| [`verification/PROOFS.md`](verification/PROOFS.md) | The repository's index of proofs: one sentence per statement and whether Lean proved it. |
| [`Spec/…/Statements.lean`](verification/lean/Spec/Booking/CancellationFee/Statements.lean) | The frozen statements. Each has its plain-language text, what it doesn't cover, a TL;DR and its hash. |
| [`Spec/…/Defs.lean`](verification/lean/Spec/Booking/CancellationFee/Defs.lean) | The executable definitions the statements use. |
| [`Bridge/…/CancellationFee.lean`](verification/lean/Bridge/Booking/CancellationFee.lean) | The proofs, about the Lean code that Charon and Aeneas generate from the Rust core. |
| [`core/src/fees.rs`](verification/core/src/fees.rs) | The pure Rust core that the host now calls through a native binding. |

The original function is
[`src/booking/fees.ts`](../../eval/fixtures/booking-core/workspace/src/booking/fees.ts). Its
planted bug: cancelling exactly 24 hours before the appointment cost 50 %, while the decision of
2026-03-01 and the terms say it is free. The run found it, reproduced it on the host, proved the
fixed rule in Lean and asked the one question no source answers (how to round half of an odd
price).
