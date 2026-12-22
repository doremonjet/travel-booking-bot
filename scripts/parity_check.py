"""Kiểm tra bộ nhận diện Python (app/nhan_dien.py) và web (web/app.html) đọc giống nhau trên mọi tin mẫu. Cần playwright + chromium.
Chạy: python3 scripts/parity_check.py  -> in "N/N giống nhau"; khác thì in chi tiết và thoát mã 1."""
import asyncio,sys
import os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,os.path.join(ROOT,'app'))
from datetime import date
from nhan_dien import extract_rules,TESTS,TODAY,REAL_TESTS,TODAY_REAL
EXTRA=["Mua bh đi Úc cho 2 vợ chồng anh Phạm Minh Tuấn (15/08/1980, B1234567) và chị Đỗ Thu Hà (22/11/1983, B7654321) đi 1/3/2027 về 15/3/2027","đi Mai Châu? không, đi Malaysia 20/12-24/12, Mai Văn Long dob 01/01/1990 hc C9999999 exp 01/01/2030","bh nhật cho Lê Văn Đức sinh 3/4/88 hộ chiếu C2345678, bay 10/1 về 15/1","hàn quốc 3 ngày từ mai, mua gói A\n1 người, võ văn test, 26/06/1990, C2123156","chị muốn mua bảo hiểm cho mẹ đi tháng sau","tết này cả nhà đi nhật","đi sing tuần sau 3 ngày","bh đi trung quốc trương gia giới 4 ng 9/1","di hanquoc 5 ngay tu 20/12","đi nhật bổn 20/12 - 25/12","đi Thailan 20/12","Anh ơi em hỏi giá bảo hiểm y tế","SMITH/JOHN 12/03/1985 P1234567","TRAN/QUYET THANG MR, 01/02/1980, C1234567, 01/02/2030\nHành trình: SGN - TYO - SGN 3/1 - 9/1"]
SPLIT=['khách đi Hàn 2 lần: 5/1-10/1 và 20/2-25/2, 1 người gói B','Đi Lào 2 lần: 5/1-8/1 và 20/1-23/1, 1 khách gói C\nNGUYEN VAN AN 12/03/1985 C1234567','Chuyến 1: Nhật 5/1-10/1\nChuyến 2: Hàn 20/2-25/2\n2 khách gói B','2 đợt: đi Thái 3/3 đến 6/3; đi Lào 10/4 - 14/4. 3 người, y tế 1,5 tỷ','2 chuyến Nhật: lần 1 từ 5/1 đến 10/1/2027, lần 2 từ 1/3 đến 8/3/2027, 2 khách gói A','NGUYEN/VAN AN\n20/11 - 07/12\n===\nTRAN/THI BINH\n20/11 - 13/12']
cases=[(m,TODAY) for m,_ in TESTS]+[(m,TODAY) for m in EXTRA]+[(m,TODAY_REAL) for m,_ in REAL_TESTS]
iso=lambda d:d and d.isoformat()
def py(m,t):
    r=extract_rules(m,t)
    return dict(to=r['countries'],tr=r['transit'],reg=r['region'],dep=iso(r['depart']),ret=iso(r['return']),days=r['days'],pax=r['travellers'],
      budget=r['budget'] and r['budget']['value'],code=r['plan_code'],cp=(r['plan'] or {}).get('cls') and [r['plan'].get(k) for k in ('cls','pa','inc','car')],kids=r['children'],fam=r['family'],ages=[p.get('age') for p in r['people']],price=r['quoted_price'],intent=r['intent'],inv=r['invoice'],
      people=[(p['name'],iso(p.get('dob')),p.get('passport')) for p in r['people']],warn=r['warnings'],given=r['plan_given'])
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch();pg=await b.new_page();errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
        await pg.route('**/fonts.googleapis.com/**',lambda r:r.abort())
        await pg.goto('file://'+os.path.join(ROOT,'web','app.html'))
        js=await pg.evaluate('''cs=>cs.map(([m,t])=>{const [y,mo,d]=t.split('-').map(Number);const o=__extract(m,new Date(y,mo-1,d));
          const iso=d=>d?d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'):null;
          return {to:o.to,tr:o.transit,reg:o.reg,dep:iso(o.dep),ret:iso(o.ret),days:o.days??null,pax:o.pax??null,budget:o.budget?o.budget.v:null,code:o.planCode,cp:o.plan&&o.plan.cls?[o.plan.cls,o.plan.pa,o.plan.inc,o.plan.car]:null,kids:o.kids,fam:o.family,ages:o.people.map(p=>p.age??null),price:o.price,intent:o.intent,inv:o.invoice,
            people:o.people.map(p=>[p.name,iso(p.dob),p.passport??null]),warn:o.warnings,given:o.planGiven}})''',[(m,t.isoformat()) for m,t in cases])
        diff=0
        for (m,t),j in zip(cases,js):
            a=py(m,t);a['people']=[list(x) for x in a['people']]
            if a!=j:
                diff+=1;print('KHÁC:',m[:60].replace('\n',' | '))
                for k in a:
                    if a[k]!=j[k]:print('   ',k,'py=',a[k],'js=',j[k])
        # tách tin nhiều nhóm / nhiều chuyến (split_batch) cũng phải giống nhau
        from nhan_dien import split_batch
        msgs=[m for m,_ in cases]+SPLIT
        jsb=await pg.evaluate('ms=>ms.map(m=>__splitBatch(m))',msgs)
        for m,j in zip(msgs,jsb):
            if split_batch(m)!=j:
                diff+=1;print('KHÁC (tách chuyến):',m[:60].replace('\n',' | '),'\n    py=',split_batch(m),'\n    js=',j)
        print(f'{len(cases)-diff}/{len(cases)} giống nhau; lỗi trang:',errs)
        await b.close()
        if diff or errs:
            sys.exit(1)
asyncio.run(main())
