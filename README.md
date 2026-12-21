# SumRivet

[![Windows source checks](https://github.com/AkuNaru13/SumRivet/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/AkuNaru13/SumRivet/actions/workflows/checks.yml)
![Windows 11 x64](https://img.shields.io/badge/Windows_11-x64-2563eb)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776ab)
[![Source available](https://img.shields.io/badge/License-Source_available-047857)](LICENSE.txt)

**Review supplier invoices and reconcile GST statements on your Windows PC.** SumRivet puts the original invoice beside the calculation, so you can trace a discrepancy back to the printed amount. Documents are processed locally.

[Install on Windows](#install-on-windows) · [Try the sample](#try-the-sample) · [Features](#features) · [License](#license)

![SumRivet invoice review in dark mode with the original invoice and a ₹10 difference in the grand total](docs/screenshots/review.png)

The sample invoice shows **₹1,131.00**. The line items and tax add up to **₹1,121.00**. SumRivet flags the ₹10 difference and highlights the printed total for review.

> [!IMPORTANT]
> **Developer preview.** Use synthetic documents only. Independent security, recovery and accessibility checks are still pending. A matching result cannot establish payment approval, GST registration or tax eligibility.

## Features

| Task | What you can do |
| --- | --- |
| Review invoices | Import PDFs, JPGs and PNGs. Check extracted fields against page evidence and correct them before validation. |
| Check arithmetic | Compare line totals, discounts, tax components and the grand total using decimal arithmetic. Add workspace policy rules. |
| Match purchases | Compare an invoice with a purchase order and goods receipt notes using configurable quantity and price tolerances. |
| Reconcile GST | Compare local GSTR-2A or GSTR-2B statements with a purchase register. Investigate missing invoices and mismatched values. |
| Manage discrepancies | Assign reviewers, set priorities and deadlines, and track aging and resolution times. |
| Share findings | Export evidence packs and management reports. Review [download privacy](PRIVACY.md) before exporting. |

![Light dashboard showing invoice counts by review status and a searchable list of synthetic documents](docs/screenshots/dashboard-light.png)

## Install on Windows

This repository ships source code. The first setup downloads dependencies and English OCR data from PyPI, npm and GitHub. No paid API key or cloud account is required.

### 1. Check your tools

Use **Windows 11 x64** and PowerShell under your regular Windows account. Install [Git for Windows](https://git-scm.com/downloads/win), [CPython 3.13 x64](https://www.python.org/downloads/windows/) and [Node.js 26 with npm 11](https://nodejs.org/en/download). Use the full Python installation. Edge is required for browser tests.

~~~powershell
git --version
python -c "import sys, struct; print(sys.version, struct.calcsize('P') * 8, 'bit')"
node --version
npm.cmd --version
~~~

Check that Python reports **3.13** and **64 bit** before continuing. If you have several Python versions, run `Get-Command python` to see which one setup will use. Reopen PowerShell after installing tools so it picks up PATH changes.

### 2. Clone the repository

Start in a private, writable folder on a local NTFS drive. Keep the path short and outside shared or cloud-synced folders.

~~~powershell
git clone https://github.com/AkuNaru13/SumRivet.git
cd SumRivet
~~~

### 3. Prepare the isolated document parser

Read the [setup script](scripts/setup.ps1) first. On a new machine, the following command registers a persistent Windows AppContainer named `InvoiceGuard.Private.Parser` under your user account. It also creates the Python environment, prepares the restricted parser, checks isolation and builds the interface.

~~~powershell
.\scripts\setup.ps1 -RegisterProfile
~~~

If this Windows account already has the profile, run `.\scripts\setup.ps1` instead. The first run can take several minutes. Wait for **Local preview ready** before launching.

<details>
<summary>Troubleshoot setup</summary>

- **PowerShell blocks the script.** Check `Get-ExecutionPolicy -List`. On a managed PC, ask your administrator for an approved way to run the reviewed script. Do not disable security controls.
- **Wrong Python environment.** If the Python launcher lists 3.13 x64 in `py -0p`, you can run `py -3.13 -m venv .venv` in a fresh checkout before setup. Keep any existing workspace intact.
- **Download interrupted.** Restore the connection and rerun the same setup command. Setup verifies the English OCR file and retries incomplete downloads. If the checksum still fails, stop and check access to `raw.githubusercontent.com`.
- **Parser isolation failed.** Confirm that the Windows account running the app is the one that registered the profile. If registration was skipped and you have permission, rerun setup with `-RegisterProfile`. Do not bypass isolation.

</details>

### 4. Launch SumRivet

~~~powershell
.\SumRivet.cmd
~~~

Keep the launcher window open while you work. The launcher opens a temporary session in your browser. Choose **Preview login** to enter the workspace, or **Preview signup** to see the tour and then **Open workspace**. These screens use sample credentials and do not create an account. For subsequent launches, open `SumRivet.cmd` directly. Start a new session from the launcher instead of bookmarking the temporary browser address.

## Try the sample

![Document workspace showing Choose file and Review sample in the Add a document panel](docs/screenshots/workspace.png)

1. Select **Review sample** in the document workspace.
2. Choose **Validate invoice**. Compare the expected and printed totals with the highlighted amount.
3. Return to **All documents** and try [offsetting-errors.pdf](examples/offsetting-errors.pdf). Check how two tax errors can cancel each other out in the total.
4. Close the session from the app when you finish.

For three-way matching, use the [sample purchase order, invoice and receipt](examples/three-way). For GST reconciliation, compare [register.csv](examples/gst/register.csv) with [gstr2b.json](examples/gst/gstr2b.json). See [GST rule coverage](docs/GST_RULES.md) and [known limitations](KNOWN_ISSUES.md).

## Development

For a first installation in a disposable Windows 11 VM, follow the [clean guest checklist](docs/WINDOWS_11_CHECK.md). The hosted Windows Server job checks a different operating system.

Run these commands from the repository root after setup.

| Task | PowerShell command |
| --- | --- |
| Run quick checks | `.\scripts\verify.ps1 -Quick` |
| Run the full local test suite | `.\scripts\verify.ps1` |
| Rebuild after changing the interface or license | `npm.cmd --prefix frontend run build` |
| Refresh the worker after parser changes | `.\.venv\Scripts\python.exe -m backend.prepare` |

[Contributing](CONTRIBUTING.md) · [Security reporting](SECURITY.md) · [Privacy](PRIVACY.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

## License

**Free local use** for individuals and businesses of any size. CA firms may charge for professional services and share reviewed reports with clients. Keep the SumRivet name and copyright notices. Resale, rebranding, binary redistribution and competing hosted services require separate written permission. Offline package tools are for local rehearsals only.

[Community License](LICENSE.txt) · [Business use examples](COMMERCIAL_LICENSE.md) · [Brand guidelines](TRADEMARK.md)

Copyright © 2026 SumRivet. All rights reserved.
