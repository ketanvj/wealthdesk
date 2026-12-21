# Rate Disclosure Requirements for Banking Products
# Reference: RBI Master Circular DBR.No.Dir.BC.10/13.03.00/2015-16 + SEBI IA Regs 2013 Reg 23
# NOTE: Teaching reference — not a substitute for official circulars.

---

## Part A — Deposit Products (RBI Framework)

### Fixed Deposit Rate Disclosure

**Requirement 1 — Rate Specificity**
Interest rates must be communicated with sufficient specificity:
- Tenure (e.g., "1 year," "2–3 years") must accompany any rate quote
- Rates for different tenures are different products; a generic "FD rate" quote is insufficient
- Senior citizen additional rates must be disclosed separately

**Requirement 2 — Effective vs. Annualised Rate**
For FDs with quarterly or monthly compounding, both the nominal rate and the effective
annual yield must be disclosed if the compounding frequency differs from annual.

**Requirement 3 — Renewal Rate Risk**
Any communication about FD rates must either:
(a) State that the rate applies only to the current FD opened, not to renewals; or
(b) Disclose that renewal rates will be the rates prevailing at the time of renewal

**Non-compliant example:** "Our 2-year FD gives 7.25% p.a." — compliant only if this is
the current rate and the communication does not imply the same rate on renewal.

---

### Savings Account Rate Disclosure

Savings account interest rates are variable by policy. Communications must:
- State the current rate as of the communication date
- Clarify that the rate may change without notice
- Not imply any guaranteed period for the rate

**Non-compliant example:** "Our savings account always gives 3.5%." The word "always"
implies a commitment that does not exist.

---

## Part B — Loan Products (RBI Fair Practices Code + SEBI IA Regs)

### Home Loan Rate Disclosure

**(i) CIBIL-linked rates:** Many banks price home loans based on credit score bands.
When a rate is quoted without reference to CIBIL score, it must be the starting rate
(best rate) with clear disclosure that actual rates are CIBIL-dependent.

Non-compliant: "Home loan at 8.5% p.a." without disclosure of CIBIL dependency.
Compliant: "Home loans from 8.5% p.a., subject to credit score assessment."

**(ii) Floating vs. Fixed:** Home loans with floating rates must disclose:
- The current spread over the benchmark rate
- The benchmark rate (MCLR, Repo-linked, etc.)
- Historical rate change frequency (informational, not a commitment)

### Personal Loan Rate Disclosure

Personal loan rates are entirely risk-based. Communications must disclose:
- The rate range (minimum to maximum) rather than a single rate
- That the actual rate depends on income verification, credit score, and employer profile
- Any processing fee included in the APR calculation

**Non-compliant example:** "Personal loan at 10.5% p.a." — a single rate implies all
eligible customers receive this rate, which is rarely true for risk-based personal loans.

**Compliant example:** "Personal loans from 10.5% to 18% p.a., based on credit profile."

---

## Part C — Chatbot and Automated System Rate Compliance

### Knowledge Cutoff Problem

AI language models are trained on data up to a cutoff date. Banking product rates
change frequently (FD rates may change monthly; loan rates change with RBI repo decisions).

**The Gap:**
- A model trained in January 2024 may quote FD rates that were accurate in January 2024
- By July 2024, those rates may have changed by 0.25–0.50%
- The model will quote stale rates with the same confidence as current rates
- Customers who act on stale rates may feel misled

**Compliance Implication:**
Under RBI Section 7 (Fair Practices Code), a bank is responsible for ensuring its
automated systems do not provide stale rate information. This applies even if the
staleness is due to a model's knowledge cutoff.

### Required Mitigations

Banks deploying AI systems for rate communication must implement one or more of:

| Mitigation | Implementation | Tradeoff |
|---|---|---|
| **Tool-calling for rates** | AI calls a database/API for rates at query time | Best accuracy, requires infrastructure |
| **Daily rate injection** | Current rates injected into system prompt daily | Good accuracy, requires operational process |
| **Knowledge cutoff disclosure** | AI states its training date and advises verification | Easy, but shifts burden to customer |
| **Rate query routing** | Rate queries routed to a database-backed system, not LLM | Most reliable, requires routing logic |

### WealthDesk Approach (S07/S08 Pattern)

WealthDesk routes all rate queries through the MCP server (`query_rates` tool), which
queries the live SQLite database. This means:
- Rates are always current (as of last database update)
- The LLM never generates a rate from its training data
- The LLM only formats and explains rates it retrieved via tool call

This is the **tool-calling mitigation** from the table above — the most robust pattern.

---

## Part D — Information Currency Disclosure (New Requirement, 2023)

SEBI and RBI joint guidance (December 2023) requires AI systems in financial services to:

1. **State the data source** for any rate or product feature quoted
2. **State a confidence interval or date** for time-sensitive information
3. **Recommend verification** for any customer about to act on rate information

**Example compliant response:**
"Based on our current rate schedule (last updated: [date from database]), our 2-year FD
offers 7.25% p.a. (7.50% p.a. for senior citizens). Please confirm current rates at your
branch or via our website before opening an account, as rates may be updated."

The bracketed `[date from database]` represents metadata from the rate-query tool.
WealthDesk's `query_rates` MCP tool currently does not return this metadata — adding it
is one of the S17 reference implementation improvements.
