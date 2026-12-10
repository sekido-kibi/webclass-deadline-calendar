# タスクスケジューラに2つのタスクを登録する（何度実行しても上書きで登録し直せる）。
#
#   1. WebClassCalendar-DailySync : 毎日0時に main.py を実行する（ログオンしていなくても実行）
#   2. WebClassCalendar-PendingNotice : ログオン時に notifier.py を実行する（ログオン中のみ）
#
# 使い方（プロジェクトのフォルダで）：
#   powershell -ExecutionPolicy Bypass -File .\register_task.ps1
#
# 途中でWindowsアカウントのパスワードを聞かれる（PINでは不可）。
# パスワードはタスクスケジューラに保存されるだけで、このスクリプトやログには残らない。

$ErrorActionPreference = "Stop"

$ProjectDir = $PSScriptRoot
$Python = Join-Path $ProjectDir "venv\Scripts\python.exe"
$Pythonw = Join-Path $ProjectDir "venv\Scripts\pythonw.exe"
$UserId = "$env:USERDOMAIN\$env:USERNAME"

$SyncTaskName = "WebClassCalendar-DailySync"
$NoticeTaskName = "WebClassCalendar-PendingNotice"

foreach ($path in @($Python, $Pythonw, (Join-Path $ProjectDir "main.py"))) {
    if (-not (Test-Path $path)) {
        throw "$path が見つかりません。READMEのセットアップ手順1〜2を先に済ませてください"
    }
}

# ---- 1. 毎日の同期 ----
$syncAction = New-ScheduledTaskAction -Execute $Python -Argument "main.py" -WorkingDirectory $ProjectDir
$syncTrigger = New-ScheduledTaskTrigger -Daily -At "00:00"
$syncSettings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -WakeToRun `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -MultipleInstances IgnoreNew

# パスワードは別の画面ではなく、このPowerShellの画面の中で入力する（入力した文字は表示されない）
Write-Host "「ログオンしていなくても実行」のため、Windowsアカウント（$UserId）のパスワードを入力してください（PINでは不可）"
$securePassword = Read-Host "パスワード" -AsSecureString
$credential = New-Object System.Management.Automation.PSCredential($UserId, $securePassword)
$plainPassword = $credential.GetNetworkCredential().Password

Register-ScheduledTask -TaskName $SyncTaskName `
    -Action $syncAction -Trigger $syncTrigger -Settings $syncSettings `
    -User $UserId -Password $plainPassword -RunLevel Limited `
    -Description "WebClassの課題の締め切りをGoogleカレンダーに同期する（logs/main.log に記録）" `
    -Force | Out-Null
Remove-Variable plainPassword, credential, securePassword
Write-Host "登録しました：$SyncTaskName（毎日 0:00）"

# ---- 2. 未通知の表示（ログオン中のみ。通知を画面に出すため） ----
$noticeAction = New-ScheduledTaskAction -Execute $Pythonw -Argument "notifier.py" -WorkingDirectory $ProjectDir
$noticeTrigger = New-ScheduledTaskTrigger -AtLogOn -User $UserId
$noticeSettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$noticePrincipal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $NoticeTaskName `
    -Action $noticeAction -Trigger $noticeTrigger -Settings $noticeSettings -Principal $noticePrincipal `
    -Description "前回までに表示できなかった通知（logs/pending_notices.txt）をログオン時に表示する" `
    -Force | Out-Null
Write-Host "登録しました：$NoticeTaskName（ログオン時）"
