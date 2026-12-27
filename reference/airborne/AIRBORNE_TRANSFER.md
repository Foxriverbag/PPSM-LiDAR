# 机载 LiDAR 算法交接（PPSM LiDAR）

本文件依据本项目现存 Notebook、从化 LAS、区域栅格及进度/QC 文件整理。路径以下均相对于 `D:/geomatics/Subtropical/LasData/LasToCHM/`，另有说明除外。当前已验证的全区生产实例是**从化**；增城与 `02区las` 仅作为边界支撑源参与从化处理，不能据此宣称其全区产品已验证。

## 1. 最终流程和代码位置

| 阶段 | 原理与实际输入、输出 | 代码位置 |
| --- | --- | --- |
| LAS 清单与邻接 | 用 `laspy` 读 Header；文件名 `Y_km-X_km` 定义 1 km Tile；检查 XY 范围、相邻及跨目录重叠。同一空间 Tile 只选一个来源：当前区域优先，缺失时按 `fallback_order` 补邻区。输出清单和支撑索引 CSV。 | `LAS_to_CHM_batch.ipynb` Step 12、13B；足迹图在 `LAS_to_CHM_footprint.ipynb` 后半部分 |
| 原始 DTM | 读中心 Tile 加四周 50 m 范围内的 Class 2、非 withheld Ground；同 XY 去重，`Delaunay` + `LinearNDInterpolator` 建 TIN；在 1100 m 方形范围以 1 m 像元中心采样，再裁为中心 1000×1000。Tile 输出 Float32、NoData `-9999`。 | 批处理 Notebook Step 13D：`read_ground_buffer`、`process_dtm_tile`、写盘循环；区域镶嵌 Step 14B |
| 异常 Ground 修正 | 从原 DTM QC 中选 `below_0_pixels > 0` 的 23 个 Tile。10 m Ground 网格中位数，再取 3×3 网格中位数作约 30 m 局部参考；剔除 `z < 0` **或** `|z - local_reference| > 30 m` 的 Ground，按相同 50 m Buffer TIN 重算。正常 Tile 继承原 DTM；修正 Tile 按精确栅格窗口写入新区域 DTM，含 NoData。 | 批处理 Notebook Step 16：`detect_ground_outliers`、`interpolate_corrected_dtm`、修正与镶嵌单元；实际修正审计见 `outputs/batch/从化/corrected_negative_DTM_tiles/` |
| 点高归一化和 CHM | 只取当前 LAS 核心区 Class 1、4 且非 withheld 的点。从区域 1 m DTM 读取局部窗口，以 `RegularGridInterpolator` 对点 XY 做双线性地面高程采样；`height = z - terrain`，仅保留有限且 `height >= 0` 的点；直接把点高分到目标 CHM 网格，每格计算 `pandas.groupby.quantile(0.98)`，至少 1 点。25 m 时每 Tile 40×40；所有 Tile 镶嵌为区域 CHM。 | 批处理 Notebook Step 13E：`read_canopy_core`、`process_chm_tile`；Step 16 设 25 m/P98 且传入修正 DTM。**P98 直接由点计算，不是从 10 m CHM 重采样。** |
| 独立产品 | Raw CHM 保留；另将 `<3 m` 或 `>35 m` 设 NoData；把 ESA WorldCover 2021 二值森林掩膜以最近邻对齐到 CHM 网格，非森林设 NoData；再输出森林且 3–35 m 的交集。DTM 不做森林掩膜。 | 10 m 版本：批处理 Notebook Step 15；25 m 版本：Step 17 |

依赖：Python、`laspy`、`numpy`、`pandas`、`scipy`（空间三角网、插值、邻域统计）、GDAL Python 绑定 `osgeo.gdal/osr`；`matplotlib` 和 Jupyter/IPython 用于图表及 Notebook 展示。代码依赖前序单元定义的全局变量和路径，尚非独立软件接口。

## 2. 代码版本判定与复用边界

