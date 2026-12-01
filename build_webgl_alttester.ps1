<#
.SYNOPSIS
    AltTester-instrumented Voca Tooki WebGL build from a clean commit, with every
    Addressables bundle rebuilt.

.DESCRIPTION
    Runs in a DEDICATED build worktree (default C:\Work\voca_tooki_build), never in your
    dev checkout, and resets that worktree after the build. So the AltTester
    instrumentation exists only in this build's output. It can never be committed and
    never reaches a store build.

    1. Syncs the worktree to -Commit (default origin/master) plus its submodules, and
       makes sure every Git LFS file is real content (not a pointer).
    2. Overlays the AltTester SDK your dev checkout runs (e.g. 2.4.1, which matches
       AltTester Desktop) when the commit still has an older one.
    3. Unity batch mode: AutomationTools.AltTesterWebGLBuild adds ALTTESTER + the project's
       AltTesterPrefab, cleans the Addressables output and build cache, then runs the team's
       VocaBuild (PackAddressabels profile, Addressables, player, build-info.json).
    4. Checks the output: index.html, the Addressables catalog, the bundles of every group.
    5. Resets the worktree. Library/ is kept so the next build only reimports changes.

    One-time setup (done 2026-11-30): git worktree add --detach C:\Work\voca_tooki_build origin/master

.EXAMPLE
    .\build_webgl_alttester.ps1
    .\build_webgl_alttester.ps1 -Commit origin/some-branch
    .\build_webgl_alttester.ps1 -NoSync          # build the worktree exactly as it is
#>
[CmdletBinding()]
param(
    [string]$Commit = 'origin/master',
    [string]$Worktree = 'C:\Work\voca_tooki_build',
    [string]$DevProject = 'C:\Work\voca_tooki',
    [string]$OutputRoot = 'C:\Work\builds\alttester\webgl',
    [string]$BitbucketUser = 'SanadAwisat',
    [switch]$NoSync,
    [switch]$KeepWorktree,
    # Reuse the Addressables build cache (content-hashed: changed assets are still rebuilt).
    # Default: wipe it and rebuild every bundle (~14 min on 2026-11-30).
    [switch]$KeepAddressablesCache
)

$ErrorActionPreference = 'Stop'
$env:GIT_TERMINAL_PROMPT = '0'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$submodules = [ordered]@{
    'Assets/gameinfra'                 = 'gameinfra'
    'Assets/voca_tooki_infra'          = 'voca_tooki_infra'
    'Assets/ExternalModules/Audiobook' = 'audiobook'
    'Assets/ExternalModules/drawin'    = 'drawin'
}

# Windows PowerShell 5.1 turns a native command's stderr (git progress, LFS) into a
# terminating error under 'Stop'; native calls run under 'Continue' and are judged by exit code.
function Invoke-Git {
    param([string]$Repo)
    $ErrorActionPreference = 'Continue'
    $a = $args
    & git.exe -C $Repo @a
    if ($LASTEXITCODE) { throw "git -C $Repo $a failed ($LASTEXITCODE)" }
}
function Step([string]$text) { Write-Host "`n== $text" -ForegroundColor Cyan }

function Reset-Worktree {
    Invoke-Git $Worktree reset --hard --quiet
    Invoke-Git $Worktree clean -fd --quiet
    foreach ($sub in $submodules.Keys) {
        $p = Join-Path $Worktree $sub
        if (Test-Path (Join-Path $p '.git')) { Invoke-Git $p reset --hard --quiet; Invoke-Git $p clean -fd --quiet }
    }
}

function Get-MissingLfs([string]$Repo) {
    # 2nd column '-' = the file on disk is not the LFS object (a pointer or a missing download).
    $ErrorActionPreference = 'Continue'
    @(& git.exe -C $Repo lfs ls-files | Where-Object { ($_ -split '\s+')[1] -eq '-' })
}

# ------------------------------------------------------------------ preconditions
$gitDir = (Invoke-Git $Worktree rev-parse --path-format=absolute --git-dir).Trim()
$commonDir = (Invoke-Git $Worktree rev-parse --path-format=absolute --git-common-dir).Trim()
if ($gitDir -eq $commonDir) { throw "$Worktree is a main checkout, not a dedicated build worktree. Never build in a dev checkout." }

