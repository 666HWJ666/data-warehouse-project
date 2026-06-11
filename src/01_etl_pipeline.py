"""
第1步：ETL 流水线 - 基于天池用户行为真实数据集

数据来源: tianchi_mobile_recommend_train_user.csv (1225万条)
         tianchi_mobile_recommend_train_item.csv (48万条)

构建星型模型: dim_date + dim_hour + dim_behavior + dim_item + fact_behavior
"""

import sqlite3
import pandas as pd
import numpy as np
import os
from datetime import datetime

DB_PATH = "warehouse.db"
USER_CSV = "user_behavior_data/tianchi_mobile_recommend_train_user.csv"
ITEM_CSV = "user_behavior_data/tianchi_mobile_recommend_train_item.csv"

print("=" * 60)
print("[ETL] 基于天池用户行为数据集构建数据仓库")
print("=" * 60)

# ==========================================
# 第一步：Extract - 读取原始数据
# ==========================================
print("\n[EXTRACT] 读取原始数据...")

# 分块读取大文件，避免内存溢出
user_chunks = pd.read_csv(USER_CSV, chunksize=500000)
df_user = pd.concat(user_chunks)
print(f"   User行为数据: {len(df_user):,} 行")

df_item = pd.read_csv(ITEM_CSV)
print(f"   Item商品数据: {len(df_item):,} 行")

# ==========================================
# 第二步：数据探查 & 清洗
# ==========================================
print("\n[CLEAN] 数据清洗...")

# 行为类型映射
behavior_map = {1: "浏览", 2: "收藏", 3: "加购", 4: "购买"}
df_user["behavior_name"] = df_user["behavior_type"].map(behavior_map)
print(f"   行为名称已映射: {df_user['behavior_name'].isnull().sum()} 条未知行为")

# 处理空值
before = df_user["user_geohash"].isnull().sum()
df_user["user_geohash"] = df_user["user_geohash"].fillna("未知")
print(f"   user_geohash: 填充了 {before:,} 个空值")

before = df_item["item_geohash"].isnull().sum()
df_item["item_geohash"] = df_item["item_geohash"].fillna("未知")
print(f"   item_geohash: 填充了 {before:,} 个空值")

# 解析时间: "2014-12-06 02" -> date + hour
df_user["time"] = df_user["time"].astype(str)
df_user["date"] = pd.to_datetime(df_user["time"].str[:10])
df_user["hour"] = df_user["time"].str[11:13].astype(int)
print(f"   时间解析完成: {df_user['date'].min().date()} ~ {df_user['date'].max().date()}")

# ==========================================
# 第三步：构建维度表
# ==========================================
print("\n[MODEL] 构建维度表...")

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# --- dim_date ---
print("   [1] dim_date (日期维度)...")
dates = pd.date_range(start=df_user["date"].min(), end=df_user["date"].max(), freq="D")
dim_date = pd.DataFrame({
    "date_key": dates.strftime("%Y%m%d").astype(int),
    "full_date": dates,
    "year": dates.year,
    "month": dates.month,
    "month_name": dates.strftime("%B"),
    "day": dates.day,
    "day_of_week": dates.dayofweek,
    "day_name": dates.strftime("%A"),
    "is_weekend": (dates.dayofweek >= 5).astype(int),
})
dim_date.to_sql("dim_date", conn, if_exists="replace", index=False)
print(f"       {len(dim_date)} 行")

# --- dim_hour ---
print("   [2] dim_hour (小时维度)...")
time_periods = {0: "凌晨", 1: "凌晨", 2: "凌晨", 3: "凌晨", 4: "凌晨", 5: "凌晨",
                6: "早上", 7: "早上", 8: "早上",
                9: "上午", 10: "上午", 11: "上午", 12: "上午",
                13: "下午", 14: "下午", 15: "下午", 16: "下午", 17: "下午",
                18: "晚上", 19: "晚上", 20: "晚上", 21: "晚上", 22: "晚上", 23: "晚上"}
dim_hour = pd.DataFrame({
    "hour_key": list(range(24)),
    "hour_of_day": list(range(24)),
    "time_period": [time_periods[h] for h in range(24)],
})
dim_hour.to_sql("dim_hour", conn, if_exists="replace", index=False)
print(f"       {len(dim_hour)} 行")