- `LAS_to_CHM_batch.ipynb` 是从化批处理的主要科研代码。Step 13D/13E 给出 DTM、CHM 基础算法；Step 16/17 给出最终修正和 25 m 产品处理。`run_dtm_batch`、`run_chm_batch`、`run_ground_correction`、`run_chm25_batch` 当前默认 `False`，不能把未执行的单元输出当成此次生产日志。
- `LAS_to_CHM.ipynb` 是单 Tile 的 Step 1–11 方法验证，包括分类、点密度、DTM、坡度/残差、归一化、Max/P98/P95、空洞和异常值检查。其 Step 9 空洞填补、Step 11 Max 等版本及末尾 5 m/P95 灵活演示**未用于最终 25 m P98 区域产品**；开头指向已删除的 `LasData/conghua`，现状不能从头直接重跑。
- 批处理 Notebook Step 12B/13/13B/13C 是 Pilot、Buffer 与接缝/跨区域来源验证；Step 13D-1 使用约 310 m 参考窗口的异常点 Pilot，**不是最终批量异常检测参数**。Step 14–15 的 10 m 产品是更早的生产版本，不能当作修正 DTM 后的 25 m 产品。
- `LAS_to_CHM_footprint.ipynb` 保存旧目录和现行三个目录的覆盖图探索。用于理解 Header、Tile 命名与覆盖，不是 DTM/CHM 生产入口；其早期 `conghua/zengcheng` 代码属于旧数据组织。
- 历史讨论中的一次性临时 Python 生产脚本已删除；现存 Step 16 是算法的 Notebook 记录，但与实际运行脚本并非逐行同一版本。例如现存 `correction_summary.csv` 含状态、负像元、耗时和支撑 LAS 等列，Notebook 内的重新生成表列较少；Step 16 的直接写盘循环也不具备实际批处理中的完整续跑/临时文件机制。移植时以**算法定义 + 现存基准成果**做一致性检核，不能把 Notebook 当作已逐行复现过 2174 Tile 运行的证据。Step 16 的 VRT 文件是中间镶嵌记录；最终 DTM 以独立 GeoTIFF 为准。

## 3. 参数：通用接口与从化取值

| 参数/假设 | 本次取值 | 移植判断 |
| --- | --- | --- |
| Tile 大小与命名 | 1000 m；`Y_km-X_km.las` | 数据组织约定，不能默认为任意 LAS 都满足 |
| 坐标 | 代码写栅格时手工构建 WGS84、中央经线 114°、3°高斯–克吕格、假东距 500000 m、单位 m | 从化数据约定；部分 LAS Header CRS 缺失，不能仅凭代码确认所有文件水平/垂直 CRS，尤其高程基准需独立核实 |
| Ground/冠层分类 | Ground 2；冠层 `[1, 4]`；排除 withheld | 本数据分类选择，软件需作为可配置参数并核对新数据分类语义；Class 3/5 没有纳入本次 CHM |
| DTM/CHM 分辨率 | 1 m / 25 m | 算法可参数化；输出网格须与 Tile 边界整除并对齐 |
| Buffer | 50 m，使用真实相邻 LAS 点 | 可配置；邻区来源优先顺序是从化/增城/02区的特定策略 |
| CHM 聚合 | P98；至少 1 点/像元；归一化高度 ≥0 | 百分位、最少点数、阈值可配置；P98 的统计对象是**逐点归一化高度** |
| 异常 Ground | 10 m 参考格、3×3 窗口、双侧残差 >30 m，另有 `z<0` 种子 | **从化特定 QC 决策**；`z<0` 不能默认套到其他地区或其他高程基准 |
| 筛选/掩膜 | 3–35 m（两端保留）；ESA WorldCover 2021 二值森林掩膜 | 研究用途参数/外部数据；掩膜最近邻对齐，森林编码 1、非森林 0 |
| NoData/输出 | Float32、`-9999`；森林掩膜 Byte 0/1 | 文件格式约定；读写须检查有限值、投影、变换和 NoData |

直接可复用的计算主体是 Ground 读取与 TIN、点位 DTM 采样、逐点归一化、像元内分位数、最近邻掩膜对齐及布尔过滤。必要的接口调整是将 Notebook 的全局变量、硬编码从化路径、文件名解析、CRS 与邻区优先表改为显式输入；输出应明确包含栅格与 QC 信息。此处仅说明接口边界，**没有修改或重新实现算法**。

## 4. 已有检核、实测与限制

