# SumRivet

Created by [Akash Behera](https://github.com/AkuNaru13) · [Copyright © 2026 Akash Behera. All rights reserved.](LICENSE.txt)

Review supplier invoices and reconcile GST statements on a Windows workstation. SumRivet links extracted values to the original page, checks arithmetic and highlights discrepancies for a person to review.

**Source-available developer preview · Windows 11 x64 · Synthetic data only during testing**

[Community license](LICENSE.txt) · [Business use](COMMERCIAL_LICENSE.md) · [Known limitations](KNOWN_ISSUES.md) · [Security](SECURITY.md)

## Can I use SumRivet for free?

Yes. You can download the source, build it and run it locally on your own Windows PC. You can also adapt it for personal use or internal work at a business of any size. CA firms can charge clients for professional services and share reviewed reports.

Keep the SumRivet name and copyright notices. Without written permission, you cannot rename the app, sell the original or a modified version, or charge others for access. For example, replacing the logo and selling your fork as a subscription app is prohibited. The [Community License](LICENSE.txt) sets out the full terms.

## What you can review

- Compare invoices against purchase orders and goods receipt notes.
- Check totals, discounts and tax components alongside the original evidence.
- Match local GSTR-2A and GSTR-2B files against purchase registers.
- Assign discrepancies, track deadlines and prepare management reports.

The current preview has outstanding security, recovery and accessibility checks. Keep real financial records out of testing. A matching result cannot establish payment approval, registration or tax eligibility.

## Build from source

Use a fresh, short, private NTFS path and a regular Windows account with full CPython 3.13 x64, Node 26, npm 11 and PowerShell. Edge is used for browser tests. Review [setup](scripts/setup.ps1) before running it. Installation contacts PyPI, npm and the Tesseract model repository. The first command registers a persistent per-user Windows AppContainer named InvoiceGuard.Private.Parser and prepares a restricted parser. Run it only if authorized to make that change. Omit `-RegisterProfile` if this profile already exists.

~~~powershell
.\scripts\setup.ps1 -RegisterProfile
.\SumRivet.cmd
~~~

The desktop launcher opens a temporary session in your local browser. Choose **Invoice**, open [the synthetic invoice](examples/invoice.pdf), check proposed fields against the page and validate. Next try [offsetting errors](examples/offsetting-errors.pdf). The tax components should disagree even though the differences cancel out. Close the session from the app.

For reconciliation, compare [register.csv](examples/gst/register.csv) with [gstr2b.json](examples/gst/gstr2b.json). Use [these examples](examples/three-way) for purchase orders and receipts. See [GST rule scope](docs/GST_RULES.md).

## Development

From a Git checkout after setup, run `.\scripts\verify.ps1 -Quick` for fast checks or `.\scripts\verify.ps1` for the full local suite. Refresh the worker with `.\.venv\Scripts\python.exe -m backend.prepare` after parser changes. Run `npm.cmd --prefix frontend run build` after browser or license changes.

This repository provides source. Offline package tools and pilot guides are for local rehearsals only. No binary distribution is authorized.

[Privacy](PRIVACY.md) · [Contributions](CONTRIBUTING.md) · [Brand use](TRADEMARK.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
