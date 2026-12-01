# (Cerebras skipped: it asks for a card.)
# Free AI model keys for FreeLLMAPI: paste each key ONCE and it goes to
#   1) Diablo on GitHub (secret FREELLMAPI_KEYS: the engineer's free first try + the team's backup brain)
#   2) your own FreeLLMAPI on this PC (http://localhost:3001)
# Keys are typed hidden; they are never shown, logged or committed. Press Enter to skip a provider.
$providers = [ordered]@{
  "groq"       = "https://console.groq.com/keys"
  "openrouter" = "https://openrouter.ai/settings/keys"
  "mistral"    = "https://console.mistral.ai/api-keys"
  "nvidia"     = "https://build.nvidia.com/settings/api-keys"
}
Write-Host ""
Write-Host "For each provider: a sign-up page opens. Sign up free (Google login is fine), create an API key, copy it," -ForegroundColor Cyan
Write-Host "then paste it here (right-click pastes) and press Enter. Press Enter on an empty line to skip one." -ForegroundColor Cyan
$lines = @(); $keys = @()
foreach ($p in $providers.Keys) {
  Start-Process $providers[$p]
  $sec = Read-Host -AsSecureString "Paste your $p key (Enter to skip)"
  $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
  if ($plain.Trim()) {
    $lines += "$p=$($plain.Trim())"
    $keys += @{ platform = $p; key = $plain.Trim(); label = "owner-$p" }
    Write-Host "  $p saved" -ForegroundColor Green
  }
}
if ($lines.Count -eq 0) { Write-Host "No keys given; nothing changed."; exit 0 }

# 1) GitHub secret for Diablo (one provider=key per line)
cmd /c "gh auth switch --user letagentswork >nul 2>&1"
($lines -join "`n") | gh secret set FREELLMAPI_KEYS --repo letagentswork/diablo
if ($LASTEXITCODE -eq 0) { Write-Host "GitHub: FREELLMAPI_KEYS set ($($lines.Count) providers)." -ForegroundColor Green } else { Write-Host "GitHub secret FAILED; tell Claude." -ForegroundColor Red }

# 2) Local FreeLLMAPI: load the same keys at start-up
$dir = "D:\Claude code\Projects\freellmapi"
$envFile = Join-Path $dir ".env"
$kept = Get-Content $envFile | Where-Object { $_ -notmatch '^FREEAPI_CONFIG_JSON=' }
$pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
$config = @{ admin = @{ email = "owner@localhost.invalid"; password = $pw }; keys = $keys; routing = @{ strategy = "balanced" } } |
  ConvertTo-Json -Depth 5 -Compress
Set-Content -Path $envFile -Encoding ascii -Value ($kept + "FREEAPI_CONFIG_JSON=$config")
Push-Location $dir; docker compose up -d --force-recreate | Out-Null; Pop-Location
Write-Host "Local FreeLLMAPI restarted with your keys: http://localhost:3001" -ForegroundColor Green
Write-Host "Dashboard login: owner@localhost.invalid / the password stored in $envFile" -ForegroundColor Green
Write-Host ""
Write-Host "Done. You can close this tab." -ForegroundColor Green
