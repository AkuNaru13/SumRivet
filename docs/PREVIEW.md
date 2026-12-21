# SumRivet · local Windows preview

For private evaluation with synthetic documents only. Unsigned test build. Do not publish, share or put real invoices in it. Requires Windows 11 x64, a full CPython 3.13 x64 installation on PATH and a local browser. Node, Docker, cloud accounts, administrator rights and an online package registry are unnecessary for this setup.

## Protect downloads and close the session

Use a retained workspace to save originals, reports, audit packs and GST exports as encrypted **.srex** files. In the save dialog choose **Save encrypted**. The file has a generic name and requires the same workspace key. Keep a verified workspace backup. In **Settings → Session health → Open encrypted download**, select a trusted .srex file and confirm to download a readable copy. This does not import or execute the file. Anyone with the corresponding restored workspace key can also open it.

Encryption covers downloads up to 64 MiB. Temporary sessions and larger files offer only cancel or **Save unencrypted**. Plain downloads and older copies remain readable outside the workspace. Cancel to avoid saving one. An export can be generated and logged before the file dialog opens. Blank templates and encrypted .srgst history archives retain their existing behavior.

After 28 minutes without a successful authenticated request, choose **Stay signed in** to extend the session. Editing locally alone does not renew it. At 30 minutes the preview closes and unsaved changes can be lost. Use **Close session** before leaving the workstation. Background tabs may suspend timers. Lock Windows whenever you step away.

## M25 · Verification candidate

Use the separate matching M25 verification kit from an approved local source. Verify both ZIP digests independently before installation. A local rehearsal cannot approve distribution, cross-PC recovery or use of customer data. Keep the candidate private and unsigned. The close-session confirmation now describes the data-loss warning to assistive software and keeps keyboard navigation on its two actions until dismissed.

## Installation

1. Verify the archive SHA-256 against its separately supplied digest. Extract the entire archive into a new short, private writable folder on an NTFS drive. Do not extract over an earlier build. Setup checks the manifest for all required files, frontend assets and pinned wheels before creating the environment. This detects accidental corruption. The archive is unsigned.
2. Confirm this account already has the InvoiceGuard.Private.Parser profile. Open Install.cmd once to prepare the isolated worker and install the bundled wheels. Use the same Windows account that registered the profile.
3. If the Windows account has no profile, only with the owner's permission, run **python -I -B offline_setup.py --register-profile** from a fresh extraction instead of Install.cmd. This registers an AppContainer under the Windows user account outside the extraction folder. No fallback to an unrestricted parser is supported.
4. Open SumRivet.cmd. Keep the terminal open during the session. Close from the app to end the session. If setup fails, preserve the log and start with a fresh folder. No in-place upgrades or automatic data migration.


## M24 · Session health and recovery

One trusted operator controls the unlocked workspace. Assignments are descriptive. In Settings choose **Check health** to inspect the database probe, storage left, startup parser verification, concurrent jobs, startup interruptions, HTTP errors, throttling and recent latency. Refresh manually. This snapshot is local and contains only the last 200 request summaries. Close the session to clear them. It does not run in the background. Keep diagnostic screenshots private.

Use a private Windows folder with synthetic data. The default desktop launcher is temporary. To open a retained client called books, run the first command from the installation folder in PowerShell. Close the session and wait for the terminal to exit before backup. Use a new backup name each time.

~~~powershell
.\.venv\Scripts\python.exe -m backend.main --client books
.\.venv\Scripts\python.exe -m backend.recovery backup books dec01
~~~

Enter the current workspace passphrase, then a separate strong recovery passphrase of at least 16 characters twice. Keep it separate from the file. Anyone with both can recover the snapshot. There is no reset. Do not put passwords in command arguments. The backup is verified before publication as .local\backup-dec01.srb. Record its printed SHA-256 separately. Keep sufficient free space for another complete copy. No automatic copies, rotation, deletion, upload or transfer occur.

To restore a trusted backup in the same installation, use the next commands. For a separate installation, prepare the private .local folder by opening and closing a different synthetic retained test client with --client, then place an independently verified backup under the same filename there only if authorized. Never ingest an unsolicited archive. Use only lowercase letters, digits, hyphens or underscores in codes, up to 40 characters.

~~~powershell
Get-FileHash -Algorithm SHA256 .\.local\backup-dec01.srb
.\.venv\Scripts\python.exe -m backend.recovery restore dec01 restored
.\.venv\Scripts\python.exe -m backend.main --client restored
~~~

