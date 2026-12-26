# Run from the repository root. Uses the system .NET Framework compiler, no global install.
$ErrorActionPreference = 'Stop'
$version = '1.0.4402.50'
$sha256 = 'CE932A5FC2E49A050839434EEC3D31F8FF0B7CB8E2FFCC79CB541B256F4B1F2B'
$dir = 'vendor\player'
New-Item -ItemType Directory -Force $dir | Out-Null
$zip = 'vendor\webview2.zip'
if (!(Test-Path $zip)) {
    Invoke-WebRequest -UseBasicParsing -Uri "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile $zip
}
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $sha256) { throw 'Unexpected WebView2 package hash' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$package = [IO.Compression.ZipFile]::OpenRead((Resolve-Path $zip))
try {
    foreach ($file in @('lib/net462/Microsoft.Web.WebView2.Core.dll', 'lib/net462/Microsoft.Web.WebView2.WinForms.dll',
                        'runtimes/win-x64/native/WebView2Loader.dll', 'LICENSE.txt')) {
        $entry = $package.GetEntry($file)
        $target = Join-Path (Resolve-Path $dir) $entry.Name
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
    }
} finally { $package.Dispose() }
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 /optimize `
    /out:$dir\Player.exe /reference:System.Web.Extensions.dll /reference:$dir\Microsoft.Web.WebView2.Core.dll `
    /reference:$dir\Microsoft.Web.WebView2.WinForms.dll tools\Player.cs tools\Series.cs tools\PlayerBar.cs tools\Scan.cs tools\Routing.cs
if ($LASTEXITCODE) { throw 'Unable to compile the WebView2 player' }
