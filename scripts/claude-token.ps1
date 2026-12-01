# Gives Diablo's engineer your Claude subscription (better code fixes, no extra cost).
# Step 1 opens your browser to approve. Step 2 stores the token as a GitHub secret (hidden; never shown or logged).
gh auth switch --user letagentswork 2>$null
Write-Host ""
Write-Host "STEP 1: approve in the browser window that opens..." -ForegroundColor Cyan
claude setup-token
Write-Host ""
Write-Host "STEP 2: copy the long token printed above (it starts with sk-ant-oat),"  -ForegroundColor Cyan
Write-Host "        paste it below (right-click pastes) and press Enter. It stays hidden." -ForegroundColor Cyan
gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo letagentswork/diablo
Write-Host ""
Write-Host "Done. You can close this tab." -ForegroundColor Green
