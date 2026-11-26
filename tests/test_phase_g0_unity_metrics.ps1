param(
    [Parameter(Mandatory = $true)]
    [string]$ModelsJson,
    [string]$OutDir = "tmp/PhaseG0_Reports",
    [string]$UnityExe = "C:\Program Files\Unity\Hub\Editor\6000.5.4f1\Editor\Unity.exe"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $UnityExe)) {
    throw "Unity executable not found at '$UnityExe'"
}
if (-not (Test-Path $ModelsJson)) {
    throw "ModelsJson not found at '$ModelsJson'"
}

$repoRoot = (Resolve-Path ".").Path
$templateProj = Join-Path $repoRoot "tmp\PhaseG0_UnityTemplate"
$outAbs = Join-Path $repoRoot $OutDir

Remove-Item -Recurse -Force $templateProj -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path "$templateProj\Assets\Editor" | Out-Null
New-Item -ItemType Directory -Force -Path "$templateProj\Logs" | Out-Null
New-Item -ItemType Directory -Force -Path $outAbs | Out-Null
# Keep a marker file so background tmp GC never prunes the empty report directory during Unity Pass 1
Set-Content -Path (Join-Path $outAbs ".active") -Value "active" -Encoding Ascii

Copy-Item (Join-Path $repoRoot "tests\unity\Falco3DGenAssetPostprocessor.cs") "$templateProj\Assets\Editor\Falco3DGenAssetPostprocessor.cs" -Force
Copy-Item (Join-Path $repoRoot "tests\unity\FalcoPhaseGUnityVerifier.cs") "$templateProj\Assets\Editor\FalcoPhaseGUnityVerifier.cs" -Force

try {
    # Pass 1: Compile Editor scripts ONCE in a pristine template project (zero FBXs)
    Write-Host "[G0 Unity] Pass 1: compiling Editor scripts (AssetPostprocessor + Verifier)..."
    $pass1Log = Join-Path $templateProj "Logs\pass1_compile.log"
    $p1 = Start-Process -FilePath $UnityExe -ArgumentList "-batchmode -projectPath `"$templateProj`" -quit -logFile `"$pass1Log`"" -PassThru -Wait
    if ($p1.ExitCode -ne 0) {
        Copy-Item $pass1Log (Join-Path $outAbs "pass1_compile.log") -Force -ErrorAction SilentlyContinue
        Get-Content $pass1Log -Tail 50
        throw "Unity Pass 1 compile failed with exit code $($p1.ExitCode)"
    }

    $models = Get-Content $ModelsJson -Raw | ConvertFrom-Json
    if ($models -isnot [System.Array]) { $models = @($models) }

    foreach ($m in $models) {
        $name = $m.name
        $fbxSrc = $m.fbx
        $manSrc = $m.manifest
        if (-not (Test-Path $fbxSrc)) { throw "Missing FBX for '$name': $fbxSrc" }
        if (-not (Test-Path $manSrc)) { throw "Missing manifest for '$name': $manSrc" }

        # Clone pristine Pass 1 template per model so Unity AssetDatabase never sees stale deleted-asset state
        $runProj = Join-Path $repoRoot "tmp\PhaseG0_Run_${name}"
        Remove-Item -Recurse -Force $runProj -ErrorAction SilentlyContinue
        robocopy $templateProj $runProj /E /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) {
            throw "robocopy failed for '$name' with exit code $LASTEXITCODE"
        }

        try {
            $modelDir = "$runProj\Assets\M_${name}"
            New-Item -ItemType Directory -Force -Path $modelDir | Out-Null

            $dstFbx = "$modelDir\${name}_unity.fbx"
            $dstMan = "$modelDir\${name}_manifest.json"
            Copy-Item $fbxSrc $dstFbx -Force
            Copy-Item $manSrc $dstMan -Force

            $fbxDir = Split-Path $fbxSrc -Parent
            $fbxStem = [System.IO.Path]::GetFileNameWithoutExtension($fbxSrc) -replace "_unity$", ""
            $texSrc = Join-Path $fbxDir "${fbxStem}_textures"
            if (Test-Path $texSrc) {
                Copy-Item $texSrc "$modelDir\${name}_textures" -Recurse -Force
            }

            Write-Host "[G0 Unity] Pass 2: verifying '$name'..."
            $pass2Log = Join-Path $runProj "Logs\pass2_${name}.log"
            $p2 = Start-Process -FilePath $UnityExe -ArgumentList "-batchmode -projectPath `"$runProj`" -executeMethod Falco3DGen.Editor.FalcoPhaseGUnityVerifier.RunSingle -quit -logFile `"$pass2Log`"" -PassThru -Wait
            if ($p2.ExitCode -ne 0) {
                New-Item -ItemType Directory -Force -Path $outAbs | Out-Null
                if (Test-Path $pass2Log) {
                    Copy-Item $pass2Log (Join-Path $outAbs "pass2_${name}.log") -Force -ErrorAction SilentlyContinue
                    Get-Content $pass2Log -Tail 60
                }
                throw "Unity Pass 2 verify failed for '$name' with exit code $($p2.ExitCode)"
            }

            $reportSrc = Join-Path $runProj "Logs\g0_${name}_unity.json"
            if (-not (Test-Path $reportSrc)) {
                Copy-Item $pass2Log (Join-Path $outAbs "pass2_${name}.log") -Force -ErrorAction SilentlyContinue
                Get-Content $pass2Log -Tail 60
                throw "Missing JSON report for '$name' at $reportSrc"
            }
            $repObj = Get-Content $reportSrc -Raw | ConvertFrom-Json
            if (-not ($repObj.avatarValid -and $repObj.avatarHuman -and $repObj.mappedBones -ge 19 -and $repObj.clipCount -ge 1)) {
                throw "Hard gate failed for '$name': $($repObj | ConvertTo-Json -Compress)"
            }
            Copy-Item $reportSrc (Join-Path $outAbs "g0_${name}.json") -Force
            Write-Host ("  OK {0}: mapped={1}, clips={2}, ForearmTwist={3}deg (delta={4}deg), HandDownUp={5}deg (delta={6}deg), legacy90x={7}deg" -f `
                $name, $repObj.mappedBones, $repObj.clipCount, `
                $repObj.forearmTwistInOut.maxAbsDeg, $repObj.forearmTwistInOut.maxDeltaFromBindDeg, `
                $repObj.handDownUp.maxAbsDeg, $repObj.handDownUp.maxDeltaFromBindDeg, `
                $repObj.legacyBuggedHandDownUp90x.maxAbsDeg)
        }
        finally {
            Remove-Item -Recurse -Force $runProj -ErrorAction SilentlyContinue
        }
    }
}
finally {
    Remove-Item -Recurse -Force $templateProj -ErrorAction SilentlyContinue
}
