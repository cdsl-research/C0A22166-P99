# container-logs-to-metrics

## 構成
```
/home/c0a22166/teian
├── /syukeifairu
    ├──<終了時刻の年月日-時刻>.csv
├── log_totalling_1week.py
├── P99.py
```

## 実行する環境
- Python verion：3.12.3

## プログラムの概要
- このシステムは、ログ集計プログラムである`log_totalling_1week.py`と、集計結果をもとにパーセンタイル99（P99）の値を求める`P99.py`の2つのプログラムで構成されています。
- まず、`log_totalling_1week.py`を実行して1週間分のログを集計し、次に集計結果を入力として`P99.py`を実行することで、P99の値を求め、異常有のコンテナを特定する流れになっています。

### 環境の構築
- elasticserchモジュールとpandas、numpy、pytz、tabulateライブラリをインストールする必要があります。
  - インストールされていない場合は下記のコマンドを入力して、コマンドを実行して下さい。
```
# 仮想環境の作成
python3 -m venv venv
```
**実行結果**

<img width="631" height="65" alt="スクリーンショット 2025-10-31 110855" src="https://github.com/user-attachments/assets/179bdba8-6a0d-4eaa-baee-54bc4ed0ca6a" />

```
# 仮想環境の有効化
source venv/bin/activate
```
**実行結果**

<img width="685" height="59" alt="スクリーンショット 2025-10-31 110917" src="https://github.com/user-attachments/assets/36cfa915-0190-467b-937c-07f57a4865d9" />

```
# elasticsearchモジュールのインストール
pip install elasticsearch
```
**実行結果**

<img width="1873" height="759" alt="スクリーンショット 2025-10-31 111021" src="https://github.com/user-attachments/assets/62b43baf-ff06-4953-a7a7-36ceca268690" />

```
# pandas、numpy、pytz、tabulteライブラリのインストール
pip install pandas numpy pytz tabulate
```
**実行結果**

<img width="1645" height="502" alt="スクリーンショット 2025-10-31 111134" src="https://github.com/user-attachments/assets/1525f573-6301-4a06-bd1b-ab3eff4f6826" />

### `log_totalling_1week.py`
**説明**:このプログラムは1週間のログを1分単位でコンテナ名別に集計し、結果をCSVファイルに出力します。

まず、ユーザは終了時刻を入力します。終了時刻を入力すると、その1週間前から終了時刻までのログを集計します。

次に、Elasticsearchのbeats-* indexに保存されたログを対象にコンテナ名別、1分単位で1週間分のログ件数を集計します。

そして、集計されたログ件数は1日ごとにCSVファイルとして/home/c0a22166/teian/syukeifairuに出力されます。
- **入力**は、Elasticsearchのbeats-* indexに保存されたログを入力します。
- **出力**は、1分単位のログの時間帯、コンテナ名、ログ件数、1分前のログ件数からの変化、日にち別の集計結果のCSVファイル
  
**使い方**:

<img width="919" height="915" alt="image" src="https://github.com/user-attachments/assets/bc8dc1fc-60bb-4a92-8a3a-7f95a5d78f24" />



**実行結果**

<img width="1459" height="74" alt="image" src="https://github.com/user-attachments/assets/be3b5d07-747a-42fc-913e-b231a3cfb783" />

- 例：20250510-1445.csvの出力結果の一部

<img width="576" height="372" alt="image" src="https://github.com/user-attachments/assets/7a047580-5cd5-4b49-aa51-3e173bc700ae" />


**注意**
- 集計したいログのindexを変更するには、log_totalling_1week.pyの以下の部分を変更してください。（log_totalling_1week.pyの19行目）
  - 'beats-*'の部分を変更することで集計するindexを変更することができます。
```
ES_INDEX_PATTERN = 'beats-*'
```
- 集計の頻度を変更するには、log_totalling_1week.pyの以下の部分を変更してください。（log_totalling_1week.pyの107行目）
  - minute = timestamp.minuteの状態だと1分ごと集計されます。
  - minute = (timestamp.minute // 15) * 15にすることで15分ごとに集計されます。
  - hour = (timestamp.hour // 2) * 2にすることで2時間ごとに集計されます。
```
minute = (timestamp_jst.minute // 1) * 1
```

- 集計の期間を変更するには、log_totalling_1week.pyの以下の部分を変更してください。（log_totalling_1week.pyの157行目）
  - ()の中をdays=1にすることで1日間、minutes=30にすることで30分間というように変更できます。
```
start_time_total = end_time_jst - timedelta(days=7)
```


---

### `P99.py`
**説明**:このプログラムは`log_totalling_1week.py`によって`home/c0a22166/teia/syukeifairu`に出力された複数のCSVファイルを読み込み、統合し、P99で求めた閾値からどのコンテナで異常が発生しているかを判定します。

まず、ユーザがカンマ区切りでCSVファイルのファイル名を入力します。

次に、`home/c0a22166/teia/syukeifairu`ディレクトリにある該当ファイルをフルパスで参照し、各ファイルの時間帯列をdetetime型に変換して1つのデータフレームに統合します。

そして、統合したデータからログ件数が0のレコードを除外してP99の値を各コンテナごとに計算します。

統合したデータ内の最新の時間帯のログ件数を抽出し、各コンテナごとに最新の時間帯のログ件数がP99より値が大きいかを比較し、値が大きい場合、異常有と判定し出力します。

出力の結果はコンソールに出力されます。
- **入力**は、`home/c0a22166/teia/syukeifairu`に保存されたCSVファイルです。
- **出力**は、各コンテナごとの最新のログ件数、P99閾値、判定結果を含むコンソールです。
  
**使い方**:

<img width="1883" height="164" alt="image" src="https://github.com/user-attachments/assets/6770ca1f-675a-444b-af55-e0dbfc315445" />



**実行結果**

<img width="947" height="827" alt="image" src="https://github.com/user-attachments/assets/1857d056-2b69-4611-99ed-0753b7bbf624" />


**注意**
- CSVファイルは`/home/<ユーザ名>/teian/syukeifairu`に保存されている必要があります。
  - 今回の場合、c0a22166が<ユーザ名>に該当し、/teian/syukeifairuはディレクトリを作成してください。
- `log_totalling_1week.py`によって事前にログ集計ファイルを生成しておく必要があります。

# 最後に
今回はコンテナの異常を検出するためにログを集計するプログラムである`log_tottaling_1week.py`と99パーセンタイルを求め閾値を決定し、異常判定を行うプログラムである`P99.py`で構成されるシステムを作成しました。

このシステムは、1週間分のログを1分単位で集計し、その結果から各コンテナのP99の値を閾値として計算することで、通常と異なるログ件数が発生しているコンテナを特定できます。


