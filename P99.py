import csv
from collections import defaultdict
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import pytz
import os 
import sys 

# --- 定義 ---
JST = pytz.timezone('Asia/Tokyo')

# 💡 CSVファイルのベースディレクトリを大前提として定義
# (例: /home/username/teian/syukeifairu)
BASE_DIR = os.path.join(os.path.expanduser('~'), 'teian', 'syukeifairu')
# ------------

# パーセンタイル閾値の計算と異常判定を行う関数
def analyze_logs_for_anomaly(file_paths):
    """
    複数のCSVファイルを統合してP99閾値を計算し、統合データ内の最新時間と比較して異常を判定します。

    Args:
        file_paths (list): P99閾値の計算に使用する集計CSVファイルのフルパスリスト。
    """
    
    # --- 1. 複数のCSVファイルを読み込み、統合する ---
    all_data_frames = []
    
    print("\n▶️ P99閾値計算用のファイルを読み込み・統合中...")
    
    for file_path in file_paths:
        try:
            df_temp = pd.read_csv(file_path)
            # '時間帯'列をdatetime型に変換
            df_temp['時間帯'] = pd.to_datetime(df_temp['時間帯'])
            all_data_frames.append(df_temp)
            # ファイル名のみ表示
            print(f"  ✅ {os.path.basename(file_path)} のデータ ({len(df_temp)} 件) を読み込みました。")
        except FileNotFoundError:
            print(f"  ❌ エラー: ファイルが見つかりません - {file_path}", file=sys.stderr)
        except Exception as e:
            print(f"  ❌ エラー: {os.path.basename(file_path)} の読み込み中に問題が発生しました: {e}", file=sys.stderr)
            
    if not all_data_frames:
        print("❌ エラー: 閾値計算に使える有効なデータがありません。", file=sys.stderr)
        return
        
    # 全データを統合
    integrated_df = pd.concat(all_data_frames, ignore_index=True)
    
    # P99計算は、ログ件数が0のレコードを除外したデータセットで行う (ノイズ除去)
    past_df_for_p99 = integrated_df[integrated_df['ログ件数'] > 0].copy()
    total_data_count = len(past_df_for_p99)
    
    if total_data_count == 0:
        print("❌ エラー: 統合されたデータ内で、ログ件数(>0)のレコードがありませんでした。", file=sys.stderr)
        return

    print(f"✅ 統合データ合計: {total_data_count} 件を閾値計算に使用します。")

    # --- 2. 最新の時間帯を取得し、比較対象を絞り込む ---
    
    # 統合データ内の全レコードから最も新しい時間帯を取得
    latest_time_naive = integrated_df['時間帯'].max()
    
    # 比較対象となる最新の時間帯のログ件数データ
    latest_df_slice = integrated_df[integrated_df['時間帯'] == latest_time_naive].copy()

    print(f"✅ 異常検知の比較時間: {latest_time_naive.strftime('%Y-%m-%d %H:%M')} (統合データ内の最新)")
    
    # --- 3. コンテナ名ごとにP99閾値を計算し、最新のログ件数と比較する ---
    result_list = []
    anomaly_messages = []
    
    # 最新のデータフレームのスライスからコンテナ名を抽出してループ
    for container_name in latest_df_slice['コンテナ名'].unique():
        
        # a) 過去データからこのコンテナ名のログ件数を抽出 (0件を除く全データ)
        past_counts = sorted(past_df_for_p99[past_df_for_p99['コンテナ名'] == container_name]['ログ件数'].tolist())
        data_count = len(past_counts)

        warning = ""
        # 閾値計算のためのデータが少ない場合の警告
        if data_count < 10: 
             warning = "⚠️ データ不足 (N<10)"

        # b) P99閾値を計算 (指示された順位ベース: 順位 = 99/100 × データ件数)
        rank = (99 / 100) * data_count
        rank_int = int(np.ceil(rank)) # 順位は切り上げ
        index = rank_int - 1
        
        # インデックスをデータ範囲内に調整
        index = max(0, min(index, data_count - 1)) 
        
        # データがない場合（全て0件だった場合など）は閾値を0とする
        threshold_int = int(past_counts[index]) if data_count > 0 else 0 

        # c) 最新の時間帯のログ件数を取得
        latest_record = latest_df_slice[latest_df_slice['コンテナ名'] == container_name]
        latest_count = latest_record['ログ件数'].iloc[0] if not latest_record.empty else 0 

        # d) 異常判定
        anomaly_status = "✅ 異常なし"
        if latest_count > threshold_int:
            anomaly_status = "🚨 異常有"
            anomaly_messages.append(
                f"🔥 **{anomaly_status}**: コンテナ '{container_name}' の最新ログ件数 **{latest_count}** が P99閾値 **{threshold_int}** を超過しました。{warning}"
            )
        elif warning:
             # P99が0でない場合にのみ警告メッセージを追加
             if threshold_int > 0:
                anomaly_messages.append(
                    f"💡 **警告**:{warning} コンテナ '{container_name}' のP99閾値計算の信頼性が低いです。"
                )

        result_list.append({
            'コンテナ名': container_name,
            '最新時間': latest_time_naive.strftime('%Y-%m-%d %H:%M'),
            '最新ログ件数': latest_count,
            'P99閾値': threshold_int,
            '判定': anomaly_status,
            '備考': warning
        })

    # --- 4. 結果の出力 ---
    print(f"\n📊 異常検知フェーズ (比較時間: {latest_time_naive.strftime('%Y-%m-%d %H:%M')})")
    for msg in anomaly_messages:
        print(msg)
    
    # 結果を表形式で表示
    results_df = pd.DataFrame(result_list)
    print("\n--- 異常判定結果 ---")
    
    try:
        # 最新ログ件数が0のコンテナは除外して表示する
        display_df = results_df[results_df['最新ログ件数'] > 0]
        # 結果をP99閾値が高い順にソート（任意）
        display_df = display_df.sort_values(by='P99閾値', ascending=False)
        print(display_df.to_markdown(index=False, numalign="left", stralign="left"))
    except ImportError:
        print("💡 tabulateライブラリがないため、表の整形ができていません。pip install tabulate を実行してください。")
        print(results_df.to_string(index=False))

    print("------------------")
    
    return results_df

# ----------------------------------------------------------------------
# メイン処理
# ----------------------------------------------------------------------
if __name__ == "__main__":
    
    print("--- 異常検知プログラム 開始 ---")
    
    # 1. 処理対象ファイルの入力 (ファイル名のみをカンマ区切りで入力)
    filename_input = input(f"閾値計算に使用するCSVファイル名をカンマ区切りで入力してください（例: 20250509-1445_log_test.csv, 20250516-1445_log_test.csv）: ")

    # 入力された文字列をカンマで分割し、空白を除去
    filenames = [f.strip() for f in filename_input.split(',') if f.strip()]
    
    if not filenames:
        print("❌ エラー: ファイル名が入力されていません。", file=sys.stderr)
        sys.exit(1)
        
    # 💡 ベースディレクトリとファイル名を結合し、フルパスのリストを生成
    full_file_paths = [os.path.join(BASE_DIR, name) for name in filenames]

    # --- 異常検知部分の実行 ---
    analyze_logs_for_anomaly(full_file_paths)
