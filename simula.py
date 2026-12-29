"""Simulador sin cartera. Ejecutar con python simula.py [carpeta]."""
import csv,json,sys,itertools
from collections import defaultdict,deque
from datetime import datetime
from pathlib import Path

def leer(folder):
    eventos=[]
    for file in sorted(folder.glob('*.json')):
        if file.name=='pools.json': continue
        grupos=defaultdict(list)
        for row in json.loads(file.read_text()):
            a=row['attributes']
            if a.get('is_anomalous') or a['kind'] not in ('buy','sell'): continue
            t=int(datetime.fromisoformat(a['block_timestamp']).timestamp())
            compra=a['kind']=='buy'
            precio=float(a['price_to_in_usd' if compra else 'price_from_in_usd'] or 0)
            volumen=float(a['volume_in_usd'] or 0)
            if precio>0 and volumen>0: grupos[t].append((precio,volumen,compra))
        for t,g in grupos.items():
            v=sum(x[1] for x in g)
            eventos.append((t,file.stem,sum(p*w for p,w,_ in g)/v,v,sum(w for _,w,b in g if b),len(g)))
    return sorted(eventos)

def probar(datos,param,slip=.005,latencia=1):
    impulso,meta,plazo,ventana=param
    saldo=100.

    pico=100.
    caida=0.
    coste=.005
    orden=5.
    factor=(1-.0125)*(1-slip)
    ventanas=defaultdict(deque)
    activo=None
    historial=[]
    for t,k,p,v,b,n in datos:
        q=ventanas[k]
        while q and t-q[0][0]>ventana: q.popleft()
        q.append((t,p,v,b))
        if activo is None:
            if saldo<orden+coste: break
            if len(q)<2 or sum(x[2] for x in q)<5: continue
            cambio=p/q[0][1]-1
            flujo=sum(x[3] for x in q)/sum(x[2] for x in q)
            tendencia=impulso>=0 and impulso<=cambio<.25 and flujo>=.65
            rebote=impulso<0 and -.25<cambio<=impulso and b>=.7*v and p>q[-2][1]
            if tendencia or rebote:
                activo=k
                alarma=t
                entrada=None
                motivo=None
            continue
        if entrada is None and t-alarma>5:
            activo=None
            continue
        if activo!=k: continue
        if entrada is None:
            if t-alarma>=latencia:
                entrada=t
                cantidad=orden*factor/p
                saldo-=orden+coste
            continue
        valor=cantidad*p*factor-coste
        neto=valor-orden-coste
        if motivo is None:
            if neto>=meta*orden: motivo='objetivo'
            elif neto<=-.05*orden: motivo='stop'
            elif t-entrada>=plazo: motivo='tiempo'
            if motivo: salida=t
        elif t-salida>=latencia:
            saldo+=valor
            historial.append((k,alarma,entrada,t,motivo,neto,saldo))
            activo=None
            pico=max(pico,saldo)
            caida=max(caida,pico-saldo)
    # Valor recuperable desconocido al acabar la muestra. Escenario conservador.
    if activo and entrada is not None:
        historial.append((activo,alarma,entrada,'','sin_cierre',-orden-coste,saldo))
        caida=max(caida,pico-saldo)
    return saldo,caida,historial

def main(folder):
    datos=leer(folder)
    if not datos: raise SystemExit('Faltan datos')
    pools=json.loads((folder/'pools.json').read_text())
    ids=[x['attributes']['address'] for x in pools if x['relationships']['quote_token']['data']['id']=='solana_So11111111111111111111111111111111111111112']
    reservados=set(ids[len(ids)//2:])
    nuevos=[x for x in datos if x[1] in reservados]
    datos=[x for x in datos if x[1] not in reservados]
    if not datos: raise SystemExit('Sin datos de ajuste')
    print('Mercados reservados',len(set(x[1] for x in nuevos)), 'transacciones',sum(x[-1] for x in nuevos))
    corte=datos[int(.6*len(datos))][0]
    train=[e for e in datos if e[0]<corte]
    test=[e for e in datos if e[0]>=corte]
    print(folder,len(set(x[1] for x in datos)),sum(x[-1] for x in datos),len(train),len(test),corte)
    grid=list(itertools.product([-.05,-.02,0,.01,.03,.06],[.005,.015,.03],[10,30,60],[15,60,120]))
    base=(0,.005,10,15)
    def puntuar(param):
        saldo,dd,h=probar(train,param)
        return (min(len(h),10),saldo-dd*.5)
    mejor=max(grid,key=puntuar)
    with (folder/'variantes.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['impulso','meta','plazo','ventana','saldo','caida_usd','operaciones'])
        for param in grid:
            s,d,h=probar(train,param)
            w.writerow([*param,s,d,len(h)])
    for nombre,muestra,param,slip,lat in [
        ('ajuste',train,mejor,.005,1),('base',test,base,.005,1),
        ('prueba',test,mejor,.005,1),('estres',test,mejor,.01,2),
        ('control_base',nuevos,base,.005,1),('control',nuevos,mejor,.005,1),
        ('control_estres',nuevos,mejor,.01,2)]:
        if not muestra: continue
        s,d,h=probar(muestra,param,slip,lat)
        print(nombre,param,'saldo %.4f caida %.4f'%(s,d),'total',len(h),'ganan',sum(r[-2]>0 for r in h),'abiertas',sum(r[4]=='sin_cierre' for r in h))
        with (folder/(nombre+'.csv')).open('w',newline='') as f:
            w=csv.writer(f)
            w.writerow(['pool','senal_unix','entrada_unix','salida_unix','motivo','neto_usd','saldo_usd'])
            w.writerows(h)

if __name__=='__main__':
    main(Path(sys.argv[1]) if len(sys.argv)>1 else max(Path('.').glob('datos-*')))


