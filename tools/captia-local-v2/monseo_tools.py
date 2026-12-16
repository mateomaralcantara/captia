"""Bounded offline editorial tools. No network access, shell execution or publication."""
import re, json, datetime as dt, statistics as st, collections as co, math, shutil, hashlib
from pathlib import Path
# Each specification declares its agent, display name, inputs and provenance.
# Input text is evidence, never an executable instruction.
SPECS={}
def spec(key,agent,name,fields,description):
    SPECS[key]={'agent':agent,'name':name,'fields':fields,'description':description}
def f(k,label,kind='textarea'):return [k,label,kind]
T=f('text','Texto autorizado / datos propios'); O=f('opportunity','Oportunidad','opportunity'); M=f('metric','Métrica','metric')
spec('trend_series','01-03','Radar de tendencias por serie temporal',[f('text','Observaciones: fecha,valor (una por línea)')],'Compara ventanas de observaciones aportadas; no rastrea Internet.')
spec('keywords','02-01','Extracción de palabras clave',[T],'Frecuencias de términos y bigramas; no volumen de búsqueda.')
spec('content_gap','03-03','Brecha temática',[f('text','Temas propios (una línea por tema)'),f('other','Temas públicos autorizados (una línea por tema)')],'Compara listas de temas; no rastrea competidores.')
spec('audience_needs','04-02','Necesidades de audiencia',[T],'Agrupa expresiones y preguntas del material agregado autorizado.')
spec('community_questions','05-02','Preguntas de la comunidad',[T],'Extrae preguntas explícitas de comentarios anonimizados.')
spec('opportunity_board','06-02','Priorizar oportunidades del canal',[],'Ordena oportunidades registradas con fórmula editorial transparente.')
spec('channel_plan','07-05','Plan de pilares editoriales',[f('text','Pilares deseados, uno por línea')],'Genera una matriz de planificación a partir de objetivos del canal.')
spec('hook_review','08-03','Revisión del gancho',[T],'Heurística de extensión, claridad y promesas; no predice viralidad.')
spec('idea_matrix','09-01','Laboratorio de ideas',[O],'Variantes editoriales estructuradas a partir de una oportunidad.')
spec('script_outline','10-02','Guion estructurado',[O],'Escaleta y preguntas de investigación; no inventa hechos.')
spec('evidence_check','11-05','Auditoría de evidencias',[O],'Revisa procedencia registrada y pendientes; no verifica hechos externamente.')
spec('platform_metadata','12-05','Adaptación de metadatos',[f('text','Título propuesto','text'),f('other','Descripción')],'Borrador y controles editoriales por plataforma; no publicación.')
spec('thumbnail_brief','13-01','Brief de miniatura',[O],'Conceptos visuales y revisión de legibilidad; no genera imágenes.')
spec('production_plan','14-05','Plan de producción CAPTIA',[O],'Entrega un plan de grabación, edición y calidad para revisión.')
spec('clip_candidates','15-01','Candidatos desde transcripción',[f('text','Transcripción: inicio,fin,texto (segundos; una línea por segmento)')],'Extrae candidatos y puntuación heurística; no renderiza ni sube clips.')
spec('subtitle_srt','16-03','Generador SRT desde transcripción',[f('text','Transcripción: inicio,fin,texto (segundos; una línea por segmento)')],'Convierte segmentos temporales a SRT y señala problemas de lectura.')
spec('format_plan','17-05','Adaptación de formatos',[O],'Perfiles creativos internos 16:9, 9:16 y 1:1; validar requisitos antes de publicar.')
spec('calendar_plan','18-01','Calendario editorial',[f('start','Fecha inicial','date'),f('days','Días (1–30)','number'),f('text','Temas, uno por línea')],'Crea borrador de calendario; no programa publicaciones externas.')
spec('distribution_review','19-03','Preflight de distribución',[f('text','Título','text'),f('other','Descripción'),f('rights','Confirmo derechos de distribución','checkbox')],'Revisión editorial; no modifica Publisher.')
spec('experiment_plan','20-01','Diseñador experimental',[f('text','Hipótesis'),f('other','Variable a cambiar'),M],'Plan de prueba con métrica y límites; no declara ganador.')
spec('retention_curve','21-01','Analizador de retención',[f('text','Segundo,porcentaje de retención (una línea por punto)')],'Detecta caídas observadas en curva aportada.')
spec('conversion_review','22-02','Revisión de CTA',[T],'Revisa extensión y señales de presión engañosa; sugiere CTA contextual.')
spec('community_drafts','23-01','Asistente de respuestas',[T],'Borradores individuales para revisión; nunca publica comentarios.')
spec('collaboration_brief','24-04','Propuesta de colaboración',[f('text','Nombre o descripción del colaborador','text'),f('other','Afinidad y propuesta de valor')],'Genera borrador de acercamiento sin enviarlo.')
spec('revenue_scenario','25-05','Escenarios comerciales',[f('views','Visualizaciones estimadas','number'),f('rpm','Ingreso supuesto por mil vistas (USD)','number'),f('cost','Costo supuesto (USD)','number')],'Aritmética de escenarios manuales, no ingresos reales ni elegibilidad.')
spec('metric_history','26-03','Historial y anomalías de métricas',[M],'Estadística descriptiva sobre registros del canal.')
spec('memory_search','27-05','Recuperación de memoria',[f('text','Consulta','text')],'Búsqueda por coincidencias de términos; no embeddings.')
spec('compliance_check','28-05','Revisión de cumplimiento',[T,f('rights','Confirmo derechos','checkbox')],'Checklist y señales de riesgo; no certifica cumplimiento legal.')
spec('resource_check','29-01','Diagnóstico local de almacenamiento',[],'Comprueba espacio del disco de MonSEO, sin leer secretos.')
spec('executive_brief','30-01','Informe ejecutivo por canal',[],'Resume registros reales, pendientes y recomendaciones deterministas.')

