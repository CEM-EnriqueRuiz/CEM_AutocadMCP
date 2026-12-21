# Sets up the AutoCAD MCP on this computer (README.md): the Python environment, the sign-in window, the connector's
# shortcut, its button in AutoCAD and the entries of the Claude desktop app. It shows what it changes in Claude and asks first
# (-Yes: no question).
# Run from the repo folder:  powershell -ExecutionPolicy Bypass -File setup_claude.ps1
param([switch]$Yes)
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
# Cemengal: never install into an ACC folder: the .venv and Python's bytecode would sync to every colleague
# (docs/decisions/0003, root decision 0031).
if ($repo.Split('\') -contains 'ACCDocs') { throw "Refusing to set up in an ACC folder ($repo): clone the repo to a local disk." }

# Cemengal: the transcript goes to the self-cleaning local temp folder, never beside this script. The .venv
# (and the Python helper autocad_mcp.temp_files) may not exist yet, so the same prune lives here too.
# >>> prune
function Test-CemReparse([string]$Path) {
  # Cemengal: a junction, a symlink or any other reparse point; one that cannot be read counts as one (SEC-1, CWE-59)
  try { $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop }
  catch [System.Management.Automation.ItemNotFoundException] { return $false }
  catch { return $true }
  return [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
}
function Get-CemFilesUnder([string]$Dir, [string]$Skip = '', [switch]$Flat) {
  # every file under $Dir; a reparse point is neither listed nor entered
  $pending = New-Object System.Collections.Stack
  $pending.Push($Dir)
  while ($pending.Count) {
    foreach ($i in @(Get-ChildItem -LiteralPath $pending.Pop() -Force -ErrorAction SilentlyContinue)) {
      if ($i.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
      if ($i.PSIsContainer) {
        if (-not $Flat -and -not ($Skip -and $i.FullName -ieq $Skip)) { $pending.Push($i.FullName) }
      } else { $i }
    }
  }
}
function Test-CemSafe([string]$Dir, [string]$Path) {
  # no reparse point from $Dir's parent down to $Path, checked again just before a delete
  $root = $Dir.TrimEnd('\')
  if ((Test-CemReparse (Split-Path -Parent $root)) -or (Test-CemReparse $root)) { return $false }
  if (-not $Path.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)) { return $false }
  $current = $root
  foreach ($part in $Path.Substring($root.Length + 1).Split('\')) {
    $current = Join-Path $current $part
    if (Test-CemReparse $current) { return $false }
  }
  return $true
}
function Remove-CemFile([string]$Dir, $File) {
  if (-not (Test-CemSafe $Dir $File.FullName)) { return $false }
  try { Remove-Item -LiteralPath $File.FullName -Force -ErrorAction Stop; return $true } catch { return $false }
}
function Invoke-CemTempPrune([string]$Dir, [int]$Days = 7, [long]$MaxBytes = 50MB, [int]$MaxExports = 3) {
  try {
    # Cemengal: never through a junction or link, at the root, its parent, exports\, a subfolder or a file (SEC-1)
    $root = $Dir.TrimEnd('\')
    if ((Test-CemReparse (Split-Path -Parent $root)) -or (Test-CemReparse $root) -or -not (Test-Path -LiteralPath $root -PathType Container)) { return }
    $limit = (Get-Date).AddDays(-$Days)
    $exports = Join-Path $root 'exports'
    # Cemengal: exports\ has its own rule, outside the 50 MB cap (docs/decisions/0006, known gap 16): the newest
    # export and the newest complete .json at any age, then others up to $MaxExports while under $Days old.
    if (-not (Test-CemReparse $exports)) {
      $listed = @(Get-CemFilesUnder $exports -Flat)
      $made = @($listed | Where-Object { $_.Name -like '*.json' } | Sort-Object LastWriteTime -Descending)
      $keep = New-Object System.Collections.Generic.List[string]
      if ($made.Count) { $keep.Add($made[0].FullName) }
      $complete = @($made | Where-Object { $_.Name -notlike '*.failed.json' } | Select-Object -First 1)
      if ($complete.Count -and -not $keep.Contains($complete[0].FullName)) { $keep.Add($complete[0].FullName) }
      foreach ($f in $made) {
        if ($keep.Count -ge $MaxExports) { break }
        if ($f.LastWriteTime -ge $limit -and -not $keep.Contains($f.FullName)) { $keep.Add($f.FullName) }
      }
      foreach ($f in $made) { if (-not $keep.Contains($f.FullName)) { [void](Remove-CemFile $root $f) } }
      foreach ($f in @($listed | Where-Object { $_.Name -notlike '*.json' })) {
        if ($f.LastWriteTime -lt $limit) { [void](Remove-CemFile $root $f) }
      }
    }
    $kept = @()
    foreach ($f in @(Get-CemFilesUnder $root -Skip $exports | Sort-Object LastWriteTime)) {
      if ($f.LastWriteTime -lt $limit -and (Remove-CemFile $root $f)) { continue }
      $kept += $f
    }
    $total = [long](($kept | Measure-Object Length -Sum).Sum)
    foreach ($f in $kept) {
      if ($total -lt $MaxBytes) { break }
      if (Remove-CemFile $root $f) { $total -= $f.Length }
    }
  } catch {}
}
function Assert-CemWritableTemp([string]$Dir, [string]$Folder = '') {
  # Cemengal: never write through a junction or link at Cemengal, the root or the artefact folder, as
  # TempFolder._prepare does (docs/decisions/0003 point 6, known gap 17)
  $root = $Dir.TrimEnd('\')
  foreach ($p in @((Split-Path -Parent $root), $root, $Folder)) {
    if ($p -and (Test-CemReparse $p)) {
      throw "Refusing to write through a junction or link: $p (it may point outside the temp folder; remove it, then retry)"
    }
  }
}
# <<< prune
$logDir = Join-Path ([IO.Path]::GetTempPath()) "Cemengal\AutocadMCP"
Assert-CemWritableTemp -Dir $logDir
Invoke-CemTempPrune -Dir $logDir
New-Item -ItemType Directory -Force $logDir | Out-Null
Assert-CemWritableTemp -Dir $logDir  # again: one may have been swapped in meanwhile (known gap 17)
$log = Join-Path $logDir ("setup-" + (Get-Date -Format yyyyMMdd) + ".log")
Start-Transcript -Path $log -Append | Out-Null
Write-Host "== AutoCAD MCP setup in $repo (log: $log)" -ForegroundColor Cyan

# 1. Find a Python >= 3.12 (what cem-mcp-service needs)
$candidates = @(
  @("py", "-3"), @("python"),
  @("$env:USERPROFILE\miniforge3\python.exe"),
  @("$env:USERPROFILE\anaconda3\python.exe"),
  @("$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"),
  @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe")
)
$py = $null
foreach ($c in $candidates) {
  try {
    $exe = $c[0]; $extra = @($c | Select-Object -Skip 1)
    $v = & $exe @extra -c "import sys;print('%d.%d'%sys.version_info[:2]) if sys.version_info>=(3,12) else exit(1)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $v) { $py = $c; Write-Host "Using Python $v -> $($c -join ' ')"; break }
  } catch {}
}
if (-not $py) { throw "No Python 3.12+ found. Install it from python.org and re-run." }

# 2. Virtual env + dependencies
# Cemengal: the shared core comes from its own repo, never from PyPI (pyproject.toml, CEMENGAL/CEM_Workspace#72); the
# workspace's list of repos says where it is.
# >>> core
# The path the list gives a repo; none when it is not there just once.
function Get-CemListedPath($Repos, [string]$Repo) {
  $found = @($Repos | Where-Object { $_.name -ceq $Repo })
  if ($found.Count -eq 1) { return [string]$found[0].path }
}
function Test-CemOutside([string]$Path) {
  return [IO.Path]::IsPathRooted($Path) -or ($Path -split '[\\/]') -contains '..'
}
function Find-CemCore([string]$From) {
  # The nearest list that has this very clone as its CEM_AutocadMCP, the rule of the core's install_sign_in.ps1. Any other is
  # passed over: whoever can write one in some folder above would otherwise choose the code that is installed (CWE-427).
  $own = "CEM_AutocadMCP"; $name = "CEM_PythonExtended"
  $clone = [IO.Path]::GetFullPath($From).TrimEnd('\')
  $others = @()
  for ($folder = Get-Item -LiteralPath $From; $folder; $folder = $folder.Parent) {
    $list = Join-Path $folder.FullName "tools\workspace\repos.json"
    if (-not (Test-Path -LiteralPath $list -PathType Leaf)) { continue }
    $repos = ([IO.File]::ReadAllText($list) | ConvertFrom-Json).repos
    $path = Get-CemListedPath $repos $own
    if (-not $path -or (Test-CemOutside $path) -or -not [string]::Equals(
        [IO.Path]::GetFullPath((Join-Path $folder.FullName $path)).TrimEnd('\'), $clone, [StringComparison]::OrdinalIgnoreCase)) {
      $others += $list
      continue
    }
    $path = Get-CemListedPath $repos $name
    if (-not $path) { throw "$name is not in the workspace's list of repos: $list" }
    if (Test-CemOutside $path) { throw "$list puts $name outside the workspace ($path)" }
    $core = [IO.Path]::GetFullPath((Join-Path $folder.FullName $path))
    if (-not (Test-Path -LiteralPath (Join-Path $core "software_mcp\pyproject.toml") -PathType Leaf)) { throw "$name is missing: clone it at $core, then re-run." }
    return Join-Path $core "software_mcp"
  }
  $seen = if ($others) { " Not this clone's: $($others -join ', ')." }
  throw "no tools\workspace\repos.json above $From has $clone as its ${own}: run this from the workspace's own $own.$seen Nothing was installed"
}
# <<< core
$core = Find-CemCore -From $repo
# -P, here and in every start below: Python never runs the code of the folder it is started in (CWE-427)
$venvPy = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  & $py[0] @(@($py | Select-Object -Skip 1) + @("-P", "-m", "venv", (Join-Path $repo ".venv")))
}
& $venvPy -P -m pip install --upgrade pip --quiet
& $venvPy -P -m pip install -e "${core}[desktop]" -e $repo --quiet | Out-Host
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
Write-Host "Dependencies installed (cem-mcp-service, mcp<2, pywin32)" -ForegroundColor Green

# 3. COM check against the running AutoCAD / Civil 3D
& $venvPy -P -c @"
import win32com.client as w
from autocad_mcp.server import AutoCADCOMServer
for pid in AutoCADCOMServer.candidate_progids():
    try:
        a = w.GetActiveObject(pid)
        print('AutoCAD COM OK via', pid, ':', a.Name, a.Version, '| drawing:', a.ActiveDocument.Name)
        break
    except Exception:
        pass
else:
    print('AutoCAD not reachable yet (open AutoCAD or Civil 3D with a drawing)')
"@ | Out-Host

# 4. CEM's sign-in window, which the connector opens: put in its place by the core's own installer. Without it only the
# mode without an account works, so a failure is said and the setup goes on (CEMENGAL/CEM_Workspace#72).
# >>> sign-in
function Install-CemSignIn([string]$Core) {
  & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $Core "install_sign_in.ps1") | Out-Host
  if ($LASTEXITCODE -ne 0) {
    Write-Host "Without the sign-in window the connector cannot sign in: fix what is said above, then re-run." -ForegroundColor Yellow
  }
}
# <<< sign-in
Install-CemSignIn -Core $core

# 5. The connector's shortcut, in the Start menu. Nothing starts it by itself: the user does, beside AutoCAD.
# >>> shortcut
function New-CemConnectorShortcut([string]$Folder, [string]$Python) {
  $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $Folder "CEM_AutocadMCP.lnk"))
  $link.TargetPath = $Python
  $link.Arguments = "-P -m autocad_mcp --transport connector"
  $link.WorkingDirectory = [Environment]::GetFolderPath("UserProfile")
  $link.Description = "CEM_AutocadMCP: une los AutoCAD de este equipo al servicio"
  $link.WindowStyle = 7  # minimized: what the person must see comes up in a dialog
  $link.Save()
  Write-Host "Shortcut: $($link.FullName)" -ForegroundColor Green
}
# <<< shortcut
New-CemConnectorShortcut -Folder ([Environment]::GetFolderPath("Programs")) -Python $venvPy

# 6. The button that opens that shortcut, in AutoCAD's ribbon (plugin/): built here, and put where AutoCAD looks for what it
# loads as it starts. Without it the shortcut does the same, so a failure is said and the setup goes on.
# >>> button
function Install-CemButton([string]$Plugin, [string]$Bundle, [string]$Dotnet) {
  try {
    if (-not $Dotnet) { throw "the .NET 10 SDK is missing (winget install Microsoft.DotNet.SDK.10)" }
    $project = Join-Path $Plugin "CEM_AutocadMCP.Button"
    & $Dotnet build (Join-Path $project "CEM_AutocadMCP.Button.csproj") -c Release -nodeReuse:false --nologo -v quiet | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "the button could not be built" }
    foreach ($framework in "net48", "net8.0-windows", "net10.0-windows") {
      $folder = Join-Path $Bundle "Contents\$framework"
      New-Item -ItemType Directory -Force $folder | Out-Null
      Copy-Item -LiteralPath (Join-Path $project "bin\Release\$framework\CEM_AutocadMCP.Button.dll") -Destination $folder -Force
    }
    Copy-Item -LiteralPath (Join-Path $Plugin "PackageContents.xml") -Destination $Bundle -Force  # last: it names the others
    Write-Host "Button: $Bundle (start AutoCAD again to see it)" -ForegroundColor Green
  } catch {
    Write-Host "The setup goes on without the button: $_" -ForegroundColor Yellow
    Write-Host "CEM_AutocadMCP in the Start menu does the same. For the button, close AutoCAD and Civil 3D, then re-run." -ForegroundColor Yellow
  }
}
# <<< button
Install-CemButton -Plugin (Join-Path $repo "plugin") -Bundle (Join-Path $env:APPDATA "Autodesk\ApplicationPlugins\CEM_AutocadMCP.bundle") `
  -Dotnet (Get-Command dotnet -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source

# 7. Register in Claude desktop config (Store and classic installs): what changes first, then the change, with a copy of
# each file beside it (autocad_mcp/client_config.py)
# Cemengal: since 2026-10-20 the Store (MSIX) app keeps its data in %LOCALAPPDATA%\Claude-Data\claude_<id>\;
# Packages\Claude_<id>\LocalCache\Roaming\Claude then holds only a .user-data-left marker.
# >>> configs
function Get-ClaudeConfigs([string]$LocalAppData, [string]$AppData) {
  $configs = @(Get-ChildItem (Join-Path $LocalAppData "Claude-Data") -Directory -ErrorAction SilentlyContinue |
    ForEach-Object { Join-Path $_.FullName "claude_desktop_config.json" })
  $configs += @(Get-ChildItem (Join-Path $LocalAppData "Packages") -Directory -Filter "Claude*" -ErrorAction SilentlyContinue |
    ForEach-Object { Join-Path $_.FullName "LocalCache\Roaming\Claude\claude_desktop_config.json" })
  $classic = Join-Path $AppData "Claude\claude_desktop_config.json"
  $existing = @(@($configs) + $classic | Where-Object { Test-Path $_ })
  if ($existing.Count -eq 0) { $existing = @($classic) }
  $existing
}
# <<< configs
$existing = @(Get-ClaudeConfigs -LocalAppData $env:LOCALAPPDATA -AppData $env:APPDATA)
Write-Host "== Claude desktop: what will change" -ForegroundColor Cyan
foreach ($cfg in $existing) {
  & $venvPy -P -m autocad_mcp.client_config $cfg $venvPy | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "Could not read $cfg" }
}
if ($Yes -or (Read-Host "Change it? (s/n)") -match '^[sSyY]') {
  foreach ($cfg in $existing) {
    & $venvPy -P -m autocad_mcp.client_config $cfg $venvPy --write | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Could not write ${cfg}: it is as it was" }
  }
} else { Write-Host "Claude desktop was left as it is." -ForegroundColor Yellow }
Write-Host ""
Write-Host "Done. Fully quit Claude (tray icon -> Quit) and reopen it." -ForegroundColor Green
Stop-Transcript | Out-Null
