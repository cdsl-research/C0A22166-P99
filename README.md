# container-logs-to-metrics

## 構成
```
/home/c0a22166/teian
├── /syukeifairu
    ├──<終了時刻の日付>.csv
├── log_totalling_1week.py
├── 99ver2.py
```

## 実行する環境
- Python verion：3.12.3

## プログラムの概要

### `log_totalling_1week.py`
**説明**:このプログラムは1週間のログを1分単位でコンテナ名別に集計し、結果をCSVファイルに出力します。

まず、ユーザは終了時刻を入力します。終了時刻を入力すると、その1週間前から終了時刻までのログを集計します。

次に、Elasticsearchのbeats-* indexに保存されたログを対象にコンテナ名別、1分単位で1週間分のログ件数を集計します。

そして、集計されたログ件数は1日ごとにCSVファイルとして/home/c0a22166/teian/syukeifairuに出力されます
- **入力**は、Elasticsearchのbeats-* indexに保存されたログを入力します。
- **出力**は、1分単位のログの時間帯、コンテナ名、ログ件数、1分前のログ件数からの変化、日にち別集計結果のCSVファイル
  
**使い方**:

< />


**実行結果**

< />

**注意**
- elasticserchモジュールをインストールする必要があります。
  - インストールされていない場合は下記のコマンドを入力して、コマンドを実行して下さい。
```
# 仮想環境の作成
python3 -m venv venv

# 仮想環境の有効化
source venv/bin/activate

# elasticsearchモジュールのインストール
pip install elasticsearch
```

- 集計したいログのindexを変更するには、log_totalling_1week.pyの以下の部分を変更してください。（log_totalling_1week.pyの18行目）
  - 'beats-*'の部分を変更することで集計するindexを変更することができます。
```
ES_INDEX_PATTERN = 'beats-*'
```
- 集計の期間を変更するには、log_totalling_1week.pyの以下の部分を変更してください。（log_totalling_1week.pyの〇行目）
  - ()の中をdays=1にすることで1日間、minutes=30にすることで30分間というように変更できます。
```
start_time_total = end_time_jst - timedelta(days=7)
```
- 集計の頻度を変更するには、log_totalling_1week.pyの以下の部分を変更してください。（log_totalling_1week.pyの〇行目）
  - minute = timestamp.minuteの状態だと1分ごと集計されます。
  - minute = (timestamp.minute // 15) * 15にすることで15分ごとに集計されます。
  - hour = (timestamp.hour // 2) * 2にすることで2時間ごとに集計されます。
```
minute = (timestamp_jst.minute // 1) * 1
rounded_time_jst = timestamp_jst.replace(minute=minute, second=0, microsecond=0)
```

---

### `99ver2.py`
**説明**:このプログラムは`log_totalling_1week.py`によって`home/c0a22166/teia/syukeifairu`に出力された複数のCSVファイルを読み込み、統合し、パーセンタイル99で求めた閾値からどのコンテナで異常が発生しているかを判定します。

まず、ユーザがカンマ区切りでCSVファイルのファイル名を入力します。

次に、`home/c0a22166/teia/syukeifairu`ディレクトリにある該当ファイルをフルパスで参照し、各ファイルの時間帯列をdetetime型に変換して1つのデータフレームに統合します。

そして、統合したデータからログ件数が0のレコードを除外してパーセンタイル99(P99)の値を各コンテナごとに計算します。

統合したデータ内の最新の時間帯のログ件数を抽出し、各コンテナごとに最新の時間帯のログ件数がパーセンタイル99より値が大きいかを比較し、値が大きい場合、異常有と判定し出力します。

出力の結果はコンソールに出力されます。
- **入力**は、`home/c0a22166/teia/syukeifairu`に保存されたCSVファイルです。
- **出力**は、各コンテナごとの最新のログ件数、P99閾値、判定結果を含むコンソールです。
  
**使い方**:

< />


**実行結果**

< />

**注意**
- pandas、numpy、pytz、tabulateライブラリをインストールする必要があります。
  - インストールされていない場合は下記のコマンドを入力して、コマンドを実行して下さい。
```
# pandas、numpy、pytz、tabulteライブラリのインストール
pip install pandas numpy pytz tabulate
```

- CSVファイルは`/home/<ユーザ名>/teian/syukeifairu`に保存されている必要があります。
  - 今回の場合、c0a22166が<ユーザ名>に該当し、/teian/syukeifairuはディレクトリを作成してください。
- `log_totalling_1week.py`によって事前にログ集計ファイルを生成しておく必要があります。


