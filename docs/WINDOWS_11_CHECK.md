# Verify a first installation on Windows 11

Use a disposable Windows 11 x64 guest with a fresh user profile. This check registers a persistent AppContainer in the guest. Use synthetic files only. Do not run this procedure against an existing workspace.

## Prepare the guest

1. Configure two virtual CPUs, at least 4 GB RAM, an 80 GB dynamic disk, EFI Secure Boot and TPM 2.0. Use NAT without port forwarding. Keep shared folders, clipboard sharing and drag-and-drop disabled.
2. Install Windows from authorized media on the blank virtual disk. A [Microsoft Enterprise evaluation](https://www.microsoft.com/en-us/evalcenter/evaluate-windows-11-enterprise) is time-limited. Complete registration and Windows setup yourself. Do not share credentials or product keys.
3. Apply Windows updates and restart the guest. Install the [documented prerequisites](../README.md#1-check-your-tools) including Edge. Use a regular Windows account for testing.
4. Shut down the guest, detach installation media and take a snapshot before cloning SumRivet. Restore this snapshot before repeating a first-install test. Never remove a working parser profile to simulate a clean machine.

## Run inside the guest

From a writable local NTFS folder, use PowerShell. Read the scripts before approving profile registration.

~~~powershell
git clone https://github.com/AkuNaru13/SumRivet.git
cd SumRivet
Get-Content .\scripts\verify_windows11.ps1
Get-Content .\scripts\setup.ps1
.\scripts\verify_windows11.ps1 -RegisterProfile
~~~

The script checks the OS and checkout, runs setup and requires a new registration. It exercises the launcher, PDF parsing and invoice calculations, then runs a synthetic review in Edge. It cannot prove that a VM has never been used. Record the snapshot origin separately.

## Confirm the desktop experience

1. After the automated checks pass, run `.\SumRivet.cmd`. Confirm the default browser opens a temporary local session.
2. Choose **Preview login**, **Review sample**, then **Validate invoice**. Confirm the printed total is ₹1,131.00, the expected total is ₹1,121.00 and the ₹10.00 discrepancy is flagged. Verify the highlighted source amount.
3. Return to **All documents** and upload `examples\offsetting-errors.pdf`. Verify both offsetting tax errors are flagged. Close the session and launch again. The temporary document list should be empty.
4. Record the Windows edition and build, Git revision, first-registration message and each result. Mark any skipped check as pending. Keep launch URLs, tokens, personal details and raw logs out of public reports.