Compare the digest with the original record before restore. Enter a new workspace passphrase twice, then the backup recovery passphrase. Only open the restored client after successful verification. Compare counts, original evidence, reviewer notes, SLA and policy versions. Never reuse an existing client name. A missing client name passed to the launcher creates a new empty workspace.

**Rollback.** Before upgrading, close the application, verify a backup and preserve the original installation, workspace and ZIP digest separately. Install into a fresh folder. If a release fails, close it, preserve any later work and return to the exact previous verified release with its untouched original workspace. If necessary use the M24 recovery tool to reconstruct the pre-upgrade v4 copy under a new name, then open the verified compatible copy with the prior version. Never overwrite the current database or open a newer schema with an older build. Stop if versions or integrity checks differ. Later changes are not merged. The CLI does not roll back software automatically.

## Smoke test

Use temporary sessions for this test. New retained clients require a terminal passphrase and the same Windows profile. Legacy v3 databases require the developer checkout's copy-only migration. The unsigned package does not migrate existing clients. Recovery requires a pre-existing backup and the separate recovery passphrase.

Use Choose file and select examples/offsetting-errors.pdf. Validate it. CGST and SGST should fail with differences of -10 and +10, while Grand total passes. The engine compares amounts against printed percentages on supported single-line invoices only. It cannot establish the legal rate. The optional HSN scope is described in docs/GST_RULES.md.

Try the built-in sample for a grand-total discrepancy. Choose Purchase order before opening examples/purchase-order.pdf. Open the invoice again and compare quantities. The original and edited fields are separate. Use synthetic corrections only.

INR-1.3 flags possible missing continuation rows, pages with no extracted fields, and embedded images alongside native text. Select **Page coverage** in the results to inspect a flagged page. Embedded images can include logos. Check the visible document before relying on any totals. The scanner cannot guarantee that it found every item.

Default work is temporary and ends on shutdown. Closing the session cancels queued uploads and signals the running parser to stop. Downloads persist. Keep this build separate from old workspaces. Read KNOWN_ISSUES.md. Removal of any retained data or the account-level profile is a separate owner decision.

## Contents

Choose **Preview login** to open the workspace, or **Sign up** and **Preview signup** for a walkthrough. The launcher controls access. No account is created.

SumRivet Source-Available Community License 1.0. Test this preview with synthetic documents only. Read LICENSE.txt or open **License and copyright** in the app for the terms covering the software, documentation, logo and favicon.

The frontend is prebuilt. Frontend license notices are under notices/. Original wheel archives under wheels/ contain their own license files. English OCR data comes from tesseract-ocr/tessdata_fast 4.1.0, included with its Apache 2.0 license. Setup copies runtime files from the machine's installed CPython. This local preview has no redistribution clearance or code signature.

## Work through a review queue

Open **Documents → All records → Filter & sort**. Search by supplier or document number, then combine a status, document type and date range. Dates refer to the time of import on this PC. Both endpoints are inclusive. A document without a usable import timestamp is excluded when either date is set. The list covers the 50 most recent documents.

Choose **Review priority** to put failed validations first, followed by invoices needing review, invoices awaiting review, validated invoices and saved orders or receipts. Select **Start review** to open the first match, or open any row. **Previous** and **Next** move through the matching documents in their original list order. The position indicator counts documents in the queue. Multi-page files have separate page controls below the preview.

Save edits before moving on. Cancel the discard prompt to keep editing. Navigation never validates a document automatically. **All documents** refreshes the list and reapplies your filters, so a changed status may remove an invoice from the results. **Reset all** clears the search, filters and sort order. Switching sections or reloading clears the queue.

If a source page fails to load, choose **Retry preview**. Wait for the page to appear before checking a highlighted value. Selecting another field on the same page reuses the loaded image.

## Evidence and supplier review

Validate a synthetic invoice and choose **Download evidence ZIP**. Save it in a private location. Choose encrypted storage when available. It contains the unmodified original, a PDF report, field-location maps, an unsigned cover letter, a JSON validation snapshot and SHA-256 checksums. Compare the manifest against a separately trusted copy before relying on it. Do not treat the original as safe to open. Exports may include other invoices' match details and reviewer reasons.

