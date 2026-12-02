#Requires -Version 7.0
[CmdletBinding()]
param(
    [ValidatePattern('^i-[a-z0-9]+$')][string]$InstanceId = $env:OJ_ECS_INSTANCE_ID,
    [ValidatePattern('^[a-z0-9-]+$')][string]$Region = 'cn-beijing',
    [ValidatePattern('^/opt/[a-zA-Z0-9/_-]+$')][string]$RemoteRoot = '/opt/fastapi-oj',
    [ValidatePattern('^https://[a-zA-Z0-9.-]+(:[0-9]+)?/?$')][string]$PublicOrigin,
    [string]$Revision = 'HEAD',
    [string]$WslDistro = 'Ubuntu'
)

$ErrorActionPreference = 'Stop'
if (!$InstanceId) { throw 'Set OJ_ECS_INSTANCE_ID or pass -InstanceId.' }
$RemoteRoot = $RemoteRoot.TrimEnd('/')
if ($PublicOrigin) { $PublicOrigin = $PublicOrigin.TrimEnd('/') }
$workbench = (Get-Command workbench -CommandType Application).Source
$target = @('--instance-id', $InstanceId, '--region', $Region)
$repo = Split-Path $PSScriptRoot -Parent
$commit = git -C $repo rev-parse --verify --end-of-options "$Revision^{commit}"
if ($LASTEXITCODE -ne 0 -or $commit -notmatch '^[a-f0-9]{40}$') { throw 'Cannot resolve the source commit.' }
$tag = "ecs-$($commit.Substring(0, 7))"

function Invoke-Remote([string]$Script) {
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Script))
    $raw = & $workbench exec @target --timeout 30 --command "printf %s $encoded | base64 -d | bash" --output json
    $exitCode = $LASTEXITCODE
    $result = ($raw -join "`n") | ConvertFrom-Json
    if ($exitCode -ne 0 -or $result.exit_code -ne 0) {
        throw "Workbench command failed. $($result.message) $($result.stderr)"
    }
    return $result.stdout
}

function Send-ReleaseFile([string]$File, [string]$Destination) {
    Invoke-Remote "test ! -e '$Destination'" | Out-Null
    & $workbench upload $File $Destination @target
    if ($LASTEXITCODE -ne 0) { throw "Upload failed for $(Split-Path $File -Leaf)." }
}

function Write-LinuxScript([string]$Path, [string]$Body) {
    [IO.File]::WriteAllText($Path, $Body.Replace("`r`n", "`n"))
}

Write-Host "Preparing $commit on $InstanceId ($Region)"
$remoteDir = (Invoke-Remote "set -eu; test -r '$RemoteRoot/production.env'; mktemp -d '$RemoteRoot/releases/$tag-XXXXXXXX'").Trim()
if (!$remoteDir.StartsWith("$RemoteRoot/releases/$tag-") -or $remoteDir -notmatch '^/opt/[a-zA-Z0-9/_-]+$') { throw 'Invalid release directory.' }
$unit = 'fastapi-oj-' + ($remoteDir.Split('/')[-1])

$tempRoot = Join-Path ([IO.Path]::GetTempPath()) 'fastapi-oj-deploy'
$stage = Join-Path $tempRoot ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage -Force | Out-Null
$localArchive = Join-Path $stage 'images.tar.gz'
$completed = $false
try {
    $sourceArchive = Join-Path $stage 'source.tar'
    git -C $repo archive --format=tar "--output=$sourceArchive" $commit
    if ($LASTEXITCODE -ne 0) { throw 'Source snapshot failed.' }
    Write-LinuxScript (Join-Path $stage 'build.sh') @'
set -euo pipefail
cd "$(dirname "$0")"
mkdir source
tar -xf source.tar -C source
for app in backend frontend; do
  docker build --quiet --platform linux/amd64 --label "org.opencontainers.image.revision=$1" \
    -f "source/deploy/Dockerfile.$app" -t "fastapi-oj-$app:$2" source
done
docker save "fastapi-oj-backend:$2" "fastapi-oj-frontend:$2" | gzip -1 > images.tar.gz
'@
    $linuxStage = (& wsl.exe -d $WslDistro --exec wslpath -u ($stage.Replace('\', '/'))).Trim()
    if ($LASTEXITCODE -ne 0 -or !$linuxStage) { throw 'Cannot find the staging directory in WSL.' }
    & wsl.exe -d $WslDistro --exec bash "$linuxStage/build.sh" $commit $tag
    if ($LASTEXITCODE -ne 0) { throw 'Docker image build failed.' }
    $hash = (Get-FileHash -LiteralPath $localArchive -Algorithm SHA256).Hash.ToLowerInvariant()
    $remoteScript = Join-Path $stage 'switch.sh'
    Write-LinuxScript $remoteScript (Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'ecs-switch.sh'))
    Send-ReleaseFile $remoteScript "$remoteDir/switch.sh"
    Send-ReleaseFile $localArchive "$remoteDir/images.tar.gz"

    Invoke-Remote "set -eu; bash -n '$remoteDir/switch.sh'; systemd-run --collect --property=Type=exec --unit='$unit' /bin/bash '$remoteDir/switch.sh' '$RemoteRoot' '$remoteDir' '$commit' '$tag' '$hash' '$PublicOrigin'" | Out-Null
    Write-Host "Release job started. Logs are in $remoteDir/deploy.log."
    $deadline = [DateTime]::UtcNow.AddMinutes(12)
    do {
        Start-Sleep -Seconds 4
        $state = (Invoke-Remote "if test -s '$remoteDir/result'; then cat '$remoteDir/result'; else echo running; fi").Trim()
    } while ($state -eq 'running' -and [DateTime]::UtcNow -lt $deadline)
    Invoke-Remote "if test -f '$remoteDir/deploy.log'; then tail -35 '$remoteDir/deploy.log'; fi" | Write-Host
    if ($state -ne 'ok') { throw "Release state is $state. Inspect $remoteDir/deploy.log before retrying." }
    $completed = $true
    if ($PublicOrigin) { Write-Host "Release $tag is ready at $PublicOrigin." }
    else { Write-Host "Release $tag is ready on the ECS loopback endpoint." }
} finally {
    if ($completed -and (Split-Path (Resolve-Path -LiteralPath $stage).ProviderPath -Parent) -eq (Resolve-Path -LiteralPath $tempRoot).ProviderPath) {
        Remove-Item -LiteralPath $stage -Recurse -Force
    } elseif (!$completed) {
        Write-Host "Local build files retained at $stage. Server release directory $remoteDir."
    }
}
