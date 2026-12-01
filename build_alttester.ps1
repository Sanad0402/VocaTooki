<#
.SYNOPSIS
    AltTester-instrumented Voca Tooki builds (Android APK + WebGL) from a clean commit,
    under C:\Work\AltTester Builds\<Platform>\<version>_<sha>\ (one folder per platform build).

.DESCRIPTION
    Each platform builds in its OWN dedicated worktree (Unity cannot open one project
    twice), never in the dev checkout, and the worktree is reset after the build. So the
    AltTester instrumentation exists only in the build output: it can never be committed
    and never reaches a store build.

    Per platform (the same steps the proven WebGL build runs):
      1. Sync the worktree to -Commit (default origin/master) + submodules; every Git LFS
         file must be real content.
      2. Overlay the dev checkout's AltTester SDK (2.4.1 = AltTester Desktop) when the
         commit has an older one; rename its WebSocket.jslib (collides with NativeWebSocket).
      3. Unity batch mode with the platform's AutomationTools build method:
           WebGL   -> AltTesterWebGLBuild   (team VocaBuild, PackAddressabels)
           Android -> AltTesterAndroidBuild (APK, debug keystore, PackAddressabels: every
                      bundle inside the APK, nothing from S3)
      4. Verify the output; reset the worktree (Library kept, so later builds are fast).

    Output layout (since 01/12/2026: only the player and its build-info.json per folder):
      C:\Work\AltTester Builds\WebGL\<version>_<sha>\     index.html, Build\, StreamingAssets\, build-info.json
      C:\Work\AltTester Builds\Android\<version>_<sha>\   VocaTooki-AltTester_<ver>_<code>.apk, build-info.json
      C:\Work\AltTester Builds\logs\                      <Platform>_<version>_<sha>.log (Unity), console_*.log
      C:\Work\AltTester Builds\latest_<platform>.txt      -> newest OK build folder of that platform
    A rebuild of the same commit replaces its folder (time suffix only if the old one is in use).

    iOS: not built (no Mac - a Windows Unity can only export an Xcode project).

    One-time setup (done 2026-11-30):
      git worktree add --detach C:\Work\voca_tooki_build         origin/master   (WebGL,   Library warm)
      git worktree add --detach C:\Work\voca_tooki_build_android origin/master   (Android, Library seeded from dev)

.EXAMPLE
    .\build_alttester.ps1                          # Android + WebGL in parallel
    .\build_alttester.ps1 -Platforms webgl
    .\build_alttester.ps1 -Platforms android -KeepAddressablesCache
    .\build_alttester.ps1 -Commit origin/some-branch
#>
[CmdletBinding()]
param(
    # android | webgl (validated below: PowerShell 5.1's [ValidateSet] rejects a [string[]] default)
    [string[]]$Platforms = @('android', 'webgl'),
    [string]$Commit = 'origin/master',
    [string]$DevProject = 'C:\Work\voca_tooki',
    [string]$OutputRoot = 'C:\Work\AltTester Builds',
    [string]$BitbucketUser = 'SanadAwisat',
    [switch]$NoSync,
    [switch]$KeepWorktree,
    # Reuse the Addressables build cache (content-hashed: changed assets are still rebuilt).
    # Default: wipe it and rebuild every bundle.
    [switch]$KeepAddressablesCache,
    # Default is one platform after another: two batch Editors on this machine froze
    # together right after asset import, twice (2026-11-30, even 45 s apart).
    # -Parallel builds side by side (only if that is proven to work here).
    [switch]$Parallel
)
$Sequential = -not $Parallel

$ErrorActionPreference = 'Stop'
# Any failure must be LOUD and non-zero: a run of this script once ended silently with
# exit 0 after a .Substring on a one-character string (2026-11-30).
trap {
    Write-Host "FATAL: $_" -ForegroundColor Red
    Write-Host $_.ScriptStackTrace -ForegroundColor DarkGray
    exit 1
}
$env:GIT_TERMINAL_PROMPT = '0'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
# "-Platforms webgl,android" arrives as ONE string through `powershell -File` (the panel's
# Builds tab and build_alttester.bat start it that way): split on commas first.
$Platforms = @($Platforms | ForEach-Object { "$_" -split ',' } | ForEach-Object { "$_".Trim().ToLower() } | Where-Object { $_ })
$bad = @($Platforms | Where-Object { $_ -notin @('android', 'webgl') })
if ($bad.Count) { throw "Unknown platform(s): $($bad -join ', '). Use android, webgl." }
if (-not $Platforms.Count) { throw 'No platform given.' }

