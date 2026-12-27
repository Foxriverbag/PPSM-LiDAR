# PPSM LiDAR

PPSM LiDAR 是面向 LiDAR 与多源遥感数据处理的科研桌面软件。当前稳定版本为 **V0.2.1**，本地 Git 标签为 `v0.2.1`。V0.2.1 的菜单、预留窗口、软件图标及二维地图可视化完善已完成开发、测试和验收。总体目标和开发约束见 [PROJECT_DESIGN.md](PROJECT_DESIGN.md) 与 [AGENTS.md](AGENTS.md)。

## 当前状态

- 已建立项目独立 Conda 环境和基础目录；已记录本机验证过的 Python 与主要依赖版本。
- 已有可启动的主界面框架，二维地图可显示本地 GeoTIFF、Shapefile、GeoJSON 和 GeoPackage。
- 三维视图可只读加载 LAS/LAZ，按高程着色、旋转缩放平移，并分块提取有限数量的显示点。
- 图层可显隐、排序、调整透明度、改变矢量颜色、设置单波段栅格色带、定位和移除；地图可缩放、平移并显示经纬度，可在无底图、OpenStreetMap、天地图影像、Esri World Imagery 和 OpenTopoMap 之间切换。
- 真实 ATL03 光子剖面、GEDI L1B 接收波形和光子高程统计图已接入；项目保存恢复、后台点云基础统计及进度日志已接入。V0.2 Step 1–8 与版本总体验收均已完成。
- V0.2.1 已按规划建立项目、机载 LiDAR、ICESat-2、GEDI、多源数据、森林参数反演、精度评价、工具、视图和帮助菜单；未实现功能仅提供明确标记的待开发窗口，不执行计算或下载。
- 开发步骤及验收状态见 [ROADMAP.md](ROADMAP.md)。

