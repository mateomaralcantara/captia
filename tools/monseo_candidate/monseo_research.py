"""Evidence extraction, editorial proposals and observed channel outcomes."""
import specialties
import collections
import json
import re
import unicodedata

# Each column follows the corresponding profile in the registry.
FIELDS = """tendencia|emergente|aceleracion|temporada|region
palabra clave|sinonimo|intencion|pregunta|frase
competidor|referencia|brecha|formato|diferencia
segmento|necesidad|preferencia|comportamiento|opinion
comentario|pregunta|categoria|sentimiento|sugerencia
oportunidad|prioridad|evidencia|viabilidad|riesgo
posicionamiento|estrategia|marca|crecimiento|pilar
compartir|interes|gancho|emocion|atractivo
idea|concepto|critica|innovacion|variacion
guion|estructura|apertura|narrativa|revision
fuente|afirmacion|fiabilidad|contradiccion|cita
youtube|instagram|tiktok|facebook|metadatos
miniatura|composicion|tipografia|identidad|legibilidad
produccion|montaje|audio|resolucion|etapa
destacado|corte|vertical|contexto|duracion
traduccion|localizacion|subtitulo|accesibilidad|idioma
youtube|shorts|tiktok|reels|compatibilidad
calendario|hora|campaña|capacidad|conflicto
publicacion|permiso|descripcion|recibo|reintento
experimento|hipotesis|variante|muestra|sesgo
retencion|abandono|inicio|ritmo|mejora
suscriptor|llamada|lealtad|recorrido|recurrente
respuesta|moderacion|preguntas frecuentes|participacion|denuncia
colaboracion|afinidad|socio|invitacion|acuerdo
elegibilidad|ingreso|patrocinio|producto|comercial
dato|duplicado|metrica|informe|anomalia
aprendizaje|patron|resultado|conocimiento|recomendacion
politica|derechos|privacidad|artificial|cumplimiento
recurso|latencia|credencial|recuperacion|incidente
objetivo|expansion|contenido|cartera|decision""".splitlines()
FOCUS = {f'{i:02}-{j:02}': word for i,row in enumerate(FIELDS,1)
         for j,word in enumerate(row.split('|'),1)}
PLATFORMS = dict(youtube='Título y resumen', instagram='Pie de foto',
                 tiktok='Pregunta de apertura', facebook='Texto para compartir')


def normalize(s):
    return ''.join(x for x in unicodedata.normalize('NFD',s.casefold())
                   if not unicodedata.combining(x))


def audit(agent, text):
    focus = FOCUS[agent]
    matches = []
    for i,line in enumerate(text.splitlines(),1):
        if re.search(r'\b'+normalize(focus)+r'\w*', normalize(line)):
            matches.append(dict(line=i, excerpt=line[:300]))
    extra = classify_intent(text) if agent == '02-03' else {}
    return dict(**extra, specialty=specialties.analyze(agent,text), agent=agent, focus=focus, occurrences=len(matches), evidence=matches[:10],
                next_step=('Contrastar con la fuente original' if matches else
                           'Solicitar evidencia sobre '+focus), verified=False)


def strategy(c, channel):
    rows = c.execute("""SELECT t.id,t.tool,o.origin,o.day,o.value,a.at
        FROM outcomes o JOIN calendar b ON b.id=o.reservation
        JOIN tasks t ON t.id=b.task JOIN approvals a ON a.task=t.id
        WHERE b.channel=? AND a.decision='approved' AND o.metric='views'
        AND o.day>=substr(b.slot,1,10) ORDER BY o.day,t.id""",(channel,))
    groups = collections.defaultdict(list)
    for row in rows:
        groups[row['tool']].append(dict(row))
    return sorted([dict(tool=k, mean_daily_views=sum(x['value'] for x in v)/len(v),
                        pieces=len({x['id'] for x in v}), observations=len(v), latest=v[-1])
                   for k,v in groups.items()], key=lambda x:-x['mean_daily_views'])


def seo(c, channel, title, description):
    words = collections.Counter(re.findall(r'\b\w{4,}\b',normalize(title+' '+description)))
    keywords = [w for w,_ in words.most_common(5)]
    tags = ' '.join('#'+w for w in keywords[:3])
    proposals = [title[:100]+'\n'+description, title+'\n'+description+'\n'+tags,
                 '¿'+title.strip('¿?')+'? '+tags, description+'\n'+title]
    history = strategy(c,channel)
    return dict(keywords=keywords, proposals=dict(zip(PLATFORMS, proposals)),
                history=history, next_test=next((x['tool'] for x in history if x['pieces']>=2),None),
                caution='Medias descriptivas por pieza y día observado, sin atribución causal')


def shot(raw):
    obj=json.loads(raw)
    if not isinstance(obj,dict) or obj.get('schemaVersion')!='1.0':
        raise ValueError('Formato ViralCine 1.0 requerido')
    result={}
    for key in ('filmId','scene','shotId','title','status'):
        val=obj.get(key)
        if not isinstance(val,str) or not 0<len(val.strip())<=200:
            raise ValueError('Campo de plano inválido '+key)
        result[key]=val.strip()
    if not result['shotId'].startswith(result['scene']+'-'):
        raise ValueError('Escena inconsistente')
    return result


# Categorías de búsqueda en español. Los empates requieren revisión.
INTENTS = {
    "navegacion": r"sitio oficial|iniciar sesion|acceder a|portal de|mi cuenta|pagina oficial|login",
    "transaccion": r"comprar|reservar|contratar|descargar|suscribirme|pedir|inscribirme|alquilar",
    "comparacion": r"mejor(?:es)?|comparativa|comparar|vs|versus|alternativas?|resenas?|opiniones|diferencias?",
    "informacion": r"como|por que|que es|que significa|tutorial|cuando|guia|donde|historia de|quien",
}


def classify_intent(query):
    normalized = ' '.join(normalize(query).split())
    signals = {category: re.findall(r'\b(?:' + pattern + r')\b', normalized)
               for category, pattern in INTENTS.items()}
    hits = [k for k,v in signals.items() if v]
    if 'transaccion' in hits and set(hits) <= {'transaccion','informacion'}:
        hits = ['transaccion']
    return dict(intent=hits[0] if len(hits)==1 else 'indeterminada', signals=signals)
