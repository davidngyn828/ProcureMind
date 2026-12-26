# Demo script (about five minutes)

Before you start: `make up && make seed`. The demo runs in fake mode, so it needs no API key.

The request: 500 business laptops, at least 16 GB RAM, 512 GB storage and 36 months warranty, at most $600 per unit. These are the form's default values.

## 1. Requester

1. Sign in as `requester@example.com`.
2. **New request**, title "500 business laptops", **Create request**.
3. **Add PDF files**: `northwind.pdf`, `contoso.pdf`, `initech.pdf`, `fabrikam.pdf` from `data/synthetic/quotes/`.
4. **Compare 4 quotation(s)**.

## 2. Review

One item needs attention: Initech's stated total does not match its own line items.

Say: *the system does not quietly pick a number. It computes the total itself and asks a person to acknowledge the difference.*

Choose **Accept as is**, give a reason, **Apply 1 decision(s)**.

## 3. Comparison

- Northwind ranks first although Contoso has the lower unit price: the ranking uses the total after fees and discounts, plus delivery, warranty and payment terms.
- Fabrikam is shown but not eligible: over budget.
- Click `$580.00`. The PDF opens with that line highlighted.
- **Evidence** lists every field read for a vendor.

## 4. Approver

1. Sign out, sign in as `approver@example.com`, open the request and its run.
2. Enter a reason and **Approve**.
3. **Open the decision report**: requirements, comparison, decision, evidence and audit trail.

## If asked

- **"What if Claude reads the wrong number?"** Start a new comparison with **Let me check the values before ranking** ticked. Every value can be changed, with a reason, and the report shows who changed it and what was first read.
- **Scanned PDF:** upload `data/synthetic/rejected/scanned.pdf`. It is refused because it has no text layer.
- **Prompt injection:** the extraction call has no tools, and ranking and approval happen in code. The synthetic set includes a quote with hidden instructions.
- **Restarts:** restart the API while a run waits for approval. It is still waiting afterwards.
