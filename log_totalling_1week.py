import csv
from datetime import datetime, timedelta
from collections import defaultdict
import os
from elasticsearch import Elasticsearch
from elasticsearch.helpers import scan
import pytz
import sys

# Elasticsearch接続設定
# 🚨 IPアドレスとポートはあなたの環境に合わせてください
ES_HOST = '192.168.100.192'
ES_PORT = 30092
ES_USER = None
ES_PASSWORD = None

# 検索対象のElasticsearchインデックスパターン
# 🚨 あなたの環境に合わせて 'syslog-*' に変更
ES_INDEX_PATTERN = 'beats-*'

# 日本標準時 (JST) タイムゾーンを定義
JST = pytz.timezone('Asia/Tokyo')

# ログを分割して取得する期間 (1日ごと)
CHUNK_DURATION = timedelta(days=1)

# 💡 CSVファイルの出力ディレクトリ
# 環境変数 HOME を使用して、実行ユーザーのホームディレクトリからの相対パスを構築
# (例: /home/c0a22166/teian/syukeifairu)
OUTPUT_DIR = os.path.join(os.path.expanduser('~'), 'teian', 'syukeifairu')

def get_logs_from_elasticsearch(start_time, end_time, es_client):
    """
    指定された期間のログをElasticsearchから取得します。
    """
    # JSTで指定された時間をUTCに変換してElasticsearchに渡します
    start_time_utc = start_time.astimezone(pytz.utc)
    end_time_utc = end_time.astimezone(pytz.utc)

    # 取得フィールドを絞り込み、データ転送量を削減
    query = {
        "_source": ["@timestamp", "kubernetes.container.name"], 
        "query": {
            "range": {
                "@timestamp": {
                    "gte": start_time_utc.isoformat(timespec='milliseconds').replace('+00:00', 'Z'),
                    "lte": end_time_utc.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
                }
            }
        },
        "sort": [
            {"@timestamp": {"order": "asc"}}
        ]
    }

    print(f"  🔍 期間: {start_time.strftime('%Y-%m-%d %H:%M')} - {end_time.strftime('%Y-%m-%d %H:%M')}")

    logs = []
    try:
        # scanヘルパーを使用して大量のログを効率的に取得
        for hit in scan(es_client,
                         query=query,
                         index=ES_INDEX_PATTERN,
                         scroll='5m', # スクロールタイムアウト
                         timeout='120s' # リクエストタイムアウト
                         ):
            source = hit['_source']
            
            # 'kubernetes.container.name' フィールドを取得
            container_name = source.get('kubernetes', {}).get('container', {}).get('name')
            timestamp = source.get('@timestamp')
            
            # コンテナ名とタイムスタンプが存在する場合のみ処理
            if container_name and timestamp:
                logs.append({
                    'container_name': container_name,
                    '@timestamp': timestamp
                })
    except Exception as e:
        # エラーが発生した場合も処理を継続するため、エラーを通知して空リストを返す
        print(f"  ❌ Elasticsearchからのログ取得中にエラーが発生しました (期間: {start_time} - {end_time}): {e}", file=sys.stderr)
        return []

    print(f"  ✅ {len(logs)} 件のログを取得しました。")
    return logs

