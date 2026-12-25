# Installs Absolute Subs as a player would, looks whether everything is there and works, updates it, and removes it again.
# Only for throwaway computers.
#     powershell -File tests/windows/install.ps1 dist\Absolute-Subs-Setup.exe GenshinImpact.exe pictures
param([string]$Setup, [string]$Program, [string]$Pictures)
if (-not $env:CI) { throw "Only for throwaway computers." }
$ErrorActionPreference = "Stop"
$Setup, $Program = (Resolve-Path $Setup).Path, (Resolve-Path $Program).Path
New-Item $Pictures -ItemType Directory -Force | Out-Null
$Pictures = (Resolve-Path $Pictures).Path
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

$app, $user = "$env:LOCALAPPDATA\Programs\Absolute Subs", "$env:LOCALAPPDATA\Absolute Subs"
$exe = "$app\Absolute Subs.exe"
$quiet = "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"
$script:wrong = @()

function Check($what, $ok, $more = "") {
    if ($ok) { Write-Host "ok      $what $more" } else { Write-Host "FAILED  $what $more"; $script:wrong += $what }
}
function Running { @(Get-Process "Absolute Subs" -ErrorAction SilentlyContinue) }
function WithWindows { (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run")."Absolute Subs" }
function Picture($name) {
    $all = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $image = New-Object System.Drawing.Bitmap $all.Width, $all.Height
    [System.Drawing.Graphics]::FromImage($image).CopyFromScreen($all.Location, [System.Drawing.Point]::Empty, $all.Size)
    $image.Save("$Pictures\$name.png")
}

# ---------- a new installation
$p = Start-Process $Setup ($quiet + "/TASKS=startup" + "/LOG=`"$Pictures\setup.log`"") -Wait -PassThru
$size = [math]::Round((Get-ChildItem $app -Recurse -File | Measure-Object Length -Sum).Sum / 1MB)
Check "installs without a question" ($p.ExitCode -eq 0 -and (Test-Path $exe)) "(code $($p.ExitCode), $size MB)"
Check "starts with Windows if the user wants that" ((WithWindows) -eq "`"$exe`" --tray")
Check "brings the licences of its parts" ((Test-Path "$app\_internal\licenses\Python\LICENSE.txt") -and @(Get-ChildItem "$app\_internal" -Directory -Filter "*.dist-info").Count -ge 3)
Check "is in the start menu" (Test-Path "$([Environment]::GetFolderPath('Programs'))\Absolute Subs.lnk")

$p = Start-Process $exe "--check" -Wait -PassThru
Get-Content "$user\check.txt" -Encoding UTF8 | Write-Host
Copy-Item "$user\check.*" $Pictures
Check "everything it needs works" ($p.ExitCode -eq 0)

# ---------- the icon and the settings
Start-Process $exe
Start-Sleep 8
Picture "settings"
$titles = (Running).MainWindowTitle | Where-Object { $_ }
Check "the icon and the settings window" ((Running).Count -eq 2 -and $titles -contains "Absolute Subs") "($((Running).Count) processes, window '$titles')"
$python = (Running)[0].Modules | Where-Object { $_.ModuleName -match "^python3\d+\.dll$" } | Select-Object -First 1
Check "brings its own Python" ($python.FileName -like "$app\*") $python.FileName
Running | ForEach-Object { Write-Host "        $([math]::Round($_.WorkingSet64 / 1MB)) MB, $([math]::Round($_.CPU, 1)) s of processor time" }
Running | Where-Object { $_.MainWindowTitle } | ForEach-Object { $_.CloseMainWindow() | Out-Null }
Start-Sleep 2
Check "the icon stays when the settings are closed" ((Running).Count -eq 1)

# ---------- a game appears
python "$PSScriptRoot\..\fake_game.py" "$env:TEMP\Genshin Impact game" $Program "$user\texts\genshin"
$game = Start-Process "$env:TEMP\Genshin Impact game\GenshinImpact.exe" "20 20 960 540" -PassThru
foreach ($i in 1..5) { Start-Sleep 2; Picture "the game is found $i" }
Check "a session starts by itself" ((Get-Content "$user\absolute-subs genshin.log" -Raw) -match "Ready\.")
$game.Kill()
Start-Sleep 12
Copy-Item "$user\absolute-subs genshin.log" $Pictures
Get-Content "$user\absolute-subs genshin.log" -Encoding UTF8 | Write-Host
Check "and ends with the game" ((Running).Count -eq 1)

# ---------- an update while it runs; the user had turned "start with Windows" off
Set-Content "$user\config.json" '{"nickname": "Zoe"}'
Remove-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" "Absolute Subs"
$p = Start-Process $Setup ($quiet + "/LOG=`"$Pictures\update.log`"") -Wait -PassThru
Check "is updated while it runs" ($p.ExitCode -eq 0 -and (Running).Count -eq 0 -and (Test-Path $exe)) "(code $($p.ExitCode))"
Check "an update keeps the settings" ((Get-Content "$user\config.json" -Raw) -match "Zoe" -and -not (WithWindows))

# ---------- and it goes without a trace
Start-Process $exe "--tray"
Start-Sleep 4
$p = Start-Process "$app\unins000.exe" $quiet -Wait -PassThru
Start-Sleep 3
Check "is removed" ($p.ExitCode -eq 0 -and -not (Test-Path $app) -and -not (Test-Path $user) -and (Running).Count -eq 0 -and -not (WithWindows))

Write-Host "$($script:wrong.Count) wrong: $($script:wrong -join ', ')"
exit [int]($script:wrong.Count -gt 0)