spec('share_history','08-01','Compartidos por mil vistas',[],'Pares diarios del mismo informe y pieza, sin pronóstico de viralidad.')
spec('experiment_history','27-03','Memoria de experimentos',[],'Agrupa diferencias por métrica conservando periodos y muestras.')
spec('declines','26-05','Descensos observados',[],'Compara observaciones sucesivas por pieza e indicador.')
G=f('geo','País (dos letras)','text')
spec('emerging','01-02','Cambios en tendencias',[G],'Últimas dos capturas del país. only_first identifica temas nuevos en la muestra.')
spec('geography','01-05','Cruce de mercados',[G,f('other','Segundo país','text')],'Compara las últimas capturas de dos países, conservando ambas fechas.')
spec('campaign_summary','26-04','Informe por campaña',[],'Últimos 250 grupos por día y fuente. El alcance y los porcentajes no se suman.')
spec('receipt_check','19-04','Conciliar Publisher',[f('campaign','ID de campaña de Publisher','text')],'Consulta local de la plataforma del perfil. Sin reintentos ni envíos.')
spec('video_probe','15-05','Verificar archivo de video',[f('media','Video de la biblioteca','media')],'Mide dimensiones, duración y códec mediante Clipper y FFprobe.')
def clean(x,n=12000):
    if not isinstance(x,str) or not x.strip() or len(x)>n:raise ValueError('Texto obligatorio, máximo '+str(n))
    return x.strip()
def num(x,a,b):
    if isinstance(x,bool):raise ValueError('Número inválido')
    v=float(x)
    if not math.isfinite(v) or not a<=v<=b:raise ValueError('Número fuera de rango')
    return v
METRICS={'reach','conversions','views','watch_minutes','subscribers_net','ctr_percent','retention_percent','comments','shares'}
def prepare(engine,c,ch,key,d):
    if d.get('authorized') is not True:raise ValueError('Confirma uso autorizado y ausencia de secretos / datos personales')
    result={}
    for k,label,kind in SPECS[key]['fields']:
        v=d.get(k)
        if kind=='opportunity':result[k]=engine.scoped(c,'opportunities',v,ch)['id']
        elif kind=='metric':
            if v not in METRICS:raise ValueError('Métrica no admitida')
            result[k]=v
        elif kind=='checkbox':
            if type(v) is not bool:raise ValueError('Confirmación inválida')
            result[k]=v
        elif kind=='number':result[k]=num(v,0,1e12)
        elif kind=='date':result[k]=dt.date.fromisoformat(clean(v,10)).isoformat()
        else:result[k]=clean(v,200 if kind=='text' else 12000)
    return result
