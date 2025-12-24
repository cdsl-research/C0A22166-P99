import csv
from datetime import datetime, timedelta
from collections import defaultdict
import os
from elasticsearch import Elasticsearch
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
# 💡 集計クエリでも期間を分割することで、1クエリあたりの処理時間を短縮
CHUNK_DURATION = timedelta(days=1)

# 💡 CSVファイルの出力ディレクトリ
# 環境変数 HOME を使用して、実行ユーザーのホームディレクトリからの相対パスを構築
# (例: /home/c0a22166/teian/syukeifairu)
OUTPUT_DIR = os.path.join(os.path.expanduser('~'), 'teian', 'syukeifairu')

def get_aggregated_logs_from_elasticsearch(start_time, end_time, es_client):
    """
    指定された期間のログをElasticsearchの集計クエリで取得します。
    サーバー側で集計を行うため、データ転送量が大幅に削減されます。
    
    Returns:
        dict: {(時間帯文字列, コンテナ名): ログ件数} の辞書
    """
    # JSTで指定された時間をUTCに変換してElasticsearchに渡します
    start_time_utc = start_time.astimezone(pytz.utc)
    end_time_utc = end_time.astimezone(pytz.utc)

    # 集計クエリ: 1分ごとのdate_histogram + コンテナ名ごとのterms集計
    query = {
        "size": 0,  # ドキュメント本体は不要（集計結果のみ取得）
        "query": {
            "range": {
                "@timestamp": {
                    "gte": start_time_utc.isoformat(timespec='milliseconds').replace('+00:00', 'Z'),
                    "lt": end_time_utc.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
                }
            }
        },
        "aggs": {
            "logs_per_minute": {
                "date_histogram": {
                    "field": "@timestamp",
                    "fixed_interval": "1m",  # 1分ごとに集計
                    "time_zone": "Asia/Tokyo",  # JSTで集計
                    "min_doc_count": 1  # ログがある時間帯のみ返す
                },
                "aggs": {
                    "containers": {
                        "terms": {
                            "field": "kubernetes.container.name.keyword",
                            "size": 10000  # 十分な数のコンテナを取得
                        }
                    }
                }
            }
        }
    }

    print(f"  🔍 期間: {start_time.strftime('%Y-%m-%d %H:%M')} - {end_time.strftime('%Y-%m-%d %H:%M')}")

    aggregated_data = {}
    total_log_count = 0
    
    try:
        # 集計クエリを実行
        response = es_client.search(
            index=ES_INDEX_PATTERN,
            body=query,
            request_timeout=120
        )
        
        # 集計結果を解析
        buckets = response.get('aggregations', {}).get('logs_per_minute', {}).get('buckets', [])
        
        for time_bucket in buckets:
            # タイムスタンプをJSTの文字列に変換
            timestamp_ms = time_bucket['key']
            timestamp_utc = datetime.utcfromtimestamp(timestamp_ms / 1000).replace(tzinfo=pytz.utc)
            timestamp_jst = timestamp_utc.astimezone(JST)
            time_str = timestamp_jst.strftime('%Y-%m-%d %H:%M')
            
            # コンテナごとのカウントを取得
            container_buckets = time_bucket.get('containers', {}).get('buckets', [])
            for container_bucket in container_buckets:
                container_name = container_bucket['key']
                doc_count = container_bucket['doc_count']
                
                aggregated_data[(time_str, container_name)] = doc_count
                total_log_count += doc_count
                
    except Exception as e:
        # エラーが発生した場合も処理を継続するため、エラーを通知して空辞書を返す
        print(f"  ❌ Elasticsearchからの集計取得中にエラーが発生しました (期間: {start_time} - {end_time}): {e}", file=sys.stderr)
        return {}

    print(f"  ✅ 集計完了: {len(aggregated_data)} 件の時間帯×コンテナの組み合わせ (合計 {total_log_count} 件のログ)")
    return aggregated_data

def export_aggregated_chunk(aggregated_data, chunk_end_time_str, output_dir):
    """
    集計済みのデータを指定されたディレクトリ内の個別のCSVファイルに出力します。
    
    Args:
        aggregated_data: {(時間帯文字列, コンテナ名): ログ件数} の辞書
        chunk_end_time_str: チャンク終了時刻の文字列（ファイル名用）
        output_dir: 出力ディレクトリ
    """
    # CSVファイルへの書き込み
    filename = f"{chunk_end_time_str}.csv"
    output_file_path = os.path.join(output_dir, filename)
    
    # ソート用にキーを (時間帯, コンテナ名) でソート
    sorted_keys = sorted(aggregated_data.keys())
    
    last_interval_counts = {}  # チャンク内での前時間帯との比較用

    with open(output_file_path, mode='w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['時間帯', 'コンテナ名', 'ログ件数', '前時間帯からの変化'])

        for time_str, container_name in sorted_keys:
            current_count = aggregated_data[(time_str, container_name)]

            # 前時間帯との比較 (このチャンク内での比較)
            change_str = "-"
            if container_name in last_interval_counts:
                previous_count = last_interval_counts[container_name]
                change = current_count - previous_count
                change_str = f"{change:+d}"

            last_interval_counts[container_name] = current_count

            writer.writerow([time_str, container_name, current_count, change_str])

    print(f"  ✅ 出力が完了しました → {output_file_path}")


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

        print(f"\n▶️ チャンク {chunk_count} の集計クエリを実行中...")
        
        # チャンクごとに集計クエリを実行（サーバー側で集計）
        aggregated_data = get_aggregated_logs_from_elasticsearch(current_start_time, current_end_time, es)
        
        # 💡 集計結果を即座に出力し、メモリを解放
        if aggregated_data:
            # 出力ディレクトリを引数として渡す
            export_aggregated_chunk(aggregated_data, chunk_end_time_str, OUTPUT_DIR)
        else:
            print(f"  ⚠️ チャンク {chunk_count} の期間にはログがありませんでした。")
        
        # 次の期間の開始時刻を設定
        current_start_time = current_end_time

    print("\n✅ 全ての集計期間の処理が完了しました。")
