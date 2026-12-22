"""Local editorial rules. Input is free text or a JSON object of evidence."""
import json, re, statistics, math
from collections import Counter

ROWS = """top temas|new temas anteriores|acc volumen|top meses|top regiones
words texto|pairs sinonimos|need consulta objetivo|questions texto|tails texto
top competidores|median vistas|gap propios competidor|top formatos|gap competidor propios
top segmentos|top necesidades|top preferencias|ratio acciones visitas|questions opiniones
words comentarios|questions comentarios|top categorias|top sentimientos|top sugerencias
gap oferta demanda|rank oportunidades|need fuente fecha autor|ratio horas disponibles|rank riesgos
draft Para {audiencia}, {marca} ofrece {valor}.|draft Priorizar {pilar} para {objetivo} con {formato}.|avoid prohibidos|delta seguidores|top pilares
ratio compartidos vistas|rank escenas|limit gancho 90|top emociones|ratio positivos respuestas
draft ¿Cómo resolver {problema} con {tema}?|draft {tema} desde la perspectiva de {personaje}.|need premisa conflicto evidencia|draft Convertir {formato} en {alternativa} sobre {tema}.|draft Antes y después de {tema} para {audiencia}.
draft {gancho} — {contexto} — {prueba} — {cierre}|need inicio giro desenlace|draft ¿Qué cambia si {premisa}?|order escenas|avoid muletillas
links texto|need afirmacion fuente cita|need autor fecha editorial metodo|conflict afirmaciones|gap citadas fuentes
limit titulo 100|limit pie 2200|limit apertura 80|limit resumen 250|need titulo descripcion etiquetas
draft Mostrar {objeto} frente a {contraste}.|need foco fondo margen|limit rotulo 32|avoid colores_excluidos|ratio contraste minimo
order tomas|order cortes|range db -60 0|ratio ancho alto|gap entregadas etapas
rank destacados|interval inicio fin|draft Reencuadrar {sujeto} en 9x16 con margen de {margen}.|need antecedente fragmento consecuencia|range segundos 1 60
translate glosario|avoid regionalismos|wrap subtitulo 42|need subtitulos descripcion transcripcion|gap traducidos idiomas
ratio ancho_youtube alto_youtube|range segundos_shorts 1 180|ratio ancho_tiktok alto_tiktok|ratio ancho_reels alto_reels|gap compatibles destinos
order fechas|rank horas|gap asignadas piezas|ratio carga capacidad|duplicates horarios
need pieza destino aprobacion|gap permisos requeridos|need titulo descripcion idioma derechos|need recibo remoto fecha plataforma|range intentos 0 2
need unidad control variante metrica|draft Si {cambio}, esperamos {efecto} en {metrica}.|duplicates variantes|mean muestra|gap observados estratos
mean retencion|drop retencion|delta apertura|median duraciones|drop escenas
delta suscriptores|ratio clics impresiones|ratio fieles audiencia|order episodios|delta recurrentes
draft Gracias por preguntar sobre {tema}. Consulta {fuente}.|avoid insultos|repeat preguntas|draft ¿Qué experiencia tienes con {tema}?|top denuncias
top colaboradores|overlap intereses socio|rank socios|draft Hola {socio}, proponemos {proyecto} para {publico}.|need responsable plazo acuerdo
gap requisitos_cubiertos requisitos|sum ingresos|rank patrocinadores|rank productos|delta margen
need origen fecha unidad valor|duplicates registros|mean metrica|stats serie|outlier serie
order revisiones|repeat patrones|pairs experimentos|duplicates notas|ratio aciertos evaluadas
gap revisadas politicas|gap licencias activos|privacy texto|avoid incentivos|need politica licencia consentimiento
ratio consumo presupuesto|median latencias|secrets texto|delta pendientes|top incidentes
rank objetivos|delta audiencia|rank contenidos|sum cartera|need decision evidencia responsable fecha"""
RULES={f'{i:02}-{j:02}':rule for i,row in enumerate(ROWS.splitlines(),1)
       for j,rule in enumerate(row.split('|'),1)}

def analyze(agent,text):
    rule=RULES[agent]
    op,*args=rule.split()
    try:
        data=json.loads(text)
    except (ValueError,RecursionError):
        data={}
    if not isinstance(data,dict): data={}
    data.setdefault('texto',text)
    try:
        value=compute(op,args,data)
        if len(json.dumps(value,allow_nan=False))>48000: raise ValueError('output')
        return dict(rule=rule,value=value)
    except (KeyError,ValueError,TypeError,IndexError,ArithmeticError,AttributeError,RecursionError):
        return dict(rule=rule,required='JSON con campos y tipos válidos para '+rule)

def compute(op,args,d):
    if op=='draft':return ' '.join(args).format_map(d)
    if op=='need':return [k for k in args if not d.get(k)]
    x=d[args[0]]
    if op=='limit':return dict(length=len(x),excess=max(0,len(x)-int(args[1])))
    if op=='range':return float(args[1])<=float(x)<=float(args[2])
    if op=='ratio':return float(x)/float(d[args[1]])
    if op=='interval':
        span=float(d[args[1]])-float(x)
        return dict(seconds=span,valid=span>0)
    if op=='wrap':
        import textwrap
        return textwrap.wrap(x,width=int(args[1]))
    if op=='translate':
        if not isinstance(x,dict) or any(not isinstance(v,str) or len(v)>120 for v in x.values()):raise TypeError
        return ' '.join(x.get(w,w) for w in d['texto'].split())
    if op=='avoid':return [w for w in x if w.casefold() in d['texto'].casefold()]
    if op=='pairs':return sorted(x.items())
    if op=='rank':return sorted(x,key=lambda k:float(x[k]),reverse=True)
    if op=='links':return re.findall(r'https?://\S+',x)
    if op=='privacy':return len(re.findall(r'\S+@\S+|\b\d{9,}\b',x))
    if op=='secrets':return bool(re.search(r'(?i)bearer\s+|(?:token|password|api_key)\s*[:=]',x))
    if op=='questions':return re.findall(r'[^?\n]+\?',x)
    if op in ('words','tails'):
        w=re.findall(r'\w+',x.casefold())
        return Counter(w if op=='words' else [' '.join(w[i:i+4]) for i in range(len(w)-3)]).most_common(10)
    if not isinstance(x,list):raise TypeError
    if op=='conflict':
        seen={}
        return sorted({k for k,v in x if seen.setdefault(k,v)!=v})
    if op=='order':return sorted(x)
    if op=='new':return sorted(set(x)-set(d[args[1]]))
    if op=='gap':return sorted(set(d[args[1]])-set(x))
    if op=='overlap':return sorted(set(x)&set(d[args[1]]))
    if op=='top':return Counter(x).most_common(5)
    if op in ('duplicates','repeat'):return [(k,n) for k,n in Counter(x).most_common() if n>1]
    v=list(map(float,x))
    if op=='delta':return v[-1]-v[-2]
    if op=='acc':return v[-1]-2*v[-2]+v[-3]
    if op=='drop':return min(enumerate((b-a for a,b in zip(v,v[1:])),1),key=lambda p:p[1])
    if op=='sum':return sum(v)
    if op=='median':return statistics.median(v)
    if op=='mean':return statistics.mean(v)
    if op=='stats':return dict(n=len(v),low=min(v),high=max(v),mean=statistics.mean(v))
    if op=='outlier':
        a,_,b=statistics.quantiles(v,method='inclusive')
        return [i for i,y in enumerate(v) if y<a-1.5*(b-a) or y>b+1.5*(b-a)]
    raise ValueError(op)
