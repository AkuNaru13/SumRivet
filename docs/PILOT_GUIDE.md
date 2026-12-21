# SumRivet M25 · private offline verification

**Hold for independent review.** Only a private same-PC rehearsal with synthetic data is authorized now. The two-PC steps below are for a future explicitly authorized evaluation. Never use a customer workspace. Do not distribute files, contact reviewers or register Windows profiles without authorization.

## Prepare a trusted test folder

1. Compare the SHA-256 digest of each ZIP against a separate trusted build record using Get-FileHash. Both ZIPs are unsigned. Stop on any difference. Do not trust a checksum supplied only with the file.
2. Use a fresh, private, short NTFS folder on Windows 11 x64. Confirm a full CPython 3.13 x64 installation and an approved local browser. For clean-machine sign-off the operator must attest to the fresh image and absence of developer dependencies. Record prior Windows profile state. Keep the system offline for the installation exercise.
3. Extract the two archives as sibling folders named SumRivet and Verification. Confirm the archive name and digest in Verification\release.json match the Windows ZIP. Read SumRivet\README.md. Open PowerShell inside SumRivet. If the dedicated parser profile already exists, run Install.cmd once. On a truly fresh account, only with permission, run the following instead of Install.cmd. This registers the dedicated Windows parser profile outside the application.

~~~powershell
python -I -B offline_setup.py --register-profile
~~~

4. After successful setup, run the following from the installed SumRivet folder. The verifier uses the installed interpreter, checks the exact release manifest and runtime pins, runs the isolated sample parser, confirms the +10.00 discrepancy and compares the two supplied synthetic Excel workbooks. It creates a disposable encrypted workspace, checks recovery of the original PDF, case note and report, then removes only its disposable test data. The result stays under .tmp\pilot-<random>\result.json. Confirm the workbook shows one exact, two mismatches, three review, one register-only and one statement-only row.

~~~powershell
.\.venv\Scripts\python.exe -I -B ..\Verification\verify_pilot.py rehearse
~~~

No script can attest to a clean image or independent reviewer. A failure, nonzero exit, missing result, mismatch or skipped check keeps the decision on hold. Record the failed step locally without copying secrets or raw application logs. Stop instead of bypassing setup or parser isolation. Use a fresh test folder for a retry.

## Paired recovery on two PCs

Only after approval to use both machines and transfer this synthetic test archive, repeat preparation on two genuinely distinct PCs and accounts. Verify the same two release digests. Rehearse on each machine first.

**PC A.** Run the command below. Choose a unique test recovery passphrase of at least 16 characters at the hidden prompts. The verifier creates its own synthetic workspace and randomly generated workspace passphrase. It writes only transfer.srb and result.json into the new pilot output folder. Record archiveSha256 separately. Never use a real backup for this exercise.

~~~powershell
.\.venv\Scripts\python.exe -I -B ..\Verification\verify_pilot.py source
~~~

**PC B.** Transfer only the authorized synthetic transfer.srb through the approved offline channel. Keep the recovery passphrase and independently recorded digest separate from the archive. Do not copy the original database, profile, .venv or .local folder. Place transfer.srb inside the private Verification folder. Confirm its hash, then enter the digest recorded on A and the recovery passphrase when prompted.

~~~powershell
Get-FileHash ..\Verification\transfer.srb -Algorithm SHA256
$expected = Read-Host "Source archive SHA-256"
.\.venv\Scripts\python.exe -I -B ..\Verification\verify_pilot.py recover --archive ..\Verification\transfer.srb --sha256 $expected
~~~

Compare the source and recovery result files. Require identical build and archiveSha256, modes source and recover, and recovered true on B. The operator must independently attest to separate machines, separate profiles and a newly opened recovered copy. A same-PC replay remains a rehearsal. These results are unsigned. Do not use them as proof of identity. No access to the original PC is required by the recovery command.

## Workflow exercise

1. Start SumRivet.cmd, choose **Preview login** and open Workspace. Select **Review sample**, then **Validate invoice**. Compare the printed ₹1,131 with ₹1,121 calculated. Open the finding and locate the printed total.
2. Expand **Optional GST checks**, select **Check supplier and buyer** and revalidate. The sample has a checksum mismatch and no buyer GSTIN. Explain why these require inspection. Changing the selection should hide the previous export.
3. Correct the total from the synthetic exercise, save, then confirm the original is still shown. Export JSON and compare the revision and original. Downloads persist after shutdown.
4. Reopen the same sample to check exact duplicate evidence. Compare examples/purchase-order.pdf and look for the quantity difference of −1. Do not post entries. Tally export and import are unimplemented.
5. Close the session. Record whether the reviewer could explain every warning, including missing page evidence. Keep feedback local.

Complete REVIEW.md in the verification kit. No pilot invitation, billing, ledger entry, real-data processing or publication is authorized.
