# Keeps the free Render services awake by requesting them every 10 minutes (they sleep after 15 idle minutes).
# Usage (PowerShell, leave the window open):
#   powershell -ExecutionPolicy Bypass -File scripts\keep_alive.ps1 -Urls https://documind-api.onrender.com/healthz,https://documind-frontend.onrender.com/login
# Note: Render's free tier gives 750 instance hours per month per workspace. Two services awake 24/7 use
# about 1,440 hours, so the free hours run out after about two weeks; run this only when the demo must be fast.
param(
    [Parameter(Mandatory = $true)][string[]]$Urls,
    [int]$IntervalMinutes = 10
)
while ($true) {
    foreach ($u in $Urls) {
        try {
            $r = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 120
            Write-Host ("{0:HH:mm:ss}  {1}  {2}" -f (Get-Date), $r.StatusCode, $u)
        } catch {
            Write-Host ("{0:HH:mm:ss}  ERROR  {1}  {2}" -f (Get-Date), $u, $_.Exception.Message)
        }
    }
    Start-Sleep -Seconds ($IntervalMinutes * 60)
}
