param(
    [string]$OtaManifestUrl = ""
)

$ErrorActionPreference = "Stop"
$env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-17.0.21.10002-hotspot"
$env:ANDROID_HOME = "D:\Terra Battle server\android-sdk"
$buildTools = "$env:ANDROID_HOME\build-tools\35.0.0"
$env:PATH = "$env:JAVA_HOME\bin;$buildTools;$env:ANDROID_HOME\platform-tools;$env:PATH"

$root = "D:\Terra Battle server"
$wrapperDir = "$root\reflourished-aio\android-wrapper"
$clientApk = "$root\terra-battle-5-5-7-reTB-64bit-webview-full.apk"
$hostApk = "$wrapperDir\app\build\outputs\apk\debug\app-debug.apk"
$unsignedApk = "$root\reflourished-aio\out-unsigned.apk"
$alignedApk = "$root\reflourished-aio\out-aligned.apk"
$finalApk = "$root\TerraBattle-Reflourished.apk"
$keystore = "$root\reflourished-aio\reflourished.keystore"

# 1. Build embedded Reflourished host payload APK
Push-Location $wrapperDir
try {
    $gradleArgs = @("assembleDebug")
    if ($OtaManifestUrl) {
        $gradleArgs += "-PotaManifestUrl=$OtaManifestUrl"
    }
    & .\gradlew.bat @gradleArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

# 2. Merge client APK + host payload APK
py -3.13 "$root\reflourished-aio\merge_aio_apk.py" $clientApk $hostApk $unsignedApk
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 3. Zipalign (4-byte + page-aligned .so)
& "$buildTools\zipalign.exe" -p -f -v 4 $unsignedApk $alignedApk | Out-Null
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 4. Create persistent signing keystore if needed
if (-not (Test-Path $keystore)) {
    & "$env:JAVA_HOME\bin\keytool.exe" -genkeypair -v -keystore $keystore -storepass reflourished -keypass reflourished -alias tbreflourished -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Terra Battle Reflourished, O=Reflourished, C=US" | Out-Null
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# 5. Sign final APK (v1 + v2 + v3)
& "$buildTools\apksigner.bat" sign --ks $keystore --ks-pass pass:reflourished --key-pass pass:reflourished --ks-key-alias tbreflourished --out $finalApk $alignedApk
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 6. Verify signature
& "$buildTools\apksigner.bat" verify --print-certs $finalApk
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Remove-Item -ErrorAction SilentlyContinue $unsignedApk, $alignedApk
$sizeMB = [math]::Round((Get-Item $finalApk).Length / 1MB, 2)
Write-Host "`nAPK TODO-EN-UNO LISTO: $finalApk ($sizeMB MB)" -ForegroundColor Green