Choose **Documents → Vendors**. Open a supplier to inspect the score, coverage, failure rate, PO comparisons and affected invoices. Verify the identity warning if different suppliers share a GSTIN. The score measures document outcomes and can reflect extraction errors. A missing score means there are no current validations. Changing the document set, revisions or tolerance can invalidate earlier checks. Revalidate to refresh. No vendor is contacted or blocked.

## GST reconciliation

Open **GST**. Download **Register template** and use synthetic data only. Supply one UTF-8 CSV invoice row per supplier and invoice number. Use text columns for GSTINs, period (MMYYYY) and invoice number to preserve leading zeros. Dates use DD-MM-YYYY. Include invoice value, taxable value, IGST, CGST, SGST and cess in INR without thousands separators. Blank amounts require review.

Choose the matching GSTR-2A or GSTR-2B form and one complete synthetic B2B JSON statement for the same recipient and period. Alternatively download the register or statement XLSX templates from GST. Use one visible sheet, one header row, plain values and text invoice numbers. For statements add form (GSTR-2A or GSTR-2B), section (B2B or B2BA), original_number for amendments and review_flag (Y for any special, uncertain or flagged record, N otherwise). Keep unknown amounts blank. For native multi-tab portal files use the separate workflow below. No macros, ZIP or split statements. Allow up to 25,000 invoices per file, 16 MiB JSON and 8 MiB CSV or XLSX per file. Set absolute per-field tolerances from INR 0 to 100 and select **Reconcile**. Verify the reported recipient, period, counts and excluded sections. Open a row to see register minus statement differences. Amendments and duplicate references are not paired automatically. A missing record does not establish vendor conduct. This comparison cannot determine credit eligibility.

Leaving GST clears the comparison. **Export full CSV** exports all rows, including rows hidden by filters. Keep downloads private. Import identifier columns as text in spreadsheet software.


## Native portal Excel and batches

Choose **GST portal workbook** for a supported synthetic GSTR-2A or GSTR-2B XLSX. Select the form and confirm the recipient GSTIN and MMYYYY statement period from the source. Some workbooks omit this information. The app checks recognizable headings and compares your confirmation with every register row. Only B2B and B2BA sheets are compared. Verify all excluded tabs and source totals yourself. Multiple distinct rate rows with the same invoice value may be combined for review. Check their source references and flags.

Use **Add pair** for up to ten independent comparisons using the same tolerances. Each has its own statement, form and register. A failed pair does not stop the next. Select **View results** to reopen a successful pair. Changing inputs clears previous results.

**Export Excel** recomputes the selected pair and checks input fingerprints. The workbook includes a summary, discrepancies requiring attention and evidence for every result. Filters on the screen do not restrict exports. Amounts are INR, missing values remain blank and long amounts are text to preserve precision. The download survives session closure. Use synthetic data only.

### GST history and vendor follow-up

After **Reconcile**, choose **Save to history** on the selected comparison. Every save keeps a separate result with its references, amounts, settings and input fingerprints. Original input files stay out. Temporary history disappears on session close. Retained workspaces keep saved comparisons encrypted.

Open **GST history** and choose a saved comparison. The monthly table subtracts the latest compatible save for the previous calendar month from the selected result. Dashes mean no compatible baseline. Check the recipient, form, engine and both tolerances. Different source coverage and separate amendment rows can change the counts. Open the baseline to inspect its evidence.

Choose a supplier and **Download follow-up** for that supplier's discrepancies only. Resolve uncertain supplier identities internally. Readable Excel copies remain in Downloads. Check the contents and destination yourself. SumRivet sends nothing.

In a retained workspace choose **Download encrypted archive** to keep a separate .srgst copy of one saved result. **Import archive** adds it to the same unlocked workspace or recognizes an existing copy. Keep the workspace database, Windows profile and passphrase. The file alone cannot recover lost access. Save limits are 500 comparisons and 512 MiB of payloads per retained workspace, 48 MiB for temporary history and 40 MiB per archive. Full history rejects new saves without removing old ones. Use synthetic data only.

### Discrepancy resolutions

Choose **GST → Resolutions** to see outstanding, overdue, due today, unassigned and resolved counts across saved comparisons. Every save counts separately. Age starts on the comparison's local save date. Use **Refresh** after midnight or after an update in another tab. Select an age band to filter the comparison list. **View cases** opens the queue. You can also open **Review discrepancies** directly from **GST history**.

Search by supplier GSTIN, reviewer or invoice number. Choose **Review case** and expand **Original evidence**. Each mismatch, review row or one-sided finding has a distinct case, even when invoice numbers repeat.