$PlatformSpecs = @{
    webgl   = @{ Name = 'WebGL';   Worktree = 'C:\Work\voca_tooki_build';         Target = 'WebGL'
                 Method = 'AutomationTools.AltTesterWebGLBuild.Build';   Helper = 'AltTesterWebGLBuild.cs' }
    android = @{ Name = 'Android'; Worktree = 'C:\Work\voca_tooki_build_android'; Target = 'Android'
                 Method = 'AutomationTools.AltTesterAndroidBuild.Build'; Helper = 'AltTesterAndroidBuild.cs' }
}
$submodules = [ordered]@{
    'Assets/gameinfra'                 = 'gameinfra'
    'Assets/voca_tooki_infra'          = 'voca_tooki_infra'
    'Assets/ExternalModules/Audiobook' = 'audiobook'
    'Assets/ExternalModules/drawin'    = 'drawin'
}

# Windows PowerShell 5.1 turns a native command's stderr into a terminating error under
# 'Stop'; native calls run under 'Continue' and are judged by exit code. (git.exe, never a
# bare `git`: a function named Git would recurse - names are case-insensitive.)
function Invoke-Git {
    param([string]$Repo)
    $ErrorActionPreference = 'Continue'
    $a = $args
    & git.exe -C $Repo @a
    if ($LASTEXITCODE) { throw "git -C $Repo $a failed ($LASTEXITCODE)" }
}
function Step([string]$text) { Write-Host "`n== $text" -ForegroundColor Cyan }

# A build stopped mid-sync (panel Stop, killed script) leaves index.lock behind and the
# next sync dies with "Another git process seems to be running" (2026-12-01 11:35). A lock
# older than two minutes with no git.exe alive is debris, not a running git: remove it.
function Clear-StaleGitLock([string]$Repo) {
    $ErrorActionPreference = 'Continue'
    $gitDir = (& git.exe -C $Repo rev-parse --git-dir 2>$null)
    $ErrorActionPreference = 'Stop'
    if (-not $gitDir) { return }
    if (-not [IO.Path]::IsPathRooted($gitDir)) { $gitDir = Join-Path $Repo $gitDir }
    $lock = Join-Path $gitDir 'index.lock'
    if (-not (Test-Path $lock)) { return }
    $age = (Get-Date) - (Get-Item $lock).LastWriteTime
    if ($age.TotalMinutes -lt 2) { return }
    if (Get-Process git, git-lfs -ErrorAction SilentlyContinue) { return }
    Write-Host "  removing stale $lock (from $((Get-Item $lock).LastWriteTime), no git running)" -ForegroundColor Yellow
    Remove-Item $lock -Force
}

function Reset-Worktree([string]$Worktree) {
    Clear-StaleGitLock $Worktree
    Invoke-Git $Worktree reset --hard --quiet
    Invoke-Git $Worktree clean -fd --quiet
    foreach ($sub in $submodules.Keys) {
        $p = Join-Path $Worktree $sub
        if (Test-Path (Join-Path $p '.git')) { Clear-StaleGitLock $p; Invoke-Git $p reset --hard --quiet; Invoke-Git $p clean -fd --quiet }
    }
}

function Get-MissingLfs([string]$Repo) {
    # Only what Unity builds: Assets/ and Packages/ (a submodule's root IS inside Assets/).
    # The main repo's content/*/dailies/dictionary.txt are LFS pointers in a fresh
    # checkout and are not part of any player - they used to fail this gate.
    $ErrorActionPreference = 'Continue'
    $inAssets = ($Repo -like '*\Assets\*')
    @(& git.exe -C $Repo lfs ls-files | Where-Object {
        $parts = $_ -split '\s+', 3
        $parts[1] -eq '-' -and ($inAssets -or $parts[2] -like 'Assets/*' -or $parts[2] -like 'Packages/*')
    })
}

