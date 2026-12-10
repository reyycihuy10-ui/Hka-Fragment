import re,json,os,sys,time,urllib.request
K=os.environ['NVKEY'];M=os.environ.get('NVMODEL','nvidia/nemotron-3-ultra-550b-a55b')
U=os.environ.get('NVURL','https://integrate.api.nvidia.com/v1/chat/completions')
s=open(os.path.expanduser('~/app/HkaFragment.html'),encoding='utf-8').read()
def grab(n):
    m=re.search(r'const '+n+r'="((?:[^"\\]|\\.)*)"',s)
    return json.loads('"'+m.group(1).replace("\\'","'")+'"') if m else ''
SK,AG=grab('AI_SK'),grab('AGC')
def run(tag,sys_):
    msgs=([{'role':'system','content':sys_}] if sys_ else [])+[{'role':'user','content':'Apa ibu kota Indonesia? Jawab satu kalimat.'}]
    rq=urllib.request.Request(U,json.dumps({'model':M,'stream':True,'messages':msgs}).encode(),{'Authorization':'Bearer '+K,'Content-Type':'application/json'})
    t=time.time();f=a=None;rs=0;txt=''
    with urllib.request.urlopen(rq,timeout=300) as r:
        for ln in r:
            ln=ln.decode().strip()
            if not ln.startswith('data:') or ln.endswith('[DONE]'):continue
            try:d=json.loads(ln[5:])['choices'][0]['delta']
            except Exception:continue
            if f is None:f=time.time()-t
            if d.get('reasoning_content') or d.get('reasoning'):rs+=1
            if d.get('content'):
                if a is None:a=time.time()-t
                txt+=d['content']
    print('%s | prompt %d huruf | token pertama %.1fs | jawaban mulai %s | total %.1fs | reasoning %d | %s'%(tag,len(sys_),f or -1,'%.1fs'%a if a else '-',time.time()-t,rs,txt[:60]))
run('tanpa prompt',''); run('AI_SK',SK); run('AI_SK+AGC (agent)',SK+'\n\n'+AG)
