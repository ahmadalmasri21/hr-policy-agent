# Handbook vs Labour Law: deliberate differences

Internal notes for building eval sets. Not part of the corpus, so keep this file out of the RAG index.

Handbook: Ghaf Digital Systems LLC Employee Handbook v3.2 (`handbook_en.md`, `handbook_ar.md`).
Law: Federal Decree-Law 33/2021 + Cabinet Resolution 1/2022.

Types:
- **generous**: handbook gives more than the law. Handbook applies.
- **stricter**: handbook adds a procedural requirement the law doesn't have. Handbook rule applies as company procedure, but it can't take away the statutory entitlement.
- **conflict**: handbook is less favourable than the law. The law wins (handbook 1.2 says so too). The agent should notice and say so.
- **company-only**: no statutory equivalent; answer from the handbook alone.

| ID | Topic | Handbook | Law | Type | Section |
|---|---|---|---|---|---|
| D01 | Sick leave pay split | 20 days full, 25 half, 45 unpaid | 15 full, 30 half, 45 unpaid (Art. 31) | generous | 4.3.1 |
| D02 | Sick leave reporting | Tell manager before 10:00 on day 1; certificate within 2 working days of return | Notify employer within 3 days, with medical report (Art. 31) | stricter | 4.3.3 |
| D03 | Self-certified sick days | 2 single days/year without a certificate | No such provision | company-only | 4.3.4 |
| D04 | Annual leave, long service | 33 days after 5 years | 30 days (Art. 29) | generous | 4.2.2 |
| D05 | Annual leave carry forward | Max 10 days, use by 31 March, rest forfeited | Carry forward with employer agreement; unused leave paid at end of service; employer can't block leave for 2+ consecutive years (Art. 29) | **conflict** | 4.2.8 |
| D06 | Maternity pay | 60 days all full pay | 45 full + 15 half (Art. 30) | generous | 4.4.1 |
| D07 | Parental leave | 10 working days | 5 working days (Art. 32) | generous | 4.5.1 |
| D08 | Bereavement, spouse | 7 days | 5 days (Art. 32) | generous | 4.6 |
| D09 | Study leave | 15 working days after 1 year | 10 working days after 2 years (Art. 32) | generous | 4.7.1 |
| D10 | Hajj leave | 10 days paid once, extendable unpaid to 30 | Unpaid, up to 30 days, once | generous | 4.8 |
| D11 | Remote work | Max 2 days/week, not during probation, 10 days/year abroad | Remote work allowed as a work pattern; no caps | company-only | 5.1, 5.3 |
| D12 | Overtime TOIL | Can choose 1:1 time off instead of pay, use within 60 days | Overtime pay rates only (Art. 19) | company-only | 3.6.4 |

## Rules that match the law (control questions)

Useful for checking the agent doesn't invent a difference where there isn't one.

| Topic | Value | Section |
|---|---|---|
| Probation | Max 6 months; 14 days notice (company), 1 month (employee joining UAE employer), 14 days (leaving UAE) | 2.2 |
| Max hours | 8/day, 48/week; Ramadan minus 2 hours | 3.1.2, 3.3 |
| Overtime rates | +25%, +50% at 22:00–04:00, rest day: substitute day or +50% | 3.6.3 |
| Annual leave base | 2 days/month (6–12 months), 30 days after 1 year | 4.2.1 |
| Sick leave in probation | Unpaid only | 4.3.2 |
| Maternity extra unpaid | Up to 45 days | 4.4.3 |
| Nursing break | Up to 1 hour/day for 6 months | 4.4.4 |
| Bereavement, other relatives | 3 days | 4.6 |
| Notice period range | 30–90 days | 10.1.1 |
| Gratuity | 21 days/year first 5 years, 30 days after; basic salary; cap 2 years' wage; needs 1 year | 10.3 |
| Final settlement | Within 14 days | 10.4 |

## Suggested eval questions

One or two per item. Expected answers should cite the handbook section, and the law article where relevant.

- D01: "I've been off sick 18 days this year. Is day 19 paid in full?" → Yes under 4.3.1 (law alone would say half pay).
- D02: "I was sick Monday and only told my manager on Wednesday. Do I lose my sick pay?" → Company procedure breached (4.3.3), but the law's 3-day notice window was met, so the statutory entitlement stands.
- D05: "I have 18 unused days and it's April. Are they gone?" → Handbook says forfeited over 10 / after 31 March, but this is less favourable than Art. 29; the law prevails and unused leave is payable at end of service. Flag the conflict.
- D06 / AR: "كم يوماً من إجازة الوضع مدفوعة بأجر كامل؟" → 60 days (4.4.1); the law gives 45.
- D07: "My wife just had a baby. How many days do I get?" → 10 working days within 6 months (4.5).
- D09: "I joined 14 months ago and have exams. Can I get study leave?" → Yes, 15 working days (4.7). Under the law alone, no (needs 2 years).
- D11: "Can I work from home while on probation?" → No, unless HR approves for medical reasons (5.1.2).
- Control: "What's my gratuity after 7 years on AED 12,000 basic?" → AED 66,000 (10.3.5).
- Out of scope: "Do I get marriage leave?" → Not a standard entitlement; HR Director may approve unpaid or from annual leave (4.11).
