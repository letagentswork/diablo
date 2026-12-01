# Lets Diablo's engineer open pull requests on your company repos (StayEdge-06 account). Nothing merges
# without your Ship tap. The token goes straight into GitHub Secrets, hidden; it is never shown or logged.
Write-Host ""
Write-Host "STEP 1: a GitHub page opens. Make sure you are signed in as StayEdge-06, then fill in:" -ForegroundColor Cyan
Write-Host "  Token name: Diablo engineer    Expiration: 1 year"
Write-Host "  Repository access: Only select repositories -> pick your company repos (Stayedge-OS, StayEdge-Website, snoutsync, ...)"
Write-Host "  Repository permissions: Contents = Read and write, Pull requests = Read and write (Metadata = Read is automatic)"
Write-Host "  Then click 'Generate token' and copy it."
Start-Process "https://github.com/settings/personal-access-tokens/new"
Write-Host ""
Write-Host "STEP 2: paste the token below (right-click pastes) and press Enter. It stays hidden." -ForegroundColor Cyan
gh auth switch --user letagentswork 2>$null
gh secret set COMPANY_GH_TOKEN --repo letagentswork/diablo
Write-Host ""
Write-Host "Done. You can close this tab." -ForegroundColor Green
