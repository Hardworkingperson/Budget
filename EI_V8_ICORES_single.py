# -*- coding: utf-8 -*-
"""
ICORES 2027 单文件运行版
======================
把这个.py放在原项目CQ2目录，或放在包含CQ2/diangongbei目录的项目根目录。
直接用PyCharm原有解释器运行，不创建环境、不安装软件、不修改原脚本。
读取原中文附件名，不需要改名，不需要其他新.py文件。

本版采用：自洽分配 + 预算修复GA + 罚函数GA + 双目标NSGA-II +
Greedy-LS + 建设方案枚举 + 内生响应联合MILP。
新分配规则不同于旧30次循环，旧论文结果必须重算。
左开响应区间保护量默认为1e-6，所有算法和联合模型使用相同政策。
联合模型的界/gap只对该已声明的数值模型成立。

常用设置在下方“运行设置”：
RUN_MODE="full"        正式30次算法比较、枚举和联合求解
RUN_MODE="quick"       一次缩小检查
RUN_MODE="sensitivity" 五组敏感性分析
RUN_MODE="joint"       只运行联合模型

仅依赖原项目常见的numpy、pandas、openpyxl；画图用原matplotlib。
联合求解优先使用已存在的SciPy；没有时使用原项目PuLP/CBC。
两者都不可用时明确记录跳过，不自动安装、不伪造结果。
默认NSGA-II是作者选择的覆盖率+满意度双目标，利润仅作输出。
"""
from __future__ import annotations
import argparse
import dataclasses
from dataclasses import dataclass, replace
from datetime import datetime
import hashlib
import importlib.metadata
import inspect
import json
import logging
import math
import os
from pathlib import Path
import platform
import random
import re
import sys
import tempfile
import time
from types import SimpleNamespace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
import uuid
import numpy as np
import pandas as pd

# ======================== 运行设置 ========================
RUN_MODE = "full"              # full / quick / sensitivity / joint
REPEATS = 30
PROJECT_DATA_DIR = None         # 通常无需填写；也可填原CQ2目录的完整路径字符串
OUTPUT_BASE_DIR = None          # None表示在本.py旁的ICORES_results中保存
MAKE_PLOTS = True
SOLVER_BACKEND = "auto"         # auto / scipy / pulp / none；不安装任何依赖
SOLVER_SECONDS = 300.0
# =========================================================
HERE = Path(__file__).resolve().parent
LOG = logging.getLogger("ICORES")



try:
    from scipy.stats import t as student_t
    CI_METHOD = "scipy_student_t"
except ImportError:
    class _StudentT95:
        @staticmethod
        def ppf(probability, df):
            if abs(probability - 0.975) > 1e-12 or df < 1:
                raise ValueError("无SciPy时仅支持双侧95% Student-t区间。")
            table = {1: 12.706204736432095, 2: 4.302652729696142, 3: 3.182446305284263, 4: 2.7764451051977987, 5: 2.570581835636314, 6: 2.4469118511449692, 7: 2.3646242515927844, 8: 2.306004135204166, 9: 2.2621571628540993, 10: 2.2281388519649385, 11: 2.200985160082949, 12: 2.1788128296634177, 13: 2.1603686564610127, 14: 2.1447866879169273, 15: 2.131449545559323, 16: 2.119905299221011, 17: 2.1098155778331806, 18: 2.10092204024096, 19: 2.093024054408263, 20: 2.0859634472658364, 21: 2.079613844727662, 22: 2.0738730679040147, 23: 2.0686576104190406, 24: 2.0638985616280205, 25: 2.059538552753294, 26: 2.055529438642871, 27: 2.0518305164802833, 28: 2.048407141795244, 29: 2.045229642132703, 30: 2.0422724563012373}
            if int(df) in table:
                return table[int(df)]
            # Asymptotic t expansion; default 30-run case uses exact tabulated df=29.
            z = 1.959963984540054
            return (z + (z**3 + z)/(4*df) +
                    (5*z**5 + 16*z**3 + 3*z)/(96*df**2) +
                    (3*z**7 + 19*z**5 + 17*z**3 - 15*z)/(384*df**3))
    student_t = _StudentT95()
    CI_METHOD = "tabulated_student_t_df1_30_then_asymptotic"



def _input_path(directory, logical, required=True):
    directory=Path(directory)
    aliases={
        "community":("community.xlsx","community_basic_data.xlsx","附件1：小区基础数据.xlsx","附件1.xlsx"),
        "services":("services.xlsx","service_demand_data.xlsx","附件2.xlsx","附件2：服务需求数据.xlsx"),
        "stations":("stations.xlsx","station_construction_and_operation_cost.xlsx","附件3：服务站建设与运营成本.xlsx","附件3.xlsx"),
        "distances":("distances.xlsx","inter_community_distance_matrix.xlsx","附件4：小区间距离矩阵.xlsx","附件4.xlsx"),
        "scoring":("scoring.xlsx","satisfaction_scoring_rules.xlsx","附件5：满意度评分规则.xlsx","附件5.xlsx"),
        "q1":("q1_baseline.xlsx","第一问结果_模型版.xlsx"),
    }
    for name in aliases[logical]:
        candidate=directory/name
        if candidate.is_file():
            return candidate
    prefix={"community":"附件1","services":"附件2","stations":"附件3",
            "distances":"附件4","scoring":"附件5","q1":"第一问结果"}[logical]
    matches=sorted(directory.glob(prefix+"*.xlsx")) if directory.is_dir() else []
    if len(matches)==1:
        return matches[0]
    if not required:
        return None
    raise FileNotFoundError(f"在 {directory} 找不到唯一的{logical}输入。可用原文件名：{aliases[logical]}")

def find_project_inputs():
    if PROJECT_DATA_DIR is not None:
        return Path(PROJECT_DATA_DIR).expanduser().resolve()
    candidates=[HERE,HERE/"CQ2",HERE/"diangongbei"/"CQ2",
                HERE.parent/"CQ2",HERE.parent/"diangongbei"/"CQ2",
                Path.cwd(),Path.cwd()/"CQ2",Path.cwd()/"diangongbei"/"CQ2"]
    for folder in candidates:
        if all(_input_path(folder,key,False) is not None for key in ("services","stations","distances","scoring")):
            return folder.resolve()
    raise FileNotFoundError("未找到原附件。请把此.py放进原CQ2目录，或在顶部PROJECT_DATA_DIR填写该目录。")

def _input_hashes(directory, rebuild):
    result={}
    keys=["community","services","stations","distances","scoring"] if rebuild else ["q1","services","stations","distances","scoring"]
    for key in keys:
        path=_input_path(directory,key,False)
        if path:
            result[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    return result



# ======================== 原项目输入读取 ========================
logger = logging.getLogger('inputs')
COMMUNITIES = list('ABCDEFGHIJ')
SERVICE_TYPES = ['助餐', '日间照料', '上门护理', '康复理疗', '助浴', '紧急救助']
SCALE_ORDER = ['小型', '中型', '大型']
SCALE_CODE_TO_NAME = {0: None, 1: '小型', 2: '中型', 3: '大型'}
DEFAULT_SERVICE_RADIUS = 1000.0
DEFAULT_DISTANCE_SCORE_CUTOFF = 1000.0
SAT_DISTANCE_WEIGHT = 0.4
SAT_RESPONSE_WEIGHT = 0.6

def to_number(x):
    if pd.isna(x):
        return np.nan
    if isinstance(x, (int, float, np.integer, np.floating)):
        return float(x)
    nums = re.findall('-?\\d+(?:\\.\\d+)?', str(x))
    return float(nums[0]) if nums else np.nan

def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df

def find_col(df: pd.DataFrame, keywords: List[str] | str) -> str:
    if isinstance(keywords, str):
        keywords = [keywords]
    cols = list(df.columns)
    strings = [str(c).strip() for c in cols]
    if len(keywords) == 1:
        key = str(keywords[0]).strip()
        for raw, s in zip(cols, strings):
            if s == key:
                return raw
    candidates = []
    for raw, s in zip(cols, strings):
        if all((str(k).strip() in s for k in keywords)):
            candidates.append((len(s), raw))
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]
    raise KeyError(f'找不到列 {keywords}，现有列：{list(df.columns)}')

def distance_score_array(distance: np.ndarray, score_cutoff: float=DEFAULT_DISTANCE_SCORE_CUTOFF) -> np.ndarray:
    """Return the Attachment-5 distance score with its fixed score cut-off.

    The score cut-off is intentionally distinct from the accessibility radius.
    Radius sensitivity changes only reachability, so it remains a one-factor-at-
    a-time experiment.  At a 1,200 m radius, a pair between 1,000 and 1,200 m is
    reachable but receives zero distance satisfaction.
    """
    if not np.isfinite(score_cutoff) or score_cutoff <= 0:
        raise ValueError(f'距离评分截断必须为正数，实际为 {score_cutoff!r}')
    S1 = np.zeros_like(distance, dtype=float)
    S1[distance <= 300] = 1.0
    S1[(distance > 300) & (distance <= 500)] = 0.9
    S1[(distance > 500) & (distance <= 650)] = 0.75
    S1[(distance > 650) & (distance <= score_cutoff)] = 0.6
    S1[distance > score_cutoff] = 0.0
    return S1

def response_score_scalar(u: float) -> float:
    if u <= 0.6:
        return 1.0
    if u <= 0.75:
        return 0.93
    if u <= 0.85:
        return 0.85
    if u <= 0.95:
        return 0.72
    if u <= 1.0:
        return 0.6
    return 0.0

def response_score_vector(u: np.ndarray) -> np.ndarray:
    out = np.zeros_like(u, dtype=float)
    out[u <= 0.6] = 1.0
    out[(u > 0.6) & (u <= 0.75)] = 0.93
    out[(u > 0.75) & (u <= 0.85)] = 0.85
    out[(u > 0.85) & (u <= 0.95)] = 0.72
    out[(u > 0.95) & (u <= 1.0)] = 0.6
    out[u > 1.0] = 0.0
    return out

@dataclass
class Q2Data:
    n: int
    m: int
    communities: List[str]
    service_types: List[str]
    elderly: np.ndarray
    demand_month: np.ndarray
    demand_day: np.ndarray
    distance: np.ndarray
    reachable: np.ndarray
    S1: np.ndarray
    cost_by_code: np.ndarray
    cap_by_code: np.ndarray
    fixed_by_code: np.ndarray
    revenue: np.ndarray
    direct_cost: np.ndarray
    margin_month_by_i: np.ndarray
    service_radius: float
    sat_distance_weight: float
    sat_response_weight: float
    budget: float = 120.0