function Assert-BuildWorktree([string]$Worktree) {
    if (-not (Test-Path (Join-Path $Worktree 'ProjectSettings\ProjectVersion.txt'))) {
        throw "$Worktree is not a Unity project worktree. One-time: git -C $DevProject worktree add --detach $Worktree origin/master"
    }
    $gitDir = (Invoke-Git $Worktree rev-parse --path-format=absolute --git-dir).Trim()
    $commonDir = (Invoke-Git $Worktree rev-parse --path-format=absolute --git-common-dir).Trim()
    if ($gitDir -eq $commonDir) { throw "$Worktree is a main checkout, not a dedicated build worktree. Never build in a dev checkout." }
    $open = Get-CimInstance Win32_Process -Filter "Name='Unity.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Replace('/', '\') -like "*$($Worktree.TrimEnd('\'))*" }
    if ($open) { throw "Unity has $Worktree open (PID $($open.ProcessId -join ', ')). Close it first." }
}

function Sync-Worktree([string]$Worktree) {
    Step "Sync $Worktree to $Commit"
    Reset-Worktree $Worktree
    Invoke-Git $Worktree fetch --quiet origin
    Invoke-Git $Worktree checkout --quiet --detach $Commit
    foreach ($sub in $submodules.Keys) {
        $p = Join-Path $Worktree $sub
        if (Test-Path (Join-Path $p '.git')) {
            Invoke-Git $p remote set-url origin "https://$BitbucketUser@bitbucket.org/forqan/$($submodules[$sub]).git"
        }
    }
    $overrides = foreach ($sub in $submodules.Keys) { '-c'; "submodule.$sub.url=https://$BitbucketUser@bitbucket.org/forqan/$($submodules[$sub]).git" }
    Invoke-Git $Worktree @overrides submodule update --init --force
    Step "Git LFS: download every real file ($Worktree)"
    foreach ($repo in @($Worktree) + ($submodules.Keys | ForEach-Object { Join-Path $Worktree $_ })) {
        Write-Host "  lfs pull $repo"
        Invoke-Git $repo lfs pull origin
    }
}

function Assert-LfsComplete([string]$Worktree) {
    $missing = @(@($Worktree) + ($submodules.Keys | ForEach-Object { Join-Path $Worktree $_ }) | ForEach-Object { Get-MissingLfs $_ })
    if ($missing.Count) {
        $missing | Select-Object -First 10 | ForEach-Object { Write-Host "  $_" }
        throw "$($missing.Count) LFS files are still pointers in $Worktree. Unity would build broken assets."
    }
    Write-Host "All LFS files are real content ($Worktree)."
}

function Install-Sdk([string]$Worktree, [string]$Helper) {
    Step "AltTester SDK ($Worktree)"
    $sdkRel = 'Assets\gameinfra\AltTester'
    $devSdk = (Get-Content (Join-Path $DevProject "$sdkRel\package.json") -Raw | ConvertFrom-Json).version
    $wtSdk = (Get-Content (Join-Path $Worktree "$sdkRel\package.json") -Raw | ConvertFrom-Json).version
    if ($devSdk -ne $wtSdk) {
        Write-Host "Commit has SDK $wtSdk, dev checkout runs $devSdk (matches AltTester Desktop): overlaying $devSdk"
        robocopy (Join-Path $DevProject $sdkRel) (Join-Path $Worktree $sdkRel) /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "robocopy of the SDK failed ($LASTEXITCODE)" }
        foreach ($f in 'Assets\Prefabs\AltTester\AltTesterPrefab.prefab', 'Assets\Plugins\AltTester\AltTesterEditorSettings.asset') {
            Copy-Item (Join-Path $DevProject $f) (Join-Path $Worktree $f) -Force
        }
        foreach ($old in 'Assets\AltTester', 'Assets\AltTester.meta') {
            $p = Join-Path $Worktree $old
            if (Test-Path $p) { Remove-Item $p -Recurse -Force }
        }
    } else { Write-Host "SDK $wtSdk (same as the dev checkout)" }

    # SDK 2.4.x WebSocket.jslib collides with com.endel.nativewebsocket's: restore the 2.3.x name.
    $altJslib = Join-Path $Worktree "$sdkRel\Runtime\Communication\Plugins\WebSocket.jslib"
    if (Test-Path $altJslib) {
        Move-Item $altJslib ($altJslib -replace 'WebSocket\.jslib$', 'AltWebSocket.jslib') -Force
        Move-Item "$altJslib.meta" ($altJslib -replace 'WebSocket\.jslib$', 'AltWebSocket.jslib.meta') -Force
        Write-Host 'Renamed AltTester WebSocket.jslib -> AltWebSocket.jslib (clashes with com.endel.nativewebsocket)'
    }
    $helperDir = Join-Path $Worktree 'Assets\Editor\AutomationTools'
    New-Item -ItemType Directory -Force $helperDir | Out-Null
    Copy-Item (Join-Path $here "Scripts\unity\$Helper") $helperDir -Force
    return $devSdk
}

function Install-AndroidLauncherTemplate([string]$Worktree, [string]$UnityExe) {
    # Gradle's release "vital" lint (lintVitalAnalyzeRelease) unpacks the unityLibrary AAR to
    # analyse it. With every Addressables bundle packed into the APK that AAR is ~1.3 GB and
    # the unpack fails ("malformed input off : 98" + StackOverflowError, 2026-12-01), so the
    # APK never gets built. The store .aab never packs the bundles, which is why the team
    # never meets this. Unity's default launcher template only has abortOnError=false, which
    # does NOT skip the vital pass; checkReleaseBuilds=false does. Build worktree only: the
    # reset after the build removes the file.
    $dest = Join-Path $Worktree 'Assets\Plugins\Android\launcherTemplate.gradle'
    $src = Join-Path (Split-Path $UnityExe) 'Data\PlaybackEngines\AndroidPlayer\Tools\GradleTemplates\launcherTemplate.gradle'
    if (-not (Test-Path $dest)) { Copy-Item $src $dest }
    $text = Get-Content $dest -Raw
    if ($text -notmatch 'checkReleaseBuilds') {
        if ($text -match 'lintOptions\s*\{') {
            $text = $text -replace 'lintOptions\s*\{', "lintOptions {`n        checkReleaseBuilds false"
        } else {
            $text = $text -replace '(?m)^(android\s*\{)', "`$1`n    lintOptions {`n        checkReleaseBuilds false`n        abortOnError false`n    }"
        }
        Set-Content $dest $text -NoNewline
    }
    Write-Host 'Android launcher Gradle template: release lint off (the packed-Addressables AAR breaks lint)'
}

function Complete-Output([string]$Name, [string]$Dir) {
    # Only the player stays in the build folder (asked 01/12/2026). VocaBuild writes
    # the WebGL player into a WebGL\ subfolder: lift it up. Unity's Burst debug folder
    # and the Addressables state file are build debris.
    if ($Name -eq 'WebGL') {
        $inner = Join-Path $Dir 'WebGL'
        if ((Test-Path (Join-Path $inner 'index.html')) -and -not (Test-Path (Join-Path $Dir 'index.html'))) {
            Get-ChildItem $inner -Force | Move-Item -Destination $Dir -Force
            Remove-Item $inner -Recurse -Force
        }
    }
    Get-ChildItem $Dir -Directory -Filter '*_BurstDebugInformation_DoNotShip' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    Remove-Item (Join-Path $Dir 'addressables_content_state.bin') -Force -ErrorAction SilentlyContinue
}

function Test-WebGLOutput([string]$Dir) {
    $player = if (Test-Path (Join-Path $Dir 'index.html')) { $Dir } else { Join-Path $Dir 'WebGL' }
    $problems = @()
    if (-not (Test-Path (Join-Path $player 'index.html'))) { $problems += 'WebGL\index.html missing' }
    $aa = Join-Path $player 'StreamingAssets\aa'
    if (-not (Get-ChildItem $aa -Filter 'catalog*.json' -ErrorAction SilentlyContinue)) { $problems += 'Addressables catalog missing' }
    $bundles = @(Get-ChildItem $aa -Recurse -Filter '*.bundle' -ErrorAction SilentlyContinue)
    if ($bundles.Count -eq 0) { $problems += 'no Addressables bundles' }
    if (-not ($bundles | Where-Object { $_.Name -like 'audiobook*' })) { $problems += 'no Audiobook bundles' }
    $sizeMb = if (Test-Path $player) { [math]::Round((Get-ChildItem $player -Recurse | Measure-Object Length -Sum).Sum / 1MB) } else { 0 }
    return @{ Problems = $problems; Summary = "$($bundles.Count) bundles, $sizeMb MB"; Artifact = $player }
}

function Test-AndroidOutput([string]$Dir) {
    $apk = Get-ChildItem $Dir -Filter '*.apk' -ErrorAction SilentlyContinue | Select-Object -First 1
    $problems = @()
    if (-not $apk) { $problems += 'no .apk produced' }
    elseif ($apk.Length -lt 200MB) { $problems += "APK is only $([math]::Round($apk.Length / 1MB)) MB - the Addressables were not packed in" }
    $sizeMb = if ($apk) { [math]::Round($apk.Length / 1MB) } else { 0 }
    return @{ Problems = $problems; Summary = "APK $sizeMb MB"; Artifact = ($(if ($apk) { $apk.FullName } else { '' })) }
}

# ------------------------------------------------------------------ prepare every worktree (serial: git/LFS/network)
$plan = @()
foreach ($key in $Platforms) {
    $p = $PlatformSpecs[$key]
    Assert-BuildWorktree $p.Worktree
    if (-not $NoSync) { Sync-Worktree $p.Worktree }
    Assert-LfsComplete $p.Worktree
    $sdk = Install-Sdk $p.Worktree $p.Helper
    $sha = (Invoke-Git $p.Worktree rev-parse HEAD).Trim()
    $version = ((Get-Content (Join-Path $p.Worktree 'ProjectSettings\ProjectVersion.txt') -TotalCount 1) -split ':\s*')[1].Trim()
    $unity = @("C:\Work\Unity\Editor\$version\Editor\Unity.exe", "C:\Program Files\Unity\Hub\Editor\$version\Editor\Unity.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $unity) { throw "Unity $version is not installed." }
    if ($key -eq 'android') { Install-AndroidLauncherTemplate $p.Worktree $unity }
    $appVersion = ((Select-String -Path (Join-Path $p.Worktree 'ProjectSettings\ProjectSettings.asset') -Pattern '^\s*bundleVersion:\s*(\S+)').Matches[0].Groups[1].Value)
    $plan += @{ Key = $key; Spec = $p; Sha = $sha; Unity = $unity; AppVersion = $appVersion; Sdk = $sdk }
}
# @(): with one distinct value Select-Object -Unique hands back a bare string, and
# indexing a string gives its first CHARACTER (then .Substring(0, 9) blows up).
$shas = @($plan | ForEach-Object { $_.Sha } | Select-Object -Unique)
if ($shas.Count -ne 1) { throw "The worktrees are on different commits ($($shas -join ', ')); sync them (drop -NoSync)." }
$sha = [string]$shas[0]; $appVersion = $plan[0].AppVersion
$buildName = "$($appVersion)_$($sha.Substring(0, 9))"
$logDir = Join-Path $OutputRoot 'logs'
New-Item -ItemType Directory -Force $logDir | Out-Null

# ------------------------------------------------------------------ build (parallel jobs)
Step "Building $($Platforms -join ' + ') : $appVersion ($($sha.Substring(0, 9))) + AltTester SDK $($plan[0].Sdk) -> $OutputRoot\<Platform>\$buildName"
$jobs = @()
foreach ($item in $plan) {
    $p = $item.Spec
    # One folder per platform, named after the build: <root>\<Platform>\<version>_<sha>
    # (asked 01/12/2026). A rebuild of the same commit replaces it; if the old one is
    # in use (served to a run), the new one gets a time suffix instead.
    $outDir = Join-Path (Join-Path $OutputRoot $p.Name) $buildName
    if (Test-Path $outDir) {
        try { Remove-Item $outDir -Recurse -Force -ErrorAction Stop; Write-Host "[$($p.Name)] replacing the earlier build of $buildName" }
        catch { $outDir = "$outDir`_$(Get-Date -Format 'yyyyMMdd-HHmm')"; Write-Host "[$($p.Name)] the earlier build is in use; building to $outDir" }
    }
    New-Item -ItemType Directory -Force $outDir | Out-Null
    Write-Host "[$($p.Name)] submodules:"
    Invoke-Git $p.Worktree submodule status --recursive | ForEach-Object { Write-Host "    $_" }
    $log = Join-Path $logDir "$($p.Name)_$(Split-Path $outDir -Leaf).log"
    $unityArgs = @('-batchmode', '-accept-apiupdate', '-projectPath', "`"$($p.Worktree)`"", '-buildTarget', $p.Target,
                   '-executeMethod', $p.Method, '-platform', $p.Target, '-appVersion', $appVersion,
                   '-outputDir', "`"$outDir`"", '-commit', $sha, '-logFile', "`"$log`"")
    if ($KeepAddressablesCache) { $unityArgs += '-altKeepAddressablesCache' }
    Write-Host "[$($p.Name)] log -> $log"
    if ($jobs.Count -and -not $Sequential) {
        # Two Editors started in the same second both froze (0 CPU) at script compilation
        # on 2026-11-30 - their ILPP/Bee helpers started 40s apart and one never worked.
        Write-Host '  (staggering the next Unity start by 45s)'
        Start-Sleep -Seconds 45
    }
    # Unity is started DIRECTLY, never inside a PowerShell background job: a job host hands
    # its children redirected standard handles that nothing drains, and the Editor's compile
    # helpers then block on a full pipe - every build launched through Start-Job froze at
    # the second domain reload with 0 CPU (2026-11-30/12-01), direct launches never did.
    $started = Get-Date
    $proc = Start-Process -FilePath $item.Unity -ArgumentList $unityArgs -PassThru -NoNewWindow
    $null = $proc.Handle   # cache the handle, or .ExitCode is empty after WaitForExit (PS 5.1 quirk)
    $jobs += @{ Item = $item; Proc = $proc; Started = $started; OutDir = $outDir; Log = $log }
    if ($Sequential) {
        $proc.WaitForExit()
        # Publish this platform now, not after the next one: the panel's build picker and
        # latest_<platform>.txt should not wait for WebGL while Android is already usable.
        if ($proc.ExitCode -eq 0) {
            Complete-Output $p.Name $outDir
            $early = if ($p.Name -eq 'WebGL') { Test-WebGLOutput $outDir } else { Test-AndroidOutput $outDir }
            if (-not $early.Problems.Count) {
                Set-Content (Join-Path $OutputRoot "latest_$($p.Name.ToLower()).txt") $outDir
                Write-Host ("[{0}] ready: {1} -> {2}" -f $p.Name, $early.Summary, $early.Artifact) -ForegroundColor Green
            }
        }
    }
}
while ($jobs | Where-Object { -not $_.Proc.HasExited }) {
    Start-Sleep -Seconds 30
    foreach ($j in $jobs) {
        $last = Select-String -Path $j.Log -Pattern '\[(AltTesterWebGLBuild|AltTesterAndroidBuild|VocaBuild)\]' -ErrorAction SilentlyContinue | Select-Object -Last 1
        if ($last) { Write-Host ("  [{0}] {1}" -f $j.Item.Spec.Name, $last.Line.Trim()) }
    }
}

# ------------------------------------------------------------------ collect, verify, reset
$results = @()
foreach ($j in $jobs) {
    $p = $j.Item.Spec
    $j.Proc.WaitForExit()
    $r = [pscustomobject]@{ ExitCode = $j.Proc.ExitCode; Seconds = [int]((Get-Date) - $j.Started).TotalSeconds }
    Select-String -Path $j.Log -Pattern '\[(AltTesterWebGLBuild|AltTesterAndroidBuild|VocaBuild)\]' -ErrorAction SilentlyContinue |
        ForEach-Object { Write-Host "  [$($p.Name)] $($_.Line.Trim())" }
    if (-not $KeepWorktree) { Reset-Worktree $p.Worktree }

    $ok = ($r.ExitCode -eq 0)
    $check = @{ Problems = @(); Summary = ''; Artifact = '' }
    if ($ok) {
        Complete-Output $p.Name $j.OutDir
        $check = if ($p.Name -eq 'WebGL') { Test-WebGLOutput $j.OutDir } else { Test-AndroidOutput $j.OutDir }
        if ($check.Problems.Count) { $ok = $false }
    } else {
        Select-String -Path $j.Log -Pattern 'error CS|Exception|FAILED|Build Failed|colliding' -ErrorAction SilentlyContinue |
            Select-Object -Last 15 | ForEach-Object { Write-Host "  [$($p.Name)] $($_.Line.Trim())" -ForegroundColor Red }
    }
    $elapsed = [timespan]::FromSeconds([int]$r.Seconds)
    $results += [ordered]@{ platform = $p.Name; ok = $ok; exitCode = $r.ExitCode; seconds = [int]$r.Seconds
                            summary = $check.Summary; problems = @($check.Problems); artifact = $check.Artifact
                            output = $j.OutDir; log = $j.Log }
    if ($ok) {
        Write-Host ("[{0}] OK in {1:hh\:mm\:ss}: {2} -> {3}" -f $p.Name, $elapsed, $check.Summary, $check.Artifact) -ForegroundColor Green
        Set-Content (Join-Path $OutputRoot "latest_$($p.Name.ToLower()).txt") $j.OutDir
    } else {
        Write-Host ("[{0}] FAILED (exit {1}) after {2:hh\:mm\:ss}: {3}  Log: {4}" -f $p.Name, $r.ExitCode, $elapsed, ($check.Problems -join '; '), $j.Log) -ForegroundColor Red
    }
}
$failed = @($results | Where-Object { -not $_.ok })
Write-Host ''
foreach ($r in $results) { if ($r.ok) { Write-Host "Build folder: $($r.output)" } }
if ($failed.Count) { throw "$($failed.Count) platform build(s) failed: $(($failed | ForEach-Object { $_.platform }) -join ', ')" }
Write-Host 'All requested platforms built.' -ForegroundColor Green
