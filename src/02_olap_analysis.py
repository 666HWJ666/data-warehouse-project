"""
第2步：OLAP 多维分析 - 基于真实用户行为数据

核心分析：用户转化漏斗、日活趋势、品类偏好、时段分析
"""

import sqlite3
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib

matplotlib.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False

DB_PATH = "warehouse.db"
conn = sqlite3.connect(DB_PATH)

print("=" * 60)
print("[OLAP] 真实用户行为数据分析")
print("=" * 60)

# ==========================================
# 分析1: 用户转化漏斗
# ==========================================
print("\n[ANALYSIS 1] 用户转化漏斗 (浏览->收藏->加购->购买)")

query1 = """
SELECT
    b.behavior_name,
    b.funnel_stage,
    COUNT(*) AS 事件数,
    COUNT(DISTINCT f.user_id) AS 独立用户数
FROM fact_behavior f
JOIN dim_behavior b ON f.behavior_key = b.behavior_key
GROUP BY b.behavior_name
ORDER BY b.funnel_stage
"""
df_funnel = pd.read_sql(query1, conn)
total_users = df_funnel["独立用户数"].iloc[0]
df_funnel["转化率"] = (df_funnel["独立用户数"] / total_users * 100).round(2)
print(df_funnel.to_string(index=False))

# 可视化漏斗
fig, ax = plt.subplots(figsize=(10, 6))
stages = df_funnel["behavior_name"].values
rates = df_funnel["转化率"].values
bars = ax.barh(stages[::-1], rates[::-1], color=["#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4"])
for bar, rate in zip(bars, rates[::-1]):
    ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height()/2,
            f"{rate}%", va="center", fontsize=12, fontweight="bold")
ax.set_xlabel("转化率 (%)")
ax.set_title("用户行为转化漏斗", fontsize=14, fontweight="bold")
plt.tight_layout()
plt.savefig("output_转化漏斗.png", dpi=150, bbox_inches="tight")
print("[SAVED] output_转化漏斗.png")

# ==========================================
# 分析2: 日活 & 日购买趋势
# ==========================================
print("\n[ANALYSIS 2] 日活用户 & 日购买趋势 (钻取)")

query2 = """
SELECT
    d.full_date,
    d.day_name,
    b.behavior_name,
    COUNT(*) AS 事件数,
    COUNT(DISTINCT f.user_id) AS 活跃用户
FROM fact_behavior f
JOIN dim_date d ON f.date_key = d.date_key
JOIN dim_behavior b ON f.behavior_key = b.behavior_key
WHERE b.behavior_name IN ('浏览', '购买')
GROUP BY d.full_date, b.behavior_name
ORDER BY d.full_date, b.behavior_name
"""
df_trend = pd.read_sql(query2, conn)

# 拆分浏览和购买
views = df_trend[df_trend["behavior_name"] == "浏览"][["full_date", "活跃用户"]].rename(columns={"活跃用户": "日活"})
buys = df_trend[df_trend["behavior_name"] == "购买"][["full_date", "事件数"]].rename(columns={"事件数": "购买量"})
merged = views.merge(buys, on="full_date")

fig, ax1 = plt.subplots(figsize=(14, 6))
ax1.plot(range(len(merged)), merged["日活"], "b-", linewidth=2, label="日活用户")
ax1.set_ylabel("日活用户", color="b")
ax1.tick_params(axis="y", labelcolor="b")
ax2 = ax1.twinx()
ax2.plot(range(len(merged)), merged["购买量"], "r-", linewidth=2, label="日购买量")
ax2.set_ylabel("购买量", color="r")
ax2.tick_params(axis="y", labelcolor="r")
ax1.set_xticks(range(0, len(merged), 3))
ax1.set_xticklabels([str(merged["full_date"].iloc[i])[:10] for i in range(0, len(merged), 3)], rotation=45)
ax1.set_title("日活用户 & 日购买量趋势", fontsize=14, fontweight="bold")
fig.legend(loc="upper left")
plt.tight_layout()
plt.savefig("output_日趋势分析.png", dpi=150, bbox_inches="tight")
print("[SAVED] output_日趋势分析.png")

# ==========================================
# 分析3: 时段偏好分析
# ==========================================
print("\n[ANALYSIS 3] 用户活跃时段分析")