# --- dim_behavior ---
print("   [3] dim_behavior (行为维度)...")
dim_behavior = pd.DataFrame({
    "behavior_key": [1, 2, 3, 4],
    "behavior_type": [1, 2, 3, 4],
    "behavior_name": ["浏览", "收藏", "加购", "购买"],
    "funnel_stage": [1, 2, 3, 4],  # 转化漏斗的阶段
})
dim_behavior.to_sql("dim_behavior", conn, if_exists="replace", index=False)
print(f"       {len(dim_behavior)} 行")

# --- dim_item ---
print("   [4] dim_item (商品维度)...")
dim_item = df_item[["item_id", "item_category"]].copy()
dim_item.to_sql("dim_item", conn, if_exists="replace", index=False)
print(f"       {len(dim_item):,} 行")

# --- dim_category ---
print("   [5] dim_category (品类维度)...")
categories = df_item["item_category"].unique()
dim_category = pd.DataFrame({
    "category_id": categories,
    "category_name": [f"品类_{c}" for c in categories],
})
dim_category.to_sql("dim_category", conn, if_exists="replace", index=False)
print(f"       {len(dim_category):,} 行")

# ==========================================
# 第四步：构建事实表（1225万行）
# ==========================================
print("\n[LOAD] 构建事实表 fact_behavior (1225万行, 分批写入)...")
print("       (这可能需要 1-2 分钟，因为数据量大)")

# 分批写入，避免一次性占用太多内存
df_user["date_key"] = df_user["date"].dt.strftime("%Y%m%d").astype(int)

fact_cols = ["user_id", "item_id", "behavior_type", "date_key", "hour"]
fact_behavior = df_user[fact_cols].copy()
fact_behavior.columns = ["user_id", "item_id", "behavior_key", "date_key", "hour_key"]

# 分批写入 SQLite（每批 50 万行）
batch_size = 500000
total_batches = (len(fact_behavior) + batch_size - 1) // batch_size

for i in range(0, len(fact_behavior), batch_size):
    batch = fact_behavior.iloc[i : i + batch_size]
    batch.to_sql("fact_behavior", conn, if_exists="append" if i > 0 else "replace", index=False)
    pct = min((i + batch_size) / len(fact_behavior) * 100, 100)
    print(f"       batch {i//batch_size + 1}/{total_batches} ({pct:.0f}%)")

# 创建索引加速查询
print("\n[INDEX] 创建索引...")
cursor.executescript("""
    CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_behavior(date_key);
    CREATE INDEX IF NOT EXISTS idx_fact_user ON fact_behavior(user_id);
    CREATE INDEX IF NOT EXISTS idx_fact_item ON fact_behavior(item_id);
    CREATE INDEX IF NOT EXISTS idx_fact_behavior ON fact_behavior(behavior_key);
    CREATE INDEX IF NOT EXISTS idx_fact_hour ON fact_behavior(hour_key);
""")
print("       5 个索引已创建")

conn.commit()

# ==========================================
# 数据验证
# ==========================================
print("\n[VERIFY] 数据验证...")
count = pd.read_sql("SELECT COUNT(*) AS cnt FROM fact_behavior", conn)
print(f"   fact_behavior: {count['cnt'][0]:,} 行")

dist_users = pd.read_sql("SELECT COUNT(DISTINCT user_id) AS cnt FROM fact_behavior", conn)
print(f"   独立用户: {dist_users['cnt'][0]:,}")

dist_items = pd.read_sql("SELECT COUNT(DISTINCT item_id) AS cnt FROM fact_behavior", conn)
print(f"   独立商品: {dist_items['cnt'][0]:,}")

# 行为分布验证
behavior_dist = pd.read_sql("""
    SELECT b.behavior_name, COUNT(*) AS cnt
    FROM fact_behavior f
    JOIN dim_behavior b ON f.behavior_key = b.behavior_key
    GROUP BY b.behavior_name
    ORDER BY b.funnel_stage
""", conn)
print(f"\n   行为分布:")
for _, r in behavior_dist.iterrows():
    pct = r["cnt"] / count['cnt'][0] * 100
    print(f"       {r['behavior_name']}: {r['cnt']:>10,} ({pct:>5.1f}%)")

conn.close()

print("\n" + "=" * 60)
print("[OK] ETL 完成！数据仓库基于真实数据构建成功！")
print("=" * 60)
print("\n下一步: python src/02_olap_analysis.py")