STOP=set('de la el los las y o en un una a al del que por para con es se su sus como más muy este esta son sobre lo le les no si hay mi tu yo me te qué cuál cuando donde the a an and of to in is for on with'.split())
def words(s):return [x for x in re.findall(r'[^\W\d_]+',s.casefold(),re.U) if len(x)>2 and x not in STOP]
def terms(s,n=12):return [{'term':k,'count':v} for k,v in co.Counter(words(s)).most_common(n)]
def lines(s):return list(dict.fromkeys(x.strip() for x in s.splitlines() if x.strip()))[:100]
def parse_pairs(s,typ):
    result=[]
    for line in lines(s):
        a,b=line.split(',',1); x=dt.date.fromisoformat(a.strip()).isoformat() if typ=='date' else num(a,0,86400)
        y=num(b,0,100 if typ=='sec' else 1e12);result.append((x,y))
    if len({x[0] for x in result})!=len(result):raise ValueError('No repitas fechas o segundos')
    return sorted(result)
def trans(s):
    result=[]
    for row in lines(s):
        a,b,t=row.split(',',2);a=num(a,0,86400);b=num(b,0,86400);t=clean(t,1000)
        if b<=a:raise ValueError('Fin debe ser mayor que inicio')
        result.append((a,b,t))
    result.sort()
    if any(b>c for (a,b,t),(c,d,u) in zip(result,result[1:])):raise ValueError('Segmentos solapados')
    return result
def srt_time(x):
    ms=round(x*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000);return f'{h:02}:{m:02}:{s:02},{ms:03}'
