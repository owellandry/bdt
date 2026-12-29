import requests,time,json,pathlib,sys
from datetime import datetime,timezone
root='https://api.geckoterminal.com/api/v2/networks/solana/'
def get(path):
    for wait in (0,20,60):
        time.sleep(wait)
        r=requests.get(root+path,timeout=20)
        if r.status_code!=429: break
    r.raise_for_status()
    return r.json()['data']
if __name__=='__main__':
    folder=pathlib.Path(datetime.now(timezone.utc).strftime('datos-%Y%m%d-%H%M%S'))
    folder.mkdir()
    pools=get('dexes/pump-fun/pools')
    (folder/'pools.json').write_text(json.dumps(pools))
    for p in pools:
        a=p['attributes']
        if p['relationships']['quote_token']['data']['id']!='solana_So11111111111111111111111111111111111111112': continue
        time.sleep(6)
        try:
            data=get('pools/'+a['address']+'/trades')
            (folder/(a['address']+'.json')).write_text(json.dumps(data))
            print(a['address'],len(data),flush=True)
        except requests.RequestException as e: print(e,flush=True)