- 原 DTM QC：`outputs/regional/从化/dtm_extreme_qc.csv` 记录 23 个负高程 Tile；另外 49 个 Tile 超过 1000 m，属于可能的真实山地，未据此删点。单 Tile Notebook 还做过 Ground 5 m 密度、坡度 >60°、Ground 距离 >5/>10 m、TIN 尺度和边界 30 m 残差检查；这些是局部分析，不能等同于全区每 Tile 的独立验收。
- 修正汇总：`outputs/batch/从化/corrected_negative_DTM_tiles/correction_summary.csv` 为 23/23 成功、修正后负像元 0；累计剔除 `z<0` 点 614156、额外局部低残差点 8、高残差点 40。输出 23 个修正 DTM 与逐 Tile 异常点 CSV。曾发现 VRT 的 NoData 透明叠加会使旧值透出，最终区域 DTM 采用修正 Tile 精确窗口写入；当时核对 23/23 窗口逐像元一致，正常区域抽样与旧 DTM 相同。
- 25 m CHM：`outputs/batch/从化/full_batch_P98_25m_corrected_DTM/chm25_progress.csv` 记 2174/2174 成功、失败 0；此前检查无 `.part.tif`。区域 Raw CHM 3240×2560、有效像元 3447122（41.560%）、中位数约 13.95 m，最小约 0.0004 m、最大约 1846.19 m。极高值仍存在，Raw 是未经高度筛选的基准，不代表这些值是真实树高。
- 25 m 过滤产品实测：3–35 m 有效像元 3246985；森林 Raw 2658907；森林且 3–35 m 2623264（31.627%），范围约 3.000–34.999 m。图见 `outputs/regional/从化/从化_CHM_P98_25m_filtered_qc.png`。产品网格、投影、NoData 已与 Raw 对齐检查；WorldCover 分类精度及其局部配准误差没有独立地面真值评估。
- Step 14 的 `step14a_tile_manifest.csv`、`step14c_seam_qc.csv` 及相应 PNG 是**旧 10 m 批次**的 QC；不能直接引用为新 25 m CHM 的完整接缝检核。新 25 m 成果做过全区浏览和结构/统计检查；逐边界定量 QC、极高冠层点来源和全部高程基准尚待确认。
- 本机当前 `outputs/batch/从化/full_batch_DTM_1m/` 无原逐 Tile DTM 文件；原区域 DTM GeoTIFF 仍在。旧 VRT 若引用已移走的 Tile 文件可能失效，做一致性测试应优先打开独立 GeoTIFF。`final_products.csv` 含早期 10 m 和新 25 m 清单；留意它是清单而非运行日志。

## 5. 一致性测试数据与基准路径

| 用途 | 路径 |
| --- | --- |
| 输入 LAS（全区） | `D:/geomatics/Subtropical/LasData/从化/`；邻区支撑 `D:/geomatics/Subtropical/LasData/增城/`、`D:/geomatics/Subtropical/LasData/02区las/` |
| 异常 Tile 样例 | `D:/geomatics/Subtropical/LasData/从化/2629.0-477.0.las`；修正成果和异常点表在 `outputs/batch/从化/corrected_negative_DTM_tiles/2629.0-477.0_*` |
| 另一低地及山地样例 | `D:/geomatics/Subtropical/LasData/从化/2589.0-449.0.las`、`2593.0-460.0.las`；同名修正 Tile 与 QC 图在上述修正目录 |
| DTM 对照 | `outputs/regional/从化/从化_DTM_1m_buffer50m.tif`（旧）；`outputs/regional/从化/从化_DTM_1m_ground_filtered_abs30m.tif`（最终） |
| CHM 对照 | `outputs/regional/从化/从化_CHM_P98_25m_corrected_DTM_raw.tif`；同目录的 `_3to35m.tif`、`_forest.tif`、`_forest_3to35m.tif` |
| 森林掩膜 | `ancillary/ESA_WorldCover_2021_v200/Conghua_ESA_WorldCover_2021_ForestMask_10m.tif`；25 m 对齐成果 `outputs/regional/从化/从化_ESA_WorldCover_2021_ForestMask_25m_aligned.tif` |
| 批次证据 | `outputs/regional/从化/dtm_extreme_qc.csv`、`outputs/batch/从化/corrected_negative_DTM_tiles/correction_summary.csv`、`outputs/batch/从化/full_batch_P98_25m_corrected_DTM/chm25_progress.csv` |

