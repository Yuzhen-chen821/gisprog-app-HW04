"""屏東縣 YouBike 2.0 站點即時狀態地圖。"""

import gzip
import json

from ipyleaflet import TileLayer
from leafmap.leafmap import Map as LeafmapMap
import pandas as pd
import plotly.express as px
import solara

from tdx import 即時模式, 快照資料夾, 取得即時資料

狀態們 = ["正常", "空車", "滿站", "暫停營運"]
狀態顏色 = {
    "正常": "#35b779",
    "空車": "#440154",
    "滿站": "#fde725",
    "暫停營運": "#e76f51",
    "尚無狀態資料": "#808080",
}


def 讀取快照更新時間(檔名):
    """讀取專案快照內最新的 UpdateTime；讀取失敗時回傳說明。"""
    路徑 = 快照資料夾 / 檔名
    try:
        with gzip.open(路徑, "rt", encoding="utf-8") as 檔案:
            記錄 = json.load(檔案)
        時間欄位 = pd.to_datetime(
            [資料.get("UpdateTime") for 資料 in 記錄], errors="coerce"
        )
        最新時間 = 時間欄位.max()
        if pd.isna(最新時間):
            return "快照未提供 UpdateTime"
        return 最新時間.isoformat()
    except (OSError, json.JSONDecodeError, ValueError) as 錯誤:
        return f"無法讀取（{type(錯誤).__name__}）"


站點快照更新時間 = 讀取快照更新時間("station_PingtungCounty.json.gz")
Availability快照更新時間 = 讀取快照更新時間(
    "availability_PingtungCounty.json.gz"
)


def 格式化數量(數值):
    """將站點數量格式化；缺值以「無資料」呈現。"""
    if pd.isna(數值):
        return "無資料"
    return str(int(數值))


def 建立站點GeoJSON(資料):
    """將站點資料轉成地圖使用的 GeoJSON 點圖層。"""
    features = []
    for row in 資料.to_dict("records"):
        if pd.isna(row["經度"]) or pd.isna(row["緯度"]):
            continue

        資料時間 = row["UpdateTime"]
        if pd.isna(資料時間):
            資料時間 = "無資料"
        else:
            資料時間 = 資料時間.strftime("%Y-%m-%d %H:%M:%S")
        是否缺少狀態 = row["狀態"] == "尚無狀態資料"
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "站名": row["站名"],
                    "狀態": row["狀態"],
                    "可借車數": (
                        "尚無狀態資料"
                        if 是否缺少狀態
                        else 格式化數量(row["可借車"])
                    ),
                    "可還空位": (
                        "尚無狀態資料"
                        if 是否缺少狀態
                        else 格式化數量(row["可還空位"])
                    ),
                    "資料時間": 資料時間,
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(row["經度"]), float(row["緯度"])],
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def 建立YouBike地圖(資料):
    """建立屏東縣 YouBike 站點地圖。"""
    底圖 = TileLayer(
        url="https://wmts.nlsc.gov.tw/wmts/EMAP/default/EPSG:3857/{z}/{y}/{x}",
        name="臺灣通用電子地圖",
        attribution=(
            '底圖：<a href="https://maps.nlsc.gov.tw/">'
            "內政部國土測繪中心</a>"
        ),
        base=True,
    )
    if 資料.empty:
        中心點 = (22.34, 120.65)
    else:
        緯度 = 資料["緯度"].dropna()
        經度 = 資料["經度"].dropna()
        中心點 = (
            float((緯度.min() + 緯度.max()) / 2),
            float((經度.min() + 經度.max()) / 2),
        )

    地圖 = LeafmapMap(center=中心點, zoom=9, basemap=底圖)
    地圖.layout.width = "100%"
    地圖.layout.height = "460px"

    GeoJSON = 建立站點GeoJSON(資料)
    if GeoJSON["features"]:
        def 站點樣式(feature):
            顏色 = 狀態顏色.get(feature["properties"]["狀態"], "#808080")
            return {
                "color": 顏色,
                "fillColor": 顏色,
                "fillOpacity": 0.85,
                "weight": 1,
            }

        地圖.add_geojson(
            GeoJSON,
            layer_name="YouBike 站點",
            info_mode="on_click",
            point_style={"radius": 7},
            style_callback=站點樣式,
            # 依目前顯示的完整站點範圍自動縮放，初始畫面可涵蓋全縣。
            zoom_to_layer=True,
        )

    地圖.add_legend(title="站點狀態", legend_dict=狀態顏色)
    return 地圖


