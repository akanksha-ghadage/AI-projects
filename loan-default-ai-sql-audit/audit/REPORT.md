# Did the documented views help?

The local Qwen2.5-Coder-3B-Instruct model answered **8 of 30 (26.7%)** questions correctly with the raw schema and **20 of 30 (66.7%)** with documented dbt views. **13** questions moved from incorrect to correct, **one** went the other way, **seven** stayed correct, and **nine** stayed incorrect. Both passes completed on 6 December 2026.

In the raw run, **9** queries executed and returned wrong values and **13** failed validation or execution. With documented views the model produced **5** wrong values and **5** execution failures. Failed queries count as incorrect.

## Why queries failed

Primary error counts are shown as raw schema → documented views. Each failed answer has one primary classification and may have additional issues in its review.

- Schema binding **10 → 5**
- Date logic **4 → 0**
- Wrong grain **3 → 1**
- Wrong filter **2 → 1**
- Dropped NULLs or missing matches **1 → 0**
- Invalid SQL aggregation **1 → 0**
- Fan-out join **1 → 1**
- Average of group averages or totals **0 → 1**
- Wrong metric **0 → 1**

Three examples show where the change helped and where it did not.

- **Q15, monthly delay share.** The first query used positive-delay records for its denominator and returned 100% every month. The documented monthly view supplied both the delayed count and the full count. The second query returned the correct rates.
- **Q21, August-to-September transitions.** The second query joined both months on both sides by account ID and filtered out August-negative rows. It still missed the 22,735 accounts with no positive delay in either month.
- **Q19, mean positive bill.** The first query averaged the qualifying observations correctly. The second averaged six monthly totals and produced NT$1.35 billion instead of about NT$51,294 per positive bill. Combining totals requires the count of contributing bills.

## Protocol

Both passes used the same instruction, questions in the same order, model snapshot, database and temperature zero. Each request was independent. The raw prompt included the five relation definitions and keys. The second prompt replaced those with three view definitions and metric notes. Neither prompt included example rows, the answer key, earlier responses, or feedback. The runner made one model request per question and executed its SQL if it passed validation.

The scorer requires the same column count and row multiset. It ignores row order and aliases, preserves column order, accepts case-insensitive text labels, and requires exact counts and binary flags. Approximate results allow a 1e-9 relative tolerance and an absolute tolerance of about 0.00005 for magnitudes up to 1 or 0.005 for other values. The run uses a fixed benchmark on one dataset and model. The comparison measures the combined change in views and documentation. It cannot isolate which part of the prompt caused a particular improvement.

[30 questions and SQL](questions.json) · [Expected results](../reports/audit/answer_key.json) · [Raw run](../reports/audit/raw.jsonl) · [Documented-view run](../reports/audit/semantic.jsonl) · [Failure review](reviews.json) · [Model and prompt metadata](../reports/audit/metadata.json)
