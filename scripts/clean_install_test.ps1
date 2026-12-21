# Rehearse inside a provisioned Windows test account with the approved parser profile.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Archive,
    [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedSha256,
    [string]$PreviousInstall,
    [string]$Kit,
    [ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedKitSha256
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$zip = (Resolve-Path -LiteralPath $Archive).Path
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash -ne $ExpectedSha256) {
    throw 'Archive digest mismatch.'
}
if ($Kit) {
    $kitPath = (Resolve-Path -LiteralPath $Kit).Path
    if ((Get-FileHash -LiteralPath $kitPath -Algorithm SHA256).Hash -ne $ExpectedKitSha256) {
        throw 'Verification kit digest mismatch.'
    }
}
$stage = Join-Path $root ('.tmp\install-' + [guid]::NewGuid().ToString('N').Substring(0, 12))
$clock = [Diagnostics.Stopwatch]::StartNew()
New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
Expand-Archive -LiteralPath $zip -DestinationPath $stage
$installed = Join-Path $stage 'SumRivet'
$python = Join-Path $installed '.venv\Scripts\python.exe'
$previousTemp = $env:TEMP
$previousTmp = $env:TMP
Push-Location -LiteralPath $installed
try {
    $env:TEMP = $stage
    $env:TMP = $stage
    python -I -B offline_setup.py
    if ($LASTEXITCODE) { throw 'Offline installation failed.' }
    Write-Output "Setup elapsed seconds $($clock.Elapsed.TotalSeconds)"
    $runner = "import runpy,sys,os;sys.path.insert(0,os.getcwd());sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
    & $python -I -B -c $runner (Join-Path $root 'tests\extraction_benchmark.py') --smoke
    if ($LASTEXITCODE) { throw 'Synthetic PDF smoke failed.' }
    # Use the installed modules in separate processes. All values are synthetic.
    $excel = @'
import os,sys,base64
sys.path.insert(0,os.getcwd())
from backend.isolation import verify
from backend.reconciliation import Reconcile,reconcile
from pathlib import Path
if not verify():
    raise RuntimeError("Isolation probe failed")
def encoded(name):
    return base64.b64encode((Path(sys.argv[1])/name).read_bytes()).decode()
body=Reconcile.model_validate(dict(form="GSTR-2B",statementFormat="xlsx",registerFormat="xlsx",statement=encoded("gstr2b.xlsx"),register=encoded("register.xlsx")))
result=reconcile(body)
if result["counts"]!={"Exact":1,"Mismatch":2,"Review":3,"Register only":1,"Statement only":1}:
    raise RuntimeError("Excel comparison failed")
print("Installed XLSX comparison",result["counts"])
from backend.gst_report import report
import io,zipfile
for form in ("GSTR-2A","GSTR-2B"):
    portal=body.model_copy(update=dict(form=form,statementFormat="portal",statement=encoded("portal-"+form[-2:].lower()+".xlsx"),portalRecipient="27ABCDE1234F1Z0",portalPeriod="112026"))
    checked=reconcile(portal)
    if checked["counts"]!={"Exact":1,"Mismatch":1,"Review":4}:
        raise RuntimeError("Native portal counts differ")
    with zipfile.ZipFile(io.BytesIO(report(checked))) as archive:
        if archive.testzip() or b"SR-103" not in archive.read("xl/worksheets/sheet2.xml"):
            raise RuntimeError("Invalid installed Excel export")
    print("Installed portal and export",form,checked["counts"])
'@
    & $python -I -B -c $excel (Join-Path $root 'examples\gst')
    if ($LASTEXITCODE) { throw 'Installed Excel smoke failed.' }
    $restart = @'
import os, sys
from pathlib import Path
sys.path.insert(0, os.getcwd())
from backend.db import INSERT, database
from backend.sample import sample
from backend.gst_history import entries, save
from backend.gst_workflow import Update, append, timeline, Bulk, Target, bulk
from backend.gst_management import management, workbook
from backend.gst_executive import executive, render_pdf, save_policy, Targets, policies
from datetime import datetime, UTC
from datetime import date
from backend.reconciliation import Reconcile, reconcile
from backend.gst_report import report
path = Path('.tmp/retention-test.sqlite').resolve()
if path.exists() != (sys.argv[1] == 'reopen'):
    raise RuntimeError('Unexpected restart state')
db = database(path, 'synthetic-test-only')
if sys.argv[1] == "create":
    fixtures = Path(sys.argv[2])
    result = reconcile(Reconcile.model_validate({
        "form": "GSTR-2B", "statement": (fixtures/"gstr2b.json").read_text(),
        "register": (fixtures/"register.csv").read_text()}))
    if save(db, result, True).status_code != 201:
        raise RuntimeError("GST history save failed")
with db.begin() as c:
    if sys.argv[1] == 'create':
        c.exec_driver_sql("INSERT INTO document(id,created,kind,digest,mime,state,job,request_key) VALUES('id','demo','invoice','demo','application/pdf','review','job','key')")
        c.exec_driver_sql(INSERT['asset'], ('id', 0, sample()))
    elif c.exec_driver_sql("SELECT reveal(data,'asset',document,page) FROM asset").scalar_one() != sample():
        raise RuntimeError('Retained asset mismatch')
    index, = entries(c)
    if sys.argv[1] == "create":
        change = Update(version=0, reviewer="Example", due="2027-01-02",
                        status="Waiting for vendor", note="Request amended invoice")
        if append(c, index["id"], 0, change).status_code != 201:
            raise RuntimeError("GST workflow save failed")
        action = Bulk(targets=[Target(position=i, version=0) for i in (1,2)],
                      reviewer="Test team", priority="Urgent", note="Synthetic batch")
        if bulk(c, index["id"], action).status_code != 201:
            raise RuntimeError("Bulk update failed")
        targets=Targets(version=0,hours=dict(Urgent=2,High=8,Normal=24,Low=48))
        if save_policy(c,targets,datetime.now(UTC)).status_code!=201:
            raise RuntimeError("SLA target update failed")
    if sys.argv[1] == "reopen":
        import json
        event, = timeline(c, index["id"], 0)
        if event.version != 1 or event.reviewer != "Example" or event.note != "Request amended invoice":
            raise RuntimeError("GST workflow restart failed")
        print("Verified reviewer and correction history after restart.")
        today = date.today()
        data = management(c, today.replace(day=1), today)
        if data["highUrgent"] != 2 or not workbook(data).startswith(b"PK"):
            raise RuntimeError("Monthly reporting failed")
        print("Verified bulk priority and monthly workbook after restart.")
        report_data=executive(c,today.replace(day=1),datetime.now(UTC))
        if policies(c)[-1].hours["Urgent"]!=2 or not render_pdf(report_data).startswith(b"%PDF"):
            raise RuntimeError("SLA restart check failed")
        print("Verified SLA settings and executive PDF after restart.")
        raw = c.exec_driver_sql("SELECT reveal(payload,'gst-snapshot-1',id) FROM gst_snapshot").scalar_one()
        result = json.loads(raw)["result"]
        if index["counts"] != result["counts"] or not report(result,"29ABCDE1234F1ZW").startswith(b"PK"):
            raise RuntimeError("GST history or vendor workbook mismatch")
        print("Verified encrypted comparison and follow-up after restart.")
db.dispose()
'@
    foreach ($step in @('create', 'reopen')) {
        & $python -I -B -c $restart $step (Join-Path $root 'examples\gst')
        if ($LASTEXITCODE) { throw "Retained store check failed at $step" }
    }
    & "$root\.venv\Scripts\python.exe" -I -B -c "import sys;sys.path.insert(0,sys.argv[1]);from scripts.smoke_preview import verify;from pathlib import Path;verify(Path(sys.argv[2]),Path.cwd())" $root $zip
    if ($LASTEXITCODE) { throw "Manifest or runtime check failed." }
    if ($PreviousInstall) {
        $manifest = (Get-FileHash -LiteralPath (Join-Path $installed 'SHA256SUMS') -Algorithm SHA256).Hash.ToLowerInvariant()
        & "$root\.venv\Scripts\python.exe" -I -B "$root\scripts\rollback_smoke.py" $PreviousInstall $installed $manifest
        if ($LASTEXITCODE) { throw "Side-by-side rollback failed." }
    }
    if ($Kit) {
        Expand-Archive -LiteralPath $kitPath -DestinationPath $stage
        & $python -I -B ..\Verification\verify_pilot.py rehearse
        if ($LASTEXITCODE) { throw "Offline kit rehearsal failed." }
    }
    Write-Output "Verified synthetic asset after restart. Total seconds $($clock.Elapsed.TotalSeconds)"
    Write-Output "Kept isolated test installation in $installed"
} finally {
    $env:TEMP = $previousTemp
    $env:TMP = $previousTmp
    Pop-Location
}
