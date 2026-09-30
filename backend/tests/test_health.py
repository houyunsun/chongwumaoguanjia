from datetime import date,timedelta
from app.health import report


def observations(visits=3,duration=60,weight=80,days=20):
    end=date(2026,9,30);events=[];cov=[]
    for i in range(days):
        day=(end-timedelta(days=days-1-i)).isoformat()
        cov.append({'day':day,'seconds':86400,'max_gap_s':0,'source':'real'})
        for j in range(visits):events.append({'day':day,'duration_s':duration,'clump_g':weight,'kind':'elimination','quality':'valid','source':'real'})
    return end,events,cov


def test_paper_uses_daily_average_not_individual_visit_threshold():
    end,es,cov=observations(days=2)
    es[0]['duration_s']=140;es[1]['duration_s']=20;es[2]['duration_s']=20
    r=report(es,cov,days=2,end=end)
    assert r['days'][0]['average_s']==60
    assert not r['days'][0]['alerts']


def test_partial_zero_missing_and_weight_semantics():
    end,es,cov=observations(days=2)
    es=[x for x in es if x['day']==end.isoformat()]
    r=report(es,[],days=2,end=end)
    assert not r['alerts'] and not r['baseline_ready']
    assert r['days'][0]['clump_g'] is None
    es[0]['clump_g']=None
    assert report(es,cov,days=2,end=end)['days'][-1]['clump_g'] is None
    # 已结束且完整监测的无访问日可以触发过少提醒；不能伪造重量=0。
    r=report([],cov,days=2,end=end)
    assert r['days'][0]['alerts'] and not r['days'][-1]['alerts']


def test_personal_baseline_is_prior_only_and_source_specific():
    end,es,cov=observations()
    yesterday=(end-timedelta(days=1)).isoformat()
    for e in es:
        if e['day']==yesterday:e['clump_g']=200
    es.append({'day':yesterday,'duration_s':900,'clump_g':3000,'kind':'elimination','quality':'valid','source':'mock'})
    r=report(es,cov,days=20,end=end)
    a=[x for x in r['alerts'] if x['metric']=='clump_g']
    assert len(a)==1 and a[0]['rule']=='personal' and a[0]['baseline']==240
    assert a[0]['samples']==18


def test_incomplete_daily_average_never_compared_to_paper():
    end,es,cov=observations(duration=140,visits=1,days=2)
    r=report(es,[],days=2,end=end)
    assert not [x for x in r['alerts'] if x['metric']=='average_s']