$open = Get-CimInstance Win32_Process -Filter "Name='Unity.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine.Replace('/', '\') -like "*$($Worktree.TrimEnd('\'))*" }
if ($open) { throw "Unity has $Worktree open (PID $($open.ProcessId -join ', ')). Close it first." }

$version = ((Get-Content (Join-Path $Worktree 'ProjectSettings\ProjectVersion.txt') -TotalCount 1) -split ':\s*')[1].Trim()
$unity = @("C:\Work\Unity\Editor\$version\Editor\Unity.exe", "C:\Program Files\Unity\Hub\Editor\$version\Editor\Unity.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $unity) { throw "Unity $version is not installed." }

# ------------------------------------------------------------------ 1. sync
if (-not $NoSync) {
    Step "Sync $Worktree to $Commit"
    Reset-Worktree
    Invoke-Git $Worktree fetch --quiet origin
    Invoke-Git $Worktree checkout --quiet --detach $Commit
    foreach ($sub in $submodules.Keys) {
        $p = Join-Path $Worktree $sub
        if (Test-Path (Join-Path $p '.git')) {
            # The worktree's own copy of the submodule repo; .gitmodules names another user.
            Invoke-Git $p remote set-url origin "https://$BitbucketUser@bitbucket.org/forqan/$($submodules[$sub]).git"
        }
    }
    $overrides = foreach ($sub in $submodules.Keys) { '-c'; "submodule.$sub.url=https://$BitbucketUser@bitbucket.org/forqan/$($submodules[$sub]).git" }
    Invoke-Git $Worktree @overrides submodule update --init --force

    Step 'Git LFS: download every real file'
    foreach ($repo in @($Worktree) + ($submodules.Keys | ForEach-Object { Join-Path $Worktree $_ })) {
        Write-Host "  lfs pull $repo"
        Invoke-Git $repo lfs pull origin
    }
}
$missing = @(@($Worktree) + ($submodules.Keys | ForEach-Object { Join-Path $Worktree $_ }) | ForEach-Object { Get-MissingLfs $_ })
if ($missing.Count) {
    $missing | Select-Object -First 10 | ForEach-Object { Write-Host "  $_" }
    throw "$($missing.Count) LFS files are still pointers. Unity would build broken assets."
}
Write-Host 'All LFS files are real content.'
$sha = (Invoke-Git $Worktree rev-parse HEAD).Trim()

# ------------------------------------------------------------------ 2. AltTester SDK + build helper
Step 'AltTester SDK'
$sdkRel = 'Assets\gameinfra\AltTester'
$devSdk = (Get-Content (Join-Path $DevProject "$sdkRel\package.json") -Raw | ConvertFrom-Json).version
$wtSdk = (Get-Content (Join-Path $Worktree "$sdkRel\package.json") -Raw | ConvertFrom-Json).version
if ($devSdk -ne $wtSdk) {
    Write-Host "Commit has SDK $wtSdk, dev checkout runs $devSdk (matches AltTester Desktop): overlaying $devSdk"
    robocopy (Join-Path $DevProject $sdkRel) (Join-Path $Worktree $sdkRel) /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy of the SDK failed ($LASTEXITCODE)" }
    # 2.4.x re-GUIDed the SDK scripts: the custom prefab + editor settings were remapped in the dev checkout.
    foreach ($f in 'Assets\Prefabs\AltTester\AltTesterPrefab.prefab', 'Assets\Plugins\AltTester\AltTesterEditorSettings.asset') {
        Copy-Item (Join-Path $DevProject $f) (Join-Path $Worktree $f) -Force
    }
    # Old-SDK leftovers (iOS libs) that duplicate files 2.4.x ships under new names.
    foreach ($old in 'Assets\AltTester', 'Assets\AltTester.meta') {
        $p = Join-Path $Worktree $old
        if (Test-Path $p) { Remove-Item $p -Recurse -Force }
    }
} else { Write-Host "SDK $wtSdk (same as the dev checkout)" }

# SDK 2.4.x renamed its WebGL plugin AltWebSocket.jslib -> WebSocket.jslib, the same file
# name as the game's com.endel.nativewebsocket plugin: the player build fails with
# "Plugins colliding with each other". The contents never clash (AltTester* functions,
# $altTesterWebSocketState vs WebSocket* / $webSocketState), so restore the 2.3.x name.
# The .meta moves with it, so the GUID is unchanged.
$altJslib = Join-Path $Worktree "$sdkRel\Runtime\Communication\Plugins\WebSocket.jslib"
if (Test-Path $altJslib) {
    Move-Item $altJslib ($altJslib -replace 'WebSocket\.jslib$', 'AltWebSocket.jslib') -Force
    Move-Item "$altJslib.meta" ($altJslib -replace 'WebSocket\.jslib$', 'AltWebSocket.jslib.meta') -Force
    Write-Host 'Renamed AltTester WebSocket.jslib -> AltWebSocket.jslib (clashes with com.endel.nativewebsocket)'
}

$helperDir = Join-Path $Worktree 'Assets\Editor\AutomationTools'
New-Item -ItemType Directory -Force $helperDir | Out-Null
Copy-Item (Join-Path $here 'Scripts\unity\AltTesterWebGLBuild.cs') $helperDir -Force

# ------------------------------------------------------------------ 3. build
$appVersion = ((Select-String -Path (Join-Path $Worktree 'ProjectSettings\ProjectSettings.asset') -Pattern '^\s*bundleVersion:\s*(\S+)').Matches[0].Groups[1].Value)
$outputDir = Join-Path $OutputRoot "$appVersion\$(Get-Date -Format 'yyyyMMdd-HHmm')_$($sha.Substring(0, 9))"
New-Item -ItemType Directory -Force $outputDir | Out-Null
$log = Join-Path $outputDir 'build.log'
Invoke-Git $Worktree submodule status --recursive | Set-Content (Join-Path $outputDir 'submodules.txt')

Step "Unity $version : WebGL $appVersion ($($sha.Substring(0, 9))) + AltTester SDK $devSdk"
Write-Host "Output: $outputDir"
Write-Host "Log   : $log"
$unityArgs = @(
    '-batchmode', '-accept-apiupdate', '-projectPath', "`"$Worktree`"", '-buildTarget', 'WebGL',
    '-executeMethod', 'AutomationTools.AltTesterWebGLBuild.Build',
    '-platform', 'WebGL', '-appVersion', $appVersion, '-outputDir', "`"$outputDir`"", '-commit', $sha,
    '-logFile', "`"$log`""
)
if ($KeepAddressablesCache) { $unityArgs += '-altKeepAddressablesCache' }
$started = Get-Date
$process = Start-Process -FilePath $unity -ArgumentList $unityArgs -Wait -PassThru -NoNewWindow
$elapsed = (Get-Date) - $started

Select-String -Path $log -Pattern '\[(AltTesterWebGLBuild|VocaBuild)\]' -ErrorAction SilentlyContinue |
    ForEach-Object { Write-Host "  $($_.Line.Trim())" }

if (-not $KeepWorktree) { Step 'Reset the build worktree'; Reset-Worktree }

if ($process.ExitCode -ne 0) {
    Select-String -Path $log -Pattern 'error CS|Exception|FAILED|Build Failed' -ErrorAction SilentlyContinue |
        Select-Object -Last 25 | ForEach-Object { Write-Host "  $($_.Line.Trim())" -ForegroundColor Red }
    throw "Build FAILED (exit $($process.ExitCode)) after $($elapsed.ToString('hh\:mm\:ss')). Log: $log"
}

# ------------------------------------------------------------------ 4. verify the output
Step 'Verify output'
$player = Join-Path $outputDir 'WebGL'
$problems = @()
if (-not (Test-Path (Join-Path $player 'index.html'))) { $problems += 'WebGL\index.html missing' }
$aa = Join-Path $player 'StreamingAssets\aa'
$catalog = Get-ChildItem $aa -Filter 'catalog*.json' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $catalog) { $problems += 'Addressables catalog missing from StreamingAssets\aa' }
$bundles = @(Get-ChildItem $aa -Recurse -Filter '*.bundle' -ErrorAction SilentlyContinue)
if ($bundles.Count -eq 0) { $problems += 'no Addressables bundles in StreamingAssets\aa' }
$audiobook = @($bundles | Where-Object { $_.Name -like 'audiobook*' })
if ($audiobook.Count -eq 0) { $problems += 'no Audiobook bundles' }
if ($problems) { throw "Build output is incomplete: $($problems -join '; ')" }

$sizeMb = [math]::Round((Get-ChildItem $player -Recurse | Measure-Object Length -Sum).Sum / 1MB)
Write-Host ("Build OK in {0:hh\:mm\:ss}: {1} bundles ({2} Audiobook), catalog {3}, {4} MB" -f $elapsed, $bundles.Count, $audiobook.Count, $catalog.Name, $sizeMb) -ForegroundColor Green
Write-Host "Player: $player"
Set-Content (Join-Path $OutputRoot 'latest.txt') $outputDir