建议后续一致性检核按同一 LAS、同一支撑来源、相同网格和参数对比：Ground 异常点集合、修正 Tile 的有效/NoData 像元与数值、点位归一化高度、25 m 像元 P98，以及森林/3–35 m 的有效像元集合。当前未新增测试代码，也未修改原科研代码。

## 6. 迁移补充信息

### 原科研 Python 环境

2026-11-30 从本机 Notebook 使用的 `E:/Software/anaconda3/envs/gee/python.exe` 实际读取：Python 3.12.9、NumPy 2.2.4、Pandas 2.2.2、SciPy 1.17.0、laspy 2.7.0、GDAL Python 绑定对应 GDAL 3.12.1、Matplotlib 3.10.1、IPython 9.0.2。属于**当前环境版本快照**；没有保存当时全区产品生成时的锁定环境文件，因此不能确认生产当天各依赖版本与现在完全一致。数值迁移测试应记录新软件的版本，尤其比较 SciPy TIN/插值、Pandas 分位数及 GDAL 栅格读写行为。

### 正常 Tile 的输入与基准

- 输入：`D:/geomatics/Subtropical/LasData/从化/2587.0-453.0.las`。DTM 的 50 m Buffer 还会读取支撑索引中与其扩展范围相交的相邻 LAS，不能只凭这个单文件重算带 Buffer DTM。
- 25 m P98 Tile 基准：`outputs/batch/从化/full_batch_P98_25m_corrected_DTM/2587.0-453.0_CHM_P98_25m_corrected_DTM_raw.tif`（40×40）。
- DTM 基准：从 `outputs/regional/从化/从化_DTM_1m_ground_filtered_abs30m.tif` 按 Tile 左下角 `(453000, 2587000)`、1 km×1 km 范围读取 1000×1000 窗口。原逐 Tile DTM 文件当前缺失。
- 原 DTM 的 `dtm_extreme_qc.csv` 记录该 Tile 为 1000000 个有效像元、负像元 0、高于 1000 m 像元 0，最小值约 38.439 m、最大值约 148.546 m。它是**常规流程样例**，不用于验证异常点修正分支。

### 单 Tile Notebook 中可复用的 QC 方法

以下位置均在 `LAS_to_CHM.ipynb`；方法可作为软件 QC 功能参考，原 Notebook 的输入路径需要更新。它们是检查方法，并非最终 25 m 产品的必经计算步骤。

| 检查目的 | 单元 ID / 步骤 | 方法 |
| --- | --- | --- |
| LAS 分类与空间分布 | Step 1 `metadata`、`classification-returns`、`density-coverage`；Step 2 `step2-class-table`、`step2-plan-view`、`step2-profiles` | Header、类别/回波计数、密度、平面分布及剖面 |
| Ground 支撑 | Step 3 `step3-ground-qc`、`step3-ground-density-5m` | Ground 高程分布与 5 m 网格点密度 |
| DTM 地形、回采样与局部异常 | Step 5 `step5-slope-support`、`step5-residuals`、`step5-residual-outliers`、`step5-profiles`；补充 `step5-tin-scale`、`step5-extreme-slope-local`、`step5-low-support-stats`、`step5-low-support-local`、`step5-boundary-comparison` | 坡度、最近 Ground 距离、Ground 回采样残差、TIN 尺度、>60° 局部区域、>5/>10 m 低支撑区、边界 30 m 与内部对照 |
| 归一化高度 | Step 7 `step7-height-stats`、`step7-class-ground`、`step7-distributions`、`step7-profiles` | 高度分布、按类别统计、负高与极高点定位 |
| CHM 覆盖与异常 | Step 8 `step8-statistics`、`step8-maps`；Step 9 `step9-gap-types`、`step9-qc`；Step 10 `step10-outlier-stats`、`step10-max-locations`、`step10-maps` | 有效像元和点数覆盖、空洞类型、极端 CHM 值及其空间位置。Step 9 的填补结果仅作试验，不应默认写入最终产品 |
| 输出一致性 | Step 4 `step4-output-check`；Step 11 `step11-output-check` | 回读尺寸、坐标变换、NoData 与 CRS |

这些 QC 单元主要在单 Tile 上执行；迁移后需用新区域的实际数据重新验证阈值与全区汇总逻辑，不能直接把单 Tile 的通过结论推广到全部 LAS。
