# Bonus: a real experiment on my Mandi price-alert Telegram bot

The Cookie Cats test had 90,000 players. Most real teams, and every side project, have far fewer users. This experiment is about running a test honestly when the sample is small.

**Status: designed, not yet run.** The scripts work. The only data in this folder is a clearly labelled **simulated** file for trying the analysis script. Real results go in `RESULTS.md` once the test ends.

## Question

Does a different alert format make more subscribers click through to the app?

| | Format A (current) | Format B (new) |
|---|---|---|
| Example | Plain text: commodity, mandi, modal price | Short headline with the change since yesterday (▲/▼ ₹ and %), then the price, then a single "See all mandis" button |
| Why B might win | | Shows what changed, which is what a trader acts on, and gives one clear call to action |

Fill in the exact formats before starting. **Change only one idea between A and B**, otherwise a difference cannot be traced to a cause.

## Plan (fixed before the first alert goes out)

| Item | Choice |
|---|---|
| Unit | Subscriber (Telegram chat id). Each subscriber always gets the same format. |
| Assignment | Salted SHA-256 hash of the chat id, 50/50 (`assign.py`). Stable, reproducible, not chosen by me. |
| Delivery | Bot direct messages. A channel post goes to everyone, so it cannot be split. |
| Click tracking | A per-subscriber deep link or UTM tag with variant and alert id, logged by the app |
| Duration | 3 weeks, fixed in advance. Covers every weekday and market day pattern three times. No early stopping. |
| **Primary metric** | Share of subscribers who click at least once during the test. One number per subscriber, so the data points are independent. |
| Secondary metric | Clicks per alert sent, with a cluster bootstrap over subscribers. Alerts from the same person are correlated, so treating each alert as independent would overstate confidence. |
| Guardrail | Unsubscribe or block rate must not be clearly higher in B |
| MDE | 5 percentage points on the primary metric |
| α / power | 0.05 two-sided / 80% |

## The honest power calculation

Detectable change at 80% power and α = 0.05 for a binary click metric:

| Subscribers per group | MDE at 10% baseline | MDE at 20% baseline | Power to detect +5 pp at 10% baseline |
|---:|---:|---:|---:|
| 50 | 22.7 pp | 26.0 pp | 12% |
| 100 | 15.0 pp | 17.9 pp | 19% |
| 250 | 8.8 pp | 10.9 pp | 39% |
| 500 | 5.9 pp | 7.5 pp | 67% |
| 1,000 | 4.1 pp | 5.2 pp | 92% |
| 2,000 | 2.8 pp | 3.7 pp | 100% |

To detect a 5 pp change at a 10% baseline you need about **690 subscribers per group (about 1,400 in total)**. With a few hundred subscribers, this test can only catch a very large effect. That is the expected and correct conclusion, not a failure:

* If B wins clearly, good. The effect was large.
* If the result is "not significant", the right statement is "we could only have detected changes above X pp; this test can't tell us whether smaller differences exist". It is **not** "the formats perform the same."
* Options for a small audience: test bolder changes (bigger expected effect), run longer, use a more frequent metric (clicks per alert, analysed with the cluster bootstrap), or treat it as directional evidence and accept a higher α for a low-risk decision.

## How to run it

```bash
# 1. export subscriber chat ids to subscribers.csv (one column: subscriber_id)
python telegram_experiment/assign.py subscribers.csv assignments.csv --salt mandi-alert-v1
# 2. bot sends format A or B according to assignments.csv; app logs clicks per alert
# 3. after 3 weeks, export send_log.csv: subscriber_id, variant, sent_at, clicked
python telegram_experiment/analyze.py send_log.csv --mde-pp 5
```

Try the analysis now on simulated data (made-up numbers, where B is truly 25% better in relative terms):

```bash
python telegram_experiment/analyze.py telegram_experiment/example_send_log_SIMULATED.csv
```

On 300 simulated subscribers the primary metric comes out **not significant (p = 0.15)**, even though B really is better. The power section of the output explains why: this sample could only detect changes of about 14 pp. That is exactly the point of this bonus experiment.

## Interview answer (once real data is in)

> "I A/B tested two alert formats on my own Telegram bot. Before starting I calculated that with about N subscribers I could only detect a change of about X points, so I set the expectation that a null result would be inconclusive, not a 'no difference'. The result was ___. I would ship / not ship B because ___, and to get a definitive answer I'd need about 1,400 subscribers or a bolder variant."