def load_q2_data(q1_file: str | Path, file2: str | Path, file3: str | Path, file4: str | Path) -> Q2Data:
    q1_file, file2, file3, file4 = map(Path, [q1_file, file2, file3, file4])
    for p in [q1_file, file2, file3, file4]:
        if not p.exists():
            raise FileNotFoundError(f'找不到文件：{p.resolve()}')
    logger.info('读取输入数据：第一问结果 + 附件2/3/4')
    pop5 = clean_columns(pd.read_excel(q1_file, sheet_name='1.1人口预测_取整值'))
    pop5 = pop5[pop5['年份'].astype(int) == 5].copy()
    pop5['小区编号'] = pop5['小区编号'].astype(str).str.strip()
    elderly = pop5.set_index('小区编号')['老人总数'].reindex(COMMUNITIES).astype(float).to_numpy()
    dm_raw = clean_columns(pd.read_excel(q1_file, sheet_name='1.3消费约束需求_小区服务汇总'))
    dm_raw['小区编号'] = dm_raw['小区编号'].astype(str).str.strip()
    dm_raw['服务项目'] = dm_raw['服务项目'].astype(str).str.strip()
    demand_col = '消费约束后月需求次数'
    if demand_col not in dm_raw.columns:
        demand_col = find_col(dm_raw, ['消费约束', '月需求'])
    demand_month_df = dm_raw.pivot_table(index='小区编号', columns='服务项目', values=demand_col, aggfunc='sum')
    demand_month_df = demand_month_df.reindex(index=COMMUNITIES, columns=SERVICE_TYPES).fillna(0.0)
    demand_month = demand_month_df.to_numpy(dtype=float)
    dday = clean_columns(pd.read_excel(q1_file, sheet_name='问题2输入_小区日均需求'))
    dday['小区编号'] = dday['小区编号'].astype(str).str.strip()
    if '日均需求次数' in dday.columns:
        demand_day = dday.set_index('小区编号')['日均需求次数'].reindex(COMMUNITIES).astype(float).to_numpy()
    else:
        demand_day = demand_month.sum(axis=1) / 30.0
    station_raw = clean_columns(pd.read_excel(file3, sheet_name=0, header=1)).dropna(how='all')
    scale_col = find_col(station_raw, '站点规模')
    build_col = find_col(station_raw, '一次性建设成本')
    fixed_col = find_col(station_raw, '日均固定管理成本')
    cap_col = find_col(station_raw, '日最大服务人次')
    station_raw[scale_col] = station_raw[scale_col].astype(str).str.strip()
    station_raw = station_raw[station_raw[scale_col].isin(SCALE_ORDER)].copy().set_index(scale_col)
    cost_by_code = np.zeros(4)
    cap_by_code = np.zeros(4)
    fixed_by_code = np.zeros(4)
    for code, scale in SCALE_CODE_TO_NAME.items():
        if scale is None:
            continue
        cost_by_code[code] = to_number(station_raw.loc[scale, build_col])
        fixed_by_code[code] = to_number(station_raw.loc[scale, fixed_col])
        cap_by_code[code] = to_number(station_raw.loc[scale, cap_col])
    dist_raw = clean_columns(pd.read_excel(file4, sheet_name=0, header=1)).dropna(how='all')
    first_col = dist_raw.columns[0]
    dist_raw[first_col] = dist_raw[first_col].astype(str).str.strip()
    dist_raw = dist_raw[dist_raw[first_col].isin(COMMUNITIES)].set_index(first_col)
    distance = dist_raw.reindex(index=COMMUNITIES, columns=COMMUNITIES).astype(float).to_numpy()
    reachable = distance <= DEFAULT_SERVICE_RADIUS
    S1 = distance_score_array(distance, DEFAULT_DISTANCE_SCORE_CUTOFF)
    sc = clean_columns(pd.read_excel(file2, sheet_name='服务营收及支出', header=1)).dropna(how='all')
    srv_col = find_col(sc, '服务项目')
    rev_col = find_col(sc, '单次服务营收')
    dc_col = find_col(sc, '单次服务直接支出')
    sc[srv_col] = sc[srv_col].astype(str).str.strip()
    rev = sc.set_index(srv_col)[rev_col].apply(to_number).reindex(SERVICE_TYPES).fillna(0.0).to_numpy(float)
    dc = sc.set_index(srv_col)[dc_col].apply(to_number).reindex(SERVICE_TYPES).fillna(0.0).to_numpy(float)
    margin_month_by_i = demand_month @ (rev - dc)
    logger.info('数据读取完成：老人总数=%.0f，日均需求合计=%.3f', elderly.sum(), demand_day.sum())
    logger.info('站点成本(万元)=%s，容量=%s', cost_by_code.tolist(), cap_by_code.tolist())
    return Q2Data(n=len(COMMUNITIES), m=len(SERVICE_TYPES), communities=COMMUNITIES, service_types=SERVICE_TYPES, elderly=elderly, demand_month=demand_month, demand_day=demand_day, distance=distance, reachable=reachable, S1=S1, cost_by_code=cost_by_code, cap_by_code=cap_by_code, fixed_by_code=fixed_by_code, revenue=rev, direct_cost=dc, margin_month_by_i=margin_month_by_i, service_radius=DEFAULT_SERVICE_RADIUS, sat_distance_weight=SAT_DISTANCE_WEIGHT, sat_response_weight=SAT_RESPONSE_WEIGHT)

def validate_data(data):
    vectors = [data.elderly, data.demand_day, data.cost_by_code, data.cap_by_code, data.fixed_by_code, data.revenue, data.direct_cost, data.margin_month_by_i]
    if any((not np.all(np.isfinite(x)) for x in vectors)) or not np.all(np.isfinite(data.distance)):
        raise ValueError('输入中存在缺失值或非数值。')
    if data.n != len(data.communities) or data.distance.shape != (data.n, data.n):
        raise ValueError('社区与距离矩阵维度不一致。')
    if np.any(data.elderly < 0) or np.any(data.demand_day < 0) or np.any(data.distance < 0):
        raise ValueError('人口、需求和距离不能为负。')
    if data.elderly.sum() <= 0 or data.demand_day.sum() <= 0:
        raise ValueError('总人口和总需求必须为正。')
    if np.any(data.cost_by_code[1:] <= 0) or np.any(data.cap_by_code[1:] <= 0):
        raise ValueError('站点成本与容量必须为正。')
    if not np.allclose(data.demand_month.sum(axis=1) / 30.0, data.demand_day, atol=1e-06):
        raise ValueError('月需求与日需求不一致，请检查第一问文件。')
    if not np.isfinite(data.budget) or data.budget < 0:
        raise ValueError('预算不能为负。')
    return data

def check_scoring_input(path):
    """Fail explicitly if the supplied bands differ from the implemented model."""
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = book.worksheets[0]
        expected = [1.0, 0.9, 0.75, 0.6, 1.0, 0.93, 0.85, 0.72, 0.6]
        thresholds = [[300], [300, 500], [500, 650], [650, 1000], [0.6], [0.6, 0.75], [0.75, 0.85], [0.85, 0.95], [0.95, 1.0]]
        for row, score, bounds in zip(range(3, 12), expected, thresholds):
            cell = str(sheet.cell(row, 2).value)
            numbers = re.findall('(?:\\d+(?:\\.\\d+)?|\\.\\d+)', cell)
            if not numbers or abs(float(numbers[-1]) - score) > 1e-09 or len(numbers) < len(bounds) or any((abs(float(x) - y) > 1e-09 for x, y in zip(numbers, bounds))):
                raise ValueError(f'评分输入B{row}与当前模型不匹配：{cell}')
    finally:
        book.close()

def load_case(directory, *, q1=None, radius=1000.0, distance_weight=0.4, capacity_factor=1.0, budget=120.0):
    directory = Path(directory).resolve()
    if not all((np.isfinite(x) for x in [distance_weight, radius, capacity_factor, budget])) or not 0 <= distance_weight <= 1 or radius <= 0 or (capacity_factor <= 0):
        raise ValueError('满意度权重、半径或容量系数无效。')
    check_scoring_input(_input_path(directory, 'scoring'))
    data = load_q2_data(q1 or _input_path(directory, 'q1'), _input_path(directory, 'services'), _input_path(directory, 'stations'), _input_path(directory, 'distances'))
    data = replace(data, reachable=data.distance <= radius, service_radius=radius, sat_distance_weight=distance_weight, sat_response_weight=1 - distance_weight, cap_by_code=data.cap_by_code * capacity_factor, budget=float(budget))
    return validate_data(data)


# ======================== 第一问预测（内部函数） ========================
q1_logger = logging.getLogger('Q1')

def q1_setup_logging(level: str='INFO') -> None:
    """配置终端日志输出。level 可取 DEBUG / INFO / WARNING / ERROR。"""
    numeric_level = getattr(logging, str(level).upper(), logging.INFO)
    logging.basicConfig(level=numeric_level, format='%(asctime)s | %(levelname)-7s | %(message)s', datefmt='%H:%M:%S')
q1_YEARS = 5
q1_DEATH_RATE = 0.05
q1_NEW_ELDERLY_RATE = 0.07
q1_COMMUNITY_COL = '小区编号'
q1_STATE_TYPES = ['自理', '半失能', '失能']
q1_SERVICE_TYPES = ['助餐', '日间照料', '上门护理', '康复理疗', '助浴', '紧急救助']

def q1_to_number(x):
    """从 Excel 单元格中提取数值；可处理 '0（公益免费）'、'≤ 20%' 等文本。"""
    if pd.isna(x):
        return np.nan
    if isinstance(x, (int, float, np.integer, np.floating)):
        return float(x)
    s = str(x).strip()
    if not s:
        return np.nan
    nums = re.findall('-?\\d+(?:\\.\\d+)?', s)
    if not nums:
        return np.nan
    return float(nums[0])

def q1_parse_percent_or_decimal(x) -> float:
    """
    将概率/比例单元格解析为小数。
    支持：
        0.045
        4.5%
        ≤ 20%
        4%~5% / 4%-5% 等区间，取均值
    """
    if pd.isna(x):
        raise ValueError('无法解析空概率/比例。')
    if isinstance(x, (int, float, np.integer, np.floating)):
        v = float(x)
        return v / 100.0 if v > 1 else v
    s = str(x).strip()
    nums = [float(v) for v in re.findall('\\d+(?:\\.\\d+)?', s)]
    if not nums:
        raise ValueError(f'无法从 {x!r} 中解析比例/概率。')
    val = sum(nums) / len(nums)
    if '%' in s or val > 1:
        val /= 100.0
    return val

def q1_round_half_up_array(arr) -> np.ndarray:
    """对非负数组按四舍五入规则取整，避免 Python round 的银行家舍入。"""
    arr = np.asarray(arr, dtype=float)
    return np.floor(arr + 0.5).astype(int)

def q1_clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    """去除列名首尾空白。"""
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df

def q1_find_col(df: pd.DataFrame, keywords: List[str] | str) -> str:
    """
    根据关键词查找列名。
    先尝试完全匹配，再做包含匹配。
    """
    if isinstance(keywords, str):
        keywords = [keywords]
    cols = list(df.columns)
    col_strs = [str(c).strip() for c in cols]
    if len(keywords) == 1:
        key = str(keywords[0]).strip()
        for raw, s in zip(cols, col_strs):
            if s == key:
                return raw
    candidates = []
    for raw, s in zip(cols, col_strs):
        if all((str(k).strip() in s for k in keywords)):
            candidates.append((len(s), raw))
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]
    raise KeyError(f'找不到列：{keywords}；当前列为：{list(df.columns)}')

