param([switch]$SetupOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$cache = Join-Path $PSScriptRoot '.runtime'
$manifest = Get-Content -Raw -LiteralPath 'downloads.json' | ConvertFrom-Json
Add-Type -AssemblyName System.Net.Http
Add-Type -AssemblyName System.IO.Compression.FileSystem
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$http = New-Object Net.Http.HttpClient
$http.Timeout = [TimeSpan]::FromMinutes(15)
$http.DefaultRequestHeaders.UserAgent.ParseAdd('FlightDesk/1.0')
function Test-Artifact($path,$spec) {
    if (!(Test-Path -LiteralPath $path -PathType Leaf) -or (Get-Item -LiteralPath $path).Length -ne $spec[1]) { return $false }
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($path)
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') -eq $spec[2] }
    finally { $stream.Dispose(); $sha.Dispose() }
}
function Save-Artifact($name,$file) {
    $spec = $manifest.$name
    $path = Join-Path $cache $file
    if (Test-Artifact $path $spec) {
        Write-Host "$name verified (cached)"
        return
    }
    $temp = "$path.part"
    for ($attempt=1; $attempt -le 2; $attempt++) {
        try {
            Write-Host "Downloading $name from $(([uri]$spec[0]).Host) (attempt $attempt)"
            $response = $http.GetAsync($spec[0],[Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
            try {
                $null = $response.EnsureSuccessStatusCode()
                if ($response.RequestMessage.RequestUri.Scheme -ne 'https') { throw "HTTPS required" }
                $stream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
                if ($stream.CanTimeout) { $stream.ReadTimeout = 60000 }
                $output = [IO.File]::Create($temp)
                try {
                    $buffer = New-Object byte[] 131072
                    $step = 0
                    while (($n = $stream.Read($buffer,0,$buffer.Length)) -gt 0) {
                        $output.Write($buffer,0,$n)
                        if ($output.Length -gt $spec[1]) { throw "Unexpected size" }
                        if ($output.Length -ge $step) {
                            Write-Host ("  {0:N1} / {1:N1} MB" -f ($output.Length/1e6),($spec[1]/1e6))
                            $step = $output.Length + 20000000
                        }
                    }
                } finally { $output.Dispose() }
            } finally { $response.Dispose() }
            if (!(Test-Artifact $temp $spec)) { throw 'Size or SHA-256 mismatch' }
            Move-Item -Force -LiteralPath $temp -Destination $path
            Write-Host "$name verified"
            return
        } catch {
            if ($attempt -eq 2) { throw "Could not verify/download $name. Check network access to $(([uri]$spec[0]).Host), disk space and retry Start.cmd. $_" }
            Start-Sleep -Seconds 2
        }
    }
}
function Expand-Runtime($name,$entry) {
    $dir = Join-Path $cache $name
    $marker = Join-Path $dir 'installed.txt'
    $hash = $manifest.$name[2]
    if ((Test-Path -LiteralPath $marker) -and ((Get-Content -LiteralPath $marker) -eq $hash) -and (Test-Path -LiteralPath (Join-Path $dir $entry))) { return }
    $stage = Join-Path $cache ([guid]::NewGuid().ToString())
    [IO.Compression.ZipFile]::ExtractToDirectory("$dir.zip",$stage)
    if (!(Test-Path -LiteralPath (Join-Path $stage $entry))) { throw "Missing $entry in $name" }
    Set-Content -LiteralPath (Join-Path $stage 'installed.txt') -Value $hash -Encoding ASCII
    if (Test-Path -LiteralPath $dir) { Move-Item -LiteralPath $dir -Destination "$stage.old" }
    Move-Item -LiteralPath $stage -Destination $dir
}
try {
    Write-Host 'Flight Desk  |  Windows x64  |  First run downloads ~531 MB'
    if (![Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { throw 'Windows x64 required.' }
    [void][IO.Directory]::CreateDirectory($cache)
    try { $lock = [IO.File]::Open((Join-Path $cache 'setup.lock'),'OpenOrCreate','ReadWrite','None') }
    catch { throw 'Setup is already running or the folder is not writable. Wait for setup or extract into a writable location.' }
    try {
        if (!(Test-Path -LiteralPath "$cache\model.gguf") -and ([IO.DriveInfo]::new([IO.Path]::GetPathRoot($cache))).AvailableFreeSpace -lt 2GB) { throw 'Free at least 2 GB and try again.' }
        Save-Artifact python python.zip
        Expand-Runtime python python.exe
        Save-Artifact llama llama.zip
        Expand-Runtime llama llama-server.exe
        Save-Artifact model model.gguf
    } finally { $lock.Dispose(); $http.Dispose() }
    if (!$SetupOnly) {
        & "$cache\python\python.exe" -B -u "$PSScriptRoot\launch.py"
        if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1073741510) { throw "Flight Desk exited ($LASTEXITCODE)." }
    }
} catch { Write-Host "Setup error: $_" -ForegroundColor Red; exit 1 }
