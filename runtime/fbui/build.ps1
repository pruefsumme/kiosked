# Build the kiosked framebuffer clock as a static ARMv7 musl binary.
# Usage: powershell -File build.ps1
$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$zigRoot = 'C:\Users\Bastian\AppData\Local\Temp\opencode\zig'
$zig = Get-ChildItem $zigRoot -Recurse -Filter zig.exe -ErrorAction SilentlyContinue |
       Select-Object -First 1
if (-not $zig) { throw "zig.exe not found under $zigRoot" }

$src = Join-Path $here 'fbclock.c'
$out = Join-Path $here 'fbclock'

Write-Output "zig: $($zig.FullName)"
Write-Output "src: $src"

& $zig.FullName cc -target arm-linux-musleabihf -static -Os -o $out $src
if ($LASTEXITCODE -ne 0) { throw "compile failed ($LASTEXITCODE)" }

$f = Get-Item $out
Write-Output ("built {0} ({1:N0} bytes)" -f $f.FullName, $f.Length)

# sanity: expect a 32-bit ARM ELF
$bytes = [System.IO.File]::ReadAllBytes($out)[0..19]
Write-Output ("magic={0} class={1} endian={2} machine=0x{3:x2}{4:x2}" -f `
    ($bytes[0..3] -join ','), $bytes[4], $bytes[5], $bytes[19], $bytes[18])
