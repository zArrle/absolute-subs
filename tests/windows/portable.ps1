# Unpacks the version without an installer, uses it, and looks whether anything is left when its folder is deleted.
# Only for throwaway computers.
#     powershell -File tests/windows/portable.ps1 dist\Absolute-Subs-Portable.zip GenshinImpact.exe
param([string]$Zip, [string]$Program)
if (-not $env:CI) { throw "Only for throwaway computers." }
$ErrorActionPreference = "Stop"
$Zip, $Program = (Resolve-Path $Zip).Path, (Resolve-Path $Program).Path
$place = "$env:TEMP\Without $([char]0x0443)$([char]0x0441)$([char]0x0442) an installer"        # (with letters that aren't English)
$app = "$place\Absolute Subs"
$exe = "$app\Absolute Subs.exe"
$script:wrong = @()

function Check($what, $ok, $more = "") {
    if ($ok) { Write-Host "ok      $what $more" } else { Write-Host "FAILED  $what $more"; $script:wrong += $what }
}
function Running { @(Get-Process "Absolute Subs" -ErrorAction SilentlyContinue) }
function Traces {
    $files = Get-ChildItem $env:USERPROFILE -Recurse -Force -Filter "*Absolute*Subs*" -ErrorAction SilentlyContinue |
        ForEach-Object FullName | Where-Object { $_ -notlike "$place*" }
    # Windows itself notes the name of every program that was ever started (MuiCache), whatever the program does
    $key = ""
    $keys = reg query HKCU\Software /f "Absolute Subs" /s 2>$null | ForEach-Object {
        if ($_ -match "^HKEY_") { $key = $_ }
        if ($_ -match "Absolute Subs" -and $_ -notmatch "\.(FriendlyAppName|ApplicationCompany) ") { "$key  $($_.Replace($key, '').Trim())" }
    }
    $notices = "HKCU:\Software\Classes\AppUserModelId", "HKCU:\Software\Microsoft\Windows\CurrentVersion\Notifications\Settings" |
        ForEach-Object { Get-ChildItem $_ -ErrorAction SilentlyContinue } | ForEach-Object Name |
        Where-Object { $_ -match "NotifyIconGenerated" }
    @($files) + @($keys) + @($notices) | Where-Object { $_ }
}

$before = Traces
Expand-Archive $Zip $place
$size = [math]::Round((Get-ChildItem $app -Recurse -File | Measure-Object Length -Sum).Sum / 1MB)
Check "is unpacked" (Test-Path $exe) "($size MB)"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$whole = [IO.Compression.ZipFile]::OpenRead($Zip)
$names = @($whole.Entries | ForEach-Object FullName)
$whole.Dispose()
Check "its folders are written as every program expects" ($names -contains "Absolute Subs/Absolute Subs.exe" -and -not ($names -match "\\"))
# (Nexus Mods turns down whatever has an archive inside. By name, and by how such files begin: zip, gz, 7z, rar, xz, cab)
$archives = @(Get-ChildItem $place -Recurse -File | Where-Object {
    $file = [IO.File]::OpenRead($_.FullName)
    $first = New-Object byte[] 4
    $file.Read($first, 0, 4) | Out-Null
    $file.Dispose()
    $_.Name -match "\.(zip|gz|tgz|7z|rar|xz|bz2|tar|cab|whl|egg)$" -or
        [BitConverter]::ToString($first) -match "^(50-4B-03-04|1F-8B-08|37-7A-BC-AF|52-61-72-21|FD-37-7A-58|4D-53-43-46)"
})
Check "has no archives inside" ($archives.Count -eq 0) "$($archives.Count) $(($archives | Select-Object -First 5 | ForEach-Object Name) -join ', ')"
$p = Start-Process $exe "--check" -Wait -PassThru
Check "everything it needs works" ($p.ExitCode -eq 0)
Get-Content "$app\Settings\check.txt" -Encoding UTF8 | Write-Host
Start-Process $exe
Start-Sleep 6
Check "the icon and the settings window" ((Running).Count -eq 2)
Running | Where-Object { $_.MainWindowTitle } | ForEach-Object { $_.CloseMainWindow() | Out-Null }

python "$PSScriptRoot\..\fake_game.py" "$env:TEMP\A game" $Program "$app\Settings\texts\genshin"
$game = Start-Process "$env:TEMP\A game\GenshinImpact.exe" "20 20 960 540" -PassThru
Start-Sleep 10
Check "a session starts by itself" ((Get-Content "$app\Settings\absolute-subs genshin.log" -Raw) -match "Ready\.")
$game.Kill()
Start-Sleep 12
Check "and ends with the game" ((Running).Count -eq 1)
Start-Process $exe                                      # the one that is there opens its settings
Start-Sleep 5
$open = (Running).Count
function Quit {                                         # the one in the menu of the icon
    python -c "import ctypes; u = ctypes.WinDLL('user32'); u.PostMessageW(u.FindWindowW('AbsoluteSubsTray', None), 0x111, 3, 0)"
    Start-Sleep 3
}
Quit
Check "quitting closes its window as well" ($open -eq 2 -and (Running).Count -eq 0) "($open, then $((Running).Count))"
Start-Process $exe
Start-Sleep 5
Check "after the first game it starts without its window" ((Running).Count -eq 1)
Quit
Running | Stop-Process
Remove-Item $place -Recurse -Force
$left = @(Traces | Where-Object { $_ -notin $before })
Check "nothing is left" (-not (Test-Path $place) -and $left.Count -eq 0)
$left | ForEach-Object { Write-Host "        $_" }

Write-Host "$($script:wrong.Count) wrong: $($script:wrong -join ', ')"
exit [int]($script:wrong.Count -gt 0)
