# 电商用户行为数据仓库项目

基于 **阿里天池移动推荐数据集**（1225万条真实用户行为记录）构建的完整数据仓库。

## 数据结构

| 源文件 | 行数 | 字段 |
|---|---|---|
| `tianchi_mobile_recommend_train_user.csv` | 12,256,906 | user_id, item_id, behavior_type, user_geohash, item_category, time |
| `tianchi_mobile_recommend_train_item.csv` | 480,723 | item_id, item_geohash, item_category |

## 数据仓库模型（星型模型）

```
源数据                         维度表                    事实表
                          dim_date (31行)
                          dim_hour (24行)
user.csv ──────────────── dim_behavior (4行) ──── fact_behavior (1225万行)
item.csv ──────────────── dim_item (48万行)
                          dim_category (991行)
```

行为类型: 1=浏览, 2=收藏, 3=加购, 4=购买

## 项目结构

```
├── src/
│   ├── 01_etl_pipeline.py       # ETL: 提取→清洗→维度建模→事实表加载
│   ├── 02_olap_analysis.py      # OLAP分析: 转化漏斗/日活/时段/品类排行
│   └── 03_data_quality.py       # 数据质量监控+血缘追踪+物化视图
├── warehouse.db                 # SQLite数据仓库
├── output_*.png                 # 分析图表
└── user_behavior_data/          # 原始数据集
```

## 运行

```bash
pip install pandas matplotlib
python src/01_etl_pipeline.py    # ETL (约1-2分钟, 1225万行)
python src/02_olap_analysis.py   # 多维分析
python src/03_data_quality.py    # 质量监控+血缘
```

## 项目亮点

1. **真实数据**: 1225万条天猫用户行为, 比模拟数据有说服力
2. **完整ETL**: 数据清洗(空值填充/时间解析) → 星型模型(5维1事实)
3. **转化漏斗分析**: 浏览→收藏→加购→购买 全链路转化(购买率0.98%)
4. **数据质量监控**: 发现3个真实数据问题(重复/孤品/日期异常)
5. **数据血缘**: 记录每条数据的来源链路(CSV→Staging→维度/事实)
6. **性能优化**: 物化视图预聚合, 常用查询直接从124行取而非1225万行
