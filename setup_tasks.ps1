# Windows Görev Zamanlayıcı'ya 3 görev kurar. Tekrar çalıştırmak güvenli (-Force ile üzerine yazar).
# Çalıştırma:  powershell -ExecutionPolicy Bypass -File setup_tasks.ps1

$project = $PSScriptRoot                                   # bu scriptin bulunduğu klasör
$python  = (Get-Command python).Source                     # ...\Python313\python.exe
$pythonw = $python -replace 'python\.exe$', 'pythonw.exe'  # penceresiz sürüm: gece ekranda pencere açılmasın

if (-not (Test-Path $pythonw)) { throw "pythonw.exe bulunamadı: $pythonw" }
Write-Host "Proje : $project"
Write-Host "Python: $pythonw`n"

# Ortak ayarlar:
#  -WakeToRun          : bilgisayar uykudaysa uyandır
#  -StartWhenAvailable : saat kaçırıldıysa (bilgisayar kapalıydı) açılınca hemen çalıştır
#  -ExecutionTimeLimit : takılırsa 2 saat sonra durdur
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable `
            -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

# 1) Her gece 04:00: topla -> extract -> sınıflandır -> embedding
Register-ScheduledTask -Force -TaskName "StartupFikir-Gunluk" `
    -Action (New-ScheduledTaskAction -Execute $pythonw -Argument "run_daily.py" -WorkingDirectory $project) `
    -Trigger (New-ScheduledTaskTrigger -Daily -At 4am) `
    -Settings $settings -Description "HN + Reddit topla, acı noktası çıkar (lokal, bedava)" | Out-Null
Write-Host "[OK] StartupFikir-Gunluk     : her gün 04:00"

# 2) 3 günde bir 09:00: fikir üret + Telegram'a gönder (~1 cent)
Register-ScheduledTask -Force -TaskName "StartupFikir-Fikirler" `
    -Action (New-ScheduledTaskAction -Execute $pythonw -Argument "run_daily.py ideas" -WorkingDirectory $project) `
    -Trigger (New-ScheduledTaskTrigger -Daily -DaysInterval 3 -At 9am) `
    -Settings $settings -Description "Kümelerden fikir üret, eleştir, Telegram'a gönder" | Out-Null
Write-Host "[OK] StartupFikir-Fikirler   : 3 günde bir 09:00"

# 3) Windows'a giriş yapınca: Telegram dinleyici (puan + yorum). Süre sınırı yok, sürekli açık.
$listenSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) `
                  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 `
                  -RestartInterval (New-TimeSpan -Minutes 5)
Register-ScheduledTask -Force -TaskName "StartupFikir-Bot" `
    -Action (New-ScheduledTaskAction -Execute $pythonw -Argument "bot.py listen" -WorkingDirectory $project) `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME) `
    -Settings $listenSettings -Description "Telegram puan/yorum dinleyici" | Out-Null
Write-Host "[OK] StartupFikir-Bot        : Windows girişinde, sürekli"

Write-Host "`nKontrol: Get-ScheduledTask -TaskName 'StartupFikir-*' | Get-ScheduledTaskInfo"
