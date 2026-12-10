# webclass-deadline-calendar

## このプロジェクトは何か

大学（福知山公立大学）のWebClassから課題の締め切りを毎日0時に自動で取得し、Googleカレンダーの専用カレンダーに登録するPythonプログラムです。

- 大学ポータル（CampusPlan）にログインし、WebClassの「課題実施状況一覧（ダッシュボード）」からCSVをダウンロードします
- 締め切りがある教材を、締め切り時刻の予定（タイトル：`コース名 課題`）として登録し、1時間前に通知します
- 自分のWindows PCで、タスクスケジューラから毎日0時に実行します

詳しい仕様は [docs/計画書.md](docs/計画書.md) にあります。

## セットアップ手順

### 1. 仮想環境を作る

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

行の先頭に `(venv)` と出れば有効です。「スクリプトの実行が無効」と出たら、`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` を1回実行してから、もう一度有効にします。

### 2. パッケージを入れる

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

### 3. `.env` を作る

`.env.example` をコピーして `.env` を作り、ポータルのログインIDとパスワードを書きます（`GOOGLE_CALENDAR_ID` は手順4で書きます）。`.env` はGitHubに上げません。

### 4. Googleカレンダーの準備をする

#### 4-1. Google Cloud の設定（最初の1回だけ）

[Google Cloud Console](https://console.cloud.google.com/) を開き、カレンダーを使うGoogleアカウントでログインして、次の順に設定します。画面の項目名は変わることがあります。

1. 新しいプロジェクトを作る（名前は自由。例：`webclass-calendar`）
2. 「APIとサービス」→「ライブラリ」で **Google Calendar API** を有効にする
3. 「OAuth 同意画面」（Google Auth Platform）を設定する
   - アプリ名・メールアドレスを入れる
   - 対象（ユーザーの種類）：**内部** を選べるなら内部にする。選べなければ **外部** にする
   - 外部にした場合は、「公開ステータス」を **本番環境** にする（「テスト中」のままだと、許可が7日で切れる）
4. 「クライアント」（認証情報）で **OAuth クライアント ID** を作る。種類は **デスクトップ アプリ**
5. できたクライアントのJSONをダウンロードし、このフォルダに `credentials.json` という名前で置く（GitHubには上げない）

#### 4-2. 許可と専用カレンダーの作成

```powershell
python setup_calendar.py
```

1. 初回はブラウザが開くので、Googleアカウントを選んで許可する。「このアプリは Google で確認されていません」と出たら、「詳細」→「（アプリ名）に移動」で進む。許可すると `token.json` が作られる
2. `.env` の `GOOGLE_CALENDAR_ID` が空なら、専用カレンダー「WebClass課題」が作られ、IDが表示される。表示された1行を `.env` に書く
3. もう一度 `python setup_calendar.py` を実行すると、ブラウザは開かずに接続し、試しの予定を1件登録する。Googleカレンダーで確認したら、Enter で消す

#### 許可が切れたとき

`token.json` を消してから `python setup_calendar.py` を実行し、もう一度許可する。

### 5. タスクスケジューラに登録する

プロジェクトのフォルダで、次を実行します（何度実行しても、上書きで登録し直せます）。

```powershell
powershell -ExecutionPolicy Bypass -File .\register_task.ps1
```

途中でWindowsアカウントのパスワードを聞かれます（**PINでは不可**。パスワードがない場合は、設定 →「アカウント」→「サインイン オプション」→「パスワード」で追加しておく）。次の2つのタスクが登録されます。

| タスク名 | いつ | 何をするか |
| --- | --- | --- |
| `WebClassCalendar-DailySync` | 毎日 0:00 | `main.py` を実行する。ログオンしていなくても実行／0時に電源が切れていたら次の起動時に実行／スリープ中なら起こす／バッテリー駆動中でも実行／30分で停止 |
| `WebClassCalendar-PendingNotice` | ログオン時 | 前回までに表示できなかった通知（`logs/pending_notices.txt`）を表示する |

#### 登録できたかの確かめ方

```powershell
Get-ScheduledTask -TaskName "WebClassCalendar-*" | Get-ScheduledTaskInfo | Format-List TaskName, LastRunTime, LastTaskResult, NextRunTime
```

`NextRunTime` が次の0時になっていれば登録できています。`LastTaskResult` が `0` なら前回の実行は成功、`1` なら失敗（`logs/main.log` を見る）です。タスクスケジューラの画面（スタートメニューで「タスク スケジューラ」と検索）の「タスク スケジューラ ライブラリ」でも確かめられます。

#### 今すぐ実行する・削除する

```powershell
Start-ScheduledTask -TaskName "WebClassCalendar-DailySync"   # 今すぐ実行する（大学のサイトにアクセスするので注意）
Unregister-ScheduledTask -TaskName "WebClassCalendar-DailySync" -Confirm:$false      # 削除する
Unregister-ScheduledTask -TaskName "WebClassCalendar-PendingNotice" -Confirm:$false  # 削除する
```

Windowsのパスワードを変えたときは、`register_task.ps1` をもう一度実行して登録し直します（古いパスワードのままだと実行されません）。

注意：スリープからの起動は、電源オプションの「スリープ解除タイマーの許可」が無効だと働きません。

## 実行する

```powershell
python main.py                          # ポータルにログインしてCSVを取得し、カレンダーに同期する
python main.py --show                   # ブラウザを表示して実行する
python main.py --csv output/latest.csv  # 開発用：ログインせず、保存済みのCSVから同期する
```

最後に「新規・更新・変化なし」などの件数が表示されます。大学のサイトへのアクセスは1日1回に限るため、動作確認を繰り返すときは `--csv` を使います。

## 失敗したとき

- 実行のたびに、日時・結果・件数が `logs/main.log` に記録されます（パスワードは `***` に伏せられます）
- 課題の取得に失敗すると、専用カレンダーの当日に終日の予定「⚠課題の取得に失敗」が入ります（1日1件まで）。理由は予定の説明欄と `logs/main.log` で確認できます
- Googleの許可が切れると、Windowsの通知が出ます。`python setup_calendar.py` で許可し直してください
- ログオンしていないときに通知を出せなかった場合は、`logs/pending_notices.txt` に残り、次にログオン中に `main.py` か `python notifier.py` を実行したときに通知されます

## 試作：CSVだけを取得する

```powershell
python fetch_dashboard.py          # ブラウザを表示せずに実行
python fetch_dashboard.py --show   # ブラウザを表示して実行
```

WebClassのダッシュボードのCSVが `output/latest.csv` に上書き保存されます。

## テスト

```powershell
python -m unittest discover tests
```

テストには `tests/fixtures/` のダミーのCSVだけを使います。
