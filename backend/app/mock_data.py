import random
import uuid
from datetime import datetime,timedelta,time
from .db import connect
from . import health


def seed(device):
    rng=random.Random(42)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        cats=c.execute('SELECT id,number FROM cats WHERE owner=? AND active=1 ORDER BY number',(device['owner'],)).fetchall()
        if not cats:
            for name in ['演示猫一','演示猫二']:
                num=c.execute('SELECT COALESCE(MAX(number),0)+1 FROM cats WHERE owner=?',(device['owner'],)).fetchone()[0]
                c.execute('INSERT INTO cats(owner,number,name,demo,notes) VALUES(?,?,?,?,?)',(device['owner'],num,name,1,'模拟档案：请另建真实猫咪档案并上传照片'))
            cats=c.execute('SELECT id,number FROM cats WHERE owner=? AND active=1',(device['owner'],)).fetchall()
        count=0
        for offset in range(22):
            day=health.today()-timedelta(days=offset)
            if offset:
                c.execute('INSERT OR IGNORE INTO coverage VALUES(?,?,?,?,?)',(device['id'],day.isoformat(),86400,0,'mock'))
            for cat in cats:
                visits=9 if offset==1 and cat['number']==cats[0]['number'] else (1 if offset==0 else rng.choice([3,3,4]))
                for i in range(visits):
                    t=datetime.combine(day,time(hour=1+i*2),tzinfo=health.TZ)
                    duration=rng.uniform(45,75) if visits<8 else rng.uniform(5,12)
                    weight=rng.uniform(65,90) if visits<8 else rng.uniform(12,20)
                    key='seed-'+uuid.uuid5(uuid.NAMESPACE_URL,f"{device['id']}:{cat['id']}:{day}:{i}").hex
                    cur=c.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                      (key,device['id'],cat['id'],'elimination',t.isoformat(),(t+timedelta(seconds=duration)).isoformat(),day.isoformat(),round(duration,2),round(weight,2),'mock',1.,'valid'))
                    count+=cur.rowcount
            for i in range(1 if offset==0 else 2):
                t=datetime.combine(day,time(hour=1+i*3),tzinfo=health.TZ)
                key='seed-'+uuid.uuid5(uuid.NAMESPACE_URL,f"scoop:{device['id']}:{day}:{i}").hex
                c.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(key,device['id'],None,'scoop',t.isoformat(),t.isoformat(),day.isoformat(),None,None,'mock',None,'valid'))
    return {'ok':True,'new_events':count,'days':22,'source':'mock','message':'模拟数据与真实数据分开统计'}
