# Authenticode-sign one file with the release certificate (used by the
# Release workflow for the exe and then the installer).
# Needs CERT_PFX_BASE64 (base64 of a code-signing .pfx) and CERT_PASSWORD.
param([Parameter(Mandatory)][string]$File)

$pfx = Join-Path $env:RUNNER_TEMP "cert.pfx"
[IO.File]::WriteAllBytes($pfx, [Convert]::FromBase64String($env:CERT_PFX_BASE64))
try {
  $signtool = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe" |
    Sort-Object FullName -Descending | Select-Object -First 1
  & $signtool.FullName sign /f $pfx /p $env:CERT_PASSWORD /fd SHA256 `
    /tr http://timestamp.digicert.com /td SHA256 $File
  if ($LASTEXITCODE -ne 0) { throw "signtool failed on $File" }
} finally { Remove-Item $pfx -ErrorAction SilentlyContinue }
