# Gives Diablo's engineer your Claude subscription (better code fixes, no extra cost).
# Step 1 opens your browser to approve. Step 2 stores the token as a GitHub secret (hidden; never shown or logged).
Write-Host ""
Write-Host "STEP 1: approve in the browser window that opens..." -ForegroundColor Cyan
claude setup-token
Write-Host ""
Write-Host "STEP 2: copy the long token printed above (it starts with sk-ant-oat),"  -ForegroundColor Cyan
Write-Host "        paste it below (right-click pastes) and press Enter. It stays hidden; line breaks from the" -ForegroundColor Cyan
Write-Host "        terminal wrapping it are removed for you." -ForegroundColor Cyan
Write-Host "        After pasting, press Enter once more on an empty line." -ForegroundColor Cyan
$tok = ""
while ($true) {  # a wrapped token can arrive as several lines: join them until an empty line
  $sec = Read-Host -AsSecureString "Paste the token"
  $part = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
  if (-not $part.Trim()) { break }
  $tok += ($part -replace '\s', '')
}
if (-not $tok.StartsWith("sk-ant-oat")) { Write-Host "That doesn't look like the token (it starts with sk-ant-oat). Run me again." -ForegroundColor Red; exit 1 }
cmd /c "gh auth switch --user letagentswork >nul 2>&1"
$tok | gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo letagentswork/diablo
if ($LASTEXITCODE -eq 0) { Write-Host "Saved ($($tok.Length) characters, line breaks removed)." -ForegroundColor Green }
Write-Host ""
Write-Host "Done. You can close this tab." -ForegroundColor Green
