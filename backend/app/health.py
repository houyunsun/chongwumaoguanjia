"""论文 RI + 工程个体基线。结团重量不是粪便净重；结果不是疾病诊断。"""
from datetime import date, datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Asia/Shanghai')
PAPER = {'visits': (1, 7), 'total_s': (8, 452), 'average_s': (4.67, 132)}
LABELS = {'visits': '每日如厕次数', 'total_s': '每日总停留时长', 'average_s': '平均单次停留时长', 'clump_g': '每日结团总重量'}
FLOORS = {'visits': 1.0, 'total_s': 45.0, 'average_s': 15.0, 'clump_g': 20.0}


def today():
    return datetime.now(TZ).date()


def day_of(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(TZ).date().isoformat()


def report(events, coverage, days=30, source='real', end=None):
    end = end or today()
    start = end - timedelta(days=days - 1)
    # 只用所选 source，禁止模拟数据参与真实基线。
    grouped = {}
    for e in events:
        if e['source'] == source and e['quality'] == 'valid' and e['kind'] == 'elimination':
            grouped.setdefault(e['day'], []).append(e)
    cov = {}
    for v in coverage:
        if v['source'] == source:
            cov.setdefault(v['day'], []).append(v)
    rows = []
    alerts = []
    for i in range(days):
        d = (start + timedelta(days=i)).isoformat()
        es = grouped.get(d, [])
        # 多设备全部完整，且日已结束，才是完整监测日。
        cs = cov.get(d, [])
        complete = bool(cs) and d < end.isoformat() and all(x['seconds'] >= 82800 and x['max_gap_s'] <= 3600 for x in cs)
        durations = [e['duration_s'] for e in es if e['duration_s'] is not None]
        weights = [e['clump_g'] for e in es if e['clump_g'] is not None]
        row = {'day': d, 'visits': len(es), 'total_s': round(sum(durations), 2),
               'average_s': round(sum(durations) / len(durations), 2) if durations else None,
               'clump_g': round(sum(weights), 2) if len(weights) == len(es) and es else None,
               'complete': complete, 'source': source, 'weight_samples': len(weights), 'alerts': []}
        for metric, (lo, hi) in PAPER.items():
            val = row[metric]
            if val is not None and ((complete and val < lo) or (metric != 'average_s' and val > hi) or (complete and val > hi)):
                row['alerts'].append({'metric': metric, 'rule': 'paper', 'level': 'attention',
                     'message': f'{LABELS[metric]}超出论文参考区间 {lo}–{hi}', 'value': val, 'low': lo, 'high': hi})
        # 先前最多 28 日，至少 14 日。当前日不参与其自身基线。
        previous = [x for x in rows if x['complete'] and (date.fromisoformat(d) - date.fromisoformat(x['day'])).days <= 28]
        for metric in ['visits', 'average_s', 'clump_g']:
            samples = [x[metric] for x in previous if x[metric] is not None]
            val = row[metric]
            if complete and val is not None and len(samples) >= 14:
                center = median(samples)
                mad = median(abs(x - center) for x in samples)
                scale = max(1.4826 * mad, FLOORS[metric])
                z = abs(val - center) / scale
                if z >= 3:
                    row['alerts'].append({'metric': metric, 'rule': 'personal', 'level': 'attention',
                      'message': f'{LABELS[metric]}偏离个体基线（工程规则）', 'value': val,
                      'baseline': round(center, 2), 'score': round(z, 2), 'samples': len(samples)})
        for a in row['alerts']:
            a.update(day=d, source=source, key=f"{source}:{d}:{a['metric']}:{a['rule']}")
            alerts.append(a)
        rows.append(row)
    complete_days = sum(x['complete'] for x in rows[-29:-1])
    return {'days': rows, 'alerts': alerts, 'baseline_days': complete_days, 'baseline_ready': complete_days >= 14,
      'source': source, 'reference': PAPER, 'notice': '论文参考区间与个体变化仅供健康观察，不用于疾病诊断。重量为含猫砂结团重量。'}
