"""以 DuckDB 唯讀查詢 HW10 YouBike Parquet 歷史快照。"""

from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
歷史資料目錄 = PROJECT_DIR / "data" / "history"
快照資料目錄 = 歷史資料目錄 / "availability"
鄉鎮對照表路徑 = 歷史資料目錄 / "站點鄉鎮_屏東縣.parquet"


def 載入歷史資料(連線, 快照清單, 對照表路徑):
    """以唯讀 Parquet 建立記憶體資料表，檢查一對一 JOIN。"""
    快照路徑清單 = [Path(路徑) for 路徑 in 快照清單]
    對照表路徑 = Path(對照表路徑)

    if len(快照路徑清單) != 14:
        raise ValueError(f"預期 14 個快照，實際收到 {len(快照路徑清單)} 個。")

    不存在的快照 = [路徑 for 路徑 in 快照路徑清單 if not 路徑.is_file()]
    if 不存在的快照:
        raise FileNotFoundError("找不到歷史快照：" + ", ".join(map(str, 不存在的快照)))
    if not 對照表路徑.is_file():
        raise FileNotFoundError(f"找不到站點鄉鎮對照表：{對照表路徑}")

    try:
        連線.execute(
            "CREATE OR REPLACE TEMP TABLE history_raw AS SELECT * FROM read_parquet(?)",
            [[路徑.as_posix() for 路徑 in 快照路徑清單]],
        )
        連線.execute(
            "CREATE OR REPLACE TEMP TABLE station_town_lookup AS SELECT * FROM read_parquet(?)",
            [對照表路徑.as_posix()],
        )
        重複UID = 連線.execute("""
            SELECT COUNT(*) FROM (
                SELECT CAST(StationUID AS VARCHAR)
                FROM station_town_lookup
                GROUP BY 1 HAVING COUNT(*) > 1
            )
        """).fetchone()[0]
        if 重複UID:
            raise ValueError("對照表有重複 StationUID，停止 JOIN。")

        原列數 = 連線.execute("SELECT COUNT(*) FROM history_raw").fetchone()[0]
        連線.execute("""
            CREATE OR REPLACE TEMP TABLE history_with_town AS
            SELECT h.*, m.TOWNNAME
            FROM history_raw h LEFT JOIN station_town_lookup m
              ON CAST(h.StationUID AS VARCHAR) = CAST(m.StationUID AS VARCHAR)
        """)
        JOIN列數 = 連線.execute(
            "SELECT COUNT(*) FROM history_with_town"
        ).fetchone()[0]
        if JOIN列數 != 原列數:
            raise AssertionError("JOIN 前後列數不同。")
    except (ValueError, AssertionError):
        raise
    except Exception as 錯誤:
        raise RuntimeError("DuckDB 讀取歷史 Parquet 或建立資料表失敗。") from 錯誤

    return 原列數


def 取得鄉鎮清單(連線):
    """取得非空鄉鎮名稱，供介面選單使用。"""
    try:
        town_rows = 連線.execute("""
            SELECT DISTINCT TOWNNAME
            FROM station_town_lookup
            WHERE TOWNNAME IS NOT NULL
            ORDER BY TOWNNAME
        """).fetchall()
    except Exception as 錯誤:
        raise RuntimeError("無法從 DuckDB 取得鄉鎮清單；請先載入歷史資料。") from 錯誤

    return [row[0] for row in town_rows]


def 查詢鄉鎮歷史(連線, 鄉鎮名稱):
    """以參數化查詢回傳指定鄉鎮各快照的空車站次與比例。"""
    try:
        return 連線.execute("""
            SELECT "抓取時間" AS 快照時間,
                   COUNT(*) FILTER (WHERE ServiceStatus = 1) AS 營運中站次,
                   COUNT(*) FILTER (
                       WHERE ServiceStatus = 1 AND AvailableRentBikes = 0
                   ) AS 空車站次,
                   COUNT(*) FILTER (
                       WHERE ServiceStatus = 1 AND AvailableRentBikes = 0
                   ) * 100.0
                   / NULLIF(COUNT(*) FILTER (WHERE ServiceStatus = 1), 0)
                       AS 空車比例百分比
            FROM history_with_town
            WHERE TOWNNAME = ?
            GROUP BY "抓取時間"
            ORDER BY "抓取時間"
        """, [鄉鎮名稱]).df()
    except Exception as 錯誤:
        raise RuntimeError("DuckDB 查詢鄉鎮歷史失敗；請確認資料已載入且欄位存在。") from 錯誤