V0.2.1 是当前已验收的稳定源码版本，可从 [GitHub Release](https://github.com/Foxriverbag/PPSM-LiDAR/releases/tag/v0.2.1) 下载。运行方法见下文的 Conda 环境与启动说明。地图资源随附 [第三方许可声明](resources/map/THIRD_PARTY_NOTICES.md)。

软件图标统一存放在 `resources/icons/`。Windows 运行时优先使用 `PPSM_LiDAR_icon.ico`，其他平台使用 `PPSM_LiDAR_icon.png`；应用、主窗口、任务栏、Alt+Tab 和“关于软件”窗口共用同一图标配置。后续 Windows 打包时应将该 ICO 文件同时配置为 EXE 和快捷方式图标，并把整个图标目录纳入发行资源。

## 开发环境

在 Windows PowerShell 中进入本项目目录，然后执行：

```powershell
conda env create --prefix .\.conda --file environment.yml
conda run --prefix .\.conda python -c "import sys; print(sys.executable); print(sys.version)"
```

环境创建后，解释器应位于本项目的 `.conda\python.exe`。`environment.yml` 记录了当前项目环境中验证过的 Python 3.12.16 及主要依赖版本；V0.2.1 没有新增依赖。安装过程中的次级依赖由包管理器解析。已经创建本地环境时，无须重复执行创建命令。

## 启动

在项目根目录执行：

```powershell
conda run --prefix .\.conda python main.py
```

主窗口的面板可拖动、关闭，并通过“视图”菜单重新显示。“视图 → 恢复默认布局”会恢复初始位置。窗口关闭后会保存当前布局，下一次启动时恢复。

如果 PowerShell 显示 `PSReadLine.ReallyRender` 或 `SetCursorPosition` 异常，这是终端输入模块报错。可新开一个 PowerShell 窗口，在项目根目录执行以下命令，临时禁用当前窗口的 PSReadLine 后启动软件：

```powershell
Remove-Module PSReadLine -ErrorAction SilentlyContinue
& ".\.conda\python.exe" ".\main.py"
```

上述禁用只影响当前 PowerShell 窗口，不改变 Conda 环境或系统 Python。若仍不能启动，请提供 Python 的错误输出及所用终端名称。

## 二维地图

通过“项目 → 导入 GeoTIFF…”或“项目 → 导入矢量…”选择本地文件；Shapefile 需保留同名 `.shp`、`.shx`、`.dbf`、`.prj` 等配套文件。图层列表中的勾选框控制显隐，双击图层可定位；列表下方可调整顺序、透明度和矢量颜色。选中单波段数值型 GeoTIFF 后，可点击“栅格渲染设置…”或使用图层右键菜单，选择 Gray、Viridis、Terrain、YlGn、Jet、Plasma 色带及反转方式，并使用有效像元最小—最大值、百分位或手动范围进行显示拉伸。NoData 透明显示；该设置只改变最长边不超过 1600 像素的地图预览，不修改原始像元。

二维地图右下角显示当前选中可见栅格的 Colorbar；可在同一窗口设置显示开关、标题、单位、小数位数和科学计数法。图例默认最多保留两位小数并去除末尾无意义的 0，小数位数可设为 0～8；科学计数法默认关闭。调整数值格式时 Colorbar 标签实时更新，但不改变原始统计值、显示范围或色带映射。修改色带或范围后 Colorbar 同步更新；图层隐藏或移除后自动切换到其他可见栅格或隐藏，不与右下角底图署名重叠。鼠标移过地图时，状态栏显示经纬度；地图显示使用 EPSG:3857，原始数据坐标系不会被改写。

软件启动及新建项目时默认显示天地图影像和中文地名注记；已有项目继续恢复其保存的底图选择。二维地图右上角的“底图”按钮可在 OpenStreetMap、天地图影像、Esri World Imagery、OpenTopoMap 和无底图之间单选切换，选择后面板自动折叠；“视图 → 底图”提供相同功能。切换只改变独立的底图图层，不改变地图中心、缩放、科研图层、经纬网、比例尺或 Colorbar。“无底图”使用无需网络的纯色背景，本地数据仍可离线查看。

“底图服务配置…”用于保存天地图 API Key 和 Esri API Key/访问令牌。认证信息分别保存在当前 Windows 用户的 `%LOCALAPPDATA%\PPSM\lidar_platform\credentials\tianditu.key` 和 `esri.key`，不写入源码、日志或共享项目；项目文件仅保存底图类型和天地图注记开关。天地图采用球面墨卡托 `img_w` 与 `cia_w` 官方 WMTS；Esri 采用需要有效令牌的官方 World Imagery 服务，不使用未授权的公共瓦片地址。在线服务不可用或认证失败时，地图面板和状态栏会提示，本地科研图层继续显示。

在线瓦片只用于当前交互视口，不提供预取或批量下载。OpenStreetMap 遵循其[瓦片使用政策](https://operations.osmfoundation.org/policies/tiles/)；Esri 使用要求见其[官方服务说明](https://developers.arcgis.com/rest/basemap-styles/service-data/)；OpenTopoMap 显示 OpenStreetMap、SRTM 和地图样式署名；天地图显示数据来源及审图信息。所有署名由 OpenLayers 根据当前可见底图显示在地图右下角。

GeoTIFF 只读加载，并生成最长边不超过 1600 像素的显示预览；色带直接基于重投影后的原始数值映射，不对灰度预览二次着色。初次读取统计第一波段全部有效像元的最小值和最大值；百分位使用最多 100 万个最近邻样本，避免为显示目的长期占用整幅大栅格内存。大型矢量数据尚未实现分块显示。缺少坐标系的文件会提示错误，不会被自动指定坐标系。

地图脚本已打包在 `resources/map/` 中，正常运行不需要 Node.js。修改 `visualization/map/` 中的 OpenLayers 源码后，可在该目录执行 `npm ci` 与 `npm run build` 重新生成脚本。

二维地图和三维点云共用主窗口时，程序启动入口会将 Qt 的窗口合成后端设为 OpenGL，以避免 Windows 默认 D3D11 与三维 OpenGL 控件冲突。请通过 `main.py` 启动软件。

## 三维点云

通过“项目 → 导入 LAS/LAZ…”或三维标签中的按钮选择文件。导入前可选择最多显示 20 万、50 万或 100 万点；软件分块读取文件并按文件顺序均匀选取显示点，原始点云不会被抽稀或改写。左键拖动旋转、滚轮缩放、中键拖动平移；右键点击显示点可在状态栏查看恢复后的原始坐标。可调整点大小、重新定位或清空视图。

渲染使用同一个局部参考坐标，原始坐标保留在内存中。多文件仅在坐标系一致时叠加；目前不自动重投影，也不把显示样本用于科学计算。若 LAS/LAZ 文件头缺少坐标系，仍可单独预览；可用“源坐标系…”输入研究者确认的 EPSG、WKT 或 PROJ 定义及高程基准。该说明仅保存在本机软件设置中，不写回原始文件。没有完整投影信息时不要将“WGS84”直接当作 EPSG:4326 指定给米制投影坐标。

本机 VTK/OpenGL 兼容性与性能记录见 [Step 4 验证记录](docs/V0.1_step4_validation.md)。

## 星载观测与统计图

通过“项目 → 导入 ATL03…”选择 `.h5` 文件。光子剖面可切换光束，横轴为沿轨距离，固定以 m 显示；纵轴为 WGS84 椭球高。程序只读加载所选光束前 20 万个光子；屏幕显示最多 10 万个，具体读取和显示数量见图下方。每次导入或切换光束后自动定位全部；顶部“定位全部”可随时恢复完整范围，“清空视图”同时清空关联统计图。这里只绘制原始光子，不做分类、滤波或高程校正。

通过“项目 → 导入 GEDI L1B…”选择通常含 `GEDI01_B` 的 `.h5` 文件。波形分析标签可切换波束和足印序号。横轴为从接收窗首样本起的相对采样时间（ns），按文件中的首末时间偏移计算；纵轴显示“幅度值”。每次导入、切换波束或足印后自动定位全部；顶部也有固定的“定位全部”和“清空视图”按钮。暂不做额外去噪、高斯分解、频谱变换或质量筛选。

导入 ATL03 后，“成果图表”显示本次读取范围内全部有效光子的高程直方图，50 个等宽区间；统计不使用屏幕绘图抽样。可导出 SVG 和 PDF，已有目标文件须确认后才覆盖。当前图表仅反映所选光束和本次读取范围，不能解释为整条轨道的总体统计。真实数据验证见 [Step 5 验证记录](docs/V0.1_step5_validation.md)。

## 项目与后台任务

通过“项目 → 新建项目…”选择一个空文件夹。软件在其中创建 `project.json`、`outputs/`、`cache/`、`logs/`。导入数据后点“保存项目”；重新启动后可用“打开项目…”恢复底图选择与天地图注记状态、地图图层的顺序、显隐、透明度和颜色，以及每个栅格的色带、显示范围、Colorbar 设置和点云、ATL03 光束、GEDI 波束与足印。项目文件只记录原始数据的绝对路径和显示参数，不复制或改写原始文件；底图认证信息不写入项目。如果源文件移动或缺失，恢复时跳过并在日志中提示，项目记录仍保留该路径。

“机载 LiDAR → 点云管理 → 点云基础统计”与左侧“处理工具 → 点云管理 → 点云基础统计”是同一个入口。选择 LAS/LAZ 后，后台完整扫描点云，统计点数、XYZ 范围及均值、分类点数；不使用三维视图的显示样本。“任务管理”显示进度，可请求取消；“日志”与“运行终端”显示结果和错误。有项目时，成功结果保存在 `outputs/stats_*.json`，任务状态和参数写入 `project.json`，日志写入 `logs/session.log`。无项目时只在界面显示结果，保存项目后处理记录可保留。坐标单位和基准遵循源文件，缺失时不自动指定。验证详情见 [Step 6 验证记录](docs/V0.1_step6_validation.md)。

## V0.2 机载处理工具

V0.2 Step 2 的完整点云属性检查、筛选及 Tile 清单可通过 `core.airborne.point_data` 和 `core.airborne.tiles` 在项目环境中独立调用，也可从“机载 LiDAR”菜单或左侧“处理工具”进入。筛选输出须指定新路径，已有文件不会被覆盖；Ground 提取使用 Class 2 且排除 withheld，其他属性筛选条件由调用者明确给出。少量真实 LAS 和临时 LAZ 的验证结果见 [Step 2 记录](docs/V0.2_STEP2_VALIDATION.md)。

V0.2 Step 3 的 `core.airborne.dtm` 可独立计算单 Tile 的 Buffer TIN DTM，也可从“机载 LiDAR → DTM 生成 → 单 Tile DTM 生成”或左侧同名工具进入。选择中心及邻块 LAS、参数、原始 LAS 目录之外的新 GeoTIFF 路径和提供水平 CRS 的参考 GeoTIFF，并确认坐标与高程基准；成果完成后自动加载到二维地图。正常 Tile 的 1 m DTM 与原独立 GeoTIFF 基准逐像元一致，输入、参数和限制见 [Step 3 记录](docs/V0.2_STEP3_VALIDATION.md)。未运行全区。

V0.2 Step 4 的 `core.airborne.normalization` 可独立按外部 DTM 计算逐点离地高度，也可从“机载 LiDAR → 点云归一化”或左侧同名工具进入。选择 LAS/LAZ、DTM GeoTIFF，核对两者水平坐标和高程基准并勾选确认，指定原始 LAS 目录之外的新 LAS/LAZ 路径。成果保留全部原始点、XYZ 和属性，新增 Float64 `height_above_ground`；withheld 点及 DTM 无法采样点的高度为 NaN，负高度保留。原始 LAS 文件头若无 CRS，成果也不擅自补写；高度单位与源 LAS 高程和 DTM 一致。结果面板显示有效、无效和负高度点数，点云成果在三维视图为空时自动预览。1 个真实 LAS 的逐点一致性检核与操作记录见 [Step 4 记录](docs/V0.2_STEP4_VALIDATION.md)。

V0.2 Step 5 的“单 Tile CHM 生成”选择按 `Y_km-X_km` 命名的 LAS/LAZ、外部 DTM、分类代码、分辨率和 P98/P95/Max，默认 Class 1/4、25 m、P98、最小点高 0 m、每像元至少 1 点。只读取核心 Tile 内非 withheld 的指定分类点，从 DTM 逐点采样后生成 Raw CHM；不执行高度范围过滤、森林掩膜或空洞填补。“DSM 生成”独立使用原始 Z，默认取核心区全部非 withheld 点的逐像元最大值、1 m 分辨率，可指定分类；参考 GeoTIFF 仅提供水平 CRS，不参与高程计算。两类成果均另存为 Float32 GeoTIFF，完成后加载到二维地图。算法与界面测试见 [Step 5 记录](docs/V0.2_STEP5_VALIDATION.md)。

V0.2 Step 6 提供“CHM 高度范围筛选”（默认保留 3–35 m，含端点）、“CHM 森林掩膜”（最近邻对齐二值掩膜，保留值为 1 的像元）、“CHM 覆盖与尖刺检查”（只读统计无覆盖和 3×3 八邻域尖刺），以及“异常地面点检查”和“异常地面点修正 DTM”。森林且高度筛选的产品可先运行森林掩膜，再对成果运行高度筛选。Ground 工具沿用原从化规则：10 m 格中位数、3×3 局部参考、`z<0` 或绝对残差超过 30 m；使用前须确认该规则适用于当前数据。修正工具需要中心及真实邻块，另存 DTM 和逐点审计 CSV，不覆盖原始文件。菜单和左侧工具共用入口；参数、后台任务、日志和地图成果的测试见 [Step 6 记录](docs/V0.2_STEP6_VALIDATION.md)。

V0.2 Step 7 提供“多 Tile DTM 批处理”和“多 Tile CHM 批处理”。选择 LAS/LAZ 清单，填写区域名及可选的跨区域来源优先顺序；“批量中心 Tile”留空表示处理选中的全部 Tile，也可填写需要生产的中心文件名，让其余文件仅作邻块支撑。DTM 复用单 Tile 的 Buffer TIN；CHM 使用外部 DTM，直接从逐点高度计算 P98/P95/Max。指定一个已存在的空成果目录，任务在 `results/tiles/` 保存单 Tile，另输出无重叠镶嵌 GeoTIFF、逐 Tile 进度 CSV 和接缝检查 CSV；CHM 还输出有效覆盖掩膜。失败的 Tile 会单独记录；部分成功的批次明确标记“部分失败”。测试输入和验收步骤见 [Step 7 记录](docs/V0.2_STEP7_VALIDATION.md)。

V0.2 Step 8 提供“点云合并”和“点云矩形裁剪”。合并选择至少 2 个 LAS/LAZ，核对各文件水平坐标及高程基准一致后，按文件清单顺序逐块写入新文件；不重投影、不去重。输入点格式、版本、坐标精度和文件头 CRS 须兼容；不同 Tile 的坐标偏移会按原精度精确换算。裁剪使用输入点云原有 XY 坐标填写 xmin、ymin、xmax、ymax，四条边均含端点；可同时设置分类、强度、回波和 withheld 条件，复用 Step 2 的筛选代码。两种工具均要求把成果另存到与原始输入不同的目录，不覆盖已有文件。源文件头缺少 CRS 时成果也不擅自补写；从化数据的平面和高程基准按研究者确认均为 WGS84，使用合并前仍须人工核对输入文件。验证与验收步骤见 [Step 8 记录](docs/V0.2_STEP8_VALIDATION.md)。

“机载 LiDAR”按点云管理、地面点处理、DTM 生成、DSM 生成、点云归一化、CHM 生成排列；左侧“处理工具”使用相同分类的可展开列表。菜单与左侧工具共用入口，右侧设置参数，底部任务管理和日志显示运行状态。点云成果在三维视图为空时自动预览；若已有缺少 CRS 的点云，程序不会自动叠加第二份成果，可核对坐标系后手动导入。Step 8 已经研究者验收。

全屏可在“视图”菜单切换，也可按 F11 切换；全屏时按 Esc 返回普通窗口。“视图 → 恢复默认布局”也会退出全屏。

## 目录

`ui/`、`core/`、`data/`、`visualization/`、`tasks/`、`resources/`、`tests/` 和 `docs/` 分别预留给界面、算法、数据管理、可视化、后台任务、资源、测试和文档。空目录会在加入实际文件后纳入 Git。

## V0.1 验收与限制

十项总体验收要求的逐项结果和验证依据见 [ROADMAP.md](ROADMAP.md)。真实数据的详细验证记录见 `docs/V0.1_step4_validation.md`、`docs/V0.1_step5_validation.md` 和 `docs/V0.1_step6_validation.md`。

- 真实 LAZ、其他坐标系和其他 ATL03/GEDI 产品版本尚未用研究者数据验收；LAZ 目前只用临时测试文件验证读取。
- 点云屏幕显示上限为 100 万点；大型矢量分块显示、海量点云分级加载、正式发行打包尚未实现。
- 成果图表目前只有所选 ATL03 光束在本次读取范围内的光子高程直方图；尚无 GEDI 图表和其他科研统计图。
- 项目引用原始数据的绝对路径；移动源文件或换电脑后，需要让原路径可用。当前仅支持同时运行一个基础统计任务。

## V0.2 验收与限制

十项总体验收要求的逐项依据及本地发布回归见 [V0.2 版本验收记录](docs/V0.2_RELEASE_VALIDATION.md)。各 Step 的实际数据和差异记录分别保留在 `docs/V0.2_STEP*_VALIDATION.md`；软件未运行全区数据，也未制作安装包。

## V0.2.1 菜单与预留窗口

顶部菜单按确认的十个一级菜单和级联结构排列。左侧“处理工具”同步展示机载 LiDAR、ICESat-2、GEDI、多源数据、森林参数反演、精度评价和工具，并与顶部菜单共用功能动作。V0.2 的机载工具继续打开原参数面板；ATL03 原始数据读取与点云可视化、GEDI L1B 原始数据读取与波形可视化复用已有功能。

其他尚未实现的叶子入口会在右侧显示统一预留窗口，列出菜单路径、待开发状态、功能说明、拟输入、拟输出及待确认参数；运行、下载或导出按钮保持禁用，不会创建任务、请求网络或生成结果。测试范围和验收依据见 [V0.2.1 验证记录](docs/V0.2.1_VALIDATION.md)。
