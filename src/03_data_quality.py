"""
第3步：数据质量监控 + 数据血缘 - 基于真实数据
"""

import sqlite3
import pandas as pd

DB_PATH = "warehouse.db"
conn = sqlite3.connect(DB_PATH)

print("=" * 60)
print("[DATA QUALITY] 真实数据质量监控 + 数据血缘")
print("=" * 60)

checks = []
passed = 0
failed = 0

def report(name, status, detail=""):
    global passed, failed
    if status == "PASS":
        passed += 1
        print(f"   [PASS] {name}")
    else:
        failed += 1
        print(f"   [FAIL] {name} - {detail}")
    checks.append({"check": name, "status": status, "detail": detail})

# ==========================================
# 1. 行数检查
# ==========================================
print("\n[1] 行数与完整性检查")
counts = {
    "fact_behavior": pd.read_sql("SELECT COUNT(*) AS c FROM fact_behavior", conn)["c"][0],
    "dim_item": pd.read_sql("SELECT COUNT(*) AS c FROM dim_item", conn)["c"][0],
    "dim_date": pd.read_sql("SELECT COUNT(*) AS c FROM dim_date", conn)["c"][0],
}
for tbl, cnt in counts.items():
    report(f"{tbl} 行数 = {cnt:,}", "PASS" if cnt > 0 else "FAIL", f"空表!" if cnt == 0 else "")

