# HSN invoice review · IN-HSN-B2B-1

## Separate GSTIN check digit option

IN-GSTIN-CHECKSUM-1 is off by default. Choose **Check supplier and buyer** under GSTIN checksum for ordinary PAN-based B2B test identifiers. Missing, unsupported or inconsistent identifiers require review. A matching digit provides no evidence of active registration, ownership or tax eligibility. No identifier is sent to a portal.

**Optional check for synthetic taxable goods invoices between registered businesses in India.** It compares the number of printed digits with a reviewer-selected threshold. A passing check says nothing about the correctness of the product classification, the applicable rate, the registration status of either business or the validity of the invoice.

## Rule basis

- [CBIC Notification 78/2020 – Central Tax](https://www.gstcouncil.gov.in/sites/default/files/2024-05/notfctn-78-central-tax-english-2020.pdf), issued 15 October 2020, changes the invoice HSN table from 1 April 2021. [Ministry of Finance explanation](https://www.pib.gov.in/PressReleasePage.aspx?PRID=1708713) describes the B2B distinction. The preceding financial year's aggregate turnover is the supplier's, not the buyer's or the current invoice amount.
- [CBIC Notification 90/2020 – Central Tax](https://gstcouncil.gov.in/sites/default/files/2024-05/notfctn-90-central-tax-english-2020.pdf) identifies goods subject to a separate eight-digit requirement. No product lookup is implemented. Leave this profile off for special cases, services, mixed supplies and unregistered buyers. Review these independently.
- The [GST portal reporting advisory](https://tutorial.gst.gov.in/downloads/news/updated_advisory_on_hsn_validation_21.01.25.pdf) covers return reporting. No return validations are implemented.

Source review date 16 December 2026. This historical rule profile implements a narrow check against the cited notification. Its review date is an application cutoff and does not establish that no other amendments or exceptions apply. Recheck the effective notification chain with a qualified reviewer before any live pilot, and version any change.

## Inputs and outcomes

Select **Supplier turnover** in invoice review and validate. The selection applies to this validation run only and is included in the report. It is not a client-wide default. Reconfirm it when an invoice date or party changes.

|Selection|Behavior|
|---|---|
|Off|Default. No HSN decision.|
|Unknown|Request confirmation of turnover. No assumed minimum.|
|Up to ₹5 crore inclusive|Check each item for at least four digits.|
|Above ₹5 crore|Check each item for at least six digits.|

Only 4, 6 and 8 ASCII digits are recognized by this implementation. This is a supported-format constraint. Preserve leading zeros. Missing or unclear codes, unsupported formats, dates outside 2021-04-01 through 2026-12-16, unknown turnover and missing buyer GSTIN require review. Checks never infer a code from an item description. An HSN issue cannot override a failed arithmetic check. Even a matching length on an OCR page requires human confirmation.

## Demonstration

Open the sample invoice and choose Above ₹5 crore. Its printed 4820 is shorter than the selected minimum. Focus the finding to see its page. Changing to Up to ₹5 crore hides the old export until revalidation. The four-digit check can then pass while the missing buyer GSTIN and the original ₹10 discrepancy remain visible.

## Offline B2B comparison sources

The GST portal describes download workflows for [GSTR-2A](https://tutorial.gst.gov.in/userguide/returns/View_of_Inward_Supplies_Returns_1.htm) and [GSTR-2B](https://tutorial.gst.gov.in/userguide/returns/Manual_gstr2b.htm). Its [Matching Offline Tool manual](https://tutorial.gst.gov.in/downloads/matchingtool.pdf) describes comparing a purchase register with 2B. SumRivet uses its own register template and deterministic review rules.

Field mappings were checked against published examples for [2A](https://sandbox-docs.readme.io/reference/upload-gstr-2a) and [2B](https://developer.sandbox.co.in/api-reference/gst/compliance/endpoints/taxpayer/gstr-2b/document). These are third-party examples. The [supported import examples](../examples/gst) were tested with synthetic data only. Current portal exports, other document sections, statement authenticity and tax eligibility have not been certified.