def q1_load_input_data(file1: str | Path='附件1.xlsx', file2: str | Path='附件2.xlsx') -> Tuple[pd.DataFrame, float, float, pd.DataFrame, pd.Series, pd.Series]:
    """
    返回：
        pop_df: 小区人口、老人结构和收入
        p: 自理 -> 半失能转移概率
        q: 半失能 -> 失能转移概率
        R_df: 服务需求矩阵，行=老人类型，列=服务项目
        price: 服务单次价格，index=服务项目
        rho: 消费上限比例，index=老人类型
    """
    file1 = Path(file1)
    file2 = Path(file2)
    q1_logger.info('开始读取附件：%s, %s', file1, file2)
    if not file1.exists():
        raise FileNotFoundError(f'找不到 {file1.resolve()}')
    if not file2.exists():
        raise FileNotFoundError(f'找不到 {file2.resolve()}')
    pop = pd.read_excel(file1, sheet_name='人口与老人结构', header=1)
    pop = q1_clean_columns(pop)
    pop = pop.dropna(how='all')
    rename_map = {q1_find_col(pop, '小区编号'): q1_COMMUNITY_COL, q1_find_col(pop, '自理老人'): '自理', q1_find_col(pop, '半失能老人'): '半失能', q1_find_col(pop, '失能老人'): '失能', q1_find_col(pop, '人均月收入'): '人均月收入'}
    pop = pop.rename(columns=rename_map)
    required_cols = [q1_COMMUNITY_COL, '自理', '半失能', '失能', '人均月收入']
    pop = pop[required_cols].copy()
    q1_logger.info('附件1-人口与老人结构读取完成：%d 个小区', len(pop))
    for c in ['自理', '半失能', '失能', '人均月收入']:
        pop[c] = pop[c].apply(q1_to_number)
    trans = pd.read_excel(file1, sheet_name='转移概率', header=1)
    trans = q1_clean_columns(trans).dropna(how='all')
    trans_type_col = q1_find_col(trans, '转移类型')
    prob_col = q1_find_col(trans, '年度转移概率')
    p = None
    q = None
    for _, row in trans.iterrows():
        t = str(row[trans_type_col])
        val = q1_parse_percent_or_decimal(row[prob_col])
        if '自理' in t and '半失能' in t:
            p = val
        elif '半失能' in t and '失能' in t:
            q = val
    if p is None or q is None:
        raise ValueError('无法从附件1“转移概率”中识别 p 或 q。')
    q1_logger.info('附件1-转移概率读取完成：p=%.6f, q=%.6f', p, q)
    demand_raw = pd.read_excel(file2, sheet_name='每位老人月均服务需求次数', header=1)
    demand_raw = q1_clean_columns(demand_raw).dropna(how='all')
    service_col = q1_find_col(demand_raw, '服务项目')
    demand_raw = demand_raw.rename(columns={q1_find_col(demand_raw, '自理'): '自理', q1_find_col(demand_raw, '半自理'): '半失能', q1_find_col(demand_raw, '失能'): '失能'})
    demand_raw[service_col] = demand_raw[service_col].astype(str).str.strip()
    R_df = demand_raw.set_index(service_col)[q1_STATE_TYPES].T
    R_df = R_df[q1_SERVICE_TYPES]
    R_df = R_df.apply(lambda column: column.map(q1_to_number)).astype(float)
    q1_logger.info('附件2-服务需求矩阵R读取完成：%s', R_df.shape)
    cost_raw = pd.read_excel(file2, sheet_name='服务营收及支出', header=1)
    cost_raw = q1_clean_columns(cost_raw).dropna(how='all')
    service_col_cost = q1_find_col(cost_raw, '服务项目')
    price_col = q1_find_col(cost_raw, '单次服务营收')
    cost_raw[service_col_cost] = cost_raw[service_col_cost].astype(str).str.strip()
    price = cost_raw.set_index(service_col_cost)[price_col].apply(q1_to_number).astype(float)
    price = price.reindex(q1_SERVICE_TYPES)
    if price.isna().any():
        raise ValueError(f'存在无法识别的服务价格：\n{price}')
    q1_logger.info('附件2-服务价格读取完成，付费服务数量：%d', int((price > 0).sum()))
    limit_raw = pd.read_excel(file2, sheet_name='月服务消费上限', header=0)
    limit_raw = q1_clean_columns(limit_raw).dropna(how='all')
    elder_type_col = q1_find_col(limit_raw, '老人类型')
    limit_col = q1_find_col(limit_raw, '月服务消费上限')
    rho_map: Dict[str, float] = {}
    for _, row in limit_raw.iterrows():
        elder = str(row[elder_type_col])
        if not any((key in elder for key in ['自理', '半失能', '失能'])):
            continue
        ratio = q1_parse_percent_or_decimal(row[limit_col])
        if '半失能' in elder:
            rho_map['半失能'] = ratio
        elif '自理' in elder:
            rho_map['自理'] = ratio
        elif '失能' in elder:
            rho_map['失能'] = ratio
    rho = pd.Series(rho_map).reindex(q1_STATE_TYPES)
    if rho.isna().any():
        raise ValueError(f'消费上限比例缺失：\n{rho}')
    q1_logger.info('附件2-消费上限比例读取完成：%s', rho.to_dict())
    return (pop, p, q, R_df, price, rho)

def q1_build_projection_matrix(p: float, q: float, d: float=q1_DEATH_RATE, g: float=q1_NEW_ELDERLY_RATE) -> np.ndarray:
    """构造人口投影矩阵 A_i。当前附件中 p、q 是统一值；若未来有分小区概率，可逐小区传入。"""
    return np.array([[(1 - d) * (1 - p) + g, g, g], [(1 - d) * p, (1 - d) * (1 - q), 0], [0, (1 - d) * q, 1 - d]], dtype=float)

def q1_calculate_question1(pop: pd.DataFrame, p: float, q: float, R_df: pd.DataFrame, price: pd.Series, rho: pd.Series, years: int=q1_YEARS) -> Dict[str, pd.DataFrame]:
    """
    执行第一问全部计算。
    """
    q1_logger.info('开始第一问模型求解：人口投影 + 理论需求 + 消费约束修正')
    A = q1_build_projection_matrix(p, q)
    q1_logger.info('已构造人口投影矩阵 A')
    q1_logger.debug('人口投影矩阵 A =\n%s', A)
    paid_services = [s for s in q1_SERVICE_TYPES if price.loc[s] > 0]
    C_plus = (R_df[paid_services] * price.loc[paid_services]).sum(axis=1)
    q1_logger.info('已计算每类老人理论付费服务费用 C_k_plus：%s', C_plus.to_dict())
    population_cont_records = []
    population_round_records = []
    population_check_records = []
    theoretical_detail_records = []
    actual_detail_records = []
    lambda_records = []
    for idx, row in pop.iterrows():
        community = row[q1_COMMUNITY_COL]
        q1_logger.info('正在计算小区 %s（%d/%d）', community, idx + 1, len(pop))
        income = float(row['人均月收入'])
        n0 = row[q1_STATE_TYPES].to_numpy(dtype=float)
        n = n0.copy()
        q1_logger.debug('小区 %s 初始状态 n0=%s', community, n0)
        for t in range(1, years + 1):
            n = A @ n
            total_pred = n.sum()
            total_check = (1 - q1_DEATH_RATE + q1_NEW_ELDERLY_RATE) ** t * n0.sum()
            rec_cont = {'小区编号': community, '年份': t, '自理': n[0], '半失能': n[1], '失能': n[2], '老人总数': total_pred}
            population_cont_records.append(rec_cont)
            rec_round = {'小区编号': community, '年份': t, '自理': q1_round_half_up_array([n[0]])[0], '半失能': q1_round_half_up_array([n[1]])[0], '失能': q1_round_half_up_array([n[2]])[0], '老人总数': q1_round_half_up_array([total_pred])[0]}
            population_round_records.append(rec_round)
            population_check_records.append({'小区编号': community, '年份': t, '递推总人数': total_pred, '校验总人数': total_check, '差值': total_pred - total_check})
        n5_hat = q1_round_half_up_array(n)
        q1_logger.info('小区 %s 第5年取整人口：自理=%d, 半失能=%d, 失能=%d', community, n5_hat[0], n5_hat[1], n5_hat[2])
        n5_by_state = pd.Series(n5_hat, index=q1_STATE_TYPES)
        D0 = R_df.mul(n5_by_state, axis=0)
        budget = rho * income
        lambda_ik = (budget / C_plus).clip(upper=1.0)
        q1_logger.debug('小区 %s 人均月收入=%.2f, B_ik=%s, lambda_ik=%s', community, income, budget.to_dict(), lambda_ik.to_dict())
        D = D0.copy()
        for state in q1_STATE_TYPES:
            for service in q1_SERVICE_TYPES:
                if price.loc[service] > 0:
                    D.loc[state, service] = lambda_ik.loc[state] * D0.loc[state, service]
                else:
                    D.loc[state, service] = D0.loc[state, service]
        for state in q1_STATE_TYPES:
            lambda_records.append({'小区编号': community, '老人类型': state, '人均月收入': income, '消费上限比例': rho.loc[state], '月消费上限B_ik': budget.loc[state], '理论付费服务费用C_k_plus': C_plus.loc[state], '可支付系数lambda_ik': lambda_ik.loc[state]})
            for service in q1_SERVICE_TYPES:
                theoretical_detail_records.append({'小区编号': community, '老人类型': state, '服务项目': service, '第5年取整人数': int(n5_by_state.loc[state]), '人均月需求次数r_ks': R_df.loc[state, service], '理论月需求次数D0_iks': D0.loc[state, service], '理论月需求次数_取整': int(q1_round_half_up_array([D0.loc[state, service]])[0])})
                actual_detail_records.append({'小区编号': community, '老人类型': state, '服务项目': service, '服务价格P_s': price.loc[service], '是否付费服务': bool(price.loc[service] > 0), '可支付系数lambda_ik': lambda_ik.loc[state] if price.loc[service] > 0 else 1.0, '消费约束后月需求次数D_iks': D.loc[state, service], '消费约束后月需求次数_取整': int(q1_round_half_up_array([D.loc[state, service]])[0])})
    population_cont = pd.DataFrame(population_cont_records)
    population_round = pd.DataFrame(population_round_records)
    population_check = pd.DataFrame(population_check_records)
    theoretical_detail = pd.DataFrame(theoretical_detail_records)
    actual_detail = pd.DataFrame(actual_detail_records)
    lambda_df = pd.DataFrame(lambda_records)
    theoretical_summary = theoretical_detail.groupby(['小区编号', '服务项目'], as_index=False).agg(理论月需求次数=('理论月需求次数D0_iks', 'sum'), 理论月需求次数_取整=('理论月需求次数_取整', 'sum'))
    actual_summary = actual_detail.groupby(['小区编号', '服务项目'], as_index=False).agg(消费约束后月需求次数=('消费约束后月需求次数D_iks', 'sum'), 消费约束后月需求次数_取整=('消费约束后月需求次数_取整', 'sum'))
    daily_summary = actual_summary.groupby('小区编号', as_index=False).agg(月需求总次数=('消费约束后月需求次数', 'sum'))
    daily_summary['日均需求次数'] = daily_summary['月需求总次数'] / 30
    daily_summary['日均需求次数_取整'] = q1_round_half_up_array(daily_summary['日均需求次数'])
    params = pd.DataFrame({'参数': ['YEARS', 'd', 'g', 'p', 'q'], '含义': ['预测年数', '年均自然死亡率', '年均新增老人比例', '自理→半失能转移概率', '半失能→失能转移概率'], '取值': [years, q1_DEATH_RATE, q1_NEW_ELDERLY_RATE, p, q]})
    A_df = pd.DataFrame(A, index=q1_STATE_TYPES, columns=q1_STATE_TYPES)
    paid_service_df = pd.DataFrame({'服务项目': q1_SERVICE_TYPES, '单次价格P_s': [price.loc[s] for s in q1_SERVICE_TYPES], '是否付费服务': [price.loc[s] > 0 for s in q1_SERVICE_TYPES]})
    C_plus_df = pd.DataFrame({'老人类型': q1_STATE_TYPES, '理论付费服务费用C_k_plus': [C_plus.loc[k] for k in q1_STATE_TYPES], '消费上限比例rho_k': [rho.loc[k] for k in q1_STATE_TYPES]})
    q1_logger.info('第一问模型求解完成，开始整理输出表')
    return {'参数': params, '人口投影矩阵A': A_df.reset_index().rename(columns={'index': '状态'}), '服务需求矩阵R': R_df.reset_index().rename(columns={'index': '老人类型'}), '服务价格与付费集合': paid_service_df, '理论付费费用与消费比例': C_plus_df, '1.1人口预测_连续值': population_cont, '1.1人口预测_取整值': population_round, '人口总数校验': population_check, '1.2理论需求_分类型': theoretical_detail, '1.2理论需求_小区服务汇总': theoretical_summary, '可支付系数lambda': lambda_df, '1.3消费约束需求_分类型': actual_detail, '1.3消费约束需求_小区服务汇总': actual_summary, '问题2输入_小区日均需求': daily_summary}