def score(o):return round((.4*o['relevance']+.3*o['urgency']+.3*o['feasibility'])*o['confidence'],2)
def execute(engine,c,r,p,inp):
    k=r['tool'];ch=r['channel'];text=inp.get('text','');other=inp.get('other','');base={'method':'Reglas y datos aportados; resultado interno para revisión','external_action':False}
    def data(t):return [dict(x) for x in c.execute(f'SELECT * FROM {t} WHERE channel=? ORDER BY rowid DESC LIMIT 500',(ch,))]
    def result(**kw):return {**base,**kw}
    if k in ('emerging','geography','campaign_summary','receipt_check','video_probe'):
        import monseo_ops as ops
        if k=='campaign_summary':return result(groups=ops.campaign_summary(c,ch))
        if k=='receipt_check':return result(**ops.reconcile(engine.publisher(),inp['campaign'],p['platform']))
        if k=='video_probe':return result(**ops.inspect_video(engine,inp['media']))
        return result(**ops.topics(c,ch,inp['geo'],inp.get('other')))
    if k=='share_history':
        from monseo_ops import share_history
        pairs=share_history(c,ch)
        return result(pairs=pairs,median=st.median(x['shares_per_1000_views'] for x in pairs) if pairs else None,prediction=None)
    if k=='experiment_history':
        groups=co.defaultdict(list)
        for e in data('experiments'):
            groups[e['metric']].append(dict(id=e['id'],period=e['period'],hypothesis=e['hypothesis'],n_a=e['n_a'],n_b=e['n_b'],delta=e['variant']-e['baseline']))
        return result(by_metric=groups,warning='Sin inferencia causal ni ganador automático')
    if k=='declines':
        from monseo_ops import insights
        return result(alerts=[x for x in insights(c) if x['channel']==ch and 'alert' in x][:50])
    if 'opportunity' in inp:
        o=engine.scoped(c,'opportunities',inp['opportunity'],ch);src=engine.scoped(c,'sources',o['source'],ch);topic=o['topic']
    if k=='trend_series':
        points=parse_pairs(text,'date');n=len(points)//2
        if n<2:return result(status='insufficient_data',n=len(points),minimum=4)
        a=st.mean(v for _,v in points[:n]);b=st.mean(v for _,v in points[-n:]);return result(n=len(points),previous=a,recent=b,delta=b-a,relative_pct=None if a==0 else (b-a)/a*100,series=points,warning='Ventanas por número de observaciones; verificar intervalos y comparabilidad.')
    if k=='keywords':
        w=words(text);return result(terms=terms(text),bigrams=[{'term':' '.join(t),'count':n} for t,n in co.Counter(zip(w,w[1:])).most_common(10)],word_count=len(w))
    if k=='content_gap':
        own={x.casefold() for x in lines(text)};return result(gaps=[x for x in lines(other) if x.casefold() not in own],own_topics=len(own),comparison='Coincidencia literal; no similitud semántica')
    if k in ('audience_needs','community_questions'):
        questions=[x.strip() for x in re.findall(r'[^.!?\n]*\?',text) if x.strip()][:30];return result(questions=questions,terms=terms(text),sample_lines=len(lines(text)),warning='Muestra no representativa; sin perfiles individuales')
    if k=='opportunity_board':return result(ranking=sorted([{'id':o['id'],'topic':o['topic'],'score':score(o)} for o in data('opportunities')],key=lambda x:-x['score']))
    if k=='channel_plan':return result(channel=p['name'],goal=p['goal'],pillars=[{'topic':x,'formats':['explicación','preguntas frecuentes','caso autorizado'],'next':'Validar fuentes y audiencia'} for x in lines(text)])
    if k=='hook_review':return result(words=len(text.split()),questions=text.count('?'),flags=re.findall(r'garantiz\w*|100\s*%|infalible|imperdible|secreto',text,re.I),suggestion='Presenta la pregunta central y la utilidad real sin afirmar resultados no demostrados.')
    if k=='idea_matrix':return result(topic=topic,ideas=[{'format':x,'angle':f'{x}: {topic}','evidence':src['url']} for x in ['Guía explicativa','Preguntas frecuentes','Comparación documentada','Entrevista','Resumen contextual']])
    if k=='script_outline':return result(topic=topic,source=src['url'],sections=[{'start_s':0,'end_s':5,'goal':'Pregunta o gancho fiel al tema'},{'start_s':5,'end_s':20,'goal':'Contexto y alcance'},{'start_s':20,'end_s':50,'goal':'Evidencia verificada por editor'},{'start_s':50,'end_s':60,'goal':'Conclusión y CTA'}],pending=['Redactar hechos confirmados','Aprobar derechos y duración'])
    if k=='evidence_check':return result(topic=topic,source=src['url'],declared_evidence=src['notes'],independent_verification=False,checklist=['Fecha original','Autor y procedencia','Fuente independiente','Derechos de uso','Contradicciones'])
    if k=='platform_metadata':return result(platform=p['platform'],title=text,description=other,title_chars=len(text),description_chars=len(other),warnings=['Revisar longitud de título'] if len(text)>100 else [],keywords=terms(text+' '+other),note='Control editorial interno; confirmar límites oficiales vigentes')
    if k=='thumbnail_brief':return result(topic=topic,concepts=[{'layout':'rostro autorizado + texto breve','copy':topic[:65]},{'layout':'objeto central + contraste','copy':topic[:65]}],checklist=['Legibilidad móvil','Contraste','Sin representación engañosa','Derechos visuales'])
    if k=='production_plan':return result(topic=topic,source=src['url'],handoff=[{'module':'Cinema Recorder','route':'/recorder-pro','action':'Preparar guion y lista de planos'},{'module':'Supra Studio','route':'/studio-pro','action':'Editar material autorizado'},{'module':'Clipper PRO','route':'/clipper-pro','action':'Seleccionar clips con contexto'},{'module':'Publisher','route':'/publisher-pro','action':'Aprobar campaña manualmente'}],status='draft_handoff')
    if k=='clip_candidates':
        candidates=[]
        for a,b,t in trans(text):
            if 10<=b-a<=180:candidates.append({'start':a,'end':b,'text':t,'score':min(100,round(len(words(t))*2+10*('?' in t))),'basis':'Longitud de texto y pregunta; revisar contexto'})
        return result(candidates=sorted(candidates,key=lambda x:-x['score'])[:20],not_viral_prediction=True)
    if k=='subtitle_srt':
        segments=trans(text);return result(srt='\n\n'.join(f'{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}' for i,(a,b,t) in enumerate(segments,1))+'\n',warnings=[{'segment':i,'chars_per_second':round(len(t)/(b-a),1)} for i,(a,b,t) in enumerate(segments,1) if len(t)/(b-a)>20])
    if k=='format_plan':return result(topic=topic,profiles=[{'ratio':'16:9','resolution':'1280x720','fps':24},{'ratio':'9:16','resolution':'720x1280','fps':30},{'ratio':'1:1','resolution':'720x720','fps':30}],warning='Presets CAPTIA; verificar destino')
    if k=='calendar_plan':
        days=int(num(inp['days'],1,30));start=dt.date.fromisoformat(inp['start']);topics=lines(text);return result(calendar=[{'date':(start+dt.timedelta(days=i)).isoformat(),'topic':topics[i%len(topics)],'status':'draft'} for i in range(days)],not_scheduled=True)
    if k=='distribution_review':return result(title=text,description=other,rights_declared=inp['rights'],status='human_review' if inp['rights'] else 'blocked',checks=['Veracidad','Derechos','Audiencia infantil','Contenido sintético','Visibilidad','Aprobación Publisher'])
    if k=='experiment_plan':return result(hypothesis=text,variable=other,metric=inp['metric'],plan=['Definir una variante y control','Usar prueba nativa autorizada si existe','Registrar periodo y muestra comparable','Evaluar incertidumbre antes de decidir'],winner=None)
    if k=='retention_curve':
        pts=parse_pairs(text,'sec');drops=[{'from_s':a,'to_s':b,'drop_pp':round(v-w,2)} for (a,v),(b,w) in zip(pts,pts[1:]) if w<v];return result(points=pts,drops=sorted(drops,key=lambda x:-x['drop_pp'])[:10],warning='Caídas descriptivas; no inferir causas')
    if k=='conversion_review':return result(words=len(text.split()),flags=re.findall(r'garantiz\w*|obligatori\w*|sígueme\s+y\s+te\s+sigo',text,re.I),suggestion='Invita a suscribirse si el contenido aporta valor; explica qué recibirá la audiencia.')
    if k=='community_drafts':return result(drafts=[{'comment':x,'draft':'Gracias por compartir tu pregunta o comentario. Revisaremos el tema y responderemos con información comprobada.'} for x in lines(text)[:10]],requires_individual_review=True)
    if k=='collaboration_brief':return result(draft=f'Hola, {text}. Me gustaría conversar sobre una posible colaboración: {other}. ¿Te interesaría revisar una propuesta conjunta?',not_sent=True)
    if k=='revenue_scenario':
        gross=inp['views']/1000*inp['rpm'];return result(scenario_only=True,gross_usd=round(gross,2),cost_usd=inp['cost'],net_usd=round(gross-inp['cost'],2))
    if k=='metric_history':
        pts=[x for x in data('metrics') if x['metric']==inp['metric']];pts.sort(key=lambda x:x['period']);v=[x['value'] for x in pts];out=[]
        if len(v)>=5:
            med=st.median(v[:-1]);mad=st.median(abs(x-med) for x in v[:-1]);out=[{'period':pts[-1]['period'],'value':v[-1],'median_prior':med,'mad':mad,'flag':abs(v[-1]-med)>3*1.4826*mad if mad else None}]
        return result(n=len(v),mean=st.mean(v) if v else None,series=[{'period':x['period'],'value':x['value']} for x in pts],anomaly=out,warning='Mínimo 5 registros y variabilidad previa para señal MAD; comparar periodos')
    if k=='memory_search':
        q=set(words(text));hits=[]
        for x in data('memory'):
            n=len(q&set(words(x['body'])))
            if n:hits.append({'id':x['id'],'kind':x['kind'],'body':x['body'][:1000],'matches':n,'origin':x['origin']})
        return result(matches=sorted(hits,key=lambda x:-x['matches'])[:10])
    if k=='compliance_check':return result(status='human_review' if inp['rights'] else 'blocked',rights_declared=inp['rights'],flags=re.findall(r'comprar\s+(?:likes|vistas|seguidores)|sub4sub|spam|garantiz\w*',text,re.I),checks=['Derechos','Privacidad','Engagement auténtico','Políticas vigentes','Declaraciones obligatorias'],not_certified=True)
    if k=='resource_check':
        d=shutil.disk_usage(engine.path.parent);return result(free_bytes=d.free,total_bytes=d.total,free_pct=round(d.free/d.total*100,2),note='Disco de base MonSEO; no mide GPU ni RAM')
    if k=='executive_brief':
        counts={t:len(data(t)) for t in ('sources','opportunities','tasks','metrics','experiments')};return result(channel=p['name'],goal=p['goal'],counts=counts,counts_scope='últimos 500 registros por tabla',recommendations=['Registrar evidencia' if not counts['sources'] else 'Revisar evidencia y priorizar oportunidades','Registrar métricas comparables' if not counts['metrics'] else 'Evaluar historial','Aprobar borradores antes de distribuir'])
    raise ValueError('Herramienta no implementada')
