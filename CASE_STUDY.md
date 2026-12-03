# Company summaries for supplier vetting

## What a good summary is for this team, and why

A reviewer should be able to skim the summary and decide which part of the company record to open next. I aimed for about 100 words with the business activity, company status, latest financial year, largest listed shareholder and any court matters worth checking. A winding-up status, a loss, a cash outflow or a gap in the records should be easy to spot.

The financial figures need their year and currency. Court cases need the company's role and the recorded status. I label claim amounts as claims and describe missing data as something the record does not provide. The full record remains the source for the reviewer's decision. The supplied data is synthetic and dated 31 December 2025.

## What you built

I compared two versions using Qwen3 4B Instruct (2507, Q4_K_M) through the free local Ollama API. Both runs used the same 4,096-token context, 280-token output limit and temperature of zero. The Python pipeline saves the model responses in `runs/` and the summaries in `summaries/`. The supplied viewer reads the saved summaries and can show them side by side. [Ollama model card](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M)

- **V1, direct summary.** The model receives the full record and writes its own short summary.
- **V2, evidence-based summary.** Python extracts required facts such as the latest financial figures, audit exceptions, shareholder percentages and case roles. It also adds up the stated amounts for pending defendant claims. The model chooses one optional review point from a short list of source-backed facts. Python writes the final text from that selection and the required facts. A bad selection leaves the required lines available.

I used four records to develop the prompts and twelve separate records to compare the versions. The sample covers companies with missing accounts, losses, audit exceptions, plaintiff and defendant cases, winding-up status and ordinary records. This let me review each result closely. [Selected records and reasons](evaluation/sample.json)

## How you know whether it's good

I set one key fact or combination of facts from each source record before reading the review summaries. For example, the check for `SYN-000217` asks whether the summary names the FY2023 disclaimer of audit opinion. Each summary gets one yes-or-no mark for stating that information explicitly and one for whether all of its material claims are supported by the source. I also measured the median length for the twelve review records. Each row of the review file explains the marks and identifies the exact summaries reviewed. [Paired review](evaluation/review.csv)

| Version | All material claims supported | Key fact stated | Median words |
| --- | ---: | ---: | ---: |
| V1, direct summary | 3/12 | 3/12 | 94.5 |
| V2, evidence-based summary | 12/12 | 12/12 | 76.5 |

For `SYN-000397`, V1 reported three pending cases. The source lists two, both with the company as defendant. V2 gave the count and role and showed that FY2023 is missing. For `SYN-001203`, V1 described RM22,500 as a settlement amount. The record gives that figure as a claim, and V2 describes the case as settled without assigning an amount to the settlement.

For the development example `SYN-000286`, the direct summary described “consistent revenue growth” even though only FY2022 and FY2024 are available. The evidence-based summary names the gap and reports two pending cases as defendant with RM466,500 in stated claims. It points the reviewer to a specific pending case.

I prefer V2 for a first read. Across all 16 companies, Ollama counted 34,431 input tokens for V1 and 5,060 for V2. V2 sends selected facts and asks for a key in response, which reduces the amount of text the model processes. Input selection and rendering changed together in this comparison.

## What you'd do next, and how you'd keep improving it

I would have two people who vet suppliers independently review a larger set, including records with ambiguous case outcomes and incomplete statements. I would track material errors, missing review facts and how quickly readers find the right part of the record. The current scores come from one source-based review with Codex on a sample selected to cover edge cases.

V2 keeps the facts explicit, and its wording can sound repetitive. I would try shorter formats with the same checks for dates, amounts and case roles. I would keep the current examples as regression checks, review a new set after each change, and save the model tag, prompt version and results so the team can compare releases.

**AI tools.** I used OpenAI Codex to help code the summarizer, check its results against the company records. I reviewed the demo walkthrough and worked through how V1 and V2 differ. Qwen3 generated the model responses locally through Ollama.