def q1_write_results_to_excel(results: Dict[str, pd.DataFrame], output_path: str | Path='第一问结果_模型版.xlsx') -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    q1_logger.info('开始写入 Excel：%s', output_path)
    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
        for sheet_name, df in results.items():
            q1_logger.info('写入工作表：%s（%d 行 × %d 列）', sheet_name, df.shape[0], df.shape[1])
            safe_sheet = sheet_name[:31]
            df.to_excel(writer, sheet_name=safe_sheet, index=False)
            ws = writer.book[safe_sheet]
            for col_cells in ws.columns:
                max_len = 0
                col_letter = col_cells[0].column_letter
                for cell in col_cells:
                    if cell.value is not None:
                        max_len = max(max_len, len(str(cell.value)))
                ws.column_dimensions[col_letter].width = min(max(max_len + 2, 10), 28)
    q1_logger.info('Excel 写入完成')
    return output_path.resolve()


# ======================== 自洽分配与校验 ========================
UPPER = np.array([0.6, 0.75, 0.85, 0.95, 1.0])
LOWER = np.array([0.0, 0.6, 0.75, 0.85, 0.95])
RESPONSE = np.array([1.0, 0.93, 0.85, 0.72, 0.6])
NUM_TOL = 1e-09

@dataclass(frozen=True)
class Settings:
    coverage_weight: float = 10.0
    lower_guard: float = 1e-06
    local_move_limit: int = 30
    swaps: bool = True

@dataclass
class Evaluation:
    codes: tuple
    assignment: np.ndarray
    response: np.ndarray
    raw_load: np.ndarray
    effective_load: np.ndarray
    scores: np.ndarray
    valid: bool
    objective: float
    coverage: float
    satisfaction: float
    profit: float
    cost: float
    local_moves: int = 0
    termination: str = ''
    reason: str = ''

def response_score(u: float) -> float:
    for upper, score in zip(UPPER, RESPONSE):
        if u <= upper + NUM_TOL:
            return float(score)
    return 0.0

def response_consistent(u: float, r: float, guard: float) -> bool:
    for k, level in enumerate(RESPONSE):
        if abs(r - level) <= NUM_TOL:
            return u <= UPPER[k] + NUM_TOL and (k == 0 or u >= LOWER[k] + guard - NUM_TOL) and (abs(response_score(u) - r) <= NUM_TOL)
    return False

class AllocationKernel:
    """Precomputes input-subset statistics, not construction-plan solutions.

    For a fixed membership set, u=A+B*r. Testing the five supplied response
    levels finds a self-consistent level without oscillatory iteration.
    The lower-open interval guard is shared with the joint MILP.
    """

    def __init__(self, data, settings: Settings=Settings()):
        self.data, self.settings = (data, settings)
        n = data.n
        if not 1 <= n <= 16:
            raise ValueError('此复现实验包支持1至16个社区；当前数据应为10个社区。')
        if not np.isfinite(settings.lower_guard) or settings.lower_guard <= 100 * NUM_TOL:
            raise ValueError('lower_guard须大于数值检查容差的100倍。')
        if not np.isfinite(settings.coverage_weight) or settings.coverage_weight < 0 or settings.local_move_limit < 0:
            raise ValueError('目标权重和局部移动次数不能为负。')
        size = 1 << n
        self.raw = np.zeros(size)
        self.population = np.zeros(size)
        self.margin = np.zeros(size)
        self.distance_sum = np.zeros((n, size))
        self.margin_distance_sum = np.zeros((n, size))
        for mask in range(1, size):
            bit = mask & -mask
            i = bit.bit_length() - 1
            previous = mask ^ bit
            self.raw[mask] = self.raw[previous] + data.demand_day[i]
            self.population[mask] = self.population[previous] + data.elderly[i]
            self.margin[mask] = self.margin[previous] + data.margin_month_by_i[i]
            self.distance_sum[:, mask] = self.distance_sum[:, previous] + data.demand_day[i] * data.S1[i, :]
            self.margin_distance_sum[:, mask] = self.margin_distance_sum[:, previous] + data.margin_month_by_i[i] * data.S1[i, :]
        self.allowed_masks = []
        for j in range(n):
            self.allowed_masks.append(sum((1 << i for i in range(n) if data.reachable[i, j])))
        self.responses = np.full((n, 4, size), np.nan)
        self.responses[:, 0, 0] = 0.0
        for j in range(n):
            reachable_masks = np.array([m & ~self.allowed_masks[j] == 0 for m in range(size)])
            for h in (1, 2, 3):
                cap = float(data.cap_by_code[h])
                if cap <= 0:
                    continue
                raw_ok = self.raw <= cap + NUM_TOL
                for k, r in enumerate(RESPONSE):
                    u = (data.sat_distance_weight * self.distance_sum[j] + data.sat_response_weight * self.raw * r) / cap
                    ok = reachable_masks & raw_ok & (u <= UPPER[k] + NUM_TOL)
                    if k:
                        ok &= u >= LOWER[k] + settings.lower_guard - NUM_TOL
                    if k:
                        ok &= u > LOWER[k] + NUM_TOL
                    unset = np.isnan(self.responses[j, h])
                    self.responses[j, h, ok & unset] = r

    def station(self, j: int, h: int, mask: int):
        r = self.responses[j, h, mask]
        if np.isnan(r):
            return None
        e = self.data.sat_distance_weight * self.distance_sum[j, mask] + self.data.sat_response_weight * self.raw[mask] * r
        return (float(r), float(e), float(self.population[mask]))

    def value(self, masks, codes):
        total_e = total_n = 0.0
        for j, (h, mask) in enumerate(zip(codes, masks)):
            val = self.station(j, h, mask)
            if val is None:
                return None
            total_e += val[1]
            total_n += val[2]
        return self.settings.coverage_weight * total_n / self.data.elderly.sum() + total_e / self.data.demand_day.sum()

    def evaluate_assignment(self, codes, assignment, *, termination='supplied', local_moves=0):
        d = self.data
        codes = tuple((int(x) for x in codes))
        a = np.asarray(assignment, dtype=int).copy()
        if len(codes) != d.n or len(a) != d.n or any((x not in (0, 1, 2, 3) for x in codes)):
            raise ValueError('建设编码或分配向量维度不正确。')
        cost = float(d.cost_by_code[list(codes)].sum())
        masks = [0] * d.n
        reason = ''
        if np.any((a < -1) | (a >= d.n)):
            reason = 'invalid_assignment_index'
        else:
            for i, j in enumerate(a):
                if j >= 0:
                    masks[j] |= 1 << i
        response = np.zeros(d.n)
        raw = np.zeros(d.n)
        effective = np.zeros(d.n)
        scores = np.zeros(d.n)
        if cost > d.budget + NUM_TOL:
            reason = 'over_budget'
        for j, (h, mask) in enumerate(zip(codes, masks)):
            val = self.station(j, h, mask)
            if val is None:
                reason = reason or 'capacity_reachability_or_response_inconsistent'
            else:
                response[j], effective[j] = (val[0], val[1])
                raw[j] = self.raw[mask]
        if not reason:
            for i, j in enumerate(a):
                if j >= 0:
                    scores[i] = d.sat_distance_weight * d.S1[i, j] + d.sat_response_weight * response[j]
        coverage = float(d.elderly[a >= 0].sum() / d.elderly.sum()) if not reason else 0.0
        satisfaction = float(np.dot(d.demand_day, scores) / d.demand_day.sum()) if not reason else 0.0
        profit = 0.0
        if not reason:
            gross = 12.0 * float(np.dot(d.margin_month_by_i, scores))
            fixed = 365.0 * float(d.fixed_by_code[list(codes)].sum())
            depreciation = 10000.0 * cost / 20.0
            profit = gross - fixed - depreciation
        return Evaluation(codes, a, response, raw, effective, scores, not bool(reason), self.settings.coverage_weight * coverage + satisfaction if not reason else -np.inf, coverage, satisfaction, profit, cost, local_moves, termination, reason)

    def evaluate_plan(self, codes):
        """Prospective consistent insertions, then strictly improving moves.

        This replaces the old fixed-point loop; it is a different allocation
        heuristic, not a claim that the old loop has now converged.
        """
        d = self.data
        codes = tuple((int(x) for x in codes))
        if len(codes) != d.n or any((x not in (0, 1, 2, 3) for x in codes)):
            raise ValueError('建设编码须为n个0/1/2/3。')
        assignment = np.full(d.n, -1, dtype=int)
        if float(d.cost_by_code[list(codes)].sum()) > d.budget + NUM_TOL:
            return self.evaluate_assignment(codes, assignment, termination='rejected')
        masks = [0] * d.n
        ratio = np.divide(d.elderly, d.demand_day, out=np.full(d.n, np.inf), where=d.demand_day > 0)
        order = sorted(range(d.n), key=lambda i: (-ratio[i], -d.elderly[i], i))
        for i in order:
            candidates = []
            for j, h in enumerate(codes):
                if not h or not d.reachable[i, j]:
                    continue
                new_mask = masks[j] | 1 << i
                val = self.station(j, h, new_mask)
                if val is not None:
                    score = d.sat_distance_weight * d.S1[i, j] + d.sat_response_weight * val[0]
                    candidates.append((score, d.cap_by_code[h] - self.raw[new_mask], -d.distance[i, j], -j, j))
            if candidates:
                j = max(candidates)[-1]
                assignment[i] = j
                masks[j] |= 1 << i
        current = self.value(masks, codes)
        moves = 0
        termination = 'move_limit'
        while moves < self.settings.local_move_limit:
            best_value, best_assignment, best_masks = (current, None, None)
            for i in range(d.n):
                old = int(assignment[i])
                for new in [-1] + [j for j, h in enumerate(codes) if h and d.reachable[i, j]]:
                    if new == old:
                        continue
                    changed = masks.copy()
                    if old >= 0:
                        changed[old] &= ~(1 << i)
                    if new >= 0:
                        changed[new] |= 1 << i
                    val = self.value(changed, codes)
                    if val is not None and val > best_value + 1e-10:
                        candidate = assignment.copy()
                        candidate[i] = new
                        best_value, best_assignment, best_masks = (val, candidate, changed)
            if self.settings.swaps:
                for i in range(d.n):
                    for k in range(i + 1, d.n):
                        j, l = (int(assignment[i]), int(assignment[k]))
                        if j == l or (l >= 0 and (not d.reachable[i, l])) or (j >= 0 and (not d.reachable[k, j])):
                            continue
                        changed = masks.copy()
                        if j >= 0:
                            changed[j] = changed[j] & ~(1 << i) | 1 << k
                        if l >= 0:
                            changed[l] = changed[l] & ~(1 << k) | 1 << i
                        val = self.value(changed, codes)
                        if val is not None and val > best_value + 1e-10:
                            candidate = assignment.copy()
                            candidate[i], candidate[k] = (l, j)
                            best_value, best_assignment, best_masks = (val, candidate, changed)
            if best_assignment is None:
                termination = 'local_optimum'
                break
            assignment, masks, current = (best_assignment, best_masks, best_value)
            moves += 1
        result = self.evaluate_assignment(codes, assignment, termination=termination, local_moves=moves)
        if not result.valid:
            raise RuntimeError('分配器内部自洽性检查失败：' + result.reason)
        return result

