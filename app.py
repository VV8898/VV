# -*- coding: utf-8 -*-
"""语音指标内部查询工具 —— Flask 后端

配合同目录下的 index.html 使用，内部自用，不含权限体系。

启动步骤：
    1) 安装依赖：pip install flask pymysql openpyxl
    2) 按需修改下方「配置区」中的数据库账号密码（也可用环境变量覆盖）
    3) 启动：python app.py
    4) 浏览器打开 http://127.0.0.1:5000
"""

import csv
import io
import json
import logging
import os
import queue
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import date, datetime
from decimal import Decimal

import pymysql
from flask import Flask, jsonify, request, send_file

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ==========================================================================
# 配置区
# ==========================================================================
DB_CONFIG = {
    "host": os.environ.get("VOICE_DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("VOICE_DB_PORT", "3306")),
    "user": os.environ.get("VOICE_DB_USER", "root"),
    "password": os.environ.get("VOICE_DB_PASSWORD", "123456"),
    "database": os.environ.get("VOICE_DB_NAME", "语音"),
    "charset": "utf8mb4",
    "connect_timeout": 10,
    "read_timeout": 600,
    "write_timeout": 600,
}

LIMITS = {
    "default_rows": 1000,      # 页面查询默认返回行数
    "max_rows": 5000,          # 页面查询最大返回行数
    "export_max_rows": 100000, # 单次导出最大行数
    "rate_window": 60,         # 频率保护：统计窗口（秒）
    "rate_max_tasks": 20,      # 频率保护：窗口内最多请求次数
    "preview_rate_max": 80,    # 组合预览：窗口内最多次数（前端自动预览更频繁）
    "max_concurrent": 3,       # 同时执行的查询数上限
    "query_timeout_ms": 120000,  # 单条 SQL 最长执行时间
}

SERVER_HOST = os.environ.get("VOICE_APP_HOST", "127.0.0.1")
SERVER_PORT = int(os.environ.get("VOICE_APP_PORT", "5000"))

# 入库配置（对应原「入库命令 / import_data.py」）
IMPORT_CONFIG = {
    "default_path": BASE_DIR,   # 默认扫描本工具所在目录
    "batch_size": 2000,         # 每批提交行数
    "max_files": 200,           # 单次最多处理的 CSV 个数
    "date_formats": (
        "%Y/%m/%d", "%Y-%m-%d",
        "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H", "%Y-%m-%d %H",
        "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S",
    ),
}

# 需要回填「日期 / 时 / 周 / 月」的地市表（对应「1-地市数据更新内容表.sql」）
DIM_TABLES = [
    "5gsaims业务地市指标分析",
    "epsfb媒体地市分析",
    "kpi地市分析",
    "vonr媒体会话指标地市分析",
    "媒体会话指标地市分析",
]

# ==========================================================================
# 表元数据（白名单，前端只能在这些表/列范围内查询）
#   level: city=地市级  cell=小区级  dim=维表
#   time : 时间过滤列（按天），None 表示该表不做时间过滤
#   id   : 小区/对象ID列；id_kind 决定 CGI 换算方式（nci5g 用 4096，eci4g 用 256）
# ==========================================================================
TABLES = {
    "5gsaims业务地市指标分析": {
        "label": "5G SAIMS 业务（地市）", "level": "city",
        "time": "日期", "week": "周", "city": "市", "id": None, "id_kind": None,
        "core": ["日期", "开始时间", "市"],
    },
    "epsfb媒体地市分析": {
        "label": "EPSFB 媒体会话（地市）", "level": "city",
        "time": "日期", "week": "周", "city": "市", "id": None, "id_kind": None,
        "core": ["日期", "开始时间", "市"],
    },
    "kpi地市分析": {
        "label": "KPI（地市）", "level": "city",
        "time": "日期", "week": "周", "city": "市", "id": None, "id_kind": None,
        "core": ["日期", "开始时间", "市"],
    },
    "vonr媒体会话指标地市分析": {
        "label": "VoNR 媒体会话（地市）", "level": "city",
        "time": "日期", "week": "周", "city": "市", "id": None, "id_kind": None,
        "core": ["日期", "开始时间", "市"],
    },
    "媒体会话指标地市分析": {
        "label": "VoLTE 媒体会话（地市）", "level": "city",
        "time": "日期", "week": "周", "city": "市", "id": None, "id_kind": None,
        "core": ["日期", "开始时间", "市"],
    },
    "5gsaims业务起始小区指标分析": {
        "label": "5G SAIMS 业务（小区，按起始5G小区）", "level": "cell",
        "time": "开始时间", "week": None, "city": "市",
        "id": "起始5G小区", "id_kind": "nci5g",
        "core": ["开始时间", "市", "起始5G小区"],
    },
    "vonr媒体会话指标小区分析": {
        "label": "VoNR 媒体会话（小区，按起呼NCI）", "level": "cell",
        "time": "开始时间", "week": None, "city": "市",
        "id": "起呼NCI", "id_kind": "nci5g",
        "core": ["开始时间", "市", "起呼NCI"],
    },
    "kpi小区分析": {
        "label": "KPI（小区，按 S1AP ECI）", "level": "cell",
        "time": "开始时间", "week": None, "city": "市",
        "id": "S1AP ECI", "id_kind": "eci4g",
        "core": ["开始时间", "市", "S1AP ECI"],
    },
    "媒体会话指标小区分析": {
        "label": "VoLTE 媒体会话（小区，按 S1AP ECI）", "level": "cell",
        "time": "开始时间", "week": None, "city": "市",
        "id": "S1AP ECI", "id_kind": "eci4g",
        "core": ["开始时间", "市", "S1AP ECI"],
    },
    "epsfb媒体小区分析": {
        "label": "EPSFB 媒体会话（小区，按 S1AP ECI）", "level": "cell",
        "time": "开始时间", "week": None, "city": "市",
        "id": "S1AP ECI", "id_kind": "eci4g",
        "core": ["开始时间", "市", "S1AP ECI"],
    },
    "周表": {
        "label": "周表（日期 ↔ 周 对照）", "level": "dim",
        "time": "日期", "week": "周", "city": None, "id": None, "id_kind": None,
        "core": ["日期", "周"],
    },
    "temp": {
        "label": "temp（小区ID临时表）", "level": "dim",
        "time": None, "week": None, "city": None, "id": "id", "id_kind": "nci5g",
        "core": ["id"],
    },
}

# ==========================================================================
# 预设报表（由原「语音」目录中的查询 SQL 整合而来）
#   fields 决定前端展示哪些输入项：
#     date_range  开始/结束日期      date_range2 对比时间段（第二段日期）
#     week_range  起止周             city        地市             ids  小区ID
# ==========================================================================
PRESETS = [
    {
        "id": "city_daily",
        "label": "地市日指标汇总",
        "desc": "5G SAIMS / EPSFB / KPI(VoLTE) / VoNR / VoLTE 五张地市表按天关联汇总",
        "fields": ["date_range", "city"],
    },
    {
        "id": "city_weekly",
        "label": "地市周指标汇总",
        "desc": "同上，按「周」维度汇总（周取自周表 / 地市表的周字段）",
        "fields": ["week_range", "city"],
    },
    {
        "id": "g5_cell_detail",
        "label": "5G 小区级指标明细",
        "desc": "5G SAIMS 起始小区指标 + VoNR 媒体会话，按「日期 + 小区」逐日输出",
        "fields": ["date_range", "ids", "city"],
        "id_kind": "nci5g",
    },
    {
        "id": "g4_cell_detail",
        "label": "4G 小区级指标明细",
        "desc": "KPI 小区 + VoLTE 媒体会话 + EPSFB 媒体会话，按「日期 + 小区」逐日输出",
        "fields": ["date_range", "ids", "city"],
        "id_kind": "eci4g",
    },
    {
        "id": "g5_cell_day",
        "label": "5G 小区按天汇总",
        "desc": "选定小区集合按天汇总（SUM），用于看整体趋势",
        "fields": ["date_range", "ids", "city"],
        "id_kind": "nci5g",
    },
    {
        "id": "g4_cell_day",
        "label": "4G 小区按天汇总",
        "desc": "选定小区集合按天汇总（SUM）：VoLTE 掉话、RTP 丢包、EPSFB 单通",
        "fields": ["date_range", "ids", "city"],
        "id_kind": "eci4g",
    },
    {
        "id": "g5_cell_range",
        "label": "5G 小区时间范围汇总",
        "desc": "整段时间内按小区汇总（SUM），用于小区排名/TOP 排查",
        "fields": ["date_range", "ids", "city"],
        "id_kind": "nci5g",
    },
    {
        "id": "g4_cell_range",
        "label": "4G 小区时间范围汇总",
        "desc": "整段时间内按小区汇总（SUM），用于小区排名/TOP 排查",
        "fields": ["date_range", "ids", "city"],
        "id_kind": "eci4g",
    },
    {
        "id": "g5_cell_compare",
        "label": "5G 单通前后对比",
        "desc": "两个时间段的小区级 VoNR 单通 / RTP 丢包对比（原「5G小区级指标前后对比」）",
        "fields": ["date_range", "date_range2", "ids", "city"],
        "id_kind": "nci5g",
    },
    {
        "id": "single_call",
        "label": "单通指标按天汇总",
        "desc": "VoNR / VoLTE / EPSFB 三套语音的本端无线单通率按天汇总（原「单通查询」）",
        "fields": ["date_range", "city"],
    },
]

app = Flask(__name__, static_folder=None)
app.config["JSON_AS_ASCII"] = False
app.json.ensure_ascii = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("voice-query")


# ==========================================================================
# 基础工具
# ==========================================================================
class BadRequest(Exception):
    """参数校验失败，直接返回给前端展示"""


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEK_RE = re.compile(r"^\d{8}-\d{4}$")
CGI_RE = re.compile(r"^460-00-(\d+)-(\d+)$")
PLACEHOLDER = "\x00PH\x00"


def esc_sql(sql):
    """pymysql 用 % 格式化参数，SQL 里的字面 % （如列名 `xxx(%)`）需转义为 %%"""
    if "%" not in sql:
        return sql
    sql = sql.replace("%s", PLACEHOLDER)
    sql = sql.replace("%", "%%")
    return sql.replace(PLACEHOLDER, "%s")


def parse_date(value, name):
    value = (value or "").strip()
    if not DATE_RE.match(value):
        raise BadRequest("%s 需为 YYYY-MM-DD 格式" % name)
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise BadRequest("%s 不是合法日期：%s" % (name, value))
    return value


def parse_date_range(payload, start_key="start", end_key="end"):
    start = parse_date(payload.get(start_key), "开始日期")
    end = parse_date(payload.get(end_key), "结束日期")
    if start > end:
        raise BadRequest("开始日期不能晚于结束日期")
    return start, end


def parse_week_range(payload):
    ws = (payload.get("ws") or "").strip()
    we = (payload.get("we") or "").strip()
    for val, name in ((ws, "起始周"), (we, "结束周")):
        if not WEEK_RE.match(val):
            raise BadRequest("%s 需为 YYYYMMDD-WWWW 格式，例如 20261203-1209" % name)
    if ws > we:
        raise BadRequest("起始周不能晚于结束周")
    return ws, we


def parse_ids(raw, id_kind):
    """小区ID支持三种写法：纯数字ID、CGI（460-00-eNB/NCI基-小区号）、逗号/空格/换行分隔"""
    text = (raw or "").strip()
    if not text:
        return []
    tokens = [t for t in re.split(r"[,;\s，；、]+", text) if t]
    ids = []
    for token in tokens:
        if re.fullmatch(r"-?\d+", token):
            ids.append(int(token))
            continue
        match = CGI_RE.match(token)
        if match:
            base, suffix = int(match.group(1)), int(match.group(2))
            step = 4096 if id_kind == "nci5g" else 256
            if suffix >= step:
                raise BadRequest("CGI 中的小区号超出范围：%s" % token)
            ids.append(base * step + suffix)
            continue
        raise BadRequest("无法识别的小区ID：%s（支持纯数字或 460-00-122148-3 形式）" % token)
    if len(ids) > 3000:
        raise BadRequest("小区ID数量过多，单次最多 3000 个")
    return ids


def json_safe(value):
    if value is None or isinstance(value, (int, float, bool, str)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return str(value)


def csv_value(value):
    """CSV 单元格格式化：空值留空、整数值去掉多余的 .0"""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value


def connect():
    try:
        return pymysql.connect(**DB_CONFIG)
    except pymysql.MySQLError as exc:
        log.exception("数据库连接失败")
        raise RuntimeError("数据库连接失败：%s" % exc)


def prepare_cursor(cursor):
    """限制单条 SQL 执行时间，老版本 MySQL 不支持时忽略"""
    try:
        cursor.execute("SET SESSION max_execution_time = %d" % int(LIMITS["query_timeout_ms"]))
    except pymysql.MySQLError:
        pass


def execute_sql(cursor, sql, args=None):
    """统一执行入口：有参数时才按 pymysql 的 % 规则转义字面 %（如列名 `xxx(%)`）"""
    if args:
        cursor.execute(esc_sql(sql), args)
    else:
        cursor.execute(sql)


def fetch_rows(sql, args, limit):
    """执行查询，返回 (列名, 行, 是否被截断)"""
    conn = connect()
    try:
        cursor = conn.cursor()
        prepare_cursor(cursor)
        execute_sql(cursor, sql, args)
        columns = [item[0] for item in cursor.description or []]
        rows = cursor.fetchmany(limit + 1)
        truncated = len(rows) > limit
        if truncated:
            rows = rows[:limit]
        return columns, [[json_safe(v) for v in row] for row in rows], truncated
    finally:
        conn.close()


_column_cache = {}
_column_lock = threading.Lock()


def table_columns(table):
    with _column_lock:
        cached = _column_cache.get(table)
    if cached:
        return cached
    conn = connect()
    try:
        cursor = conn.cursor()
        cursor.execute("SHOW COLUMNS FROM `%s`" % table)
        columns = [row[0] for row in cursor.fetchall()]
    finally:
        conn.close()
    with _column_lock:
        _column_cache[table] = columns
    return columns


# ==========================================================================
# 入库（CSV → MySQL） 与 地市表维度列回填
# ==========================================================================
def human_size(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return "%.1f %s" % (size, unit) if unit != "B" else "%d B" % size
        size /= 1024.0


def match_table_by_filename(filename):
    """与原入库脚本一致：用文件名中下划线前的部分匹配表名（不区分大小写）"""
    prefix = os.path.basename(filename).split("_")[0].strip()
    if not prefix:
        return None
    for table in TABLES:
        if table.lower() == prefix.lower():
            return table
    return None


def describe_import_files(paths):
    """把文件路径列表整理为前端需要的结构（文件名 / 大小 / 匹配表）"""
    result = []
    for full in paths:
        if not full or not os.path.isfile(full):
            continue
        if not full.lower().endswith(".csv"):
            continue
        size = os.path.getsize(full)
        result.append({
            "name": os.path.basename(full),
            "path": full,
            "size": size,
            "size_text": human_size(size),
            "table": match_table_by_filename(full),
        })
    return result


def scan_import_files(path, recursive=True, files=None):
    """files 非空时按指定文件清单处理，否则扫描 path 目录"""
    if files:
        if not isinstance(files, list):
            raise BadRequest("files 需为文件路径数组")
        if len(files) > IMPORT_CONFIG["max_files"]:
            raise BadRequest("文件过多（%d 个），单次最多 %d 个" % (len(files), IMPORT_CONFIG["max_files"]))
        result = describe_import_files(files)
        if not result:
            raise BadRequest("所选文件中没有可用的 csv 文件")
        return result

    folder = (path or "").strip() or IMPORT_CONFIG["default_path"]
    if not os.path.isdir(folder):
        raise BadRequest("文件夹不存在：%s" % folder)
    matched = []
    if recursive:
        for root, _dirs, names in os.walk(folder):
            for name in names:
                if name.lower().endswith(".csv"):
                    matched.append(os.path.join(root, name))
    else:
        for name in os.listdir(folder):
            full = os.path.join(folder, name)
            if os.path.isfile(full) and name.lower().endswith(".csv"):
                matched.append(full)
    matched.sort()
    if len(matched) > IMPORT_CONFIG["max_files"]:
        raise BadRequest("CSV 文件过多（%d 个），单次最多 %d 个，请分批入库"
                         % (len(matched), IMPORT_CONFIG["max_files"]))
    return describe_import_files(matched)


_dialog_lock = threading.Semaphore(1)
_dialog_queue = queue.Queue()
_dialog_ready = threading.Event()
_dialog_init_error = [None]


def _tkinter_ready():
    try:
        import tkinter  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _dialog_worker_loop():
    """常驻的 Tk 线程：所有系统选择框都在这个线程里串行弹出，避免多线程 Tk 崩溃"""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:  # noqa: BLE001
            pass
    except Exception as exc:  # noqa: BLE001
        _dialog_init_error[0] = exc
        _dialog_ready.set()
        return

    _dialog_ready.set()
    while True:
        kind, initial, box = _dialog_queue.get()
        try:
            start = initial if (initial and os.path.isdir(initial)) else IMPORT_CONFIG["default_path"]
            if kind == "folder":
                box["result"] = filedialog.askdirectory(
                    parent=root, title="选择包含 CSV 的文件夹", initialdir=start,
                )
            else:
                box["result"] = list(filedialog.askopenfilenames(
                    parent=root,
                    title="选择要入库的 CSV 文件（可多选）",
                    initialdir=start,
                    filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")],
                ) or [])
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc
        finally:
            box["event"].set()


def request_dialog(kind, initial=""):
    """在运行后端的那台电脑上弹出系统原生选择框，等待用户选择后返回路径"""
    if not _dialog_ready.is_set():
        threading.Thread(target=_dialog_worker_loop, daemon=True, name="tk-dialog").start()
    _dialog_ready.wait(10)
    if _dialog_init_error[0]:
        raise RuntimeError("无法初始化系统选择框：%s" % _dialog_init_error[0])
    box = {"event": threading.Event(), "result": None, "error": None}
    _dialog_queue.put((kind, initial, box))
    if not box["event"].wait(600):
        raise RuntimeError("等待选择超时（10 分钟），请重试")
    if box["error"]:
        raise RuntimeError(str(box["error"]))
    return box["result"]


def open_csv_text(path):
    """按 GBK → UTF-8 顺序尝试打开（原脚本用 GBK，兼容 UTF-8 导出）"""
    handle = None
    for encoding in ("gbk", "utf-8-sig", "utf-8"):
        try:
            handle = open(path, "r", encoding=encoding, newline="")
            handle.read(8192)
            handle.seek(0)
            return handle, encoding
        except UnicodeDecodeError:
            if handle:
                handle.close()
    return open(path, "r", encoding="gbk", errors="replace", newline=""), "gbk(替换非法字符)"


def parse_cell_date(value):
    text = (value or "").strip()
    if not text:
        return None
    for fmt in IMPORT_CONFIG["date_formats"]:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    match = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    return None


def latest_table_date(conn, table, column):
    """取表内某日期列的最大值（只保留日期部分）"""
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT MAX(`%s`) FROM `%s`" % (column, table))
        row = cursor.fetchone()
    finally:
        cursor.close()
    if not row or row[0] is None:
        return None
    match = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", str(row[0]).strip())
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def detect_date_column(headers, columns):
    """优先用「日期」，其次「开始时间」，再退化为第一个含日期/时间的列"""
    for candidate in ("日期", "开始时间"):
        if candidate in headers and candidate in columns:
            return headers.index(candidate), candidate
    for idx, header in enumerate(headers):
        if header in columns and ("日期" in header or "时间" in header):
            return idx, header
    return None, None


def import_one_file(conn, table, file_path, only_new):
    """导入单个 CSV，返回统计信息（表头与表结构做交集，只插入匹配的列）"""
    log = {
        "file": os.path.basename(file_path), "table": table,
        "read": 0, "skipped": 0, "inserted": 0, "status": "成功", "encoding": "",
    }
    columns = table_columns(table)
    handle, encoding = open_csv_text(file_path)
    log["encoding"] = encoding
    try:
        reader = csv.reader(handle)
        headers = next(reader, None)
        if not headers:
            log["status"] = "空文件，已跳过"
            return log
        headers = [h.strip().lstrip("\ufeff") for h in headers]
        pairs = [(i, h) for i, h in enumerate(headers) if h and h in columns]
        if not pairs:
            log["status"] = "表头与表结构没有匹配的列，已跳过"
            return log

        date_idx, date_col = detect_date_column(headers, columns)
        latest = latest_table_date(conn, table, date_col) if (only_new and date_col) else None

        insert_sql = esc_sql(
            "INSERT INTO `%s` (%s) VALUES (%s)" % (
                table,
                ", ".join("`%s`" % header for _idx, header in pairs),
                ", ".join(["%s"] * len(pairs)),
            )
        )
        cursor = conn.cursor()
        try:
            batch = []
            for row in reader:
                if not row or all(not cell.strip() for cell in row):
                    continue
                log["read"] += 1
                if latest and date_idx is not None and date_idx < len(row):
                    cell_date = parse_cell_date(row[date_idx])
                    if cell_date and cell_date <= latest:
                        log["skipped"] += 1
                        continue
                batch.append([
                    None if (idx >= len(row) or row[idx] == "") else row[idx]
                    for idx, _header in pairs
                ])
                if len(batch) >= IMPORT_CONFIG["batch_size"]:
                    cursor.executemany(insert_sql, batch)
                    conn.commit()
                    if cursor.rowcount and cursor.rowcount > 0:
                        log["inserted"] += cursor.rowcount
                    batch = []
            if batch:
                cursor.executemany(insert_sql, batch)
                conn.commit()
                if cursor.rowcount and cursor.rowcount > 0:
                    log["inserted"] += cursor.rowcount
        finally:
            cursor.close()
        return log
    finally:
        handle.close()


def refresh_dim_columns(conn, tables, since=""):
    """回填地市表的 日期 / 时 / 周 / 月（对应原「1-地市数据更新内容表.sql」）"""
    since = (since or "").strip()
    if since and not DATE_RE.match(since):
        raise BadRequest("更新起始日期需为 YYYY-MM-DD 格式")
    where = " WHERE `开始时间` >= %s" if since else ""
    args = [since] if since else None
    logs = []
    cursor = conn.cursor()
    try:
        for table in tables:
            if table not in DIM_TABLES:
                raise BadRequest("不支持更新的表：%s" % table)
            statements = [
                ("日期", "UPDATE `" + table + "` SET `日期` = COALESCE(DATE(`开始时间`), "
                         "SUBSTRING_INDEX(`开始时间`, ' ', 1))" + where),
                ("时", "UPDATE `" + table + "` SET `时` = SUBSTRING_INDEX(`开始时间`, ' ', -1)" + where),
                ("周", "UPDATE `" + table + "` a JOIN `周表` b ON a.`日期` = b.`日期` SET a.`周` = b.`周`"
                       + (" WHERE a.`开始时间` >= %s" if since else "")),
                ("月", "UPDATE `" + table + "` SET `月` = DATE_FORMAT(`开始时间`, '%m')" + where),
            ]
            log = {"table": table, "steps": []}
            for step_name, sql in statements:
                execute_sql(cursor, sql, args)
                conn.commit()
                log["steps"].append({"step": step_name, "affected": max(cursor.rowcount, 0)})
            logs.append(log)
        return logs
    finally:
        cursor.close()


# ==========================================================================
# 预设报表 SQL 构造
# ==========================================================================
def _dim_where(col, start, end, city):
    """构造时间 + 可选地市过滤条件（各子查询共用同一份条件）"""
    where = "`" + col + "` BETWEEN %s AND %s"
    args = [start, end]
    if city:
        where += " AND `市` = %s"
        args.append(city)
    return where, args


_CITY_REPORT_SQL = """
SELECT
    t1.`{G}`, t1.`市`,
    ROUND(t1.`EPS FB 网络接通率(%)`, 2) AS `EPS FB 网络接通率(%)`,
    ROUND(t1.`EPS FB 掉话率(%)`, 2) AS `EPS FB 掉话率(%)`,
    ROUND(t1.`EPS FB 回落成功率(%)`, 2) AS `EPS FB 回落成功率(%)`,
    ROUND(t1.`EPS FB 平均回落时延(ms)`, 2) AS `EPS FB 平均回落时延(ms)`,
    ROUND(t1.`EPS FB 2.5秒内返回占比(%)`, 2) AS `EPS FB 2.5秒内返回占比(%)`,
    ROUND(t1.`EPS FB-EPS FB 平均接续时长(ms)`, 2) AS `EPS FB-EPS FB 平均接续时长(ms)`,
    ROUND(t2.`RTP上行丢包率`, 2) AS `EPSFB_RTP上行丢包率`,
    ROUND(t2.`RTP下行丢包率`, 2) AS `EPSFB_RTP下行丢包率`,
    ROUND(t2.`EPS FB语音本端无线单通率`, 2) AS `EPS FB语音本端无线单通率`,
    ROUND(t1.`VoNR 网络接通率(%)`, 2) AS `VoNR 网络接通率(%)`,
    ROUND(t1.`VoNR 掉话率(%)`, 2) AS `VoNR 掉话率(%)`,
    ROUND(t1.`VoNR 54切换呼叫比(%)`, 2) AS `VoNR 54切换呼叫比(%)`,
    ROUND(t1.`VoNR-VoNR 平均接续时长(ms)`, 2) AS `VoNR-VoNR 平均接续时长(ms)`,
    ROUND(t4.`RTP上行丢包率`, 2) AS `VoNR_RTP上行丢包率`,
    ROUND(t4.`RTP下行丢包率`, 2) AS `VoNR_RTP下行丢包率`,
    ROUND(t4.`VoNR语音本端无线单通率`, 2) AS `VoNR语音本端无线单通率`,
    ROUND(t3.`呼叫接通率（MOC+MTC）`, 2) AS `呼叫接通率（MOC+MTC）`,
    ROUND(t3.`网络接通率(MOC+MTC)`, 2) AS `网络接通率(MOC+MTC)`,
    ROUND(t3.`VoLTE 掉话率`, 2) AS `VoLTE 掉话率`,
    ROUND(t3.`平均呼叫接续时长(V2V)(ms)`, 2) AS `平均呼叫接续时长(V2V)(ms)`,
    ROUND(t5.`RTP上行丢包率`, 2) AS `VoLTE_RTP上行丢包率`,
    ROUND(t5.`VoLTE语音本端无线单通率`, 2) AS `VoLTE语音本端无线单通率`,
    ROUND(t1.`VoNR 应答次数`, 0) AS `VoNR 应答次数`,
    ROUND(t1.`VoNR 掉话次数`, 0) AS `VoNR 掉话次数`,
    ROUND(t1.`EPS FB 应答次数`, 0) AS `EPS FB 应答次数`,
    ROUND(t1.`EPS FB 掉话次数`, 0) AS `EPS FB 掉话次数`,
    ROUND(t3.`应答次数`, 0) AS `应答次数`,
    ROUND(t3.`VoLTE 掉话次数`, 0) AS `VoLTE 掉话次数`,
    ROUND(t4.`VoNR语音通话总数`, 0) AS `VoNR语音通话总数`,
    ROUND(t4.`VoNR语音本端无线单通通话数`, 0) AS `VoNR语音本端无线单通通话数`,
    ROUND(t2.`EPS FB语音通话总数`, 0) AS `EPS FB语音通话总数`,
    ROUND(t2.`EPS FB语音本端无线单通通话数`, 0) AS `EPS FB语音本端无线单通通话数`,
    ROUND(t5.`VoLTE语音通话总数`, 0) AS `VoLTE语音通话总数`,
    ROUND(t5.`VoLTE语音本端无线单通通话数`, 0) AS `VoLTE语音本端无线单通通话数`,
    (t4.`VoNR语音本端无线单通通话数` + t2.`EPS FB语音本端无线单通通话数` + t5.`VoLTE语音本端无线单通通话数`)
        / NULLIF(t4.`VoNR语音通话总数` + t2.`EPS FB语音通话总数` + t5.`VoLTE语音通话总数`, 0) * 100 AS `语音本端无线单通率`,
    NULLIF(t1.`VoNR 掉话次数` + t1.`EPS FB 掉话次数` + t3.`VoLTE 掉话次数`, 0)
        / NULLIF(t1.`VoNR 应答次数` + t1.`EPS FB 应答次数` + t3.`应答次数`, 0) * 100 AS `掉话率`,
    (1 - (t4.`VoNR语音本端无线单通通话数` + t2.`EPS FB语音本端无线单通通话数` + t5.`VoLTE语音本端无线单通通话数`)
        / NULLIF(t4.`VoNR语音通话总数` + t2.`EPS FB语音通话总数` + t5.`VoLTE语音通话总数`, 0))
    * (1 - NULLIF(t1.`VoNR 掉话次数` + t1.`EPS FB 掉话次数` + t3.`VoLTE 掉话次数`, 0)
        / NULLIF(t1.`VoNR 应答次数` + t1.`EPS FB 应答次数` + t3.`应答次数`, 0)) * 100 AS `语音业务完好率`
FROM (
    SELECT `{G}`, `市`,
        AVG(`EPS FB 网络接通率(%)`) AS `EPS FB 网络接通率(%)`,
        AVG(`EPS FB 掉话率(%)`) AS `EPS FB 掉话率(%)`,
        AVG(`EPS FB 回落成功率(%)`) AS `EPS FB 回落成功率(%)`,
        AVG(`EPS FB 平均回落时延(ms)`) AS `EPS FB 平均回落时延(ms)`,
        AVG(`EPS FB 2.5秒内返回占比(%)`) AS `EPS FB 2.5秒内返回占比(%)`,
        AVG(`EPS FB-EPS FB 平均接续时长(ms)`) AS `EPS FB-EPS FB 平均接续时长(ms)`,
        AVG(`VoNR 网络接通率(%)`) AS `VoNR 网络接通率(%)`,
        AVG(`VoNR 掉话率(%)`) AS `VoNR 掉话率(%)`,
        AVG(`VoNR 54切换呼叫比(%)`) AS `VoNR 54切换呼叫比(%)`,
        AVG(`VoNR-VoNR 平均接续时长(ms)`) AS `VoNR-VoNR 平均接续时长(ms)`,
        SUM(`EPS FB 应答次数`) AS `EPS FB 应答次数`,
        SUM(`EPS FB 掉话次数`) AS `EPS FB 掉话次数`,
        SUM(`VoNR 应答次数`) AS `VoNR 应答次数`,
        SUM(`VoNR 掉话次数`) AS `VoNR 掉话次数`
    FROM `5gsaims业务地市指标分析` WHERE {W} GROUP BY `{G}`, `市`
) t1
LEFT JOIN (
    SELECT `{G}`, `市`,
        AVG(`RTP上行丢包率(%)`) AS `RTP上行丢包率`,
        AVG(`RTP下行丢包率(%)`) AS `RTP下行丢包率`,
        AVG(`EPS FB语音本端无线单通率(%)`) AS `EPS FB语音本端无线单通率`,
        SUM(`EPS FB语音通话总数`) AS `EPS FB语音通话总数`,
        SUM(`EPS FB语音本端无线单通通话数`) AS `EPS FB语音本端无线单通通话数`
    FROM `epsfb媒体地市分析` WHERE {W} GROUP BY `{G}`, `市`
) t2 ON t1.`{G}` = t2.`{G}` AND t1.`市` = t2.`市`
LEFT JOIN (
    SELECT `{G}`, `市`,
        AVG(`呼叫接通率(%)`) AS `呼叫接通率（MOC+MTC）`,
        AVG(`网络接通率(%)`) AS `网络接通率(MOC+MTC)`,
        AVG(`VoLTE 掉话率(%)`) AS `VoLTE 掉话率`,
        AVG(`平均呼叫接续时长(V2V)(ms)`) AS `平均呼叫接续时长(V2V)(ms)`,
        SUM(`应答次数`) AS `应答次数`,
        SUM(`VoLTE 掉话次数`) AS `VoLTE 掉话次数`
    FROM `kpi地市分析` WHERE {W} GROUP BY `{G}`, `市`
) t3 ON t1.`{G}` = t3.`{G}` AND t1.`市` = t3.`市`
LEFT JOIN (
    SELECT `{G}`, `市`,
        AVG(`RTP上行丢包率(%)`) AS `RTP上行丢包率`,
        AVG(`RTP下行丢包率(%)`) AS `RTP下行丢包率`,
        AVG(`VoNR语音本端无线单通率(%)`) AS `VoNR语音本端无线单通率`,
        SUM(`VoNR语音通话总数`) AS `VoNR语音通话总数`,
        SUM(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`
    FROM `vonr媒体会话指标地市分析` WHERE {W} GROUP BY `{G}`, `市`
) t4 ON t1.`{G}` = t4.`{G}` AND t1.`市` = t4.`市`
LEFT JOIN (
    SELECT `{G}`, `市`,
        AVG(`RTP上行丢包率(%)`) AS `RTP上行丢包率`,
        AVG(`VoLTE语音本端无线单通率(%)`) AS `VoLTE语音本端无线单通率`,
        SUM(`VoLTE语音通话总数`) AS `VoLTE语音通话总数`,
        SUM(`VoLTE语音本端无线单通通话数`) AS `VoLTE语音本端无线单通通话数`
    FROM `媒体会话指标地市分析` WHERE {W} GROUP BY `{G}`, `市`
) t5 ON t1.`{G}` = t5.`{G}` AND t1.`市` = t5.`市`
ORDER BY t1.`{G}`, t1.`市`
"""


def build_city_report(gcol, start, end, city):
    where, args = _dim_where(gcol, start, end, city)
    sql = _CITY_REPORT_SQL.replace("{G}", gcol).replace("{W}", where)
    return sql, args * 5


_G5_DETAIL_SQL = """
SELECT
    t1.`开始时间`,
    t1.`起始5G小区`,
    CONCAT_WS('-', '460-00', t1.`起始5G小区` DIV 4096, MOD(t1.`起始5G小区`, 4096)) AS `CGI`,
    ROUND(t1.`VoNR 掉话次数`, 0) AS `VoNR 掉话次数`,
    ROUND(t1.`VoNR 应答次数`, 0) AS `VoNR 应答次数`,
    ROUND(t1.`VoNR 掉话次数` / NULLIF(t1.`VoNR 应答次数`, 0), 4) AS `VoNR 掉话率(%)`,
    ROUND(t2.`RTP上行丢包数`, 0) AS `RTP上行丢包数`,
    ROUND(t2.`RTP上行期望包数`, 0) AS `RTP上行期望包数`,
    ROUND(t2.`RTP上行丢包数` / NULLIF(t2.`RTP上行期望包数`, 0), 4) AS `RTP上行丢包率(%)`,
    ROUND(t2.`RTP下行丢包数`, 0) AS `RTP下行丢包数`,
    ROUND(t2.`RTP下行期望包数`, 0) AS `RTP下行期望包数`,
    ROUND(t2.`RTP下行丢包数` / NULLIF(t2.`RTP下行期望包数`, 0), 4) AS `RTP下行丢包率(%)`,
    ROUND(t2.`VoNR语音本端无线单通通话数`, 0) AS `VoNR语音本端无线单通通话数`,
    ROUND(t2.`VoNR语音通话总数`, 0) AS `VoNR语音通话总数`,
    ROUND(t2.`VoNR语音本端无线单通通话数` / NULLIF(t2.`VoNR语音通话总数`, 0), 4) AS `VoNR语音本端无线单通率(%)`
FROM (
    SELECT `开始时间`, `起始5G小区`,
        AVG(`VoNR 掉话次数`) AS `VoNR 掉话次数`,
        AVG(`VoNR 应答次数`) AS `VoNR 应答次数`
    FROM `5gsaims业务起始小区指标分析` WHERE {W1} GROUP BY `起始5G小区`, `开始时间`
) t1
LEFT JOIN (
    SELECT `开始时间`, `起呼NCI`,
        AVG(`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        AVG(`VoNR语音通话总数`) AS `VoNR语音通话总数`
    FROM `vonr媒体会话指标小区分析` WHERE {W2} GROUP BY `起呼NCI`, `开始时间`
) t2 ON t1.`起始5G小区` = t2.`起呼NCI` AND t1.`开始时间` = t2.`开始时间`
ORDER BY t1.`开始时间`, t1.`起始5G小区`
"""


def build_g5_detail(start, end, ids, city):
    w1, a1 = _dim_where("开始时间", start, end, city)
    w2, a2 = _dim_where("开始时间", start, end, city)
    if ids:
        ph = ", ".join(["%s"] * len(ids))
        w1 += " AND `起始5G小区` IN (" + ph + ")"
        w2 += " AND `起呼NCI` IN (" + ph + ")"
        a1 += ids
        a2 += ids
    sql = _G5_DETAIL_SQL.replace("{W1}", w1).replace("{W2}", w2)
    return sql, a1 + a2


_G4_DETAIL_SQL = """
SELECT
    t1.`开始时间`,
    t1.`S1AP ECI`,
    CONCAT_WS('-', '460-00', t1.`S1AP ECI` DIV 256, MOD(t1.`S1AP ECI`, 256)) AS `CGI`,
    ROUND(t1.`应答次数`, 0) AS `应答次数`,
    ROUND(t1.`VoLTE 掉话次数`, 0) AS `VoLTE 掉话次数`,
    ROUND(t1.`VoLTE 掉话次数` / NULLIF(t1.`应答次数`, 0), 4) AS `VoLTE 掉话率(%)`,
    ROUND(t2.`VoLTE_RTP上行丢包数`, 0) AS `VoLTE_RTP上行丢包数`,
    ROUND(t2.`VoLTE_RTP上行期望包数`, 0) AS `VoLTE_RTP上行期望包数`,
    ROUND(t2.`VoLTE_RTP上行丢包数` / NULLIF(t2.`VoLTE_RTP上行期望包数`, 0), 4) AS `VoLTE_RTP上行丢包率(%)`,
    ROUND(t2.`VoLTE_RTP下行丢包数`, 0) AS `VoLTE_RTP下行丢包数`,
    ROUND(t2.`VoLTE_RTP下行期望包数`, 0) AS `VoLTE_RTP下行期望包数`,
    ROUND(t2.`VoLTE_RTP下行丢包数` / NULLIF(t2.`VoLTE_RTP下行期望包数`, 0), 4) AS `VoLTE_RTP下行丢包率(%)`,
    ROUND(t2.`VoLTE语音本端无线单通通话数`, 0) AS `VoLTE语音本端无线单通通话数`,
    ROUND(t2.`VoLTE语音通话总数`, 0) AS `VoLTE语音通话总数`,
    ROUND(t2.`VoLTE语音本端无线单通通话数` / NULLIF(t2.`VoLTE语音通话总数`, 0), 4) AS `VoLTE语音本端无线单通率(%)`,
    ROUND(t3.`RTP上行丢包数`, 0) AS `EPSFB_RTP上行丢包数`,
    ROUND(t3.`RTP上行期望包数`, 0) AS `EPSFB_RTP上行期望包数`,
    ROUND(t3.`RTP上行丢包数` / NULLIF(t3.`RTP上行期望包数`, 0), 4) AS `EPSFB_RTP上行丢包率(%)`,
    ROUND(t3.`RTP下行丢包数`, 0) AS `EPSFB_RTP下行丢包数`,
    ROUND(t3.`RTP下行期望包数`, 0) AS `EPSFB_RTP下行期望包数`,
    ROUND(t3.`RTP下行丢包数` / NULLIF(t3.`RTP下行期望包数`, 0), 4) AS `EPSFB_RTP下行丢包率(%)`,
    ROUND(t3.`EPS FB语音本端无线单通通话数`, 0) AS `EPS FB语音本端无线单通通话数`,
    ROUND(t3.`EPS FB语音通话总数`, 0) AS `EPS FB语音通话总数`,
    ROUND(t3.`EPS FB语音本端无线单通通话数` / NULLIF(t3.`EPS FB语音通话总数`, 0), 4) AS `EPS FB语音本端无线单通率(%)`
FROM (
    SELECT `开始时间`, `S1AP ECI`,
        AVG(`应答次数`) AS `应答次数`,
        AVG(`VoLTE 掉话次数`) AS `VoLTE 掉话次数`
    FROM `kpi小区分析` WHERE {W1} GROUP BY `开始时间`, `S1AP ECI`
) t1
LEFT JOIN (
    SELECT `开始时间`, `S1AP ECI`,
        AVG(`RTP上行期望包数`) AS `VoLTE_RTP上行期望包数`,
        AVG(`RTP上行丢包数`) AS `VoLTE_RTP上行丢包数`,
        AVG(`RTP下行期望包数`) AS `VoLTE_RTP下行期望包数`,
        AVG(`RTP下行丢包数`) AS `VoLTE_RTP下行丢包数`,
        AVG(`VoLTE语音通话总数`) AS `VoLTE语音通话总数`,
        AVG(`VoLTE语音本端无线单通通话数`) AS `VoLTE语音本端无线单通通话数`
    FROM `媒体会话指标小区分析` WHERE {W2} GROUP BY `开始时间`, `S1AP ECI`
) t2 ON t1.`开始时间` = t2.`开始时间` AND t1.`S1AP ECI` = t2.`S1AP ECI`
LEFT JOIN (
    SELECT `开始时间`, `S1AP ECI`,
        AVG(`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`EPS FB语音通话总数`) AS `EPS FB语音通话总数`,
        AVG(`EPS FB语音本端无线单通通话数`) AS `EPS FB语音本端无线单通通话数`
    FROM `epsfb媒体小区分析` WHERE {W3} GROUP BY `开始时间`, `S1AP ECI`
) t3 ON t1.`开始时间` = t3.`开始时间` AND t1.`S1AP ECI` = t3.`S1AP ECI`
ORDER BY t1.`开始时间`, t1.`S1AP ECI`
"""


def build_g4_detail(start, end, ids, city):
    parts, args = [], []
    for _ in range(3):
        where, chunk = _dim_where("开始时间", start, end, city)
        if ids:
            where += " AND `S1AP ECI` IN (" + ", ".join(["%s"] * len(ids)) + ")"
            chunk = chunk + ids
        parts.append(where)
        args.extend(chunk)
    sql = _G4_DETAIL_SQL
    for idx, where in enumerate(parts, start=1):
        sql = sql.replace("{W%d}" % idx, where)
    return sql, args


_G5_DAY_SQL = """
SELECT
    t1.`开始时间`,
    t1.`VoNR 网络接通次数`,
    t1.`VoNR 网络试呼次数`,
    ROUND(t1.`VoNR 网络接通率(%)`, 4) AS `VoNR 网络接通率(%)`,
    t1.`VoNR 掉话次数`,
    t1.`VoNR 应答次数`,
    ROUND(t1.`VoNR 掉话率(%)`, 4) AS `VoNR 掉话率(%)`,
    t1.`VoNR 切换成功次数`,
    t1.`VoNR 切换请求次数`,
    ROUND(t1.`VoNR 切换成功率(%)`, 4) AS `VoNR 切换成功率(%)`,
    t1.`VoNR 54切换成功次数`,
    t1.`VoNR 54切换请求次数`,
    ROUND(t1.`VoNR 54切换成功率(%)`, 4) AS `VoNR 54切换成功率(%)`,
    t2.`VoNR语音通话总数`,
    t2.`VoNR语音本端无线单通通话数`,
    ROUND(t2.`VoNR语音本端无线单通率`, 6) AS `VoNR语音本端无线单通率(%)`,
    t2.`RTP上行期望包数`,
    t2.`RTP上行丢包数`,
    ROUND(t2.`RTP上行丢包率`, 6) AS `VoNR_RTP上行丢包率(%)`,
    t2.`RTP下行期望包数`,
    t2.`RTP下行丢包数`,
    ROUND(t2.`RTP下行丢包率`, 6) AS `VoNR_RTP下行丢包率(%)`
FROM (
    SELECT `开始时间`,
        SUM(`VoNR 网络接通次数`) AS `VoNR 网络接通次数`,
        SUM(`VoNR 网络试呼次数`) AS `VoNR 网络试呼次数`,
        SUM(`VoNR 网络接通次数`) / NULLIF(SUM(`VoNR 网络试呼次数`), 0) AS `VoNR 网络接通率(%)`,
        SUM(`VoNR 掉话次数`) AS `VoNR 掉话次数`,
        SUM(`VoNR 应答次数`) AS `VoNR 应答次数`,
        SUM(`VoNR 掉话次数`) / NULLIF(SUM(`VoNR 应答次数`), 0) AS `VoNR 掉话率(%)`,
        SUM(`VoNR Xn切换成功次数`) + SUM(`VoNR N2切换成功次数`) AS `VoNR 切换成功次数`,
        SUM(`VoNR Xn切换请求次数`) + SUM(`VoNR N2切换请求次数`) AS `VoNR 切换请求次数`,
        (SUM(`VoNR Xn切换成功次数`) + SUM(`VoNR N2切换成功次数`))
            / NULLIF(SUM(`VoNR Xn切换请求次数`) + SUM(`VoNR N2切换请求次数`), 0) AS `VoNR 切换成功率(%)`,
        SUM(`VoNR 54切换成功次数`) AS `VoNR 54切换成功次数`,
        SUM(`VoNR 54切换请求次数`) AS `VoNR 54切换请求次数`,
        SUM(`VoNR 54切换成功次数`) / NULLIF(SUM(`VoNR 54切换请求次数`), 0) AS `VoNR 54切换成功率(%)`
    FROM `5gsaims业务起始小区指标分析` WHERE {W1} GROUP BY `开始时间`
) t1
LEFT JOIN (
    SELECT `开始时间`,
        SUM(`VoNR语音通话总数`) AS `VoNR语音通话总数`,
        SUM(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        SUM(`VoNR语音本端无线单通通话数`) / NULLIF(SUM(`VoNR语音通话总数`), 0) AS `VoNR语音本端无线单通率`,
        SUM(`RTP上行期望包数`) AS `RTP上行期望包数`,
        SUM(`RTP上行丢包数`) AS `RTP上行丢包数`,
        SUM(`RTP上行丢包数`) / NULLIF(SUM(`RTP上行期望包数`), 0) AS `RTP上行丢包率`,
        SUM(`RTP下行期望包数`) AS `RTP下行期望包数`,
        SUM(`RTP下行丢包数`) AS `RTP下行丢包数`,
        SUM(`RTP下行丢包数`) / NULLIF(SUM(`RTP下行期望包数`), 0) AS `RTP下行丢包率`
    FROM `vonr媒体会话指标小区分析` WHERE {W2} GROUP BY `开始时间`
) t2 ON t1.`开始时间` = t2.`开始时间`
ORDER BY t1.`开始时间`
"""


def build_g5_day(start, end, ids, city):
    w1, a1 = _dim_where("开始时间", start, end, city)
    w2, a2 = _dim_where("开始时间", start, end, city)
    if ids:
        ph = ", ".join(["%s"] * len(ids))
        w1 += " AND `起始5G小区` IN (" + ph + ")"
        w2 += " AND `起呼NCI` IN (" + ph + ")"
        a1 += ids
        a2 += ids
    return _G5_DAY_SQL.replace("{W1}", w1).replace("{W2}", w2), a1 + a2


_G4_DAY_SQL = """
SELECT
    t1.`开始时间`,
    ROUND(t1.`应答次数`, 0) AS `应答次数`,
    ROUND(t1.`VoLTE 掉话次数`, 0) AS `VoLTE 掉话次数`,
    ROUND(t1.`VoLTE 掉话次数` / NULLIF(t1.`应答次数`, 0), 4) AS `VoLTE 掉话率(%)`,
    ROUND(t2.`VoLTE_RTP上行丢包数`, 0) AS `VoLTE_RTP上行丢包数`,
    ROUND(t2.`VoLTE_RTP上行期望包数`, 0) AS `VoLTE_RTP上行期望包数`,
    ROUND(t2.`VoLTE_RTP上行丢包数` / NULLIF(t2.`VoLTE_RTP上行期望包数`, 0), 4) AS `VoLTE_RTP上行丢包率(%)`,
    ROUND(t2.`VoLTE_RTP下行丢包数`, 0) AS `VoLTE_RTP下行丢包数`,
    ROUND(t2.`VoLTE_RTP下行期望包数`, 0) AS `VoLTE_RTP下行期望包数`,
    ROUND(t2.`VoLTE_RTP下行丢包数` / NULLIF(t2.`VoLTE_RTP下行期望包数`, 0), 4) AS `VoLTE_RTP下行丢包率(%)`,
    ROUND(t2.`VoLTE语音本端无线单通通话数`, 0) AS `VoLTE语音本端无线单通通话数`,
    ROUND(t2.`VoLTE语音通话总数`, 0) AS `VoLTE语音通话总数`,
    ROUND(t2.`VoLTE语音本端无线单通通话数` / NULLIF(t2.`VoLTE语音通话总数`, 0), 4) AS `VoLTE语音本端无线单通率(%)`,
    ROUND(t3.`RTP上行丢包数`, 0) AS `EPSFB_RTP上行丢包数`,
    ROUND(t3.`RTP上行期望包数`, 0) AS `EPSFB_RTP上行期望包数`,
    ROUND(t3.`RTP上行丢包数` / NULLIF(t3.`RTP上行期望包数`, 0), 4) AS `EPSFB_RTP上行丢包率(%)`,
    ROUND(t3.`RTP下行丢包数`, 0) AS `EPSFB_RTP下行丢包数`,
    ROUND(t3.`RTP下行期望包数`, 0) AS `EPSFB_RTP下行期望包数`,
    ROUND(t3.`RTP下行丢包数` / NULLIF(t3.`RTP下行期望包数`, 0), 4) AS `EPSFB_RTP下行丢包率(%)`,
    ROUND(t3.`EPS FB语音本端无线单通通话数`, 0) AS `EPS FB语音本端无线单通通话数`,
    ROUND(t3.`EPS FB语音通话总数`, 0) AS `EPS FB语音通话总数`,
    ROUND(t3.`EPS FB语音本端无线单通通话数` / NULLIF(t3.`EPS FB语音通话总数`, 0), 4) AS `EPS FB语音本端无线单通率(%)`
FROM (
    SELECT `开始时间`,
        SUM(`应答次数`) AS `应答次数`,
        SUM(`VoLTE 掉话次数`) AS `VoLTE 掉话次数`
    FROM `kpi小区分析` WHERE {W1} GROUP BY `开始时间`
) t1
INNER JOIN (
    SELECT `开始时间`,
        SUM(`RTP上行期望包数`) AS `VoLTE_RTP上行期望包数`,
        SUM(`RTP上行丢包数`) AS `VoLTE_RTP上行丢包数`,
        SUM(`RTP下行期望包数`) AS `VoLTE_RTP下行期望包数`,
        SUM(`RTP下行丢包数`) AS `VoLTE_RTP下行丢包数`,
        SUM(`VoLTE语音通话总数`) AS `VoLTE语音通话总数`,
        SUM(`VoLTE语音本端无线单通通话数`) AS `VoLTE语音本端无线单通通话数`
    FROM `媒体会话指标小区分析` WHERE {W2} GROUP BY `开始时间`
) t2 ON t1.`开始时间` = t2.`开始时间`
LEFT JOIN (
    SELECT `开始时间`,
        SUM(`RTP上行丢包数`) AS `RTP上行丢包数`,
        SUM(`RTP上行期望包数`) AS `RTP上行期望包数`,
        SUM(`RTP下行丢包数`) AS `RTP下行丢包数`,
        SUM(`RTP下行期望包数`) AS `RTP下行期望包数`,
        SUM(`EPS FB语音通话总数`) AS `EPS FB语音通话总数`,
        SUM(`EPS FB语音本端无线单通通话数`) AS `EPS FB语音本端无线单通通话数`
    FROM `epsfb媒体小区分析` WHERE {W3} GROUP BY `开始时间`
) t3 ON t1.`开始时间` = t3.`开始时间`
ORDER BY t1.`开始时间`
"""


def build_g4_day(start, end, ids, city):
    return _build_g4_plain(_G4_DAY_SQL, start, end, ids, city)


def _build_g4_plain(template, start, end, ids, city):
    sql, args = template, []
    for idx in range(1, 4):
        where, chunk = _dim_where("开始时间", start, end, city)
        if ids:
            where += " AND `S1AP ECI` IN (" + ", ".join(["%s"] * len(ids)) + ")"
            chunk = chunk + ids
        sql = sql.replace("{W%d}" % idx, where)
        args.extend(chunk)
    return sql, args


_G5_RANGE_SQL = """
SELECT
    t1.`起始5G小区`,
    CONCAT_WS('-', '460-00', t1.`起始5G小区` DIV 4096, MOD(t1.`起始5G小区`, 4096)) AS `CGI`,
    t1.`VoNR 网络接通次数`,
    t1.`VoNR 网络试呼次数`,
    ROUND(t1.`VoNR 网络接通率(%)`, 4) AS `VoNR 网络接通率(%)`,
    t1.`VoNR 掉话次数`,
    t1.`VoNR 应答次数`,
    ROUND(t1.`VoNR 掉话率(%)`, 6) AS `VoNR 掉话率(%)`,
    t1.`VoNR 切换成功次数`,
    t1.`VoNR 切换请求次数`,
    ROUND(t1.`VoNR 切换成功率(%)`, 4) AS `VoNR 切换成功率(%)`,
    t1.`VoNR 54切换成功次数`,
    t1.`VoNR 54切换请求次数`,
    ROUND(t1.`VoNR 54切换成功率(%)`, 4) AS `VoNR 54切换成功率(%)`,
    t2.`VoNR语音通话总数`,
    t2.`VoNR语音本端无线单通通话数`,
    ROUND(t2.`VoNR语音本端无线单通率`, 6) AS `VoNR语音本端无线单通率(%)`,
    t2.`RTP上行期望包数`,
    t2.`RTP上行丢包数`,
    ROUND(t2.`RTP上行丢包率`, 6) AS `VoNR_RTP上行丢包率(%)`,
    t2.`RTP下行期望包数`,
    t2.`RTP下行丢包数`,
    ROUND(t2.`RTP下行丢包率`, 6) AS `VoNR_RTP下行丢包率(%)`
FROM (
    SELECT `起始5G小区`,
        SUM(`VoNR 网络接通次数`) AS `VoNR 网络接通次数`,
        SUM(`VoNR 网络试呼次数`) AS `VoNR 网络试呼次数`,
        SUM(`VoNR 网络接通次数`) / NULLIF(SUM(`VoNR 网络试呼次数`), 0) AS `VoNR 网络接通率(%)`,
        SUM(`VoNR 掉话次数`) AS `VoNR 掉话次数`,
        SUM(`VoNR 应答次数`) AS `VoNR 应答次数`,
        SUM(`VoNR 掉话次数`) / NULLIF(SUM(`VoNR 应答次数`), 0) AS `VoNR 掉话率(%)`,
        SUM(`VoNR Xn切换成功次数`) + SUM(`VoNR N2切换成功次数`) AS `VoNR 切换成功次数`,
        SUM(`VoNR Xn切换请求次数`) + SUM(`VoNR N2切换请求次数`) AS `VoNR 切换请求次数`,
        (SUM(`VoNR Xn切换成功次数`) + SUM(`VoNR N2切换成功次数`))
            / NULLIF(SUM(`VoNR Xn切换请求次数`) + SUM(`VoNR N2切换请求次数`), 0) AS `VoNR 切换成功率(%)`,
        SUM(`VoNR 54切换成功次数`) AS `VoNR 54切换成功次数`,
        SUM(`VoNR 54切换请求次数`) AS `VoNR 54切换请求次数`,
        SUM(`VoNR 54切换成功次数`) / NULLIF(SUM(`VoNR 54切换请求次数`), 0) AS `VoNR 54切换成功率(%)`
    FROM `5gsaims业务起始小区指标分析` WHERE {W1} GROUP BY `起始5G小区`
) t1
LEFT JOIN (
    SELECT `起呼NCI`,
        SUM(`VoNR语音通话总数`) AS `VoNR语音通话总数`,
        SUM(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        SUM(`VoNR语音本端无线单通通话数`) / NULLIF(SUM(`VoNR语音通话总数`), 0) AS `VoNR语音本端无线单通率`,
        SUM(`RTP上行期望包数`) AS `RTP上行期望包数`,
        SUM(`RTP上行丢包数`) AS `RTP上行丢包数`,
        SUM(`RTP上行丢包数`) / NULLIF(SUM(`RTP上行期望包数`), 0) AS `RTP上行丢包率`,
        SUM(`RTP下行期望包数`) AS `RTP下行期望包数`,
        SUM(`RTP下行丢包数`) AS `RTP下行丢包数`,
        SUM(`RTP下行丢包数`) / NULLIF(SUM(`RTP下行期望包数`), 0) AS `RTP下行丢包率`
    FROM `vonr媒体会话指标小区分析` WHERE {W2} GROUP BY `起呼NCI`
) t2 ON t1.`起始5G小区` = t2.`起呼NCI`
ORDER BY t1.`起始5G小区`
"""


def build_g5_range(start, end, ids, city):
    w1, a1 = _dim_where("开始时间", start, end, city)
    w2, a2 = _dim_where("开始时间", start, end, city)
    if ids:
        ph = ", ".join(["%s"] * len(ids))
        w1 += " AND `起始5G小区` IN (" + ph + ")"
        w2 += " AND `起呼NCI` IN (" + ph + ")"
        a1 += ids
        a2 += ids
    return _G5_RANGE_SQL.replace("{W1}", w1).replace("{W2}", w2), a1 + a2


_G4_RANGE_SQL = """
SELECT
    t1.`S1AP ECI`,
    CONCAT_WS('-', '460-00', t1.`S1AP ECI` DIV 256, MOD(t1.`S1AP ECI`, 256)) AS `CGI`,
    ROUND(t1.`应答次数`, 0) AS `应答次数`,
    ROUND(t1.`VoLTE 掉话次数`, 0) AS `VoLTE 掉话次数`,
    ROUND(t1.`VoLTE 掉话次数` / NULLIF(t1.`应答次数`, 0), 4) AS `VoLTE 掉话率(%)`,
    ROUND(t2.`VoLTE_RTP上行丢包数`, 0) AS `VoLTE_RTP上行丢包数`,
    ROUND(t2.`VoLTE_RTP上行期望包数`, 0) AS `VoLTE_RTP上行期望包数`,
    ROUND(t2.`VoLTE_RTP上行丢包数` / NULLIF(t2.`VoLTE_RTP上行期望包数`, 0), 4) AS `VoLTE_RTP上行丢包率(%)`,
    ROUND(t2.`VoLTE_RTP下行丢包数`, 0) AS `VoLTE_RTP下行丢包数`,
    ROUND(t2.`VoLTE_RTP下行期望包数`, 0) AS `VoLTE_RTP下行期望包数`,
    ROUND(t2.`VoLTE_RTP下行丢包数` / NULLIF(t2.`VoLTE_RTP下行期望包数`, 0), 4) AS `VoLTE_RTP下行丢包率(%)`,
    ROUND(t2.`VoLTE语音本端无线单通通话数`, 0) AS `VoLTE语音本端无线单通通话数`,
    ROUND(t2.`VoLTE语音通话总数`, 0) AS `VoLTE语音通话总数`,
    ROUND(t2.`VoLTE语音本端无线单通通话数` / NULLIF(t2.`VoLTE语音通话总数`, 0), 4) AS `VoLTE语音本端无线单通率(%)`,
    ROUND(t3.`RTP上行丢包数`, 0) AS `EPSFB_RTP上行丢包数`,
    ROUND(t3.`RTP上行期望包数`, 0) AS `EPSFB_RTP上行期望包数`,
    ROUND(t3.`RTP上行丢包数` / NULLIF(t3.`RTP上行期望包数`, 0), 4) AS `EPSFB_RTP上行丢包率(%)`,
    ROUND(t3.`RTP下行丢包数`, 0) AS `EPSFB_RTP下行丢包数`,
    ROUND(t3.`RTP下行期望包数`, 0) AS `EPSFB_RTP下行期望包数`,
    ROUND(t3.`RTP下行丢包数` / NULLIF(t3.`RTP下行期望包数`, 0), 4) AS `EPSFB_RTP下行丢包率(%)`,
    ROUND(t3.`EPS FB语音本端无线单通通话数`, 0) AS `EPS FB语音本端无线单通通话数`,
    ROUND(t3.`EPS FB语音通话总数`, 0) AS `EPS FB语音通话总数`,
    ROUND(t3.`EPS FB语音本端无线单通通话数` / NULLIF(t3.`EPS FB语音通话总数`, 0), 4) AS `EPS FB语音本端无线单通率(%)`
FROM (
    SELECT `S1AP ECI`,
        SUM(`应答次数`) AS `应答次数`,
        SUM(`VoLTE 掉话次数`) AS `VoLTE 掉话次数`
    FROM `kpi小区分析` WHERE {W1} GROUP BY `S1AP ECI`
) t1
INNER JOIN (
    SELECT `S1AP ECI`,
        SUM(`RTP上行期望包数`) AS `VoLTE_RTP上行期望包数`,
        SUM(`RTP上行丢包数`) AS `VoLTE_RTP上行丢包数`,
        SUM(`RTP下行期望包数`) AS `VoLTE_RTP下行期望包数`,
        SUM(`RTP下行丢包数`) AS `VoLTE_RTP下行丢包数`,
        SUM(`VoLTE语音通话总数`) AS `VoLTE语音通话总数`,
        SUM(`VoLTE语音本端无线单通通话数`) AS `VoLTE语音本端无线单通通话数`
    FROM `媒体会话指标小区分析` WHERE {W2} GROUP BY `S1AP ECI`
) t2 ON t1.`S1AP ECI` = t2.`S1AP ECI`
LEFT JOIN (
    SELECT `S1AP ECI`,
        SUM(`RTP上行丢包数`) AS `RTP上行丢包数`,
        SUM(`RTP上行期望包数`) AS `RTP上行期望包数`,
        SUM(`RTP下行丢包数`) AS `RTP下行丢包数`,
        SUM(`RTP下行期望包数`) AS `RTP下行期望包数`,
        SUM(`EPS FB语音通话总数`) AS `EPS FB语音通话总数`,
        SUM(`EPS FB语音本端无线单通通话数`) AS `EPS FB语音本端无线单通通话数`
    FROM `epsfb媒体小区分析` WHERE {W3} GROUP BY `S1AP ECI`
) t3 ON t1.`S1AP ECI` = t3.`S1AP ECI`
ORDER BY t1.`S1AP ECI`
"""


def build_g4_range(start, end, ids, city):
    return _build_g4_plain(_G4_RANGE_SQL, start, end, ids, city)


_G5_COMPARE_SQL = """
SELECT
    t1.`起呼NCI`,
    CONCAT_WS('-', '460-00', t1.`起呼NCI` DIV 4096, MOD(t1.`起呼NCI`, 4096)) AS `CGI`,
    ROUND(t1.`RTP上行丢包数`, 2) AS `RTP上行丢包数(前)`,
    ROUND(t1.`RTP上行期望包数`, 2) AS `RTP上行期望包数(前)`,
    ROUND(t1.`RTP上行丢包数` / NULLIF(t1.`RTP上行期望包数`, 0), 4) AS `RTP上行丢包率(前)`,
    ROUND(t1.`RTP下行丢包数`, 2) AS `RTP下行丢包数(前)`,
    ROUND(t1.`RTP下行期望包数`, 2) AS `RTP下行期望包数(前)`,
    ROUND(t1.`RTP下行丢包数` / NULLIF(t1.`RTP下行期望包数`, 0), 4) AS `RTP下行丢包率(前)`,
    ROUND(t1.`VoNR语音本端无线单通通话数`, 2) AS `VoNR语音本端无线单通通话数(前)`,
    ROUND(t1.`VoNR语音通话总数`, 2) AS `VoNR语音通话总数(前)`,
    ROUND(t1.`VoNR语音本端无线单通通话数` / NULLIF(t1.`VoNR语音通话总数`, 0), 4) AS `VoNR语音本端无线单通率(前)`,
    ROUND(t2.`RTP上行丢包数`, 2) AS `RTP上行丢包数(后)`,
    ROUND(t2.`RTP上行期望包数`, 2) AS `RTP上行期望包数(后)`,
    ROUND(t2.`RTP上行丢包数` / NULLIF(t2.`RTP上行期望包数`, 0), 4) AS `RTP上行丢包率(后)`,
    ROUND(t2.`RTP下行丢包数`, 2) AS `RTP下行丢包数(后)`,
    ROUND(t2.`RTP下行期望包数`, 2) AS `RTP下行期望包数(后)`,
    ROUND(t2.`RTP下行丢包数` / NULLIF(t2.`RTP下行期望包数`, 0), 4) AS `RTP下行丢包率(后)`,
    ROUND(t2.`VoNR语音本端无线单通通话数`, 2) AS `VoNR语音本端无线单通通话数(后)`,
    ROUND(t2.`VoNR语音通话总数`, 2) AS `VoNR语音通话总数(后)`,
    ROUND(t2.`VoNR语音本端无线单通通话数` / NULLIF(t2.`VoNR语音通话总数`, 0), 4) AS `VoNR语音本端无线单通率(后)`
FROM (
    SELECT `起呼NCI`,
        AVG(`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        AVG(`VoNR语音通话总数`) AS `VoNR语音通话总数`
    FROM `vonr媒体会话指标小区分析` WHERE {W1} GROUP BY `起呼NCI`
) t1
INNER JOIN (
    SELECT `起呼NCI`,
        AVG(`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        AVG(`VoNR语音通话总数`) AS `VoNR语音通话总数`
    FROM `vonr媒体会话指标小区分析` WHERE {W2} GROUP BY `起呼NCI`
) t2 ON t1.`起呼NCI` = t2.`起呼NCI`
ORDER BY t1.`起呼NCI`
"""


def build_g5_compare(start, end, start2, end2, ids, city):
    w1, a1 = _dim_where("开始时间", start, end, city)
    w2, a2 = _dim_where("开始时间", start2, end2, city)
    if ids:
        ph = ", ".join(["%s"] * len(ids))
        w1 += " AND `起呼NCI` IN (" + ph + ")"
        w2 += " AND `起呼NCI` IN (" + ph + ")"
        a1 += ids
        a2 += ids
    return _G5_COMPARE_SQL.replace("{W1}", w1).replace("{W2}", w2), a1 + a2


_SINGLE_CALL_SQL = """
SELECT
    t1.`开始时间`,
    t1.`VoNR语音通话总数`,
    t1.`VoNR语音本端无线单通通话数`,
    ROUND(t1.`VoNR语音本端无线单通率`, 4) AS `VoNR语音本端无线单通率`,
    t2.`VoLTE语音通话总数`,
    t2.`VoLTE语音本端无线单通通话数`,
    ROUND(t2.`VoLTE语音本端无线单通率`, 4) AS `VoLTE语音本端无线单通率`,
    t3.`EPS FB语音通话总数`,
    t3.`EPS FB语音本端无线单通通话数`,
    ROUND(t3.`EPS FB语音本端无线单通率`, 4) AS `EPS FB语音本端无线单通率`,
    ROUND((t1.`VoNR语音本端无线单通通话数` + t2.`VoLTE语音本端无线单通通话数` + t3.`EPS FB语音本端无线单通通话数`)
        / NULLIF(t1.`VoNR语音通话总数` + t2.`VoLTE语音通话总数` + t3.`EPS FB语音通话总数`, 0), 4) AS `合计语音本端无线单通率`
FROM (
    SELECT `开始时间`,
        SUM(`VoNR语音通话总数`) AS `VoNR语音通话总数`,
        SUM(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        SUM(`VoNR语音本端无线单通通话数`) / NULLIF(SUM(`VoNR语音通话总数`), 0) AS `VoNR语音本端无线单通率`
    FROM `vonr媒体会话指标小区分析` WHERE {W1} GROUP BY `开始时间`
) t1
LEFT JOIN (
    SELECT `开始时间`,
        SUM(`VoLTE语音通话总数`) AS `VoLTE语音通话总数`,
        SUM(`VoLTE语音本端无线单通通话数`) AS `VoLTE语音本端无线单通通话数`,
        SUM(`VoLTE语音本端无线单通通话数`) / NULLIF(SUM(`VoLTE语音通话总数`), 0) AS `VoLTE语音本端无线单通率`
    FROM `媒体会话指标小区分析` WHERE {W2} GROUP BY `开始时间`
) t2 ON t1.`开始时间` = t2.`开始时间`
LEFT JOIN (
    SELECT `开始时间`,
        SUM(`EPS FB语音通话总数`) AS `EPS FB语音通话总数`,
        SUM(`EPS FB语音本端无线单通通话数`) AS `EPS FB语音本端无线单通通话数`,
        SUM(`EPS FB语音本端无线单通通话数`) / NULLIF(SUM(`EPS FB语音通话总数`), 0) AS `EPS FB语音本端无线单通率`
    FROM `epsfb媒体小区分析` WHERE {W3} GROUP BY `开始时间`
) t3 ON t1.`开始时间` = t3.`开始时间`
ORDER BY t1.`开始时间`
"""


def build_single_call(start, end, city):
    sql, args = _SINGLE_CALL_SQL, []
    for idx in range(1, 4):
        where, chunk = _dim_where("开始时间", start, end, city)
        sql = sql.replace("{W%d}" % idx, where)
        args.extend(chunk)
    return sql, args


def build_preset(payload):
    preset_id = (payload.get("preset") or "").strip()
    preset = next((p for p in PRESETS if p["id"] == preset_id), None)
    if not preset:
        raise BadRequest("未知的预设报表：%s" % preset_id)
    city = (payload.get("city") or "").strip()
    ids = parse_ids(payload.get("ids"), preset.get("id_kind"))

    if preset_id == "city_daily":
        start, end = parse_date_range(payload)
        return build_city_report("日期", start, end, city)
    if preset_id == "city_weekly":
        ws, we = parse_week_range(payload)
        return build_city_report("周", ws, we, city)
    if preset_id == "g5_cell_detail":
        start, end = parse_date_range(payload)
        return build_g5_detail(start, end, ids, city)
    if preset_id == "g4_cell_detail":
        start, end = parse_date_range(payload)
        return build_g4_detail(start, end, ids, city)
    if preset_id == "g5_cell_day":
        start, end = parse_date_range(payload)
        return build_g5_day(start, end, ids, city)
    if preset_id == "g4_cell_day":
        start, end = parse_date_range(payload)
        return build_g4_day(start, end, ids, city)
    if preset_id == "g5_cell_range":
        start, end = parse_date_range(payload)
        return build_g5_range(start, end, ids, city)
    if preset_id == "g4_cell_range":
        start, end = parse_date_range(payload)
        return build_g4_range(start, end, ids, city)
    if preset_id == "g5_cell_compare":
        start, end = parse_date_range(payload)
        start2 = parse_date(payload.get("start2"), "对比时间段开始日期")
        end2 = parse_date(payload.get("end2"), "对比时间段结束日期")
        if start2 > end2:
            raise BadRequest("对比时间段的开始日期不能晚于结束日期")
        return build_g5_compare(start, end, start2, end2, ids, city)
    if preset_id == "single_call":
        start, end = parse_date_range(payload)
        return build_single_call(start, end, city)
    raise BadRequest("预设报表未实现：%s" % preset_id)


def build_table_query(payload):
    table = (payload.get("table") or "").strip()
    meta = TABLES.get(table)
    if not meta:
        raise BadRequest("未知的数据表：%s" % table)

    available = table_columns(table)
    core = [c for c in meta.get("core", []) if c in available]
    chosen = payload.get("columns") or []
    if not isinstance(chosen, list):
        raise BadRequest("columns 需为数组")
    chosen = [c for c in chosen if c in available and c not in core]
    columns = core + chosen
    if not columns:
        raise BadRequest("请至少选择一列")

    clauses, args = [], []
    time_col = meta.get("time")
    if time_col:
        start, end = parse_date_range(payload)
        clauses.append("`" + time_col + "` BETWEEN %s AND %s")
        args.extend([start, end])
    city_col = meta.get("city")
    city = (payload.get("city") or "").strip()
    if city and city_col:
        clauses.append("`" + city_col + "` = %s")
        args.append(city)
    ids = parse_ids(payload.get("ids"), meta.get("id_kind"))
    if ids and meta.get("id"):
        clauses.append("`" + meta["id"] + "` IN (" + ", ".join(["%s"] * len(ids)) + ")")
        args.extend(ids)

    sql = "SELECT " + ", ".join("`" + c + "`" for c in columns) + " FROM `" + table + "`"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    order_cols = []
    if time_col:
        order_cols.append("`" + time_col + "`")
    if meta.get("id"):
        order_cols.append("`" + meta["id"] + "`")
    if order_cols:
        sql += " ORDER BY " + ", ".join(order_cols)
    return sql, args


# ==========================================================================
# 频率保护
# ==========================================================================
_rate_hits = defaultdict(deque)
_rate_lock = threading.Lock()
_query_semaphore = threading.Semaphore(LIMITS["max_concurrent"])


def check_rate(ip, bucket="query", max_tasks=None):
    """滑动窗口限流，返回 (是否放行, 需等待秒数)"""
    now = time.time()
    window = LIMITS["rate_window"]
    limit = max_tasks or LIMITS["rate_max_tasks"]
    key = "%s|%s" % (ip, bucket)
    with _rate_lock:
        hits = _rate_hits[key]
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= limit:
            return False, max(1, int(window - (now - hits[0])) + 1)
        hits.append(now)
        if len(_rate_hits) > 5000:
            for stale in [k for k, v in _rate_hits.items() if not v]:
                _rate_hits.pop(stale, None)
        return True, 0


def client_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "-")


def guard():
    """频率 + 并发保护，被拒时抛出带状态码的响应"""
    allowed, wait = check_rate(client_ip())
    if not allowed:
        resp = jsonify({"ok": False, "error": "查询过于频繁，请 %d 秒后再试" % wait})
        resp.status_code = 429
        resp.headers["Retry-After"] = str(wait)
        return resp
    if not _query_semaphore.acquire(blocking=False):
        resp = jsonify({"ok": False, "error": "当前并发查询已达上限（%d），请稍后再试" % LIMITS["max_concurrent"]})
        resp.status_code = 429
        return resp
    return None


# ==========================================================================
# 路由
# ==========================================================================
@app.route("/")
def index_page():
    return send_file(os.path.join(BASE_DIR, "index.html"))


@app.route("/api/health")
def api_health():
    started = time.time()
    try:
        conn = connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        finally:
            conn.close()
        return jsonify({"ok": True, "elapsed_ms": int((time.time() - started) * 1000)})
    except Exception as exc:  # noqa: BLE001
        log.exception("健康检查失败")
        return jsonify({"ok": False, "error": "数据库连接失败：%s" % exc}), 503


@app.route("/api/meta")
def api_meta():
    tables = []
    for name, meta in TABLES.items():
        tables.append({
            "name": name,
            "label": meta["label"],
            "level": meta["level"],
            "has_time": bool(meta.get("time")),
            "has_city": bool(meta.get("city")),
            "id_label": meta.get("id"),
            "id_kind": meta.get("id_kind"),
        })

    data = {
        "ok": True,
        "tables": tables,
        "presets": PRESETS,
        "cities": [],
        "weeks": [],
        "default_start": "",
        "default_end": "",
        "default_import_path": IMPORT_CONFIG["default_path"],
        "dim_tables": DIM_TABLES,
        "warning": "",
    }

    try:
        conn = connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT DISTINCT `市` FROM `5gsaims业务地市指标分析` "
                    "WHERE `市` IS NOT NULL AND `市` <> '' ORDER BY `市`"
                )
                data["cities"] = [row[0] for row in cursor.fetchall()]

                cursor.execute("SELECT DISTINCT `周` FROM `周表` ORDER BY `周` DESC")
                data["weeks"] = sorted(row[0] for row in cursor.fetchall())

                cursor.execute("SELECT MAX(`日期`) FROM `5gsaims业务地市指标分析`")
                max_city_day = cursor.fetchone()[0]
                cursor.execute("SELECT MAX(`开始时间`) FROM `5gsaims业务起始小区指标分析`")
                max_cell_day = cursor.fetchone()[0]
        finally:
            conn.close()

        candidates = [d for d in (max_city_day, max_cell_day) if d]
        if candidates:
            latest = max(str(d)[:10] for d in candidates)
            latest_dt = datetime.strptime(latest, "%Y-%m-%d")
            data["default_end"] = latest
            data["default_start"] = (latest_dt.replace(day=1)).strftime("%Y-%m-%d")
    except Exception as exc:  # noqa: BLE001
        log.exception("加载元信息失败")
        data["warning"] = "数据库元信息加载失败：%s（城市/周列表为空，默认日期不可用）" % exc

    return jsonify(data)


@app.route("/api/columns")
def api_columns():
    table = (request.args.get("table") or "").strip()
    meta = TABLES.get(table)
    if not meta:
        return jsonify({"ok": False, "error": "未知的数据表：%s" % table}), 400
    try:
        available = table_columns(table)
    except Exception as exc:  # noqa: BLE001
        log.exception("读取列信息失败")
        return jsonify({"ok": False, "error": "读取表结构失败：%s" % exc}), 500
    core = [c for c in meta.get("core", []) if c in available]
    return jsonify({
        "ok": True,
        "table": table,
        "id_label": meta.get("id"),
        "core": core,
        "metrics": [c for c in available if c not in core],
        "total": len(available),
    })


@app.route("/api/compose/objects")
def api_compose_objects():
    """返回某表在指定时间范围内的「对象」去重列表：地市级=市，小区级=小区ID列。
    用于自由组合的对象范围多选（对应图中「管理网元 / 对象范围」选择器）。"""
    table = (request.args.get("table") or "").strip()
    meta = TABLES.get(table)
    if not meta:
        return jsonify({"ok": False, "error": "未知的数据表：%s" % table}), 400
    allowed, wait = check_rate(client_ip(), "query")
    if not allowed:
        return jsonify({"ok": False, "error": "请求过于频繁，请 %d 秒后再试" % wait}), 429
    if not _query_semaphore.acquire(blocking=False):
        return jsonify({"ok": False, "error": "当前并发查询已达上限，请稍后再试"}), 429
    try:
        level = meta.get("level")
        clauses, args = [], []
        time_col = meta.get("time")
        if time_col:
            start, end = parse_date_range(request.args)
            clauses.append("`" + time_col + "` BETWEEN %s AND %s")
            args.extend([start, end])

        if level == "cell":
            city_col = meta.get("city")
            cities_raw = (request.args.get("cities") or "").strip()
            if cities_raw and city_col:
                city_list = [c.strip() for c in re.split(r"[,，;；、]+", cities_raw) if c.strip()]
                if city_list:
                    clauses.append("`" + city_col + "` IN ("
                                   + ", ".join(["%s"] * len(city_list)) + ")")
                    args.extend(city_list)
            obj_col = meta.get("id")
        else:
            obj_col = meta.get("city")

        if not obj_col:
            return jsonify({"ok": True, "objects": [], "truncated": False, "column": None})

        clauses.append("`" + obj_col + "` IS NOT NULL")
        if level != "cell":
            clauses.append("`" + obj_col + "` <> ''")

        limit = 5000 if level == "cell" else 300
        # 关键词搜索：只查匹配的对象，避免一次性把整表 ID 全部拉回前端
        # 支持一次输入多个 ID（用逗号、空格、换行分隔），按 OR 匹配，实现多选搜索
        keyword_raw = (request.args.get("q") or "").strip()
        keywords = [k for k in re.split(r"[,，;；\s、]+", keyword_raw) if k][:50] if keyword_raw else []
        has_keyword = bool(keywords)
        if keywords:
            like_parts = []
            for kw in keywords:
                like_parts.append("`" + obj_col + "` LIKE %s")
                args.append("%" + kw + "%")
            clauses.append("(" + " OR ".join(like_parts) + ")")
        try:
            limit = int(request.args.get("limit") or limit)
        except (TypeError, ValueError):
            limit = 5000 if level == "cell" else 300
        limit = max(1, min(limit, 5000))
        sql = "SELECT DISTINCT `" + obj_col + "` AS `obj` FROM `" + table + "`"
        sql += " WHERE " + " AND ".join(clauses)
        # 关键词搜索时不加 ORDER BY：避免整段时间范围排序，命中足够条数即返回（结果在下面排序）
        sql += " LIMIT %s" if has_keyword else " ORDER BY `obj` LIMIT %s"
        args.append(limit + 1)

        conn = connect()
        try:
            cursor = conn.cursor()
            prepare_cursor(cursor)
            execute_sql(cursor, sql, args)
            rows = cursor.fetchall()
        finally:
            conn.close()
        truncated = len(rows) > limit
        objects = [json_safe(r[0]) for r in rows[:limit]]
        if has_keyword:
            objects.sort()
        return jsonify({"ok": True, "objects": objects, "truncated": truncated,
                        "keywords": len(keywords), "column": obj_col, "level": level})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        log.exception("读取对象列表失败")
        return jsonify({"ok": False, "error": "读取对象列表失败：%s" % exc}), 500
    finally:
        _query_semaphore.release()


def _payload_limit(payload, hard_key="max_rows"):
    try:
        limit = int(payload.get("limit") or LIMITS["default_rows"])
    except (TypeError, ValueError):
        raise BadRequest("返回行数需为整数")
    return max(1, min(limit, LIMITS[hard_key]))


def _build(payload):
    mode = (payload.get("mode") or "preset").strip()
    if mode == "table":
        return build_table_query(payload)
    if mode == "preset":
        return build_preset(payload)
    if mode == "compose":
        sql, args, _groups = build_compose(payload)
        return sql, args
    raise BadRequest("未知的查询模式：%s" % mode)


@app.route("/api/query", methods=["POST"])
def api_query():
    rejected = guard()
    if rejected:
        return rejected

    payload = request.get_json(silent=True) or {}
    try:
        started = time.time()
        sql, args = _build(payload)
        limit = _payload_limit(payload)
        columns, rows, truncated = fetch_rows(sql, args, limit)
        return jsonify({
            "ok": True,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
            "limit": limit,
            "elapsed_ms": int((time.time() - started) * 1000),
        })
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        log.exception("查询失败")
        return jsonify({"ok": False, "error": "查询失败：%s" % exc}), 500
    except Exception as exc:  # noqa: BLE001
        log.exception("查询异常")
        return jsonify({"ok": False, "error": "服务异常：%s" % exc}), 500
    finally:
        _query_semaphore.release()


@app.route("/api/export", methods=["POST"])
def api_export():
    rejected = guard()
    if rejected:
        return rejected

    payload = request.get_json(silent=True) or {}
    fmt = (payload.get("format") or "csv").strip().lower()
    if fmt not in ("csv", "xlsx"):
        _query_semaphore.release()
        return jsonify({"ok": False, "error": "仅支持 csv / xlsx"}), 400

    conn = None
    try:
        sql, args = _build(payload)
        limit = _payload_limit(payload, "export_max_rows")
        started = time.time()

        conn = connect()
        cursor = conn.cursor()
        prepare_cursor(cursor)
        execute_sql(cursor, sql, args)
        columns = [item[0] for item in cursor.description or []]
        rows = cursor.fetchmany(limit + 1)
        truncated = len(rows) > limit
        if truncated:
            rows = rows[:limit]

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = "查询结果_%s.%s" % (stamp, fmt)

        if fmt == "csv":
            text = io.StringIO()
            text.write("\ufeff")  # 带 BOM，Excel 直接双击不乱码
            writer = csv.writer(text)
            writer.writerow(columns)
            for row in rows:
                writer.writerow([csv_value(v) for v in row])
            data = io.BytesIO(text.getvalue().encode("utf-8"))
            mimetype = "text/csv; charset=utf-8"
        else:
            try:
                from openpyxl import Workbook
            except ImportError:
                return jsonify({
                    "ok": False,
                    "error": "未安装 openpyxl，无法导出 xlsx。请先执行：pip install openpyxl",
                }), 500
            workbook = Workbook(write_only=True)
            sheet = workbook.create_sheet("查询结果")
            sheet.append(columns)
            for row in rows:
                sheet.append([None if v is None else json_safe(v) for v in row])
            buffer = io.BytesIO()
            workbook.save(buffer)
            buffer.seek(0)
            data = buffer
            mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        log.info(
            "导出 %s：%d 行（%s，取数 %d ms）",
            fmt, len(rows), "已截断" if truncated else "完整", int((time.time() - started) * 1000),
        )
        response = send_file(data, mimetype=mimetype, as_attachment=True, download_name=filename)
        response.headers["X-Row-Count"] = str(len(rows))
        response.headers["X-Row-Truncated"] = "1" if truncated else "0"
        return response
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        log.exception("导出失败")
        return jsonify({"ok": False, "error": "导出失败：%s" % exc}), 500
    except Exception as exc:  # noqa: BLE001
        log.exception("导出异常")
        return jsonify({"ok": False, "error": "服务异常：%s" % exc}), 500
    finally:
        if conn:
            conn.close()
        _query_semaphore.release()


@app.route("/api/dialog/<kind>", methods=["POST"])
def api_dialog(kind):
    """弹出后端所在电脑的系统原生选择框（文件夹 / 多选文件）"""
    if kind not in ("folder", "files"):
        return jsonify({"ok": False, "error": "不支持的选择类型"}), 400
    if not _tkinter_ready():
        return jsonify({
            "ok": False,
            "error": "后端 Python 缺少 tkinter，无法弹出系统选择框；请直接手动填写文件夹路径",
        }), 500
    if not _dialog_lock.acquire(blocking=False):
        return jsonify({"ok": False, "error": "已经有一个选择窗口打开了，请先完成或取消它"}), 429
    try:
        payload = request.get_json(silent=True) or {}
        initial = (payload.get("initial") or "").strip()
        if kind == "folder":
            path = request_dialog("folder", initial) or ""
            log.info("系统选择框-文件夹：%s", path or "（已取消）")
            return jsonify({"ok": True, "path": path, "cancelled": not path})
        files = request_dialog("files", initial) or []
        log.info("系统选择框-文件：%d 个", len(files))
        return jsonify({"ok": True, "files": files, "cancelled": not files})
    except Exception as exc:  # noqa: BLE001
        log.exception("打开系统选择窗口失败")
        return jsonify({"ok": False, "error": "打开系统选择窗口失败：%s" % exc}), 500
    finally:
        _dialog_lock.release()


@app.route("/api/import/scan", methods=["POST"])
def api_import_scan():
    payload = request.get_json(silent=True) or {}
    try:
        files = scan_import_files(
            payload.get("path"), bool(payload.get("recursive", True)), payload.get("files")
        )
        return jsonify({
            "ok": True,
            "files": files,
            "matched": sum(1 for item in files if item["table"]),
        })
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:  # noqa: BLE001
        log.exception("扫描文件失败")
        return jsonify({"ok": False, "error": "扫描失败：%s" % exc}), 500


@app.route("/api/import", methods=["POST"])
def api_import():
    rejected = guard()
    if rejected:
        return rejected

    payload = request.get_json(silent=True) or {}
    conn = None
    try:
        started = time.time()
        files = scan_import_files(
            payload.get("path"), bool(payload.get("recursive", True)), payload.get("files")
        )
        if not files:
            raise BadRequest("该文件夹下没有找到 csv 文件")
        only_new = bool(payload.get("only_new", True))
        update_dims = bool(payload.get("update_dims", False))

        conn = connect()
        logs = []
        for item in files:
            if not item["table"]:
                logs.append({
                    "file": item["name"], "table": "", "read": 0, "skipped": 0,
                    "inserted": 0, "status": "文件名未匹配到数据表，已跳过", "elapsed_ms": 0,
                })
                continue
            if item["table"] not in TABLES:
                logs.append({
                    "file": item["name"], "table": item["table"], "read": 0, "skipped": 0,
                    "inserted": 0, "status": "该表不在允许入库的范围内，已跳过", "elapsed_ms": 0,
                })
                continue
            file_started = time.time()
            try:
                log_row = import_one_file(conn, item["table"], item["path"], only_new)
            except Exception as exc:  # noqa: BLE001
                conn.rollback()
                log.exception("文件入库失败：%s", item["name"])
                log_row = {
                    "file": item["name"], "table": item["table"], "read": 0, "skipped": 0,
                    "inserted": 0, "status": "失败：%s" % exc,
                }
            log_row["elapsed_ms"] = int((time.time() - file_started) * 1000)
            logs.append(log_row)
            log.info("入库 %s → %s：读取 %s，跳过 %s，插入 %s",
                     log_row["file"], log_row["table"], log_row["read"], log_row["skipped"], log_row["inserted"])

        dim_logs = []
        if update_dims:
            touched = sorted({row["table"] for row in logs
                              if row.get("table") in DIM_TABLES and row.get("inserted", 0) > 0})
            if touched:
                dim_logs = refresh_dim_columns(conn, touched)

        return jsonify({
            "ok": True,
            "logs": logs,
            "dim_logs": dim_logs,
            "elapsed_ms": int((time.time() - started) * 1000),
        })
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        log.exception("入库失败")
        return jsonify({"ok": False, "error": "入库失败：%s" % exc}), 500
    except Exception as exc:  # noqa: BLE001
        log.exception("入库异常")
        return jsonify({"ok": False, "error": "服务异常：%s" % exc}), 500
    finally:
        if conn:
            conn.close()
        _query_semaphore.release()


@app.route("/api/refresh-dims", methods=["POST"])
def api_refresh_dims():
    rejected = guard()
    if rejected:
        return rejected

    payload = request.get_json(silent=True) or {}
    conn = None
    try:
        tables = payload.get("tables") or []
        if not isinstance(tables, list) or not tables:
            raise BadRequest("请至少选择一张需要更新的地市表")
        started = time.time()
        conn = connect()
        logs = refresh_dim_columns(conn, tables, payload.get("since") or "")
        log.info("回填维度列完成：%s（%d ms）", tables, int((time.time() - started) * 1000))
        return jsonify({"ok": True, "logs": logs, "elapsed_ms": int((time.time() - started) * 1000)})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        log.exception("更新维度列失败")
        return jsonify({"ok": False, "error": "更新失败：%s" % exc}), 500
    except Exception as exc:  # noqa: BLE001
        log.exception("更新维度列异常")
        return jsonify({"ok": False, "error": "服务异常：%s" % exc}), 500
    finally:
        if conn:
            conn.close()
        _query_semaphore.release()


@app.errorhandler(413)
def handle_too_large(_error):
    return jsonify({"ok": False, "error": "请求体过大"}), 413


# ==========================================================================
# 自定义指标 + 自由组合（指标库 / 组合预览 / 组合模板）
# ==========================================================================
METRICS_FILE = os.path.join(BASE_DIR, "metrics_store.json")
AGGREGATES = ("SUM", "AVG", "MAX", "MIN", "COUNT")
FORMAT_DIGITS = {"raw": None, "int": 0, "float2": 2, "float4": 4}
FORMULA_FORBIDDEN = (";", "--", "/*", "*/", " union ", " into ", " outfile ", " update ",
                     " delete ", " insert ", " drop ", " replace ", " truncate ")

_store_lock = threading.Lock()


def load_store():
    if not os.path.exists(METRICS_FILE):
        return {"version": 1, "metrics": [], "field_formulas": [], "templates": []}
    try:
        with open(METRICS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data.setdefault("metrics", [])
        data.setdefault("field_formulas", [])
        data.setdefault("templates", [])
        return data
    except (OSError, ValueError):
        log.exception("读取指标配置失败，使用空配置")
        return {"version": 1, "metrics": [], "field_formulas": [], "templates": []}


def save_store(data):
    tmp = METRICS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, METRICS_FILE)


def find_metric(metric_id):
    for metric in load_store()["metrics"]:
        if metric["id"] == metric_id:
            return metric
    raise BadRequest("自定义指标不存在或已被删除：%s" % metric_id)


def check_formula(formula, table, run_test=True):
    """校验自定义指标的计算逻辑（SQL 聚合表达式）"""
    formula = (formula or "").strip()
    if not formula:
        raise BadRequest("计算逻辑不能为空")
    if len(formula) > 500:
        raise BadRequest("计算逻辑过长（最多 500 字符）")
    lowered = " " + formula.lower() + " "
    for bad in FORMULA_FORBIDDEN:
        if bad in lowered:
            raise BadRequest("计算逻辑中不允许出现「%s」" % bad.strip())
    if table not in TABLES:
        raise BadRequest("数据来源表不在允许范围内：%s" % table)
    if run_test:
        conn = connect()
        try:
            cursor = conn.cursor()
            try:
                execute_sql(cursor, "SELECT " + formula + " FROM `" + table + "` LIMIT 1")
                cursor.fetchone()
            except pymysql.MySQLError as exc:
                raise BadRequest("计算逻辑无法执行：%s" % exc)
        finally:
            conn.close()
    return formula


def build_formula_from_components(components, table):
    """把可视化组合（操作数 + 运算符 + 尾部表达式）编译成安全的 SQL 聚合表达式。

    components: {"operands": [{field, agg}, ...], "ops": ["+","-","*","/"], "tail": "* 100"}
    规则：每个操作数渲染为 AGG(`field`)；运算符 / 的右侧自动包裹 NULLIF(..., 0) 防除零；
    所有字段必须真实存在于当前数据表，避免「列名找不到」类静默错误。
    """
    operands = components.get("operands") or []
    if not isinstance(operands, list) or not operands:
        raise BadRequest("请至少选择一个指标")
    if len(operands) > 12:
        raise BadRequest("单个指标最多组合 12 个操作数")
    available = set(table_columns(table))
    rendered = []
    for index, operand in enumerate(operands):
        if not isinstance(operand, dict):
            raise BadRequest("操作数格式不正确")
        field = (operand.get("field") or "").strip()
        agg = (operand.get("agg") or "SUM").strip().upper()
        if not field:
            raise BadRequest("第 %d 个操作数未选择指标" % (index + 1))
        if field not in available:
            raise BadRequest("字段不存在于当前数据表：%s" % field)
        if agg not in AGGREGATES:
            raise BadRequest("未知的聚合方式：%s" % agg)
        rendered.append("%s(`%s`)" % (agg, field))

    ops = components.get("ops") or []
    if not isinstance(ops, list):
        raise BadRequest("运算符格式不正确")
    parts = [rendered[0]]
    for index in range(1, len(rendered)):
        op = (ops[index - 1] if index - 1 < len(ops) else "+").strip()
        if op not in ("+", "-", "*", "/"):
            raise BadRequest("不支持的运算符：%s" % op)
        right = rendered[index]
        if op == "/":
            right = "NULLIF(%s, 0)" % right
        parts.extend([op, right])
    formula = " ".join(parts)

    tail = (components.get("tail") or "").strip()
    if tail:
        if len(tail) > 80:
            raise BadRequest("尾部表达式过长（最多 80 字符）")
        lowered = " " + tail.lower() + " "
        for bad in FORMULA_FORBIDDEN:
            if bad in lowered:
                raise BadRequest("尾部表达式不允许出现「%s」" % bad.strip())
        formula = formula + " " + tail
    if len(formula) > 500:
        raise BadRequest("组合后的公式过长（最多 500 字符）")
    return formula


def normalize_metric(payload, metric_id=None):
    name = (payload.get("name") or "").strip()
    table = (payload.get("table") or "").strip()
    if not name:
        raise BadRequest("指标名称不能为空")
    if len(name) > 60:
        raise BadRequest("指标名称过长（最多 60 字符）")
    if table not in TABLES:
        raise BadRequest("请选择合法的数据来源表")
    fmt = (payload.get("format") or "float2").strip()
    if fmt not in FORMAT_DIGITS:
        raise BadRequest("展示格式不合法")
    components = payload.get("components")
    comp_stored = None
    if isinstance(components, dict) and components.get("operands"):
        # 可视化组合：由操作数编译出公式，再跑一次 SQL 校验确保可执行
        formula = build_formula_from_components(components, table)
        formula = check_formula(formula, table)
        comp_stored = {
            "operands": [
                {"field": (str(operand.get("field") or "")).strip(),
                 "agg": (str(operand.get("agg") or "SUM")).strip().upper()}
                for operand in components.get("operands") or []
            ],
            "ops": [(str(op) or "+").strip() for op in (components.get("ops") or [])],
            "tail": (str(components.get("tail") or "")).strip(),
        }
    else:
        formula = check_formula(payload.get("formula"), table)
    store = load_store()
    for metric in store["metrics"]:
        if metric["name"].lower() == name.lower() and metric["id"] != metric_id:
            raise BadRequest("已存在同名指标：%s" % name)
    record = {
        "name": name,
        "table": table,
        "formula": formula,
        "format": fmt,
        "group": (payload.get("group") or "").strip()[:30],
        "desc": (payload.get("desc") or "").strip()[:200],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if comp_stored:
        record["components"] = comp_stored
    if metric_id:
        record["id"] = metric_id
    else:
        record["id"] = "m_" + uuid.uuid4().hex[:10]
        record["created_at"] = record["updated_at"]
    return record


def table_short_label(table):
    """数据源短名：取 label 中「（」之前的部分，用于多表联合时区分同名字段"""
    label = (TABLES.get(table) or {}).get("label") or table
    return label.split("（")[0].strip()


def compose_metric_expr(item, table, available, metric_map, override_map):
    """解析单个指标项，返回 (表达式, 列别名, 小数位)"""
    kind = (item.get("type") or "builtin").strip()
    if kind == "custom":
        metric = metric_map.get(item.get("metric_id"))
        if not metric:
            raise BadRequest("组合中的自定义指标已失效，请重新选择")
        if metric["table"] != table:
            raise BadRequest("指标「%s」的来源表是「%s」，与当前数据源不一致"
                             % (metric["name"], metric["table"]))
        return metric["formula"], metric["name"], FORMAT_DIGITS.get(metric.get("format"), 2)
    field = (item.get("field") or "").strip()
    agg = (item.get("agg") or "SUM").strip().upper()
    if agg not in AGGREGATES:
        raise BadRequest("未知的聚合方式：%s" % agg)
    if field not in available:
        raise BadRequest("字段不存在：%s" % field)
    override = override_map.get((table, field))
    if override:
        return override["formula"], field, FORMAT_DIGITS.get(override.get("format"), 2)
    return ("%s(`%s`)" % (agg, field),
            field if agg == "SUM" else "%s(%s)" % (agg, field),
            0 if agg == "COUNT" else 2)


def compose_where(meta, payload, id_allowed=True):
    """按单表元数据生成 WHERE 子句与参数（多表联合时每张表各用一次）"""
    clauses, args = [], []
    time_col = meta.get("time")
    if time_col:
        start, end = parse_date_range(payload)
        clauses.append("`" + time_col + "` BETWEEN %s AND %s")
        args.extend([start, end])
    if meta.get("city"):
        cities = payload.get("cities")
        if isinstance(cities, list) and cities:
            city_list = [str(c).strip() for c in cities if str(c).strip()]
            if city_list:
                if len(city_list) > 500:
                    raise BadRequest("地市筛选数量过多，单次最多 500 个")
                clauses.append("`" + meta["city"] + "` IN ("
                               + ", ".join(["%s"] * len(city_list)) + ")")
                args.extend(city_list)
        else:
            city = (payload.get("city") or "").strip()
            if city:
                clauses.append("`" + meta["city"] + "` = %s")
                args.append(city)
    if id_allowed and meta.get("id"):
        ids = parse_ids(payload.get("ids"), meta.get("id_kind"))
        if ids:
            clauses.append("`" + meta["id"] + "` IN (" + ", ".join(["%s"] * len(ids)) + ")")
            args.extend(ids)
    return clauses, args


def build_compose_wide(payload, tables):
    """多表横向对齐：按共同维度取键并集，再 LEFT JOIN 各表的聚合结果"""
    if len(tables) > 6:
        raise BadRequest("多表联合最多同时选择 6 张数据源表")
    metas = []
    for name in tables:
        meta = TABLES.get(name)
        if not meta or meta.get("level") == "dim":
            raise BadRequest("不可用于联合查询的数据源表：%s" % name)
        metas.append((name, meta))
    if len({m.get("level") for _, m in metas}) > 1:
        raise BadRequest("多表联合查询要求数据级别一致（同为地市级或同为小区级）")
    if len({m.get("time") for _, m in metas}) > 1:
        raise BadRequest("多表联合查询要求时间列一致")

    col_sets = [set(table_columns(name)) for name, _ in metas]
    common = set.intersection(*col_sets)
    # 各表的小区 ID 列名可能不同（起始5G小区 / 起呼NCI），只要 ID 类型一致就统一成「小区」维度
    id_cols = [meta.get("id") for _, meta in metas]
    id_kinds = {meta.get("id_kind") for _, meta in metas}
    unified_id = all(id_cols) and len(id_kinds) == 1 and None not in id_kinds
    cell_dim = "小区" if unified_id else None

    raw_dims = payload.get("dims") or []
    if not isinstance(raw_dims, list):
        raise BadRequest("dims 需为数组")
    dims = []
    for d in raw_dims:
        if d in common:
            if d not in dims:
                dims.append(d)
        elif cell_dim and (d == cell_dim or d in id_cols):
            if cell_dim not in dims:
                dims.append(cell_dim)
    if not dims:
        raise BadRequest("多表联合时请至少选择一个共同维度（市 / 时间 / 小区）")
    if len(dims) > 4:
        raise BadRequest("维度列最多选择 4 个")

    items = payload.get("items") or []
    if not isinstance(items, list) or not items:
        raise BadRequest("请至少选择一个指标")
    if len(items) > 40:
        raise BadRequest("单次最多组合 40 个指标")

    store = load_store()
    metric_map = {m["id"]: m for m in store["metrics"]}
    override_map = {(r.get("table"), r.get("field")): r for r in store.get("field_formulas", [])}

    table_cols = {name: [] for name, _ in metas}   # [(表达式, 列别名, 分组)]
    item_order = []                                # [(表名, 列别名, 分组)] 保持已选指标的顺序
    used_alias = set()
    for item in items:
        name = (item.get("table") or "").strip()
        if (item.get("type") or "builtin").strip() == "custom":
            metric = metric_map.get(item.get("metric_id"))
            if not metric:
                raise BadRequest("组合中的自定义指标已失效，请重新选择")
            name = metric["table"]
        if not name:
            name = metas[0][0]
        if name not in table_cols:
            raise BadRequest("指标所属数据源不在勾选范围内：%s" % name)
        expr, alias, digits = compose_metric_expr(
            item, name, table_columns(name), metric_map, override_map)
        if digits is not None:
            expr = "ROUND(%s, %d)" % (expr, digits)
        alias = alias.replace("`", "")
        final = alias
        if final in used_alias:
            base = "%s·%s" % (alias, table_short_label(name))
            final, seq = base, 2
            while final in used_alias:
                final = "%s_%d" % (base, seq)
                seq += 1
        used_alias.add(final)
        table_cols[name].append((expr, final, (item.get("group") or "").strip()))
        item_order.append((name, final, (item.get("group") or "").strip()))

    primary_id = metas[0][1].get("id")

    def dims_select(meta):
        parts = []
        for d in dims:
            if cell_dim and d == cell_dim:
                parts.append("`" + meta["id"] + "` AS `" + cell_dim + "`")
            else:
                parts.append("`" + d + "`")
        return ", ".join(parts)

    def dims_group(meta):
        parts = []
        for d in dims:
            parts.append("`" + (meta["id"] if (cell_dim and d == cell_dim) else d) + "`")
        return ", ".join(parts)

    def id_allowed(meta):
        return unified_id or meta.get("id") == primary_id

    union_parts, union_args = [], []
    for name, meta in metas:
        if not table_cols[name]:
            continue
        clauses, args = compose_where(meta, payload, id_allowed(meta))
        part = "SELECT " + dims_select(meta) + " FROM `" + name + "`"
        if clauses:
            part += " WHERE " + " AND ".join(clauses)
        part += " GROUP BY " + dims_group(meta)
        union_parts.append(part)
        union_args.extend(args)

    groups = ["" for _ in dims]
    joins, join_args = [], []
    table_alias = {}
    for index, (name, meta) in enumerate(metas):
        if not table_cols[name]:
            continue
        clauses, args = compose_where(meta, payload, id_allowed(meta))
        cols_sql = ", ".join(expr + " AS `" + alias + "`" for expr, alias, _ in table_cols[name])
        sub = "SELECT " + dims_select(meta) + ", " + cols_sql + " FROM `" + name + "`"
        if clauses:
            sub += " WHERE " + " AND ".join(clauses)
        sub += " GROUP BY " + dims_group(meta)
        alias = "u%d" % index
        on = " AND ".join("%s.`%s` <=> k.`%s`" % (alias, d, d) for d in dims)
        joins.append("LEFT JOIN (" + sub + ") " + alias + " ON " + on)
        join_args.extend(args)
        table_alias[name] = alias
    # 输出列顺序按「已选指标」的前后顺序，而不是按数据源表分组拼接
    outer_cols = ["k.`" + d + "` AS `" + d + "`" for d in dims]
    for name, col_alias, group in item_order:
        outer_cols.append(table_alias[name] + ".`" + col_alias + "` AS `" + col_alias + "`")
        groups.append(group)

    sql = ("SELECT " + ", ".join(outer_cols)
           + " FROM (" + " UNION ".join(union_parts) + ") k "
           + " ".join(joins))
    sql += " ORDER BY " + ", ".join("k.`" + d + "`" for d in dims)
    return sql, union_args + join_args, groups


def build_compose(payload):
    """把「维度 + 若干指标项（预设字段/自定义指标）」编译成一条 GROUP BY 查询"""
    multi = payload.get("tables")
    if isinstance(multi, list):
        names = [str(t).strip() for t in multi if str(t).strip()]
        if len(names) > 1:
            return build_compose_wide(payload, names)
    table = (payload.get("table") or "").strip()
    meta = TABLES.get(table)
    if not meta:
        raise BadRequest("未知的数据源表：%s" % table)
    available = table_columns(table)

    dims = payload.get("dims") or []
    if not isinstance(dims, list):
        raise BadRequest("dims 需为数组")
    dims = [d for d in dims if d in available]
    if not dims:
        raise BadRequest("请至少选择一个维度列（分组依据）")
    if len(dims) > 4:
        raise BadRequest("维度列最多选择 4 个")

    items = payload.get("items") or []
    if not isinstance(items, list) or not items:
        raise BadRequest("请至少选择一个指标")
    if len(items) > 40:
        raise BadRequest("单次最多组合 40 个指标")

    store = load_store()
    metric_map = {m["id"]: m for m in store["metrics"]}
    override_map = {(r.get("table"), r.get("field")): r for r in store.get("field_formulas", [])}
    select_parts = ["`" + d + "`" for d in dims]
    groups = ["" for _ in dims]
    used_alias = {}
    for item in items:
        kind = (item.get("type") or "builtin").strip()
        if kind == "custom":
            metric = metric_map.get(item.get("metric_id"))
            if not metric:
                raise BadRequest("组合中的自定义指标已失效，请重新选择")
            if metric["table"] != table:
                raise BadRequest("指标「%s」的来源表是「%s」，与当前数据源不一致"
                                 % (metric["name"], metric["table"]))
            expr = metric["formula"]
            alias = metric["name"]
            digits = FORMAT_DIGITS.get(metric.get("format"), 2)
        else:
            field = (item.get("field") or "").strip()
            agg = (item.get("agg") or "SUM").strip().upper()
            if agg not in AGGREGATES:
                raise BadRequest("未知的聚合方式：%s" % agg)
            if field not in available:
                raise BadRequest("字段不存在：%s" % field)
            override = override_map.get((table, field))
            if override:
                # 该字段已被用户定义过组合公式：用覆盖公式，列名保持不变
                expr = override["formula"]
                alias = field
                digits = FORMAT_DIGITS.get(override.get("format"), 2)
            else:
                expr = "%s(`%s`)" % (agg, field)
                alias = field if agg == "SUM" else "%s(%s)" % (agg, field)
                digits = 0 if agg == "COUNT" else 2
        if digits is not None:
            expr = "ROUND(%s, %d)" % (expr, digits)

        alias = alias.replace("`", "")
        final_alias = alias
        seq = used_alias.get(alias, 0)
        if seq:
            final_alias = "%s_%d" % (alias, seq + 1)
        used_alias[alias] = seq + 1
        select_parts.append(expr + " AS `" + final_alias + "`")
        groups.append((item.get("group") or "").strip())

    clauses, args = [], []
    time_col = meta.get("time")
    if time_col:
        start, end = parse_date_range(payload)
        clauses.append("`" + time_col + "` BETWEEN %s AND %s")
        args.extend([start, end])
    if meta.get("city"):
        cities = payload.get("cities")
        if isinstance(cities, list) and cities:
            city_list = [str(c).strip() for c in cities if str(c).strip()]
            if city_list:
                if len(city_list) > 500:
                    raise BadRequest("地市筛选数量过多，单次最多 500 个")
                clauses.append("`" + meta["city"] + "` IN ("
                               + ", ".join(["%s"] * len(city_list)) + ")")
                args.extend(city_list)
        else:
            city = (payload.get("city") or "").strip()
            if city:
                clauses.append("`" + meta["city"] + "` = %s")
                args.append(city)
    ids = parse_ids(payload.get("ids"), meta.get("id_kind"))
    if ids and meta.get("id"):
        clauses.append("`" + meta["id"] + "` IN (" + ", ".join(["%s"] * len(ids)) + ")")
        args.extend(ids)

    sql = "SELECT " + ", ".join(select_parts) + " FROM `" + table + "`"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY " + ", ".join("`" + d + "`" for d in dims)
    sql += " ORDER BY " + ", ".join("`" + d + "`" for d in dims)
    return sql, args, groups


@app.route("/api/metrics", methods=["GET"])
def api_metrics():
    store = load_store()
    return jsonify({
        "ok": True,
        "metrics": store["metrics"],
        "field_formulas": store.get("field_formulas", []),
        "templates": store["templates"],
        "aggregates": list(AGGREGATES),
        "formats": [{"value": "raw", "label": "原值"}, {"value": "int", "label": "整数"},
                    {"value": "float2", "label": "两位小数"}, {"value": "float4", "label": "四位小数"}],
    })


@app.route("/api/field-formulas", methods=["PUT"])
def api_field_formula_save():
    """保存某个预设字段的组合公式（覆盖该字段的默认聚合）"""
    payload = request.get_json(silent=True) or {}
    try:
        table = (payload.get("table") or "").strip()
        field = (payload.get("field") or "").strip()
        if table not in TABLES:
            raise BadRequest("请选择合法的数据来源表")
        if field not in table_columns(table):
            raise BadRequest("字段不存在于当前数据表：%s" % field)
        components = payload.get("components")
        raw_formula = (payload.get("formula") or "").strip()
        has_components = isinstance(components, dict) and bool(components.get("operands"))
        if not has_components and not raw_formula:
            raise BadRequest("请至少选择一个指标")
        fmt = (payload.get("format") or "float2").strip()
        if fmt not in FORMAT_DIGITS:
            raise BadRequest("展示格式不合法")
        if has_components:
            formula = check_formula(build_formula_from_components(components, table), table)
            stored_components = {
                "operands": [{"field": str(o.get("field") or "").strip(),
                              "agg": str(o.get("agg") or "SUM").strip().upper()}
                             for o in components.get("operands") or []],
                "ops": [str(op) or "+" for op in components.get("ops") or []],
                "tail": str(components.get("tail") or "").strip(),
            }
        else:
            # 允许直接编辑「计算逻辑」后保存（不再还原为结构化组件）
            formula = check_formula(raw_formula, table)
            stored_components = {}
        record = {
            "table": table,
            "field": field,
            "formula": formula,
            "format": fmt,
            "components": stored_components,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with _store_lock:
            store = load_store()
            items = store.setdefault("field_formulas", [])
            for index, existing in enumerate(items):
                if existing.get("table") == table and existing.get("field") == field:
                    items[index] = record
                    break
            else:
                items.append(record)
            save_store(store)
        return jsonify({"ok": True, "field_formula": record})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        return jsonify({"ok": False, "error": "保存失败：%s" % exc}), 500


@app.route("/api/field-formulas", methods=["DELETE"])
def api_field_formula_delete():
    """还原某个预设字段的默认聚合"""
    table = (request.args.get("table") or "").strip()
    field = (request.args.get("field") or "").strip()
    try:
        with _store_lock:
            store = load_store()
            items = store.setdefault("field_formulas", [])
            kept = [r for r in items if not (r.get("table") == table and r.get("field") == field)]
            if len(kept) == len(items):
                raise BadRequest("该字段没有自定义公式")
            store["field_formulas"] = kept
            save_store(store)
        return jsonify({"ok": True})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/metrics", methods=["POST"])
def api_metric_create():
    payload = request.get_json(silent=True) or {}
    try:
        record = normalize_metric(payload)
        with _store_lock:
            store = load_store()
            store["metrics"].append(record)
            save_store(store)
        return jsonify({"ok": True, "metric": record})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        return jsonify({"ok": False, "error": "保存失败：%s" % exc}), 500


@app.route("/api/metrics/<metric_id>", methods=["PUT"])
def api_metric_update(metric_id):
    payload = request.get_json(silent=True) or {}
    try:
        with _store_lock:
            store = load_store()
            for index, metric in enumerate(store["metrics"]):
                if metric["id"] == metric_id:
                    store["metrics"][index] = normalize_metric(payload, metric_id)
                    save_store(store)
                    return jsonify({"ok": True, "metric": store["metrics"][index]})
            raise BadRequest("自定义指标不存在：%s" % metric_id)
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        return jsonify({"ok": False, "error": "保存失败：%s" % exc}), 500


@app.route("/api/metrics/<metric_id>", methods=["DELETE"])
def api_metric_delete(metric_id):
    try:
        with _store_lock:
            store = load_store()
            before = len(store["metrics"])
            store["metrics"] = [m for m in store["metrics"] if m["id"] != metric_id]
            if len(store["metrics"]) == before:
                raise BadRequest("自定义指标不存在：%s" % metric_id)
            cleaned = 0
            for template in store["templates"]:
                items = template.get("config", {}).get("items", [])
                kept = [i for i in items if i.get("metric_id") != metric_id]
                if len(kept) != len(items):
                    cleaned += len(items) - len(kept)
                    template["config"]["items"] = kept
            save_store(store)
        return jsonify({"ok": True, "removed_from_templates": cleaned})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/metrics/validate", methods=["POST"])
def api_metric_validate():
    payload = request.get_json(silent=True) or {}
    try:
        table = (payload.get("table") or "").strip()
        formula = check_formula(payload.get("formula"), table)
        conn = connect()
        try:
            cursor = conn.cursor()
            execute_sql(cursor, "SELECT " + formula + " AS `v` FROM `" + table + "` LIMIT 1")
            row = cursor.fetchone()
        finally:
            conn.close()
        return jsonify({"ok": True, "formula": formula, "sample": json_safe(row[0]) if row else None})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        return jsonify({"ok": False, "error": "校验失败：%s" % exc}), 500


@app.route("/api/metrics/preview", methods=["POST"])
def api_metric_preview():
    payload = request.get_json(silent=True) or {}
    allowed, wait = check_rate(client_ip(), "preview", LIMITS["preview_rate_max"])
    if not allowed:
        return jsonify({"ok": False, "error": "预览过于频繁，请 %d 秒后再试" % wait}), 429
    if not _query_semaphore.acquire(blocking=False):
        return jsonify({"ok": False, "error": "当前并发查询已达上限，请稍后再试"}), 429
    try:
        started = time.time()
        sql, args, groups = build_compose(payload)
        try:
            limit = int(payload.get("limit") or 20)
        except (TypeError, ValueError):
            limit = 20
        limit = max(1, min(limit, 200))
        columns, rows, truncated = fetch_rows(sql, args, limit)
        return jsonify({
            "ok": True, "columns": columns, "groups": groups, "rows": rows,
            "row_count": len(rows), "truncated": truncated,
            "sql": sql, "elapsed_ms": int((time.time() - started) * 1000),
        })
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        log.exception("组合预览失败")
        return jsonify({"ok": False, "error": "预览失败：%s" % exc}), 500
    except Exception as exc:  # noqa: BLE001
        log.exception("组合预览异常")
        return jsonify({"ok": False, "error": "服务异常：%s" % exc}), 500
    finally:
        _query_semaphore.release()


@app.route("/api/templates", methods=["POST"])
def api_template_create():
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    config = payload.get("config") or {}
    try:
        if not name:
            raise BadRequest("请填写方案名称")
        if len(name) > 60:
            raise BadRequest("方案名称过长（最多 60 字符）")
        if not isinstance(config, dict) or not config.get("table") or not config.get("items"):
            raise BadRequest("方案内容不完整：请先选择数据源与指标")
        if not config.get("dims"):
            raise BadRequest("方案内容不完整：请至少选择一个维度列")
        build_compose(config)  # 保存前先编译一遍，保证方案可用
        record = {
            "id": "t_" + uuid.uuid4().hex[:10],
            "name": name,
            "config": config,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with _store_lock:
            store = load_store()
            for template in store["templates"]:
                if template["name"] == name:
                    raise BadRequest("已存在同名方案：%s，请换个名称" % name)
            store["templates"].append(record)
            save_store(store)
        return jsonify({"ok": True, "template": record})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        return jsonify({"ok": False, "error": "保存失败：%s" % exc}), 500


@app.route("/api/templates/<template_id>", methods=["PUT"])
def api_template_update(template_id):
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    config = payload.get("config") or {}
    try:
        if not name:
            raise BadRequest("请填写方案名称")
        if len(name) > 60:
            raise BadRequest("方案名称过长（最多 60 字符）")
        if not isinstance(config, dict) or not config.get("table") or not config.get("items"):
            raise BadRequest("方案内容不完整：请先选择数据源与指标")
        if not config.get("dims"):
            raise BadRequest("方案内容不完整：请至少选择一个维度列")
        build_compose(config)  # 更新前先编译一遍，保证方案可用
        with _store_lock:
            store = load_store()
            target = None
            for template in store["templates"]:
                if template["id"] == template_id:
                    target = template
                elif template["name"] == name:
                    raise BadRequest("已存在同名方案：%s，请换个名称" % name)
            if not target:
                raise BadRequest("方案不存在：%s" % template_id)
            target["name"] = name
            target["config"] = config
            target["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            save_store(store)
        return jsonify({"ok": True, "template": target})
    except BadRequest as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (pymysql.MySQLError, RuntimeError) as exc:
        return jsonify({"ok": False, "error": "更新失败：%s" % exc}), 500


@app.route("/api/templates/<template_id>", methods=["DELETE"])
def api_template_delete(template_id):
    with _store_lock:
        store = load_store()
        before = len(store["templates"])
        store["templates"] = [t for t in store["templates"] if t["id"] != template_id]
        if len(store["templates"]) == before:
            return jsonify({"ok": False, "error": "方案不存在：%s" % template_id}), 400
        save_store(store)
    return jsonify({"ok": True})


if __name__ == "__main__":
    log.info("数据库：%s:%s/%s", DB_CONFIG["host"], DB_CONFIG["port"], DB_CONFIG["database"])
    log.info("前端地址：http://%s:%d", SERVER_HOST, SERVER_PORT)
    app.run(host=SERVER_HOST, port=SERVER_PORT, debug=False, threaded=True)