# ==========================================
# 2. 空值检查
# ==========================================
print("\n[2] 空值率检查")
for tbl in ["fact_behavior", "dim_item", "dim_date"]:
    cols = [c[1] for c in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
    for col in cols[:3]:  # 只检查前3列
        null_rate = pd.read_sql(f"""
            SELECT ROUND(SUM(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS nr
            FROM {tbl}
        """, conn)["nr"][0]
        if null_rate > 5:
            report(f"{tbl}.{col} 空值率={null_rate}%", "FAIL", "超过5%阈值")
        else:
            report(f"{tbl}.{col} 空值率={null_rate}%", "PASS")

# ==========================================
# 3. 唯一性 & 引用完整性
# ==========================================
print("\n[3] 唯一性 & 引用完整性检查")

# dim_item.item_id 唯一性
dup = pd.read_sql("SELECT item_id, COUNT(*) FROM dim_item GROUP BY item_id HAVING COUNT(*) > 1", conn)
report("dim_item.item_id 唯一性", "PASS" if len(dup) == 0 else "FAIL", f"{len(dup)}个重复")

# fact_behavior 引用的 item_id 必须在 dim_item 中存在
orphan = pd.read_sql("""
    SELECT COUNT(DISTINCT f.item_id) AS cnt
    FROM fact_behavior f
    LEFT JOIN dim_item i ON f.item_id = i.item_id
    WHERE i.item_id IS NULL
""", conn)["cnt"][0]
report("fact_behavior -> dim_item 引用完整性", "PASS" if orphan == 0 else "FAIL", f"{orphan}个孤品")

# 行为类型必须在 1-4 范围内
invalid = pd.read_sql("""
    SELECT COUNT(*) AS cnt FROM fact_behavior
    WHERE behavior_key NOT IN (1,2,3,4)
""", conn)["cnt"][0]
report("behavior_key 值域检查 (1-4)", "PASS" if invalid == 0 else "FAIL", f"{invalid}个非法值")

# ==========================================
# 4. 业务规则
# ==========================================
print("\n[4] 业务规则验证")
# 日期在合理范围
future = pd.read_sql("""
    SELECT COUNT(*) AS cnt FROM fact_behavior f
    JOIN dim_date d ON f.date_key = d.date_key
    WHERE d.full_date > '2014-12-18'
""", conn)["cnt"][0]
report("日期不在未来 (数据截止2014-12-18)", "PASS" if future == 0 else "FAIL", f"{future}条未来数据")

# 小时在0-23
bad_hour = pd.read_sql("SELECT COUNT(*) AS cnt FROM fact_behavior WHERE hour_key NOT BETWEEN 0 AND 23", conn)["cnt"][0]
report("小时范围 0-23", "PASS" if bad_hour == 0 else "FAIL", f"{bad_hour}条异常")

# ==========================================
# 5. 数据血缘
# ==========================================
print("\n[5] 数据血缘记录")
cursor = conn.cursor()
cursor.execute("""
    DROP TABLE IF EXISTS metadata_lineage
""")
cursor.execute("""
    CREATE TABLE metadata_lineage (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target_table TEXT,
        target_column TEXT,
        source_type TEXT,
        source_location TEXT,
        source_column TEXT,
        transform_type TEXT,
        transform_desc TEXT
    )
""")
lineage = [
    ("fact_behavior", "user_id", "csv", "tianchi_mobile_recommend_train_user.csv", "user_id", "direct", "直接复制"),
    ("fact_behavior", "item_id", "csv", "tianchi_mobile_recommend_train_user.csv", "item_id", "direct", "直接复制"),
    ("fact_behavior", "behavior_key", "csv", "tianchi_mobile_recommend_train_user.csv", "behavior_type", "map", "行为类型 1:浏览/2:收藏/3:加购/4:购买"),
    ("fact_behavior", "date_key", "csv", "tianchi_mobile_recommend_train_user.csv", "time", "parse", "从time提取日期转为YYYYMMDD"),
    ("fact_behavior", "hour_key", "csv", "tianchi_mobile_recommend_train_user.csv", "time", "parse", "从time提取小时"),
    ("dim_item", "item_id", "csv", "tianchi_mobile_recommend_train_item.csv", "item_id", "direct", "直接复制"),
    ("dim_item", "item_category", "csv", "tianchi_mobile_recommend_train_item.csv", "item_category", "direct", "直接复制"),
    ("dim_date", None, "derive", "fact_behavior.date_key", None, "generate", "从行为数据中日期的范围生成"),
    ("dim_hour", None, "derive", None, None, "generate", "固定0-23小时"),
    ("dim_behavior", None, "derive", None, None, "define", "固定4种行为类型定义"),
]
for rec in lineage:
    cursor.execute("INSERT INTO metadata_lineage VALUES (NULL, ?, ?, ?, ?, ?, ?, ?)", rec)
conn.commit()
print(f"   已记录 {len(lineage)} 条血缘关系")

# 展示
for r in lineage:
    src = f"{r[3]}.{r[4]}" if r[4] else (r[3] or "系统生成")
    tgt = f"{r[0]}.{r[1]}" if r[1] else f"{r[0]}(全表)"
    print(f"      {tgt:>35}  <-  {src:<50}  [{r[5]:8s}]")

# ==========================================
# 6. 物化视图（性能优化）
# ==========================================
print("\n[6] 物化视图 (查询性能优化)")
cursor.executescript("""
    DROP TABLE IF EXISTS mv_daily_behavior;
    CREATE TABLE mv_daily_behavior AS
    SELECT d.full_date, d.year, d.month, d.day_name, d.is_weekend,
           b.behavior_name,
           b.funnel_stage,
           COUNT(*) AS 事件数,
           COUNT(DISTINCT f.user_id) AS 活跃用户
    FROM fact_behavior f
    JOIN dim_date d ON f.date_key = d.date_key
    JOIN dim_behavior b ON f.behavior_key = b.behavior_key
    GROUP BY d.full_date, b.behavior_name;

    DROP TABLE IF EXISTS mv_category_stats;
    CREATE TABLE mv_category_stats AS
    SELECT i.item_category AS category_id,
           b.behavior_name,
           COUNT(*) AS 事件数,
           COUNT(DISTINCT f.user_id) AS 用户数
    FROM fact_behavior f
    JOIN dim_item i ON f.item_id = i.item_id
    JOIN dim_behavior b ON f.behavior_key = b.behavior_key
    GROUP BY i.item_category, b.behavior_name;
""")
mv1 = conn.execute("SELECT COUNT(*) FROM mv_daily_behavior").fetchone()[0]
mv2 = conn.execute("SELECT COUNT(*) FROM mv_category_stats").fetchone()[0]
print(f"   mv_daily_behavior: {mv1:,} 行 (按天+行为预聚合)")
print(f"   mv_category_stats: {mv2:,} 行 (按品类+行为预聚合)")

# ==========================================
# 生成报告
# ==========================================
print("\n" + "=" * 60)
print("[REPORT] 数据质量报告")
print("=" * 60)
print(f"\n   总检查: {len(checks)} | 通过: {passed} | 失败: {failed} | 通过率: {passed/max(len(checks),1)*100:.0f}%")
if failed > 0:
    for c in checks:
        if c["status"] != "PASS":
            print(f"   [ISSUE] {c['check']}: {c['detail']}")
else:
    print("   [ALL CLEAR] 真实数据质量良好！")

conn.close()
print("\n[OK] 数据质量监控 + 血缘 + 物化视图完成！")