class Evaluator:
    """Plan caches are fresh for every timed algorithm run."""

    def __init__(self, kernel):
        self.kernel, self.cache = (kernel, {})
        self.requests = self.hits = self.evaluations = 0
        self.allocation_evaluations = self.budget_rejections = 0

    def __call__(self, codes):
        key = tuple((int(x) for x in codes))
        self.requests += 1
        if key in self.cache:
            self.hits += 1
            return self.cache[key]
        result = self.kernel.evaluate_plan(key)
        self.cache[key] = result
        self.evaluations += 1
        if result.reason == 'over_budget':
            self.budget_rejections += 1
        else:
            self.allocation_evaluations += 1
        return result


# ======================== 四种启发式与枚举 ========================
@dataclass(frozen=True)
class SearchSettings:
    population: int = 60
    generations: int = 80
    crossover: float = 0.85
    mutation: float = 0.1
    elites: int = 4
    nsga_population: int = 80
    nsga_generations: int = 100
    nsga_objectives: int = 2
    greedy_restarts: int = 6

def repair(codes, data, rng):
    result = list(codes)
    while sum((data.cost_by_code[h] for h in result)) > data.budget + 1e-09:
        indices = [j for j, h in enumerate(result) if h]
        if not indices:
            break
        result[rng.choice(indices)] = 0
    return tuple(result)

def random_feasible(data, rng):
    return repair([rng.randrange(4) for _ in range(data.n)], data, rng)

def shared_population(data, size, seed):
    rng = random.Random(seed)
    population, seen = ([], set())
    for _ in range(max(100, size * 100)):
        codes = random_feasible(data, rng)
        if codes not in seen:
            population.append(codes)
            seen.add(codes)
        if len(population) == size:
            return population
    while len(population) < size:
        population.append(random_feasible(data, rng))
    return population

def population_hash(population):
    return hashlib.sha256(json.dumps(population, separators=(',', ':')).encode()).hexdigest()

def best_valid(evaluator):
    choices = [x for x in evaluator.cache.values() if x.valid]
    if not choices:
        return evaluator(tuple([0] * evaluator.kernel.data.n))
    return max(choices, key=lambda r: r.objective)

def counters(e):
    return {'evaluation_requests': e.requests, 'cache_hits': e.hits, 'unique_plan_evaluations': e.evaluations, 'allocation_evaluations': e.allocation_evaluations, 'budget_rejections': e.budget_rejections}

def run_ga(kernel, initial, seed, settings, *, budget_repair):
    started, rng = (time.perf_counter(), random.Random(seed))
    evaluator = Evaluator(kernel)
    pop = list(initial)
    initial_hash = population_hash(pop)
    data = kernel.data

    def fitness(codes):
        r = evaluator(codes)
        if r.valid:
            return r.objective
        return -1000.0 - 5.0 * max(0.0, r.cost - data.budget) + 0.01 * sum((h > 0 for h in codes))

    def checkpoint(generation):
        incumbent = best_valid(evaluator)
        return {'generation': generation, 'best_objective': incumbent.objective, 'evaluations': evaluator.evaluations}
    values = {s: fitness(s) for s in pop}
    trace = [checkpoint(0)]
    for generation in range(1, settings.generations + 1):
        ranked = sorted(pop, key=lambda s: values[s], reverse=True)
        next_pop = ranked[:min(settings.elites, len(ranked))]

        def select():
            choices = rng.sample(pop, min(3, len(pop)))
            return max(choices, key=lambda s: values[s])
        while len(next_pop) < settings.population:
            p, q = (select(), select())
            if data.n > 1 and rng.random() < settings.crossover:
                cut = rng.randrange(1, data.n)
                child = list(p[:cut] + q[cut:])
            else:
                child = list(p)
            for j in range(data.n):
                if rng.random() < settings.mutation:
                    child[j] = rng.randrange(4)
            child = repair(child, data, rng) if budget_repair else tuple(child)
            next_pop.append(child)
        pop = list(dict.fromkeys(next_pop))
        attempts = 0
        while len(pop) < settings.population and attempts < settings.population * 100:
            candidate = random_feasible(data, rng)
            if candidate not in pop:
                pop.append(candidate)
            attempts += 1
        while len(pop) < settings.population:
            pop.append(random_feasible(data, rng))
        values = {s: fitness(s) for s in pop}
        trace.append(checkpoint(generation))
    result = best_valid(evaluator)
    return (result, trace, {'seconds': time.perf_counter() - started, 'initial_population_sha256': initial_hash, **counters(evaluator)})

def dominates(a, b):
    return all((x >= y for x, y in zip(a, b))) and any((x > y for x, y in zip(a, b)))

def fronts_and_crowding(pop, objectives):
    dominated = [[] for _ in pop]
    counts = [0] * len(pop)
    for i in range(len(pop)):
        for j in range(i + 1, len(pop)):
            if dominates(objectives[pop[i]], objectives[pop[j]]):
                dominated[i].append(j)
                counts[j] += 1
            elif dominates(objectives[pop[j]], objectives[pop[i]]):
                dominated[j].append(i)
                counts[i] += 1
    fronts, current = ([], [i for i, count in enumerate(counts) if count == 0])
    while current:
        fronts.append([pop[i] for i in current])
        following = []
        for i in current:
            for j in dominated[i]:
                counts[j] -= 1
                if counts[j] == 0:
                    following.append(j)
        current = following
    ranks, crowding = ({}, {})
    for rank, front in enumerate(fronts):
        for s in front:
            ranks[s], crowding[s] = (rank, 0.0)
        for k in range(len(next(iter(objectives.values())))):
            ordered = sorted(front, key=lambda s: objectives[s][k])
            crowding[ordered[0]] = crowding[ordered[-1]] = float('inf')
            span = objectives[ordered[-1]][k] - objectives[ordered[0]][k]
            if span > 0:
                for i in range(1, len(ordered) - 1):
                    crowding[ordered[i]] += (objectives[ordered[i + 1]][k] - objectives[ordered[i - 1]][k]) / span
    return (fronts, ranks, crowding)

def run_nsga(kernel, seed, settings, initial_seed):
    started, rng = (time.perf_counter(), random.Random(seed))
    evaluator = Evaluator(kernel)
    pop = shared_population(kernel.data, settings.nsga_population, initial_seed)

    def objective(s):
        r = evaluator(s)
        return (r.coverage, r.satisfaction) if settings.nsga_objectives == 2 else (r.coverage, r.satisfaction, r.profit / 10000000.0)
    objs = {s: objective(s) for s in pop}
    trace = [{'generation': 0, 'best_objective': best_valid(evaluator).objective, 'evaluations': evaluator.evaluations}]
    for generation in range(1, settings.nsga_generations + 1):
        unique = list(dict.fromkeys(pop))
        _, ranks, crowd = fronts_and_crowding(unique, objs)

        def select():
            a, b = rng.choices(pop, k=2)
            ka, kb = ((ranks[a], -crowd[a]), (ranks[b], -crowd[b]))
            return a if ka < kb else b if kb < ka else rng.choice([a, b])
        children = []
        while len(children) < settings.nsga_population:
            p, q = (select(), select())
            if kernel.data.n > 2 and rng.random() < 0.9:
                lo, hi = sorted(rng.sample(range(1, kernel.data.n), 2))
                child = list(p[:lo] + q[lo:hi] + p[hi:])
            elif kernel.data.n == 2 and rng.random() < 0.9:
                child = [p[0], q[1]]
            else:
                child = list(p)
            for j in range(kernel.data.n):
                if rng.random() < 0.12:
                    child[j] = rng.randrange(4)
            children.append(repair(child, kernel.data, rng))
        combined = list(dict.fromkeys(pop + children))
        objs = {s: objective(s) for s in combined}
        fronts, _, crowd = fronts_and_crowding(combined, objs)
        pop = []
        for front in fronts:
            space = settings.nsga_population - len(pop)
            pop.extend(sorted(front, key=lambda s: crowd[s], reverse=True)[:space])
            if len(pop) >= settings.nsga_population:
                break
        while len(pop) < settings.nsga_population:
            pop.append(rng.choice(pop))
        trace.append({'generation': generation, 'best_objective': best_valid(evaluator).objective, 'evaluations': evaluator.evaluations})
    result = best_valid(evaluator)
    return (result, trace, {'seconds': time.perf_counter() - started, **counters(evaluator)})

def run_greedy(kernel, seed, settings):
    started, rng = (time.perf_counter(), random.Random(seed))
    evaluator, trace = (Evaluator(kernel), [])
    starts = [tuple([0] * kernel.data.n)]
    starts += [random_feasible(kernel.data, rng) for _ in range(settings.greedy_restarts - 1)]
    for restart, start in enumerate(starts):
        current = evaluator(start)
        for step in range(1, 201):
            best = current
            positions = list(range(kernel.data.n))
            rng.shuffle(positions)
            for j in positions:
                scales = list(range(4))
                rng.shuffle(scales)
                for h in scales:
                    if h == current.codes[j]:
                        continue
                    candidate = list(current.codes)
                    candidate[j] = h
                    if sum((kernel.data.cost_by_code[x] for x in candidate)) > kernel.data.budget + 1e-09:
                        continue
                    r = evaluator(tuple(candidate))
                    if r.valid and r.objective > best.objective + 1e-10:
                        best = r
            if best.objective <= current.objective + 1e-10:
                break
            current = best
            trace.append({'restart': restart + 1, 'step': step, 'best_objective': current.objective, 'evaluations': evaluator.evaluations})
    return (best_valid(evaluator), trace, {'seconds': time.perf_counter() - started, **counters(evaluator)})

def enumerate_plans(kernel, progress=None):
    started = time.perf_counter()
    evaluator, best, ties, feasible_count = (Evaluator(kernel), None, [], 0)
    data = kernel.data

    def visit(prefix, cost):
        nonlocal best, ties, feasible_count
        if len(prefix) == data.n:
            feasible_count += 1
            result = evaluator(tuple(prefix))
            if best is None or result.objective > best.objective + 1e-06:
                best, ties = (result, [result])
            elif abs(result.objective - best.objective) <= 1e-06:
                ties.append(result)
            if progress and feasible_count % 1000 == 0:
                progress(feasible_count, best.objective)
            return
        for h in range(4):
            new_cost = cost + data.cost_by_code[h]
            if new_cost <= data.budget + 1e-09:
                visit(prefix + [h], new_cost)
    visit([], 0.0)
    return (best, ties, {'seconds': time.perf_counter() - started, 'raw_space': 4 ** data.n, 'budget_feasible_plans': feasible_count, 'reference_kind': 'enumerated_response_consistent_allocation_policy', 'tie_tolerance': 1e-06, **counters(evaluator)})