def 篩選站點資料(資料, 狀態):
    """依站點狀態篩選；選擇全部時保留所有站點。"""
    if 狀態 == "全部":
        return 資料.copy()
    return 資料.loc[資料["狀態"] == 狀態].copy()


def 建立站點狀態統計(資料):
    """依目前資料計算各種站點狀態數量。"""
    return (
        資料["狀態"]
        .value_counts()
        .reindex(狀態們, fill_value=0)
        .rename_axis("站點狀態")
        .reset_index(name="站點數")
    )


@solara.component
def 摘要卡片(標題, 數值, 顏色, 說明=None):
    with solara.Card(title=標題, style={"height": "100%", "min-width": "0"}):
        solara.Markdown(
            f"## {數值}",
            style={"color": 顏色, "margin": "0", "font-size": "2rem"},
        )
        if 說明:
            solara.Markdown(說明, style={"font-size": "0.85rem", "margin-top": "4px"})


@solara.component
def Page():
    solara.Title("屏東縣 YouBike 站點即時狀態")
    solara.Style(
        """
        html, body, #root, #solara-main {
            width: 100%;
            max-width: 100%;
            min-width: 0;
        }

        @media (max-width: 600px) {
            *,
            *::before,
            *::after {
                box-sizing: border-box;
            }

            html,
            body,
            #root,
            #solara-main,
            #solara-main .v-application,
            #solara-main .v-application__wrap,
            #solara-main .v-main,
            #solara-main .v-container {
                width: 100%;
                max-width: 100%;
                min-width: 0;
            }

            #solara-main .v-container {
                padding-right: 12px;
                padding-left: 12px;
            }

            #solara-main .v-row,
            #solara-main .v-col,
            #solara-main .v-card {
                min-width: 0;
                max-width: 100%;
            }

            #solara-main .v-row {
                width: 100%;
                margin-right: 0 !important;
                margin-left: 0 !important;
            }

            #solara-main .v-col {
                flex: 0 0 100%;
                width: 100%;
                padding-right: 6px;
                padding-left: 6px;
            }

            #solara-main .v-card,
            #solara-main .leaflet-container,
            #solara-main .js-plotly-plot,
            #solara-main .solara-dataframe {
                width: 100%;
                min-width: 0;
            }

            #solara-main .v-card-title,
            #solara-main .v-card-subtitle,
            #solara-main p,
            #solara-main h1,
            #solara-main h2,
            #solara-main h3,
            #solara-main td,
            #solara-main th {
                overflow-wrap: anywhere;
            }

            #solara-main .leaflet-container {
                width: 100% !important;
                max-width: 100% !important;
                height: 380px !important;
            }

            #solara-main .leaflet-control-layers,
            #solara-main .leaflet-control-layers-expanded {
                max-width: calc(100% - 48px);
                max-height: 45%;
                overflow-y: auto;
            }

            #solara-main .js-plotly-plot,
            #solara-main .plot-container,
            #solara-main .svg-container {
                width: 100% !important;
                max-width: 100% !important;
                min-width: 0 !important;
            }

            #solara-main .v-table__wrapper,
            #solara-main .v-data-table__wrapper {
                width: 100%;
                max-width: 100%;
                min-width: 0;
                overflow-x: auto !important;
                overscroll-behavior-x: contain;
            }

            #solara-main .v-table__wrapper table,
            #solara-main .v-data-table__wrapper table,
            #solara-main table {
                min-width: 620px;
            }

            #solara-main .solara-dataframe,
            #solara-main .solara-dataframe > div {
                max-width: 100%;
                min-width: 0;
                overflow-x: auto;
                overscroll-behavior-x: contain;
            }
        }
        """
    )
    with solara.Column(
        style={
            "max-width": "1440px",
            "width": "100%",
            "margin": "0 auto",
            "padding": "12px",
            "box-sizing": "border-box",
            "min-width": "0",
        }
    ):
        solara.Markdown("# 屏東縣 YouBike 2.0 站點營運概況")

        try:
            資料包 = 取得即時資料()
        except Exception as 錯誤:
            solara.Error(
                "目前無法載入屏東縣站點資料。請確認快照檔案可讀，或檢查 TDX 設定。"
            )
            solara.Markdown(f"載入錯誤：`{type(錯誤).__name__}`")
            return

        有狀態資料 = 資料包["表"]
        無狀態資料 = 資料包["無狀態站點"].copy()
        無狀態資料["狀態"] = "尚無狀態資料"
        無狀態資料["可借車"] = pd.Series(
            pd.NA, index=無狀態資料.index, dtype="Int64"
        )
        無狀態資料["可還空位"] = pd.Series(
            pd.NA, index=無狀態資料.index, dtype="Int64"
        )
        無狀態資料["UpdateTime"] = pd.NaT
        全部資料 = pd.concat([有狀態資料, 無狀態資料], ignore_index=True)
        狀態統計 = 建立站點狀態統計(有狀態資料)
        狀態數量 = dict(zip(狀態統計["站點狀態"], 狀態統計["站點數"]))
        總站點數 = 資料包["總站點數"]
        有效Availability = 有狀態資料.loc[
            有狀態資料["ServiceStatus"].notna()
        ]
        營運中Availability = 有效Availability.loc[
            有效Availability["ServiceStatus"] == 1
        ]
        營運中有狀態站數 = len(營運中Availability)
        零車有效狀態資料 = 有效Availability.loc[
            有效Availability["可借車"] == 0
        ]
        缺少狀態零車數 = int(
            (
                有狀態資料["ServiceStatus"].isna()
                & 有狀態資料["可借車"].eq(0)
            ).sum()
        )
        if len(有效Availability):
            零車條件 = 有效Availability["可借車"].eq(0)
            營運中空車站數 = int(
                (零車條件 & 有效Availability["ServiceStatus"].eq(1)).sum()
            )
            非營運零車站數 = int(
                (零車條件 & 有效Availability["ServiceStatus"].eq(0)).sum()
            )
            其他狀態零車站數 = (
                len(零車有效狀態資料)
                - 營運中空車站數
                - 非營運零車站數
            )
            if 營運中有狀態站數:
                營運中空車率 = 營運中空車站數 / 營運中有狀態站數 * 100
                營運中空車率文字 = f"{營運中空車率:.2f}%"
                計算基準文字 = (
                    f"計算基準：{營運中空車站數}／{營運中有狀態站數} "
                    "個營運中且有狀態資料站點"
                )
            else:
                營運中空車率文字 = "無資料"
                計算基準文字 = "沒有營運中且有狀態資料的站點"

            空車站顯示 = f"{營運中空車站數} 站"
            空車站說明行 = [
                f"營運中空車率：{營運中空車率文字}",
                f"營運中空車站：{營運中空車站數} 站",
                f"非營運空車站：{非營運零車站數} 站",
                計算基準文字,
            ]
            if 其他狀態零車站數:
                空車站說明行.append(
                    f"其他 ServiceStatus 的零車記錄：{其他狀態零車站數} 站（未納入營運率）"
                )
            空車站說明 = "  \n".join(空車站說明行)
        else:
            空車站顯示 = "無資料"
            空車站說明 = "Availability 無有效狀態資料；營運中空車率：無資料"
        if 缺少狀態零車數:
            空車站說明 += (
                f"  \nServiceStatus 缺漏的零車記錄：{缺少狀態零車數} 站（未納入營運率）"
            )

        if 總站點數:
            無狀態站比例 = len(無狀態資料) / 總站點數 * 100
            無狀態站說明 = f"占全部 {總站點數} 站的 {無狀態站比例:.2f}%"
        else:
            無狀態站說明 = "全部站點數為 0，無法計算比例"

        solara.Markdown("整合站點空間分布與營運資訊，呈現屏東縣 YouBike 服務現況。")
        with solara.ColumnsResponsive(12, small=12, medium=4, large=4):
            摘要卡片(
                "正常營運站點",
                f"{狀態數量.get('正常', 0)} 站",
                狀態顏色["正常"],
                "依目前 ServiceStatus 狀態分類計算",
            )
            摘要卡片(
                "空車站點",
                空車站顯示,
                "#D97706",
                空車站說明,
            )
            摘要卡片(
                "尚無狀態資料",
                f"{len(無狀態資料)} 站",
                狀態顏色["尚無狀態資料"],
                無狀態站說明 + "；不代表故障或停用",
            )
        solara.Markdown(
            f"統計範圍：Station 共 **{總站點數}** 站；"
            f"Availability 配對且 ServiceStatus 有效者 **{len(有效Availability)}** 站；"
            f"其中 ServiceStatus=1 **{營運中有狀態站數}** 站。  \n"
            f"營運狀態圖表依既有狀態分類顯示空車 **{狀態數量.get('空車', 0)}** 站；"
            "空車摘要依 AvailableRentBikes = 0 計算，因此也包含 ServiceStatus=0 的非營運站。"
        )

        狀態 = solara.use_reactive("全部")
        站名搜尋 = solara.use_reactive("")
        排序方式 = solara.use_reactive("站名（A 到 Z）")

        def 套用圖表篩選(事件):
            if not 事件:
                return
            點擊資料 = 事件.get("points", {})
            點擊類別 = 點擊資料.get("xs", [])
            if 點擊類別 and 點擊類別[0] in 狀態們:
                狀態.value = 點擊類別[0]

        def 清除篩選():
            狀態.value = "全部"
            站名搜尋.value = ""
            排序方式.value = "站名（A 到 Z）"

        狀態選項 = ["全部"] + 狀態們 + ["尚無狀態資料"]
        狀態資料 = 篩選站點資料(全部資料, 狀態.value)
        地圖 = 建立YouBike地圖(狀態資料)

        圖 = px.bar(
            狀態統計,
            x="站點狀態",
            y="站點數",
            color="站點狀態",
            color_discrete_map=狀態顏色,
            category_orders={"站點狀態": 狀態們},
            title="各站點營運狀態分布",
            labels={"站點狀態": "站點狀態", "站點數": "站點數"},
        )
        圖.update_layout(
            autosize=True,
            height=360,
            clickmode="event+select",
            margin={"l": 8, "r": 8, "t": 60, "b": 8},
        )

        solara.Markdown("## 站點空間分布與營運圖表")
        with solara.ColumnsResponsive(12, large=[7, 5]):
            with solara.Column(style={"min-width": "0", "max-width": "100%"}):
                with solara.Card(
                    title="屏東縣站點地圖",
                    subtitle=(
                        "灰色標記表示目前 Availability 快照中找不到對應資料；"
                        "點選標記查看站點資訊"
                    ),
                    style={"min-width": "0", "overflow": "hidden"},
                ):
                    solara.display(地圖)
            with solara.Column(style={"min-width": "0", "max-width": "100%"}):
                with solara.Card(
                    title="營運狀態統計",
                    subtitle="點擊長條可同步篩選下方站點表格",
                    style={"min-width": "0", "overflow": "hidden"},
                ):
                    solara.FigurePlotly(圖, on_click=套用圖表篩選)

        solara.Markdown("## 搜尋與篩選站點")
        with solara.ColumnsResponsive(12, medium=4):
            solara.InputText(
                "站名搜尋",
                value=站名搜尋,
                placeholder="輸入站名關鍵字",
                clearable=True,
                continuous_update=True,
                style={"min-width": "0", "width": "100%"},
            )
            solara.Select(
                label="站點狀態",
                value=狀態,
                values=狀態選項,
            )
            solara.Select(
                label="排序方式",
                value=排序方式,
                values=[
                    "站名（A 到 Z）",
                    "可借車數（多到少）",
                    "可還空位（多到少）",
                ],
            )

        顯示資料 = 篩選站點資料(全部資料, 狀態.value)
        關鍵字 = (站名搜尋.value or "").strip().casefold()
        if 關鍵字:
            符合站名 = 顯示資料["站名"].map(
                lambda 站名: 關鍵字 in str(站名).casefold()
            )
            顯示資料 = 顯示資料.loc[符合站名].copy()

        排序欄位 = {
            "站名（A 到 Z）": ("站名", True),
            "可借車數（多到少）": ("可借車", False),
            "可還空位（多到少）": ("可還空位", False),
        }
        排序欄, 遞增 = 排序欄位[排序方式.value]
        顯示資料 = 顯示資料.sort_values(
            排序欄,
            ascending=遞增,
            na_position="last",
            kind="stable",
        )
        solara.Markdown(f"目前顯示 **{len(顯示資料)}** / {總站點數} 個站點。")
        with solara.Row():
            solara.Button("清除篩選", on_click=清除篩選, text=True)

        顯示表格 = 顯示資料[
            ["站名", "狀態", "可借車", "可還空位", "UpdateTime"]
        ].rename(
            columns={
                "可借車": "可借車數",
                "UpdateTime": "資料更新時間（台灣時間）",
            }
        )
        顯示表格["資料更新時間（台灣時間）"] = 顯示表格[
            "資料更新時間（台灣時間）"
        ].map(
            lambda 時間: "無資料"
            if pd.isna(時間)
            else 時間.strftime("%m-%d %H:%M")
        )
        with solara.Card(
            title="站點資料表",
            style={"min-width": "0", "overflow": "hidden"},
        ):
            with solara.Div(
                style={
                    "width": "100%",
                    "max-width": "100%",
                    "min-width": "0",
                    "overflow-x": "auto",
                }
            ):
                solara.DataFrame(顯示表格, items_per_page=15, scrollable=True)

        資料時間 = 資料包["資料時間"]
        if pd.isna(資料時間):
            資料時間文字 = "無可用的 TDX UpdateTime"
        else:
            資料時間文字 = str(資料時間)

        抓取時間 = 資料包["抓取時間"]
        if pd.isna(抓取時間):
            抓取時間文字 = "未透過 API 成功取得（目前使用快照）"
            資料來源模式 = (
                "snapshot（快照資料）"
                if not 即時模式
                else "live 設定；本次顯示快照資料"
            )
        else:
            抓取時間文字 = str(抓取時間)
            if 即時模式 and 資料包["錯誤"]:
                資料來源模式 = "live（保留上次成功的 TDX 資料）"
            elif 即時模式:
                資料來源模式 = "live（TDX 資料）"
            else:
                資料來源模式 = "snapshot（快照資料）"

        with solara.Card(title="資料來源與更新時間"):
            solara.Markdown(
                f"**資料模式：** {資料來源模式}  \n"
                "**資料來源：** 交通部 TDx 運輸資料流通服務平台，YouBike 2.0 屏東縣資料  \n"
                f"**資料來源更新時間（UpdateTime）：** {資料時間文字}  \n"
                f"**伺服器抓取時間：** {抓取時間文字}  \n"
                f"**Station 快照 UpdateTime：** {站點快照更新時間}  \n"
                f"**Availability 快照 UpdateTime：** {Availability快照更新時間}  \n"
                "Station 與 Availability 快照可能在不同時間更新；尚無狀態資料表示目前 Availability 快照中找不到對應站點，不代表故障或暫停營運。  \n"
                "**底圖來源：** 內政部國土測繪中心，臺灣通用電子地圖（WMTS）"
            )
        if 資料包["錯誤"]:
            solara.Warning(
                f"TDX 更新失敗：{資料包['錯誤']}。目前畫面保留的資料已依上方資料模式標示。"
            )
