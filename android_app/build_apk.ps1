$ErrorActionPreference = "Stop"

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildTools = "D:\Android\sdk\build-tools\34.0.0"
$AndroidJar = "D:\Android\sdk\platforms\android-34\android.jar"

$ClassesDir = Join-Path $AppDir "build\classes"
$OutDir = Join-Path $AppDir "build\out"
$Keystore = Join-Path $AppDir "debug.keystore"

New-Item -ItemType Directory -Force -Path $ClassesDir | Out-Null
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

if (-not (Test-Path $Keystore)) {
    & keytool -genkeypair -v -keystore $Keystore -storepass android -alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug,O=Android,C=US"
    if ($LASTEXITCODE -ne 0) { throw "keytool failed" }
}

$JavaFiles = Get-ChildItem -Path (Join-Path $AppDir "src") -Recurse -Filter "*.java" | ForEach-Object { $_.FullName }
& javac -encoding UTF-8 -source 11 -target 11 -classpath $AndroidJar -d $ClassesDir $JavaFiles
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

$ClassFiles = Get-ChildItem -Path $ClassesDir -Recurse -Filter "*.class" | ForEach-Object { $_.FullName }
& (Join-Path $BuildTools "d8.bat") --lib $AndroidJar --output $OutDir $ClassFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

$Unaligned = Join-Path $OutDir "unaligned.apk"
$Aligned = Join-Path $OutDir "aligned.apk"
$FinalApk = Join-Path $OutDir "pc-deck.apk"
$ResZip = Join-Path $AppDir "build\res.zip"

& (Join-Path $BuildTools "aapt2.exe") compile --dir (Join-Path $AppDir "res") -o $ResZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

& (Join-Path $BuildTools "aapt2.exe") link -I $AndroidJar --manifest (Join-Path $AppDir "AndroidManifest.xml") -R $ResZip -o $Unaligned
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Push-Location $OutDir
try {
    & jar uf "unaligned.apk" "classes.dex"
    if ($LASTEXITCODE -ne 0) { throw "jar uf failed" }
} finally {
    Pop-Location
}

& (Join-Path $BuildTools "zipalign.exe") -f -p 4 $Unaligned $Aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

& (Join-Path $BuildTools "apksigner.bat") sign --ks $Keystore --ks-pass pass:android --key-pass pass:android --out $FinalApk $Aligned
if ($LASTEXITCODE -ne 0) { throw "apksigner sign failed" }

& (Join-Path $BuildTools "apksigner.bat") verify $FinalApk
if ($LASTEXITCODE -ne 0) { throw "apksigner verify failed" }

Write-Host "Built and verified: $FinalApk"