# ======================== 利用原环境的联合求解器 ========================

def _empty_solver_result(message, backend="unavailable"):
    return SimpleNamespace(status=4,success=False,message=message,x=None,fun=None,
                           mip_dual_bound=None,mip_gap=None,mip_node_count=None,
                           backend=backend,bound_source=None,solver_log="")

def _binary_backend(c, rr, cc, vv, lbs, ubs, *, time_limit, relative_gap, display):
    wanted=SOLVER_BACKEND
    if wanted=="none":
        return _empty_solver_result("按设置跳过联合求解器。","disabled")
    if wanted in ("auto","scipy"):
        try:
            from scipy.optimize import Bounds,LinearConstraint,milp
            from scipy.sparse import coo_matrix
        except ImportError as error:
            if wanted=="scipy":
                return _empty_solver_result("当前原解释器没有可用scipy.optimize.milp："+str(error),"scipy_unavailable")
        else:
            matrix=coo_matrix((vv,(rr,cc)),shape=(len(lbs),len(c))).tocsc()
            matrix.indices=matrix.indices.astype(np.int32)
            matrix.indptr=matrix.indptr.astype(np.int32)
            result=milp(np.asarray(c),integrality=np.ones(len(c),dtype=int),
                        bounds=Bounds(np.zeros(len(c)),np.ones(len(c))),
                        constraints=LinearConstraint(matrix,np.asarray(lbs),np.asarray(ubs)),
                        options={"time_limit":float(time_limit),"mip_rel_gap":float(relative_gap),
                                 "presolve":True,"disp":bool(display)})
            result.backend="scipy_highs"
            result.bound_source="solver_api"
            result.solver_log=""
            return result
    try:
        import pulp
    except ImportError as error:
        return _empty_solver_result("当前解释器既无可用SciPy MILP，也无PuLP；只跳过联合模型，不安装软件。")
    constructor=getattr(pulp,"PULP_CBC_CMD",None) or getattr(pulp,"COIN_CMD",None)
    if constructor is None:
        return _empty_solver_result("原PuLP没有可用CBC接口。","pulp_unavailable")
    try:
        with tempfile.TemporaryDirectory(prefix="icores_cbc_") as folder:
            log_path=Path(folder)/"cbc.log"
            options={"msg":False,"timeLimit":float(time_limit),"gapRel":float(relative_gap),
                     "threads":1,"logPath":str(log_path),"options":["randomSeed 2026"]}
            supported=inspect.signature(constructor).parameters
            solver=constructor(**{k:v for k,v in options.items() if k in supported})
            if not solver.available():
                return _empty_solver_result("原PuLP的CBC不可用；没有修改或安装环境。","pulp_cbc_unavailable")
            problem=pulp.LpProblem("ICORES_joint_guarded",pulp.LpMinimize)
            variables=[pulp.LpVariable(f"x_{i}",0,1,cat="Binary") for i in range(len(c))]
            problem+=pulp.lpSum(float(value)*variables[i] for i,value in enumerate(c))
            grouped=[[] for _ in lbs]
            for row,col,coefficient in zip(rr,cc,vv):
                grouped[row].append((col,coefficient))
            for i,terms in enumerate(grouped):
                expression=pulp.lpSum(float(value)*variables[col] for col,value in terms)
                if np.isfinite(lbs[i]):
                    problem+=expression>=float(lbs[i]),f"r{i}_lower"
                if np.isfinite(ubs[i]):
                    problem+=expression<=float(ubs[i]),f"r{i}_upper"
            problem.solve(solver)
            log=log_path.read_text(encoding="utf-8",errors="replace") if log_path.exists() else ""
            if display and log:
                print(log,flush=True)
            lp_status=problem.status
            solution_status=getattr(problem,"sol_status",None)
            has_solution=solution_status in (getattr(pulp,"LpSolutionOptimal",1),
                                             getattr(pulp,"LpSolutionIntegerFeasible",2))
            values=[variable.varValue for variable in variables]
            x=np.asarray(values,dtype=float) if has_solution and all(v is not None for v in values) else None
            objective=float(np.dot(np.asarray(c),x)) if x is not None else None
            within_gap="within gap tolerance" in log.lower()
            proven=("optimal solution found" in log.lower() and not within_gap
                    and "stopped on time" not in log.lower()
                    and solution_status==getattr(pulp,"LpSolutionOptimal",1))
            if lp_status==getattr(pulp,"LpStatusInfeasible",-1):
                status=2
            elif lp_status==getattr(pulp,"LpStatusUnbounded",-2):
                status=3
            elif proven or within_gap:
                status=0
            elif has_solution or "time limit" in log.lower() or "stopped on time" in log.lower():
                status=1
            else:
                status=4
            lower_bound=None
            bound_source=None
            if proven and objective is not None:
                lower_bound=objective
                bound_source="cbc_optimal_status_and_validated_objective"
            else:
                tokens=re.findall(r"Lower bound:\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)",log)
                if tokens:
                    token=tokens[-1]
                    # CBC rounds its final printed bound. Subtract half a displayed
                    # unit to avoid converting a rounded minimization bound upward.
                    mantissa,_,exp=token.lower().partition("e")
                    decimals=len(mantissa.partition(".")[2])
                    quantum=10.0**(int(exp or 0)-decimals)
                    lower_bound=float(token)-.5*quantum
                    bound_source="cbc_log_conservative_rounding_interval"
            gap=(abs(objective-lower_bound)/max(1e-12,abs(objective))
                 if objective is not None and lower_bound is not None and abs(objective)>1e-12 else
                 0.0 if proven and objective==0 else None)
            nodes=re.findall(r"Enumerated nodes:\s*(\d+)",log)
            return SimpleNamespace(status=status,success=status==0,
                    message=f"CBC: {pulp.LpStatus.get(lp_status,lp_status)}; sol_status={solution_status}",
                    x=x,fun=objective,mip_dual_bound=lower_bound,mip_gap=gap,
                    mip_node_count=int(nodes[-1]) if nodes else None,
                    backend="pulp_cbc",bound_source=bound_source,solver_log=log)
    except Exception as error:
        return _empty_solver_result("原CBC接口运行失败："+repr(error),"pulp_cbc_error")
def solve_joint(kernel, *, time_limit=300.0, relative_gap=0.0, fixed_codes=None, display=False):
    d, cfg = (kernel.data, kernel.settings)
    started = time.perf_counter()
    q, v, objective = ({}, {}, [])
    for j in range(d.n):
        for h in (1, 2, 3):
            if fixed_codes is not None and int(fixed_codes[j]) != h:
                continue
            for k in range(5):
                q[j, h, k] = len(objective)
                objective.append(0.0)
    for j, h, k in q:
        for i in range(d.n):
            if d.reachable[i, j] and d.demand_day[i] <= d.cap_by_code[h] + 1e-09:
                v[i, j, h, k] = len(objective)
                score = d.sat_distance_weight * d.S1[i, j] + d.sat_response_weight * RESPONSE[k]
                objective.append(-(cfg.coverage_weight * d.elderly[i] / d.elderly.sum() + d.demand_day[i] * score / d.demand_day.sum()))
    if not objective:
        result = kernel.evaluate_assignment(tuple([0] * d.n), np.full(d.n, -1))
        return (result, {'status': 0, 'message': 'empty fixed construction', 'optimal': True, 'objective': 0.0, 'maximization_upper_bound': 0.0, 'mip_gap': 0.0, 'seconds': time.perf_counter() - started, 'validation_passed': True})
    rr, cc, vv, lbs, ubs = ([], [], [], [], [])

    def row(terms, lower=-np.inf, upper=np.inf):
        row_id = len(lbs)
        for column, coefficient in terms:
            if coefficient:
                rr.append(row_id)
                cc.append(column)
                vv.append(float(coefficient))
        lbs.append(lower)
        ubs.append(upper)
    for j in range(d.n):
        cols = [(index, 1.0) for (site, h, k), index in q.items() if site == j]
        if cols:
            required = fixed_codes is not None and int(fixed_codes[j]) > 0
            row(cols, lower=1.0 if required else 0.0, upper=1.0)
    row([(index, d.cost_by_code[h]) for (j, h, k), index in q.items()], upper=d.budget)
    for i in range(d.n):
        row([(index, 1.0) for (community, j, h, k), index in v.items() if community == i], upper=1.0)
    for (i, j, h, k), index in v.items():
        row([(index, 1.0), (q[j, h, k], -1.0)], upper=0.0)
    grouped = {key: [] for key in q}
    for (i, j, h, k), index in v.items():
        grouped[j, h, k].append((i, index))
    for (j, h, k), selected in q.items():
        cap = d.cap_by_code[h]
        raw = [(index, d.demand_day[i] / cap) for i, index in grouped[j, h, k]]
        row(raw + [(selected, -1.0)], upper=0.0)
        effective = [(index, d.demand_day[i] / cap * (d.sat_distance_weight * d.S1[i, j] + d.sat_response_weight * RESPONSE[k])) for i, index in grouped[j, h, k]]
        row(effective + [(selected, -UPPER[k])], upper=0.0)
        if k:
            row(effective + [(selected, -(LOWER[k] + cfg.lower_guard))], lower=0.0)
    raw_result = _binary_backend(objective, rr, cc, vv, lbs, ubs, time_limit=time_limit, relative_gap=relative_gap, display=display)
    info = {'status': int(raw_result.status), 'message': str(raw_result.message), 'solver_success': bool(raw_result.success), 'seconds': time.perf_counter() - started, 'variables': len(objective), 'constraints': len(lbs), 'lower_interval_guard': cfg.lower_guard, 'model': 'joint_response_consistent_guarded', 'backend': getattr(raw_result, 'backend', 'unknown'), 'bound_source': getattr(raw_result, 'bound_source', None), 'solver_log': getattr(raw_result, 'solver_log', ''), 'maximization_upper_bound': None, 'mip_gap': None, 'mip_node_count': None, 'validation_passed': False, 'optimal': False}
    for attribute, name in [('mip_dual_bound', 'maximization_upper_bound'), ('mip_gap', 'mip_gap'), ('mip_node_count', 'mip_node_count')]:
        value = getattr(raw_result, attribute, None)
        if value is not None and np.isfinite(value):
            info[name] = -float(value) if attribute == 'mip_dual_bound' else float(value)
    result = None
    if raw_result.status in (0, 1) and raw_result.x is not None and np.all(np.isfinite(raw_result.x)):
        x = raw_result.x
        integer_ok = bool(np.max(np.abs(x - np.round(x))) < 1e-05)
        values = np.bincount(rr, weights=np.asarray(vv) * np.round(x)[np.asarray(cc, dtype=int)], minlength=len(lbs))
        rows_ok = bool(np.all(values >= np.asarray(lbs) - 1e-07) and np.all(values <= np.asarray(ubs) + 1e-07))
        codes, assignment, chosen_response = ([0] * d.n, np.full(d.n, -1, dtype=int), np.zeros(d.n))
        for (j, h, k), index in q.items():
            if x[index] > 0.5:
                codes[j], chosen_response[j] = (h, RESPONSE[k])
        for (i, j, h, k), index in v.items():
            if x[index] > 0.5:
                assignment[i] = j
        candidate = kernel.evaluate_assignment(tuple(codes), assignment, termination='joint_milp')
        response_ok = np.max(np.abs(candidate.response - chosen_response)) < 1e-08
        objective_ok = candidate.valid and abs(candidate.objective + float(raw_result.fun)) < 1e-06
        info.update(integer_valid=integer_ok, linear_rows_valid=rows_ok, response_valid=bool(response_ok), objective_valid=bool(objective_ok))
        if integer_ok and rows_ok and response_ok and objective_ok:
            result = candidate
            info['validation_passed'] = True
            info['objective'] = candidate.objective
            info['within_requested_gap'] = bool(raw_result.status == 0)
            gap = info.get('mip_gap')
            upper = info.get('maximization_upper_bound')
            info['optimal'] = bool(raw_result.status == 0 and gap is not None and (gap <= 1e-08) and (upper is not None) and (abs(upper - candidate.objective) <= 1e-06))
        else:
            info['validation_error'] = candidate.reason or 'integer/linear/response/objective check failed'
    return (result, info)


