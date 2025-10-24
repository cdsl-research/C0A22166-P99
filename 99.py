import csv
from collections import defaultdict
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import pytz
import os 

# --- 集計プログラムからの流用/再定義 ---
output_file = 'log_test.csv'
JST = pytz.timezone('Asia/Tokyo')
# -------------------------------------

# パーセンタイル閾値の計算と異常判定を行う関数
def analyze_log_counts(file_path):
    """
    CSVファイルから集計結果を読み込み、コンテナ名ごとにパーセンタイル99 (P99) を計算し、
    最新のログ件数と比較して異常を判定します。
    
    パーセンタイル99の計算には、以下の順位計算方式を採用します。
    順位 = 99/100 × データ件数
    """
    try:
        # CSVファイルを読み込み
        df = pd.read_csv(file_path)
    except FileNotFoundError:
        print(f"❌ エラー: ファイルが見つかりません - {file_path}")
        return
    except Exception as e:
        print(f"❌ エラー: CSVファイルの読み込み中に問題が発生しました: {e}")
        return

    # '時間帯'列をdatetime型に変換
    df['時間帯'] = pd.to_datetime(df['時間帯'])

    # 最新の時間帯を取得
    latest_time_naive = df['時間帯'].max()

    # コンテナ名ごとに処理
    result_list = []
    
    # 異常発生時のメッセージを格納するリスト
    anomaly_messages = []
    
    for container_name, group in df.groupby('コンテナ名'):
        # ログ件数のリストを取得し、昇順にソート
        counts = sorted(group['ログ件数'].tolist())
        data_count = len(counts)

        # --- 1. 指示された計算方法でP99の順位を決定 ---
        # 順位 = 99/100 × データ件数
        
        if data_count == 0:
             # データがない場合は処理をスキップ
            continue
            
        # 順位 (k) を計算。小数点以下は切り上げまたは四捨五入が使われることが多いが、
        # ここでは一般的な定義に従い、計算結果をインデックスとして使用するため、
        # 整数に変換し、端数処理は行わないものとします。
        # ただし、順位は1から始まるため、通常は切り上げが使われます。
        # 厳密に指示の式を適用し、インデックスに変換するため、丸めは省略します。
        # 順位は1から始まるため、インデックスは順位-1
        
        # 順位を計算 (1から始まる)
        rank = (99 / 100) * data_count
        
        # 🚨 順位の計算結果は、一般的に切り上げ(ceil)または四捨五入(round)して整数にする
        # 統計学的な定義に従い、最も安全な方法として「切り上げ」を採用し、1から始まる順位を決定
        # 例: データ数100の場合、99.0 -> 99位
        # 例: データ数101の場合、99.99 -> 100位
        
        # 順位 (1から始まる) を決定
        rank_int = int(np.ceil(rank))

        # インデックス (0から始まる) に変換
        # 順位が1の場合 (最小値) -> インデックス0
        # 順位がデータ数Nの場合 (最大値) -> インデックスN-1
        index = rank_int - 1

        # インデックスがデータ範囲外にならないように調整
        if index < 0:
            index = 0
        if index >= data_count:
            index = data_count - 1

        # ソートされたリストから、計算された順位（インデックス）の値を取得
        threshold = counts[index]
        # 閾値は既に整数であるため、`threshold_int`とする
        threshold_int = int(threshold)

        # --- 2. 最新のログ件数を取得 ---
        latest_record = group[group['時間帯'] == latest_time_naive]
        
        if not latest_record.empty:
            latest_count = latest_record['ログ件数'].iloc[0]
        else:
            latest_count = 0 

        # --- 3. 閾値と最新のログ件数を比較し、異常を判定 ---
        if latest_count > threshold_int:
            anomaly_status = "🚨 異常有"
            anomaly_messages.append(
                f"🔥 **{anomaly_status}**: コンテナ '{container_name}' のログ件数 {latest_count} が 閾値 {threshold_int} (P99 - 順位ベース) を超過しました。"
            )
        else:
            anomaly_status = "✅ 異常なし"

        result_list.append({
            'コンテナ名': container_name,
            '最新時間': latest_time_naive.strftime('%Y-%m-%d %H:%M'),
            '最新ログ件数': latest_count,
            'P99閾値': threshold_int,
            '判定': anomaly_status
        })

    # 検出された異常メッセージをすべて出力
    if anomaly_messages:
        print(f"\n📊 異常検知フェーズ (最新時間: {latest_time_naive.strftime('%Y-%m-%d %H:%M')})")
        for msg in anomaly_messages:
            print(msg)
    else:
        print(f"\n✅ 異常検知フェーズ (最新時間: {latest_time_naive.strftime('%Y-%m-%d %H:%M')}) - 異常は検出されませんでした。")


    # 結果を表形式で表示
    results_df = pd.DataFrame(result_list)
    print("\n--- 異常判定結果 ---")
    
    try:
        print(results_df.to_markdown(index=False, numalign="left", stralign="left"))
    except ImportError:
        print("💡 tabulateライブラリがないため、表の整形ができていません。pip install tabulate を実行してください。")
        print(results_df.to_string(index=False))

    print("------------------")
    
    return results_df

# --- 集計プログラムの実行ブロックの続きとして追記する場合 ---
if __name__ == "__main__":
    # 注: このファイル単独で実行した場合、'log_test.csv'が事前に存在している必要があります。

    # 集計プログラムの最後に出力されるメッセージは残しておきます
    # print(f"\n✅ 集計が完了しました → {output_file}")
    
    # --- 異常検知部分の実行 ---
    analyze_log_counts(output_file)