1. Choose **Open** for intake or **In review** to assign active work. A reviewer is required outside Open.
2. Choose **Waiting for vendor** and set a follow-up deadline. No message is sent. Dates use the PC's calendar. Yesterday is overdue and today is due today.
3. Note the correction, original details, evidence checked or next action. Save the update. History shows the latest change first.
4. **Resolved** clears the current deadline. To change a resolved case, enter a reason and choose **Reopen case**. The original age and previous notes remain.

Reviewer names are labels, with no login or identity verification. Updates remain in this workspace, encrypted for retained clients and temporary otherwise. Use synthetic data only. Each case accepts up to 200 updates. Notes never change source amounts, matching results or credit decisions. Reports and archives omit workflow updates. A vendor report can still include resolved discrepancies. Inspect it before sharing. Restoring a comparison alone into an earlier backup cannot recover later review work.

### Bulk review and management reports

Choose **GST → Resolutions → View cases**. Select individual cases, one page or all filtered results when there are at most 500. Page changes keep the selection. Changing a filter, searching or refreshing clears it. Use **Bulk update** to check the case numbers and change assignment, priority, deadline or status. Leave other fields unchanged. Enter a reason for the whole selection. Each case receives a separate history entry with a common batch reference. If a case is stale or ineligible the whole batch is rejected. Refresh and select again.

Set priority manually to Low, Normal, High or Urgent. Earlier cases start at Normal. Priority changes do not change validation. Move resolved cases to Open before assigning active work. Only Open can be unassigned. Waiting for vendor needs a deadline. Resolving clears the deadline.

On the **Aging dashboard**, choose a calendar month under **Monthly management** and select **View report**. Reports cover all saves in the workspace, including repeated saves. The local save date determines new work, independent of GST statement period. Earlier months show the closing position. The current month runs through today. Opening backlog plus new cases and reopenings minus closures equals closing backlog.

Workload shows open cases by reviewer at cutoff. Each resolution counts for the reviewer assigned at closure. Hours run continuously from save or reopening until resolution, including waiting time. Each repeat closure counts separately. Blank timing cells mean no closures. Rounded values of 0.00 can represent very brief work. Reviewer names are exact local labels. Avoid putting financial or private identifiers in labels.

**Download monthly Excel** recalculates from the latest workspace history. The workbook contains Summary, Reviewer workload and Priority sheets. It includes reviewer labels and aggregate counts and times. Keep it private. No emails are sent. Restoring a comparison archive without its workspace history cannot recreate earlier reviewer actions.

### Executive dashboard and SLA targets

Open **GST → Executive**. Choose a local calendar month, then **View month**. The current month runs through the time of refresh. Earlier months end at local midnight before the next month. The three-month trend includes the selected month. Reviewer names are local labels. Search narrows the tables on screen.

Open **SLA targets** to set whole hours from 1 to 8,760 in ascending priority order. Urgent starts at 8 hours, High at 24, Normal at 72 and Low at 168. These are editable product defaults. They are not statutory deadlines. Urgent must have the shortest or equal target. Save to create a new version for future saves and reopenings. Earlier cycles use the version in force when they started. Original cases predating configuration use the defaults. Reassignment and waiting for a vendor keep the clock running. Changing priority selects another target in the same version.

Under **Resolutions → View cases**, use **Case filter** to find cases past SLA or at a specific stage. The queue shows the local target time and elapsed-hour allowance. Due soon starts at 80%. Breached begins after 100% and Escalated after 150%. A closure exactly at its target meets SLA. Refresh for current indicators. No background notifications or vendor messages are sent. Follow-up deadlines are separate.

The percentage is on-time closures divided by closures. A dash means none closed. Reopening starts another cycle. Workload counts repeated saves separately. Recurring vendor analysis uses the latest available save per recipient, form and statement month, through the reporting cutoff. It requires the same finding category for the same supplier under comparable settings in two or more of three statement periods. Confirm source coverage before drawing conclusions. A missing period can mean missing data.

**Monthly PDF** recalculates the full report, including rows hidden by search. The internal file includes reviewer labels and report-specific vendor codes showing the last four characters only. Keep sensitive identifiers out of reviewer names. Long labels may be shortened and non-ASCII characters display as escape codes. Use the dashboard for complete names and identifiers. Retain the original workspace for workflow and target history. Comparison archives omit both.