# ======================== 实验、敏感性及结果导出 ========================
HERE = Path(__file__).resolve().parent
LOG = logging.getLogger('run')

def plain(value):
    if dataclasses.is_dataclass(value):
        return plain(dataclasses.asdict(value))
    if isinstance(value, np.ndarray):
        return plain(value.tolist())
    if isinstance(value, np.generic):
        return plain(value.item())
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(x) for x in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, float) and (not math.isfinite(value)):
        return None
    return value

def save_json(path, value):
    path.write_text(json.dumps(plain(value), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def export_solution(directory, name, result, data):
    save_json(directory / (name + '.json'), result)
    community = []
    for i in range(data.n):
        j = int(result.assignment[i])
        community.append({'community': data.communities[i], 'population': data.elderly[i], 'daily_demand': data.demand_day[i], 'station': data.communities[j] if j >= 0 else '', 'distance': data.distance[i, j] if j >= 0 else None, 'score': result.scores[i]})
    stations = []
    for j, h in enumerate(result.codes):
        if h:
            stations.append({'station': data.communities[j], 'scale_code': h, 'capacity': data.cap_by_code[h], 'cost_wan': data.cost_by_code[h], 'raw_load': result.raw_load[j], 'effective_load': result.effective_load[j], 'raw_utilization': result.raw_load[j] / data.cap_by_code[h], 'effective_utilization': result.effective_load[j] / data.cap_by_code[h], 'response_score': result.response[j]})
    pd.DataFrame(community).to_csv(directory / (name + '_assignments.csv'), index=False, encoding='utf-8-sig')
    pd.DataFrame(stations).to_csv(directory / (name + '_stations.csv'), index=False, encoding='utf-8-sig')

def record(algorithm, seed, result, stats):
    return {'algorithm': algorithm, 'seed': seed, 'valid': result.valid, 'objective': result.objective, 'coverage': result.coverage, 'satisfaction': result.satisfaction, 'profit': result.profit, 'cost_wan': result.cost, 'codes': ','.join(map(str, result.codes)), 'allocation_termination': result.termination, 'allocation_local_moves': result.local_moves, **stats}

def summarize(records, enum_z=None, joint_info=None):
    rows = []
    for algorithm, group in pd.DataFrame(records).groupby('algorithm', sort=False):
        valid = group[group['valid'] == True]
        z = valid['objective'].to_numpy(float)
        n = len(z)
        mean = float(np.mean(z)) if n else np.nan
        sd = float(np.std(z, ddof=1)) if n > 1 else np.nan
        half = float(student_t.ppf(0.975, n - 1) * sd / np.sqrt(n)) if n > 1 else np.nan
        reference = enum_z
        kind = 'policy_enum' if enum_z is not None else 'none'
        if reference is None and joint_info and joint_info.get('optimal'):
            reference, kind = (joint_info['objective'], 'joint_guarded_certified')
        upper = joint_info.get('maximization_upper_bound') if joint_info else None
        if upper is not None and n and (np.max(z) > upper + 1e-05):
            raise RuntimeError('启发式分值高于联合模型上界，必须检查模型一致性。')
        rows.append({'algorithm': algorithm, 'runs': len(group), 'valid_runs': n, 'best_Z': float(np.max(z)) if n else np.nan, 'mean_Z': mean, 'sd_Z': sd, 'CI95_low': mean - half, 'CI95_high': mean + half, 'mean_seconds': float(group['seconds'].mean()), 'mean_unique_plan_evaluations': float(group['unique_plan_evaluations'].mean()), 'mean_allocation_evaluations': float(group['allocation_evaluations'].mean()), 'reference_kind': kind, 'reference_Z': reference, 'reference_attainment_rate': float(np.mean(np.abs(z - reference) <= 1e-06)) if n and reference is not None else None, 'joint_upper_bound': upper, 'best_gap_to_joint_upper_bound': max(0.0, (upper - float(np.max(z))) / max(1.0, abs(upper))) if upper is not None and n else None})
    return pd.DataFrame(rows)

def write_excel(path, frames):
    with pd.ExcelWriter(path, engine='openpyxl') as writer:
        for name, frame in frames.items():
            pd.DataFrame(frame).to_excel(writer, sheet_name=name[:31], index=False)

def plot_results(directory, summary, traces):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    if not summary.empty:
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
        axes[0].bar(summary['algorithm'], summary['mean_Z'])
        axes[0].set_ylabel('Mean objective')
        axes[1].bar(summary['algorithm'], summary['mean_seconds'])
        axes[1].set_ylabel('Mean wall time (s)')
        for ax in axes:
            ax.tick_params(axis='x', rotation=25)
        fig.savefig(directory / 'algorithm_summary.pdf')
        fig.savefig(directory / 'algorithm_summary.png', dpi=200)
        plt.close(fig)
    if traces:
        frame = pd.DataFrame(traces)
        chosen = frame[frame['algorithm'].isin(['BP-GA', 'Traditional-GA'])]
        if not chosen.empty:
            fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
            for algorithm, group in chosen.groupby('algorithm', sort=False):
                mean = group.groupby('generation', sort=True)['best_objective'].mean()
                ax.plot(mean.index, mean.values, label=algorithm)
            ax.set(xlabel='Generation', ylabel='Mean best-so-far objective')
            ax.legend()
            fig.savefig(directory / 'search_trajectories.pdf')
            fig.savefig(directory / 'search_trajectories.png', dpi=200)
            plt.close(fig)

def export_readable_tables(directory, summary):
    import html
    title = 'ICORES 新版实验结果'
    warning = '本页结果来自新版自洽分配规则。PolicyEnum是该启发式分配规则的枚举基准；JointMILP是带明确数值边界保护的联合模型。求解超时不等于已证明最优。单次快速检查不提供有意义的重复实验置信区间。'
    table = summary.to_html(index=False, na_rep='—', float_format=lambda x: f'{x:.6f}')
    document = "<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>" + title + '</title><style>body{font:16px system-ui;margin:32px;line-height:1.6}table{border-collapse:collapse;font-size:13px}th,td{padding:8px;border:1px solid #ccc}th{background:#edf2f7}p{max-width:900px}</style><h1>' + title + '</h1><p>' + html.escape(warning) + "</p><div style='overflow:auto'>" + table + '</div></html>'
    (directory / 'summary.html').write_text(document, encoding='utf-8')

    def number(value, places=6):
        return f'{float(value):.{places}f}' if value is not None and np.isfinite(value) else '--'
    lines = ['\\begin{tabular}{lrrrrrr}', '\\toprule', 'Method & Best $Z$ & Mean $Z$ & SD & 95\\% CI & Calls & Seconds\\\\', '\\midrule']
    for row in summary.to_dict(orient='records'):
        interval = '[' + number(row['CI95_low']) + ', ' + number(row['CI95_high']) + ']' if np.isfinite(row['CI95_low']) else '--'
        lines.append(' & '.join([row['algorithm'], number(row['best_Z']), number(row['mean_Z']), number(row['sd_Z']), interval, number(row['mean_unique_plan_evaluations'], 1), number(row['mean_seconds'], 4)]) + '\\\\')
    lines += ['\\bottomrule', '\\end{tabular}']
    (directory / 'paper_table.tex').write_text('\n'.join(lines) + '\n', encoding='utf-8')

def rebuild_forecast(inputs, output, transition_factor):
    pop, p, q, demand, price, ceiling = q1_load_input_data(_input_path(inputs,'community'), _input_path(inputs,'services'))
    p, q = (p * transition_factor, q * transition_factor)
    if not 0 <= p <= 1 or not 0 <= q <= 1:
        raise ValueError('转移概率超出[0,1]。')
    result = q1_calculate_question1(pop, p, q, demand, price, ceiling)
    q1_write_results_to_excel(result, output)
    return output

def run_case(args, directory, *, weight=None, radius=None, distance_weight=None, capacity_factor=1.0, transition_factor=1.0, algorithms=None, do_enum=None):
    directory.mkdir(parents=True, exist_ok=True)
    q1 = None
    if args.rebuild_forecast or transition_factor != 1.0:
        q1 = rebuild_forecast(args.inputs, directory / 'forecast_inputs.xlsx', transition_factor)
    data = load_case(args.inputs, q1=q1, radius=radius if radius is not None else args.radius, distance_weight=distance_weight if distance_weight is not None else args.distance_weight, capacity_factor=capacity_factor, budget=args.budget)
    settings = Settings(coverage_weight=weight if weight is not None else args.weight, lower_guard=args.lower_guard, local_move_limit=args.local_moves, swaps=not args.no_swaps)
    started = time.perf_counter()
    kernel = AllocationKernel(data, settings)
    preprocessing = time.perf_counter() - started
    config = {'settings': dataclasses.asdict(settings), 'search': dataclasses.asdict(args.search), 'radius': data.service_radius, 'distance_score_cutoff': 1000.0, 'distance_weight': data.sat_distance_weight, 'capacity_factor': capacity_factor, 'transition_factor': transition_factor, 'budget_wan': data.budget, 'kernel_preprocessing_seconds': preprocessing, 'model_change': 'response-consistent insertion and improving local moves; no old capped fixed-point loop'}
    save_json(directory / 'case_settings.json', config)
    selected = algorithms if algorithms is not None else args.algorithms
    config['algorithms'] = sorted(selected)
    save_json(directory / 'case_settings.json', config)
    enum_z, joint_info, enum_info = (None, None, None)
    if 'joint' in selected:
        LOG.info('联合MILP开始，时间上限 %.1f 秒', args.solver_seconds)
        joint, joint_info = solve_joint(kernel, time_limit=args.solver_seconds, relative_gap=args.mip_gap, display=args.solver_log)
        save_json(directory / 'joint_solver.json', joint_info)
        if joint is not None:
            export_solution(directory, 'JointMILP', joint, data)
        LOG.info('联合MILP：status=%s optimal=%s Z=%s gap=%s', joint_info['status'], joint_info['optimal'], joint_info.get('objective'), joint_info.get('mip_gap'))
    if 'enum' in selected if do_enum is None else do_enum:
        LOG.info('枚举新分配规则下的预算可行建设方案')
        best, ties, enum_info = enumerate_plans(kernel, lambda n, z: LOG.info('枚举 %d，当前Z=%.8f', n, z))
        enum_z = best.objective
        save_json(directory / 'enum_statistics.json', enum_info)
        export_solution(directory, 'PolicyEnum', best, data)
        pd.DataFrame([{'Z': r.objective, 'codes': ','.join(map(str, r.codes)), 'coverage': r.coverage, 'satisfaction': r.satisfaction} for r in ties]).to_csv(directory / 'enum_tied_plans.csv', index=False, encoding='utf-8-sig')
    records, traces, best_by_algorithm = ([], [], {})
    for run in range(args.runs):
        initial_seed = args.seed + 20000 + run
        initial = shared_population(data, args.search.population, initial_seed)
        for algorithm, token, offset in [('BP-GA', 'bpga', 20000), ('Traditional-GA', 'ga', 40000), ('NSGA-II', 'nsga', 10000), ('Greedy-LS', 'greedy', 30000)]:
            if token not in selected:
                continue
            seed = args.seed + offset + run
            LOG.info('%s run=%d/%d seed=%d', algorithm, run + 1, args.runs, seed)
            if token in ('bpga', 'ga'):
                result, trace, stats = run_ga(kernel, initial, seed, args.search, budget_repair=token == 'bpga')
            elif token == 'nsga':
                result, trace, stats = run_nsga(kernel, seed, args.search, initial_seed)
            else:
                result, trace, stats = run_greedy(kernel, seed, args.search)
            row = record(algorithm, seed, result, stats)
            records.append(row)
            traces.extend((dict(item, algorithm=algorithm, seed=seed) for item in trace))
            old = best_by_algorithm.get(algorithm)
            if old is None or result.objective > old.objective:
                best_by_algorithm[algorithm] = result
            pd.DataFrame(records).to_csv(directory / 'runs.csv', index=False, encoding='utf-8-sig')
            LOG.info('%s Z=%.8f 有效=%s 耗时=%.3fs', algorithm, result.objective, result.valid, stats['seconds'])
    summary = summarize(records, enum_z, joint_info) if records else pd.DataFrame()
    summary.to_csv(directory / 'summary.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(traces).to_csv(directory / 'trajectories.csv', index=False, encoding='utf-8-sig')
    for algorithm, result in best_by_algorithm.items():
        export_solution(directory, algorithm, result, data)
    frames = {'summary': summary, 'runs': records, 'trajectories': traces, 'joint_solver': [plain(joint_info)] if joint_info else [], 'enum': [plain(enum_info)] if enum_info else []}
    write_excel(directory / 'results.xlsx', frames)
    export_readable_tables(directory, summary)
    if args.plots:
        try:
            plot_results(directory,summary,traces)
        except ImportError as error:
            LOG.warning('原解释器绘图库不可用，数值结果已保存；不安装任何软件：%s',error)
    report = {'case_settings': config, 'joint': joint_info, 'enum': enum_info, 'summary': summary.to_dict(orient='records'), 'full_experiment_runs': args.runs, 'validity': 'validated allocations under the guarded response-consistent model'}
    save_json(directory / 'case_report.json', report)
    return report

def run_sensitivity(args, root):
    scenarios = []
    for level in (5, 8, 10, 12, 15):
        scenarios.append(('coverage_weight', str(level), {'weight': float(level)}))
    for level in (800, 1000, 1200):
        scenarios.append(('reachability_radius', str(level), {'radius': float(level)}))
    for level in (0.3, 0.4, 0.5):
        scenarios.append(('distance_weight', str(level), {'distance_weight': level}))
    for level in (0.8, 1.0, 1.2):
        scenarios.append(('capacity_factor', str(level), {'capacity_factor': level}))
    for level in (0.8, 1.0, 1.2):
        scenarios.append(('transition_factor', str(level), {'transition_factor': level}))
    if args.sensitivity_group != 'all':
        scenarios = [x for x in scenarios if x[0] == args.sensitivity_group]
    cache, output_rows = ({}, [])
    for group, level, changes in scenarios:
        merged = {'weight': args.weight, 'radius': args.radius, 'distance_weight': args.distance_weight, 'capacity_factor': 1.0, 'transition_factor': 1.0, **changes}
        key = tuple(sorted(merged.items()))
        if key not in cache:
            folder = root / (group + '_' + level)
            selected = {'bpga', args.sensitivity_reference}
            if args.sensitivity_reference == 'enum':
                selected.add('joint')
            report = run_case(args, folder, **merged, algorithms=selected)
            cache[key] = (report, str(folder))
        report, folder = cache[key]
        joint = report.get('joint') or {}
        enum = report.get('enum') or {}
        best_mean = report['summary'][0] if report['summary'] else {}
        output_rows.append({'factor': group, 'level': level, 'result_folder': folder, 'joint_Z': joint.get('objective'), 'joint_upper_bound': joint.get('maximization_upper_bound'), 'joint_gap': joint.get('mip_gap'), 'joint_optimal': joint.get('optimal'), 'joint_validated': joint.get('validation_passed'), 'policy_enum_plans': enum.get('budget_feasible_plans'), **{'BPGA_' + k: v for k, v in best_mean.items()}})
        pd.DataFrame(output_rows).to_csv(root / 'sensitivity_summary.csv', index=False, encoding='utf-8-sig')
    write_excel(root / 'sensitivity_summary.xlsx', {'sensitivity': output_rows})
    return output_rows

def parse_args(argv=None):
    p = argparse.ArgumentParser(description='ICORES修订实验：自洽分配、联合MILP、统一GA消融、双目标NSGA-II')
    p.add_argument('--mode', choices=['quick', 'full', 'joint', 'sensitivity'], default=RUN_MODE)
    p.add_argument('--inputs', type=Path, default=None)
    p.add_argument('--output', type=Path)
    p.add_argument('--runs', type=int)
    p.add_argument('--seed', type=int, default=2026)
    p.add_argument('--population', type=int)
    p.add_argument('--generations', type=int)
    p.add_argument('--nsga-population', type=int)
    p.add_argument('--nsga-generations', type=int)
    p.add_argument('--nsga-objectives', type=int, choices=[2, 3], default=2)
    p.add_argument('--greedy-restarts', type=int, default=6)
    p.add_argument('--algorithms', default=None, help='joint,enum,bpga,ga,nsga,greedy')
    p.add_argument('--solver-seconds', type=float)
    p.add_argument('--mip-gap', type=float, default=0.0)
    p.add_argument('--weight', type=float, default=10.0)
    p.add_argument('--budget', type=float, default=120.0, help='万元')
    p.add_argument('--radius', type=float, default=1000.0)
    p.add_argument('--distance-weight', type=float, default=0.4)
    p.add_argument('--lower-guard', type=float, default=1e-06)
    p.add_argument('--local-moves', type=int, default=30)
    p.add_argument('--no-swaps', action='store_true')
    p.add_argument('--rebuild-forecast', action='store_true', default=True, help='从原始附件重新计算第一问（默认开启）')
    p.add_argument('--use-provided-forecast', action='store_false', dest='rebuild_forecast', help='改用原项目既有第一问工作簿，不重新预测')
    p.add_argument('--plots',action='store_true',default=MAKE_PLOTS)
    p.add_argument('--no-plots',action='store_false',dest='plots')
    p.add_argument('--solver-backend',choices=['auto','scipy','pulp','none'],default=SOLVER_BACKEND)
    p.add_argument('--solver-log', action='store_true')
    p.add_argument('--sensitivity-reference', choices=['joint', 'enum'], default='joint')
    p.add_argument('--sensitivity-group', choices=['all', 'coverage_weight', 'reachability_radius', 'distance_weight', 'capacity_factor', 'transition_factor'], default='all')
    args = p.parse_args(argv)
    quick = args.mode == 'quick'
    args.runs = args.runs if args.runs is not None else 1 if quick or args.mode == 'joint' else 30
    args.solver_seconds = args.solver_seconds if args.solver_seconds is not None else 30.0 if quick else 300.0
    args.search = SearchSettings(population=args.population if args.population is not None else 16 if quick else 60, generations=args.generations if args.generations is not None else 6 if quick else 80, nsga_population=args.nsga_population if args.nsga_population is not None else 20 if quick else 80, nsga_generations=args.nsga_generations if args.nsga_generations is not None else 8 if quick else 100, nsga_objectives=args.nsga_objectives, greedy_restarts=args.greedy_restarts)
    if args.runs < 1 or args.solver_seconds <= 0 or args.search.population < 2 or (args.search.nsga_population < 2):
        p.error('运行次数、时间上限和种群大小必须为正，种群至少为2。')
    if min(args.search.generations, args.search.nsga_generations, args.local_moves) < 0:
        p.error('代数和局部移动上限不能为负。')
    if args.greedy_restarts < 1 or not 0 <= args.mip_gap < 1:
        p.error('重启次数或MIP差距无效。')
    if args.algorithms:
        args.algorithms = set(args.algorithms.split(','))
        if not args.algorithms <= {'joint', 'enum', 'bpga', 'ga', 'nsga', 'greedy'}:
            p.error('algorithms包含不支持的方法名。')
    else:
        args.algorithms = {'joint'} if args.mode == 'joint' else {'joint', 'bpga', 'ga', 'nsga', 'greedy'}
        if args.mode == 'full':
            args.algorithms.add('enum')
    args.inputs = args.inputs.resolve() if args.inputs is not None else find_project_inputs()
    return args

def main(argv=None):
    global SOLVER_BACKEND
    args = parse_args(argv)
    SOLVER_BACKEND=args.solver_backend
    if args.output:
        output = args.output.resolve()
    else:
        output = (Path(OUTPUT_BASE_DIR).expanduser().resolve() if OUTPUT_BASE_DIR else HERE / 'ICORES_results') / (datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:6])
    output.mkdir(parents=True, exist_ok=False)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s', handlers=[logging.StreamHandler(), logging.FileHandler(output / 'run.log', encoding='utf-8')])
    record_config = vars(args).copy()
    record_config['algorithms'] = sorted(args.algorithms)
    versions = {}
    for package in ('numpy', 'pandas', 'scipy', 'pulp', 'openpyxl', 'matplotlib'):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    metadata = {'started': datetime.now().astimezone().isoformat(), 'arguments': record_config, 'python': sys.version, 'platform': platform.platform(), 'processor': platform.processor(), 'logical_cpus': os.cpu_count(), 'versions': versions, 'source_sha256': {Path(__file__).name:sha(Path(__file__))}, 'input_sha256': _input_hashes(args.inputs,args.rebuild_forecast), 'note': 'New model/procedure; old 30-update results are not reused.', 'ci_method':CI_METHOD}
    save_json(output / 'run_metadata.json', metadata)
    LOG.info('输出目录：%s', output)
    LOG.info('NSGA-II目标数=%d；旧论文结果必须按新版重算。', args.nsga_objectives)
    try:
        if args.mode == 'sensitivity':
            run_sensitivity(args, output)
        else:
            run_case(args, output)
        save_json(output / 'completion.json', {'completed': True, 'ended': datetime.now().astimezone().isoformat()})
    except (KeyboardInterrupt, Exception) as error:
        save_json(output / 'completion.json', {'completed': False, 'error_type': type(error).__name__, 'error': str(error)})
        LOG.exception('运行中断；已完成记录保留在 %s', output)
        if isinstance(error, KeyboardInterrupt):
            raise SystemExit(130)
        raise
    print('\n运行完成。结果目录：', output, flush=True)


if __name__ == '__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    main()