query3 = """
SELECT
    h.time_period AS 时段,
    h.hour_of_day AS 小时,
    b.behavior_name AS 行为,
    COUNT(*) AS 事件数
FROM fact_behavior f
JOIN dim_hour h ON f.hour_key = h.hour_key
JOIN dim_behavior b ON f.behavior_key = b.behavior_key
GROUP BY h.time_period, h.hour_of_day, b.behavior_name
ORDER BY h.hour_of_day, b.funnel_stage
"""
df_hour = pd.read_sql(query3, conn)

# 按时段汇总
period_summary = df_hour.groupby(["时段", "行为"], as_index=False)["事件数"].sum()
period_order = {"凌晨": 0, "早上": 1, "上午": 2, "下午": 3, "晚上": 4}
period_summary["sort_key"] = period_summary["时段"].map(period_order)
period_summary = period_summary.sort_values(["sort_key", "行为"])

print(period_summary.to_string(index=False))

# 按小时热力图
hour_pivot = df_hour.pivot_table(
    index="小时", columns="行为", values="事件数", aggfunc="sum", fill_value=0
)
hour_pivot_pct = hour_pivot.div(hour_pivot.sum(axis=1), axis=0) * 100

fig, ax = plt.subplots(figsize=(12, 6))
hour_pivot_pct.plot(kind="bar", stacked=True, ax=ax, colormap="Set2")
ax.set_xlabel("小时")
ax.set_ylabel("占比 (%)")
ax.set_title("各小时用户行为分布", fontsize=14, fontweight="bold")
ax.legend(title="行为", bbox_to_anchor=(1.05, 1))
plt.tight_layout()
plt.savefig("output_时段分析.png", dpi=150, bbox_inches="tight")
print("[SAVED] output_时段分析.png")

# ==========================================
# 分析4: 品类销售排行 (上卷)
# ==========================================
print("\n[ANALYSIS 4] 品类购买排行")

query4 = """
SELECT
    c.category_id AS 品类ID,
    COUNT(DISTINCT f.user_id) AS 购买用户数,
    COUNT(*) AS 购买次数
FROM fact_behavior f
JOIN dim_item i ON f.item_id = i.item_id
JOIN dim_category c ON i.item_category = c.category_id
WHERE f.behavior_key = 4
GROUP BY c.category_id
ORDER BY 购买次数 DESC
LIMIT 15
"""
df_cat = pd.read_sql(query4, conn)
print(df_cat.to_string(index=False))

# ==========================================
# 分析5: 周末 vs 工作日
# ==========================================
print("\n[ANALYSIS 5] 周末 vs 工作日分析")

query5 = """
SELECT
    CASE WHEN d.is_weekend = 1 THEN '周末' ELSE '工作日' END AS 日期类型,
    b.behavior_name AS 行为,
    ROUND(COUNT(*) * 1.0 / COUNT(DISTINCT d.full_date), 0) AS 日均事件数
FROM fact_behavior f
JOIN dim_date d ON f.date_key = d.date_key
JOIN dim_behavior b ON f.behavior_key = b.behavior_key
GROUP BY d.is_weekend, b.behavior_name
ORDER BY d.is_weekend, b.funnel_stage
"""
df_weekend = pd.read_sql(query5, conn)
print(df_weekend.to_string(index=False))

# ==========================================
# 汇总
# ==========================================
print("\n" + "=" * 60)
print("[SUMMARY] 数据仓库分析总结")
print("=" * 60)

summary = pd.read_sql("""
    SELECT
        COUNT(DISTINCT user_id) AS 总用户数,
        COUNT(DISTINCT item_id) AS 总商品数,
        ROUND(COUNT(*) * 1.0 / COUNT(DISTINCT full_date), 0) AS 日均事件数,
        SUM(CASE WHEN behavior_key = 4 THEN 1 ELSE 0 END) AS 总购买数,
        ROUND(SUM(CASE WHEN behavior_key = 4 THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS 购买转化率
    FROM fact_behavior f
    JOIN dim_date d ON f.date_key = d.date_key
""", conn)
print(f"\n   总用户数:   {summary['总用户数'][0]:,}")
print(f"   总商品数:   {summary['总商品数'][0]:,}")
print(f"   日均事件数: {summary['日均事件数'][0]:,.0f}")
print(f"   总购买数:   {summary['总购买数'][0]:,}")
print(f"   购买转化率: {summary['购买转化率'][0]}%")
print(f"\n   生成图表: output_转化漏斗.png, output_日趋势分析.png, output_时段分析.png")

conn.close()
print("\n[OK] 分析完成！")