def process_and_export_chunk(log_entries, chunk_end_time_str, output_dir):
    """
    単一チャンクのログを集計し、指定されたディレクトリ内の個別のCSVファイルに出力します。
    """
    counter = defaultdict(int)
    
    # ログの集計と丸め処理
    for row in log_entries:
        timestamp_str = row.get('@timestamp')
        container_name = row.get('container_name')

        if not timestamp_str or not container_name:
            continue

        try:
            # UTCタイムスタンプ文字列をdatetimeオブジェクトに変換し、JSTに変換
            timestamp_utc = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00')).astimezone(pytz.utc)
            timestamp_jst = timestamp_utc.astimezone(JST)

            # 1分単位に切り捨て
            minute = (timestamp_jst.minute // 1) * 1 
            rounded_time_jst = timestamp_jst.replace(minute=minute, second=0, microsecond=0)

            key = f"{rounded_time_jst.strftime('%Y-%m-%d %H:%M')} {container_name}"
            counter[key] += 1

        except ValueError as e:
            print(f"エラー: タイムスタンプのパースに失敗しました - {e} → {timestamp_str}", file=sys.stderr)
            continue

    # CSVファイルへの書き込み
    # 💡 出力ファイル名にディレクトリパスを追加
    filename = f"{chunk_end_time_str}.csv"
    output_file_path = os.path.join(output_dir, filename)
    
    last_interval_counts = {} # チャンク内での前時間帯との比較用

    with open(output_file_path, mode='w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['時間帯', 'コンテナ名', 'ログ件数', '前時間帯からの変化'])

        for key, current_count in sorted(counter.items()):
            time_str, container_name = key.rsplit(' ', 1)

            # 前時間帯との比較 (このチャンク内での比較)
            change_str = "-"
            if container_name in last_interval_counts:
                previous_count = last_interval_counts[container_name]
                change = current_count - previous_count
                change_str = f"{change:+d}"

            last_interval_counts[container_name] = current_count

            writer.writerow([time_str, container_name, current_count, change_str])

    print(f"  ✅ 集計・出力が完了しました → {output_file_path}")


if __name__ == "__main__":
    
    # ユーザーに入力を求める
    end_input_str = input("終了時刻を入力してください（例: 20250904-1400）: ")

    try:
        # 'YYYYMMDD-HH:MM' 形式で入力された時刻をパースしてナイーブなdatetimeオブジェクトを作成
        end_time_naive = datetime.strptime(end_input_str, '%Y%m%d-%H%M')
        # ナイーブなdatetimeオブジェクトにJSTタイムゾーンを明示的に付与
        end_time_jst = JST.localize(end_time_naive)
        
        # 終了時刻から7日 (1週間) 前の時間を開始時刻として計算
        start_time_total = end_time_jst - timedelta(days=7)
        print(f"✅ 全ログ検索期間: {start_time_total.strftime('%Y-%m-%d %H:%M:%S')} から {end_time_jst.strftime('%Y-%m-%d %H:%M:%S')} (7日間)")
    except ValueError:
        print("❌ 入力された時刻の形式が正しくありません。'YYYYMMDD-HHMM'の形式で入力してください。", file=sys.stderr)
        sys.exit(1)

    # 💡 出力ディレクトリの存在確認と作成
    try:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        print(f"✅ 出力ディレクトリを確認しました/作成しました: {OUTPUT_DIR}")
    except Exception as e:
        print(f"❌ 出力ディレクトリの作成に失敗しました: {e}", file=sys.stderr)
        sys.exit(1)

    # Elasticsearchクライアントの初期化 (ループ外で一度だけ行う)
    print(f"✅ Elasticsearch ({ES_HOST}:{ES_PORT}, Index: {ES_INDEX_PATTERN}) に接続中...")
    try:
        es = Elasticsearch(
            hosts=[{'host': ES_HOST, 'port': ES_PORT, 'scheme': 'http'}],
            http_auth=(ES_USER, ES_PASSWORD) if ES_USER and ES_PASSWORD else None,
            request_timeout=60,
            verify_certs=False,
        )
        # 接続確認 (オプション)
        es.info()
    except Exception as e:
        print(f"❌ Elasticsearch接続エラー: {e}", file=sys.stderr)
        sys.exit(1)

    current_start_time = start_time_total
    
    # 【核心部分】期間を分割してログを取得、取得ごとに集計・出力
    chunk_count = 0
    while current_start_time < end_time_jst:
        chunk_count += 1
        # 次のチャンクの終了時刻を計算 (CHUNK_DURATION=1日 を足すか、全体の終了時刻のどちらか早い方)
        current_end_time = min(current_start_time + CHUNK_DURATION, end_time_jst)
        
        # 💡 チャンク終了時刻の文字列をファイル名用として整形
        chunk_end_time_str = current_end_time.strftime('%Y%m%d-%H%M')

        print(f"\n▶️ チャンク {chunk_count} のログを取得開始...")
        
        # チャンクごとにログを取得
        chunk_logs = get_logs_from_elasticsearch(current_start_time, current_end_time, es)
        
        # 💡 取得したログを即座に処理・出力し、メモリを解放
        if chunk_logs:
            # 出力ディレクトリを引数として渡す
            process_and_export_chunk(chunk_logs, chunk_end_time_str, OUTPUT_DIR)
        else:
            print(f"  ⚠️ チャンク {chunk_count} の期間にはログがありませんでした。")
        
        # 次の期間の開始時刻を設定
        current_start_time = current_end_time

    print("\n✅ 全ての集計期間の処理が完了しました。")
