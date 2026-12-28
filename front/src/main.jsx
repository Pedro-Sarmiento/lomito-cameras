import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { VideoRTC } from '/video-rtc.js'
import './style.css'

// go2rtc solo guarda 5 s, y borrar a medias entre dos imágenes completas (hasta 4 s)
// se lleva también lo que se está viendo. Se guardan 10 s más.
if (window.SourceBuffer) {
  const { remove } = SourceBuffer.prototype
  SourceBuffer.prototype.remove = function (desde, hasta) {
    if (hasta - 10 > desde) remove.call(this, desde, hasta - 10)
  }
}

customElements.define('video-camara', class extends VideoRTC {
  oninit() {
    super.oninit()
    this.mode = 'mse,mp4'
    this.video.muted = true
    this.video.controls = false
    // La primera imagen puede llegar a medias: reintenta ya, sin los 15 s de espera.
    // Solo si falla el vídeo; con la cámara caída o mal el código, se mantiene la espera.
    this.video.addEventListener('error', () => { this.connectTS = 0 })
    // go2rtc acelera o frena para ir 1 s por detrás; en grande, menos, para girar viendo.
    const { get, set } = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'playbackRate')
    Object.defineProperty(this.video, 'playbackRate', {
      get,
      set: (retraso) => set.call(this.video, Math.max(0.1, retraso + 1 - this.margen)),
    })
    // Si con ese retraso se para (mala WiFi), se le da más.
    this.video.addEventListener('waiting', () => { this.margen = Math.min(1, this.margen + 0.2) })
    // Nadie la vigila: si la imagen no avanza en 40 s, vuelve a conectar.
    let antes = 0 // tampoco si no ha llegado a empezar
    const vigia = setInterval(() => {
      if (!this.isConnected) {
        // La de batería se quita y se pone todo el día, y VideoRTC se queda apuntado en
        // `document`: sin esto, cada vez se quedarían ocupados los 2 MB de su búfer.
        this.ondata = () => {}
        this.onmessage = {}
        return clearInterval(vigia)
      }
      if (this.video.currentTime === antes) this.ws?.close()
      antes = this.video.currentTime
    }, 40_000)
  }
})

function Video({ id, margen, alVerse, callado }) {
  const ref = useRef()
  const [vivo, setVivo] = useState(false)

  useEffect(() => { ref.current.margen = margen }, [margen])

  useEffect(() => {
    const { video } = ref.current
    const estado = (e) => {
      setVivo(e.type === 'playing')
      if (e.type === 'playing') alVerse?.()
    }
    const eventos = ['playing', 'waiting', 'emptied']
    eventos.forEach((e) => video.addEventListener(e, estado))
    ref.current.src = `/api/ws?src=${id}`
    return () => eventos.forEach((e) => video.removeEventListener(e, estado))
  }, [id])

  return (
    <>
      <video-camara ref={ref} />
      {!vivo && !callado && <span className="aviso" role="status">Conectando…</span>}
    </>
  )
}

// nombre, lado contrario, flecha y flecha contra el tope
const FLECHAS = {
  UP: ['arriba', 'DOWN', 'M6 15l6-6 6 6', 'M5 5h14M6 17l6-6 6 6'],
  LEFT: ['izquierda', 'RIGHT', 'M15 6l-6 6 6 6', 'M5 5v14M17 6l-6 6 6 6'],
  RIGHT: ['derecha', 'LEFT', 'M9 6l6 6-6 6', 'M19 5v14M7 6l6 6-6 6'],
  DOWN: ['abajo', 'UP', 'M6 9l6 6 6-6', 'M5 19h14M6 7l6 6 6-6'],
}

// Responde el JSON, o null si ha fallado.
const enviar = (ruta, body, method = 'POST', headers = {}) =>
  fetch(ruta, {
    method,
    body,
    headers: { 'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)?.[1], ...headers },
  }).then((r) => (r.ok ? r.json() : null)).catch(() => null)

async function enviarJson(ruta, datos, method = 'POST') {
  try {
    const r = await fetch(ruta, {
      method,
      body: datos ? JSON.stringify(datos) : undefined,
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)?.[1],
      },
    })
    const cuerpo = await r.json().catch(() => ({}))
    return { ok: r.ok, datos: cuerpo }
  } catch {
    return { ok: false, datos: { error: 'Sin conexión con el servidor' } }
  }
}

// Pulsar un punto de la imagen lo lleva al centro. Las flechas giran mientras se
// mantienen pulsadas; si el STOP no llega, para el servidor.
function Mando({ id }) {
  const [punto, setPunto] = useState(null)
  const [fallo, setFallo] = useState(false)
  const [topes, setTopes] = useState([])
  const activa = useRef(null)
  const cola = useRef(Promise.resolve())

  function anotar(giros) {
    setTopes((antes) => {
      let ahora = antes
      for (const [lado, tope] of Object.entries(giros)) {
        ahora = ahora.filter((l) => l !== lado && l !== FLECHAS[lado][1])
        if (tope) ahora = [...ahora, lado]
      }
      return ahora
    })
  }

  async function apuntar(e) {
    if (punto || !e.detail) return // con el teclado no hay punto: para eso están las flechas
    const r = e.currentTarget.getBoundingClientRect()
    const x = (e.clientX - r.left) / r.width
    const y = (e.clientY - r.top) / r.height
    setPunto({ left: `${x * 100}%`, top: `${y * 100}%` })
    const giros = await enviar(`/api/centrar/${id}?x=${x.toFixed(3)}&y=${y.toFixed(3)}`)
    setPunto(null)
    setFallo(!giros)
    if (giros) anotar(giros)
  }

  function mandar(hacia, accion) {
    cola.current = cola.current
      .then(() => enviar(`/api/mover/${id}/${hacia}/${accion}`))
      .then((giros) => {
        setFallo((antes) => !giros || (accion === 'STOP' && antes))
        if (giros && (accion === 'START' || giros[hacia])) anotar(giros)
      })
  }
  function empezar(hacia) {
    if (activa.current) return
    activa.current = hacia
    mandar(hacia, 'START')
  }
  function parar() {
    if (!activa.current) return
    mandar(activa.current, 'STOP')
    activa.current = null
  }
  const tecla = (e) => e.key === ' ' || e.key === 'Enter'

  return (
    <>
      <button className="apuntar" tabIndex={-1} aria-label="Centrar en el punto pulsado" onClick={apuntar} />
      {punto && <span className="punto" style={punto} />}
      <div className="flechas" role="group" aria-label="Mover la cámara">
        {Object.entries(FLECHAS).map(([hacia, [nombre, , flecha, contraTope]]) => {
          const tope = topes.includes(hacia)
          return (
            <button
              key={hacia}
              className={tope ? `${hacia} tope` : hacia}
              aria-label={`Mover: ${nombre}${tope ? ' (en el tope)' : ''}`}
              onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); empezar(hacia) }}
              onLostPointerCapture={parar}
              onKeyDown={(e) => { if (tecla(e) && !e.repeat) empezar(hacia) }}
              onKeyUp={parar}
              onBlur={parar}
              onContextMenu={(e) => e.preventDefault()}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d={tope ? contraTope : flecha} /></svg>
            </button>
          )
        })}
        {fallo && <p role="alert">Sin respuesta de la cámara</p>}
      </div>
    </>
  )
}

// Hay que mantenerla pulsada 2 s para que suene; para pararla basta un toque.
function Sirena({ id, sonando, setSonando }) {
  const [cargando, setCargando] = useState(false)
  const [fallo, setFallo] = useState(false)

  async function mandar(accion) {
    const ok = await enviar(`/api/sirena/${id}/${accion}`)
    setFallo(!ok)
    if (ok) setSonando(accion === 'START')
  }

  useEffect(() => {
    if (!cargando) return
    const t = setTimeout(() => { setCargando(false); mandar('START') }, 2000)
    return () => clearTimeout(t)
  }, [cargando])

  const pulsar = () => (sonando ? mandar('STOP') : setCargando(true))
  const soltar = () => setCargando(false)
  const tecla = (e) => e.key === ' ' || e.key === 'Enter'
  const nombre = sonando ? 'Parar la sirena' : 'Sirena: mantén pulsado 2 segundos'

  return (
    <>
      <button
        className={`sirena ${sonando ? 'sonando' : cargando ? 'cargando' : ''}`}
        aria-label={nombre}
        title={nombre}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); pulsar() }}
        onLostPointerCapture={soltar}
        onKeyDown={(e) => { if (tecla(e) && !e.repeat) pulsar() }}
        onKeyUp={soltar}
        onBlur={soltar}
        onContextMenu={(e) => e.preventDefault()}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 18v-5a6 6 0 0 1 12 0v5M4 21h16M12 2v2M3.5 5.5L5 7M20.5 5.5L19 7" />
        </svg>
        <svg className="anillo" viewBox="0 0 36 36" aria-hidden="true"><circle cx="18" cy="18" r="16" pathLength="1" /></svg>
      </button>
      {fallo && <p role="alert">La sirena no responde</p>}
    </>
  )
}

// Graba mientras se mantiene pulsado y entrega el audio al soltar.
function Grabar({ alGrabar, ocupado, nombre, className = '', children }) {
  const [grabando, setGrabando] = useState(false)
  const [fallo, setFallo] = useState(false)
  const pulsado = useRef(false)
  const grabadora = useRef(null)

  async function pulsar() {
    if (ocupado || grabadora.current || pulsado.current) return
    pulsado.current = true
    setFallo(false)
    try {
      const micro = await navigator.mediaDevices.getUserMedia({ audio: true })
      const g = new MediaRecorder(micro)
      const trozos = []
      g.ondataavailable = (e) => trozos.push(e.data)
      g.onstop = () => {
        micro.getTracks().forEach((pista) => pista.stop())
        grabadora.current = null
        setGrabando(false)
        alGrabar(new Blob(trozos, { type: g.mimeType }))
      }
      // Se soltó mientras el navegador pedía permiso: no hay nada que mandar.
      if (!pulsado.current) return micro.getTracks().forEach((pista) => pista.stop())
      grabadora.current = g
      g.start()
      setGrabando(true)
      setTimeout(() => g.state === 'recording' && g.stop(), 50_000) // más no cabe
    } catch {
      pulsado.current = false
      setFallo(true)
    }
  }
  function soltar() {
    pulsado.current = false
    if (grabadora.current?.state === 'recording') grabadora.current.stop()
  }
  const tecla = (e) => e.key === ' ' || e.key === 'Enter'

  return (
    <>
      <button
        type="button"
        className={`${className} ${grabando ? 'grabando' : ocupado ? 'sonando' : ''}`}
        aria-label={nombre}
        title={nombre}
        aria-busy={ocupado}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); pulsar() }}
        onLostPointerCapture={soltar}
        onKeyDown={(e) => { if (tecla(e) && !e.repeat) pulsar() }}
        onKeyUp={soltar}
        onBlur={soltar}
        onContextMenu={(e) => e.preventDefault()}
      >
        {children}
      </button>
      {fallo && <p role="alert">Sin micrófono</p>}
    </>
  )
}
// El navegador solo da el micrófono en localhost o con https.
const hayMicro = Boolean(navigator.mediaDevices?.getUserMedia)

function Hablar({ id }) {
  const [ocupado, setOcupado] = useState(false)
  const [fallo, setFallo] = useState(false)

  async function mandar(audio) {
    setOcupado(true)
    setFallo(!(await enviar(`/api/hablar/${id}`, audio)))
    setOcupado(false)
  }

  return (
    <>
      <Grabar alGrabar={mandar} ocupado={ocupado} className="hablar" nombre={ocupado ? 'Sonando' : 'Hablar: mantén pulsado'}>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3" />
        </svg>
      </Grabar>
      {fallo && <p role="alert">No se ha podido hablar</p>}
    </>
  )
}

const hora = new Intl.DateTimeFormat('es', { weekday: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })

function Panel({ id, nombre, capturar, cerrar }) {
  const [datos, setDatos] = useState(null)
  const [aviso, setAviso] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [foto, setFoto] = useState(null)
  const grabado = useRef(null)

  async function cargar() {
    const r = await fetch(`/api/ajustes/${id}`).catch(() => null)
    if (r?.ok) setDatos(await r.json())
    else setAviso('Sin respuesta de la cámara')
  }
  useEffect(() => { cargar() }, [])

  async function hacer(ruta, body, method) {
    setOcupado(true)
    setAviso('')
    const ok = await enviar(ruta, body, method)
    if (!ok) setAviso('No se ha podido hacer')
    await new Promise((listo) => setTimeout(listo, 1500)) // EZVIZ tarda hasta 1 s en reflejarlo
    await cargar()
    setOcupado(false)
    return ok
  }
  function poner(que, valor) {
    setDatos({ ...datos, [que]: valor })
    hacer(`/api/ajustes/${id}/${que}/${Number(valor)}`)
  }
  const con = (nombre) => `?nombre=${encodeURIComponent(nombre)}`
  const borrar = (que, ruta) => confirm(`¿Borrar «${que}»?`) && hacer(ruta, null, 'DELETE')

  async function guardarVista(e) {
    e.preventDefault()
    const form = e.currentTarget
    const imagen = await capturar()
    if (!imagen) return setAviso('Espera a que se vea la imagen')
    if (await hacer(`/api/posiciones/${id}${con(form.nombre.value)}`, imagen)) form.reset()
  }
  async function guardarMensaje(e) {
    e.preventDefault()
    const form = e.currentTarget
    if (!grabado.current) return setAviso('Graba antes el mensaje')
    if (await hacer(`/api/mensajes${con(form.nombre.value)}`, grabado.current)) {
      grabado.current = null
      form.reset()
    }
  }
  function ponerHorario(e) {
    e.preventDefault()
    const { desde, hasta } = e.currentTarget
    hacer(`/api/horario/${id}?desde=${desde.value}&hasta=${hasta.value}`)
  }

  const interruptor = (que, texto) => (
    <label>
      {texto}
      <input type="checkbox" switch="" role="switch" checked={datos[que]} onChange={(e) => poner(que, e.target.checked)} />
    </label>
  )

  return (
    <aside aria-label={`Ajustes: ${nombre}`}>
      <div className="panel">
        <button className="cerrar" onClick={cerrar}>Cerrar</button>
        {aviso && <p role="alert">{aviso}</p>}
        {!datos ? !aviso && <p role="status">Cargando…</p> : (
          <fieldset disabled={ocupado}>
            {interruptor('foco', 'Foco')}
            {interruptor('seguir', 'Seguir lo que se mueve')}
            <label>
              Visión nocturna
              <select value={datos.vision} onChange={(e) => poner('vision', e.target.value)}>
                <option value="0">Blanco y negro</option>
                <option value="1">Color</option>
                <option value="2">Inteligente</option>
              </select>
            </label>
            {interruptor('detecta', 'Detectar movimiento')}
            <form onSubmit={ponerHorario} key={datos.horario?.join()}>
              <label>De <input type="time" name="desde" required defaultValue={datos.horario?.[0] ?? '22:00'} /></label>
              <label>a <input type="time" name="hasta" required defaultValue={datos.horario?.[1] ?? '07:00'} /></label>
              <button>{datos.horario ? 'Cambiar' : 'Poner horario'}</button>
              {datos.horario && <button type="button" onClick={() => hacer(`/api/horario/${id}`, null, 'DELETE')}>Quitar</button>}
            </form>

            <h3>Posiciones</h3>
            <ul className="fotos">
              {datos.posiciones.map((p) => (
                <li key={p.n}>
                  <button onClick={() => hacer(`/api/posiciones/${id}/${p.n}`)}>
                    {p.foto && <img src={`/api/foto/${p.foto}`} alt="" loading="lazy" />}
                    {p.nombre}
                  </button>
                  <button className="borrar" aria-label={`Borrar ${p.nombre}`} onClick={() => borrar(p.nombre, `/api/posiciones/${id}/${p.n}`)}>×</button>
                </li>
              ))}
            </ul>
            <form onSubmit={guardarVista}>
              <input name="nombre" required maxLength="20" placeholder="Nombre" aria-label="Nombre de la posición" />
              <button>Guardar esta vista</button>
            </form>

            <h3>Mensajes de voz</h3>
            <ul>
              {datos.mensajes.map((m) => (
                <li key={m}>
                  <button onClick={() => hacer(`/api/hablar/${id}${con(m)}`)}>▶ {m}</button>
                  <button className="borrar" aria-label={`Borrar ${m}`} onClick={() => borrar(m, `/api/mensajes${con(m)}`)}>×</button>
                </li>
              ))}
            </ul>
            {hayMicro ? (
              <form onSubmit={guardarMensaje}>
                <Grabar nombre="Grabar: mantén pulsado" alGrabar={(audio) => { grabado.current = audio; setAviso('Grabado. Ponle nombre y guárdalo.') }}>● Grabar</Grabar>
                <input name="nombre" required maxLength="20" placeholder="Nombre" aria-label="Nombre del mensaje" />
                <button>Guardar</button>
              </form>
            ) : <p>Para grabar o hablar, abre la página en el propio Mac o por https.</p>}

            <h3>Movimiento</h3>
            {!datos.avisos.length && <p>Sin avisos</p>}
            <ul className="fotos">
              {datos.avisos.map((a) => (
                <li key={a.foto}>
                  <button onClick={() => setFoto(a)}>
                    <img src={`/api/foto/${a.foto}`} alt="" loading="lazy" />
                    <time dateTime={new Date(a.hora).toISOString()}>{hora.format(a.hora)}</time>
                  </button>
                </li>
              ))}
            </ul>
          </fieldset>
        )}
      </div>
      {foto && (
        <dialog ref={(d) => { if (d && !d.open) d.showModal() }} onClose={() => setFoto(null)} aria-label="Aviso de movimiento">
          <button onClick={(e) => e.currentTarget.closest('dialog').close()}>
            <img src={`/api/foto/${foto.foto}`} alt={`Movimiento, ${hora.format(foto.hora)}`} />
            Cerrar
          </button>
        </dialog>
      )}
    </aside>
  )
}

// La de batería se enciende un rato cada 10 minutos, cuando detecta algo y al ponerla en
// grande. Entre medias se queda la última imagen, con su hora.
const CADA = 10 * 60_000
const REPASO = 30_000
const MOVIMIENTO = 60_000
const EN_GRANDE = 5 * 60_000
const ARRANQUE = 40_000 // tarda unos 10 s en despertar
const REINTENTO = 60_000 // si no ha dado imagen: a veces falla la nube de EZVIZ

function useTurnos({ id, activa, grande, capturar, alDetectar }) {
  const [encendida, setEncendida] = useState(true)
  const [foto, setFoto] = useState(null)
  const [movimiento, setMovimiento] = useState(null)
  const t = useRef({ fin: 0, proximo: 0, rato: 0, seVe: false }).current

  function despertar(rato) {
    if (!encendida) t.seVe = false
    t.rato = Math.max(encendida ? t.rato : 0, rato)
    t.fin = Math.max(encendida ? t.fin : 0, Date.now() + rato + (t.seVe ? 0 : ARRANQUE))
    setEncendida(true)
  }
  // El rato cuenta desde que hay imagen, no desde que se le pide.
  function alVerse() {
    if (t.seVe) return
    t.seVe = true
    t.fin = Date.now() + t.rato
  }
  function dormir() {
    const imagen = capturar()?.toDataURL('image/jpeg', 0.85)
    if (imagen) setFoto({ imagen, hora: Date.now() })
    t.proximo = Date.now() + (t.seVe ? CADA : REINTENTO)
    setEncendida(false)
  }

  useEffect(() => {
    if (!activa) return
    const reloj = setInterval(() => {
      if (document.hidden) return // nadie mira: ni se enciende ni se corta
      if (encendida && Date.now() > t.fin) dormir()
      if (!encendida && Date.now() > t.proximo) despertar(REPASO)
    }, 1000)
    return () => clearInterval(reloj)
  }, [activa, encendida])

  useEffect(() => {
    if (!activa) return
    Object.assign(t, { fin: 0, rato: 0, seVe: false })
    despertar(REPASO)
  }, [activa])

  useEffect(() => {
    if (!activa) return
    if (grande) {
      despertar(EN_GRANDE)
      return
    }
    t.rato = Math.min(t.rato, REPASO)
    if (t.seVe) t.fin = Math.min(t.fin, Date.now() + REPASO)
  }, [grande])

  // Lo detecta la propia cámara, dormida; aquí solo se pregunta a EZVIZ si hay algo nuevo.
  const avisar = useRef()
  avisar.current = (hora, clave) => {
    setMovimiento(hora)
    if (!encendida) setFoto({ imagen: `/api/foto/${clave}`, hora }) // la que hizo al detectarlo
    despertar(MOVIMIENTO)
    alDetectar(id)
  }
  useEffect(() => {
    if (!activa) return
    let ultimo
    const reloj = setInterval(async () => {
      if (document.hidden) return
      const r = await fetch(`/api/movimiento/${id}`).catch(() => null)
      if (!r?.ok) return
      const { hora, foto: clave } = await r.json()
      if (ultimo !== undefined && hora > ultimo) avisar.current(hora, clave)
      ultimo = hora ?? 0
    }, 15_000)
    return () => clearInterval(reloj)
  }, [activa, id])

  return { encendida, foto, movimiento, alVerse, despertar }
}

const reloj = new Intl.DateTimeFormat('es', { hour: '2-digit', minute: '2-digit' })

function Camara({ id, nombre, bateria, mueve, lista, grande, sola, elegir, alDetectar }) {
  const [ajustes, setAjustes] = useState(false)
  useEffect(() => { if (!grande) setAjustes(false) }, [grande])
  const seccion = useRef()

  function capturar(ancho = 1280) {
    const video = seccion.current?.querySelector('video')
    if (!video?.videoWidth) return null
    const lienzo = document.createElement('canvas')
    lienzo.width = ancho
    lienzo.height = (ancho * 9) / 16
    lienzo.getContext('2d').drawImage(video, 0, 0, lienzo.width, lienzo.height)
    return lienzo
  }
  // La vista, en pequeño, para la foto de la posición guardada.
  const miniatura = () => new Promise((listo) => {
    const lienzo = capturar(640)
    lienzo ? lienzo.toBlob(listo, 'image/jpeg') : listo(null)
  })

  // La de batería se puede apagar, y así se queda aunque se recargue la página.
  const [apagada, setApagada] = useState(bateria && localStorage.getItem(`apagada-${id}`) === '1')

  // Si se ha puesto en grande sola, no gasta los 5 minutos de cuando se toca.
  const turnos = useTurnos({ id, activa: bateria && lista && !apagada, grande: grande && !sola, capturar, alDetectar })
  const dormida = bateria && !turnos.encendida
  const { foto, movimiento } = turnos

  // La cámara la corta sola a los 60 s.
  const [sonando, setSonando] = useState(false)
  useEffect(() => {
    if (!sonando) return
    const t = setTimeout(() => setSonando(false), 60_000)
    return () => clearTimeout(t)
  }, [sonando])

  function apagar(si) {
    localStorage.setItem(`apagada-${id}`, si ? '1' : '0')
    setApagada(si)
    if (si && grande) elegir(null)
  }

  return (
    <>
    <section
      ref={seccion}
      aria-label={nombre}
      className={grande ? 'grande' : undefined}
      onPointerDown={bateria && grande && !dormida && !apagada ? () => turnos.despertar(EN_GRANDE) : undefined}
    >
      {!lista ? (
        <span className="aviso">Sin configurar</span>
      ) : apagada ? (
        <button aria-label={`Encender: ${nombre}`} onClick={() => apagar(false)}>Encender</button>
      ) : (
        <>
          {foto && <img className="ultima" src={foto.imagen} alt={`${nombre}, imagen de las ${reloj.format(foto.hora)}`} />}
          {!dormida && <Video id={id} margen={grande ? 0.35 : 1} alVerse={bateria ? turnos.alVerse : undefined} callado={Boolean(foto)} />}
          {dormida && !foto && <span className="aviso">Sin imagen</span>}
          {dormida && grande && <button className="reanudar" onClick={() => turnos.despertar(EN_GRANDE)}>Ver en directo</button>}
          {!grande && <button aria-label={`Poner en grande: ${nombre}`} onClick={() => elegir(id)} />}
          {grande && mueve && !dormida && <Mando id={id} />}
          <div className="iconos">
            {grande && mueve && hayMicro && <Hablar id={id} />}
            {mueve && (grande || sonando) && <Sirena id={id} sonando={sonando} setSonando={setSonando} />}
            {bateria && (
              <button aria-label={`Apagar: ${nombre}`} title="Apagar" onClick={() => apagar(true)}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v9M6.3 6.8a8 8 0 1 0 11.4 0" /></svg>
              </button>
            )}
            {grande && mueve && (
              <button aria-label="Ajustes" title="Ajustes" aria-expanded={ajustes} onClick={() => setAjustes(!ajustes)}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h9M19 7h1M4 17h1M11 17h9M16 4v6M8 14v6" /></svg>
              </button>
            )}
            {grande && (
              <button aria-label="Volver a ver todas" title="Volver" onClick={() => elegir(null)}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
              </button>
            )}
          </div>
        </>
      )}
      <h2>
        {nombre}
        {bateria && lista && !apagada && (dormida ? foto : movimiento) && (
          <small>
            {dormida && `Imagen de las ${reloj.format(foto.hora)}`}
            {dormida && movimiento && ' · '}
            {movimiento && `Movimiento a las ${reloj.format(movimiento)}`}
          </small>
        )}
      </h2>
    </section>
    {grande && ajustes && <Panel id={id} nombre={nombre} capturar={miniatura} cerrar={() => setAjustes(false)} />}
    </>
  )
}

const VACIA = { nombre: '', tipo: 'rtsp', ip: '', code: '', serie: '' }

function GestionCamaras({ camaras, recargar, cerrar }) {
  const [editando, setEditando] = useState(null)
  const [form, setForm] = useState(VACIA)
  const [aviso, setAviso] = useState('')
  const [ocupado, setOcupado] = useState(false)

  function empezarEditar(c) {
    setEditando(c.id)
    setForm({ nombre: c.nombre, tipo: c.tipo || 'rtsp', ip: c.ip || '', code: '', serie: c.serie || '' })
    setAviso('')
  }

  function cancelar() {
    setEditando(null)
    setForm(VACIA)
    setAviso('')
  }

  async function guardar(e) {
    e.preventDefault()
    setOcupado(true)
    setAviso('')
    const ruta = editando ? `/api/camaras/${editando}` : '/api/camaras'
    const metodo = editando ? 'PUT' : 'POST'
    const { ok, datos } = await enviarJson(ruta, form, metodo)
    setOcupado(false)
    if (!ok) return setAviso(datos.error || 'No se pudo guardar la cámara')
    cancelar()
    await recargar()
  }

  async function borrar(c) {
    if (!confirm(`¿Borrar la cámara «${c.nombre}»?`)) return
    setOcupado(true)
    setAviso('')
    const { ok } = await enviarJson(`/api/camaras/${c.id}`, null, 'DELETE')
    setOcupado(false)
    if (!ok) return setAviso('No se pudo borrar la cámara')
    if (editando === c.id) cancelar()
    await recargar()
  }

  const cambiar = (campo) => (e) => setForm({ ...form, [campo]: e.target.value })

  return (
    <dialog
      className="gestion"
      ref={(d) => { if (d && !d.open) d.showModal() }}
      onClose={cerrar}
      aria-label="Gestionar cámaras"
    >
      <div className="panel">
        <div className="cabecera-panel">
          <h3>Cámaras ({camaras.length})</h3>
          <button className="cerrar" onClick={cerrar}>Cerrar</button>
        </div>
        {aviso && <p role="alert">{aviso}</p>}
        <fieldset disabled={ocupado}>
          {camaras.length > 0 && (
            <ul className="lista-camaras">
              {camaras.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => empezarEditar(c)}>
                    <strong>{c.nombre}</strong>
                    <small>{c.tipo === 'nube' ? `Nube EZVIZ · ${c.serie}` : `RTSP · ${c.ip || 'sin IP'}`}</small>
                  </button>
                  <button type="button" className="borrar" aria-label={`Borrar ${c.nombre}`} onClick={() => borrar(c)}>×</button>
                </li>
              ))}
            </ul>
          )}

          <h3>{editando ? 'Editar cámara' : 'Añadir cámara'}</h3>
          <form className="form-camara" onSubmit={guardar}>
            <label>
              Nombre
              <input required maxLength="40" placeholder="Ej. Jardín" value={form.nombre} onChange={cambiar('nombre')} />
            </label>
            <label>
              Conexión
              <select value={form.tipo} onChange={cambiar('tipo')}>
                <option value="rtsp">Red local (RTSP)</option>
                <option value="nube">Batería / Nube EZVIZ</option>
              </select>
            </label>
            {form.tipo === 'rtsp' && (
              <label>
                IP local
                <input required placeholder="192.168.0.50" value={form.ip} onChange={cambiar('ip')} />
              </label>
            )}
            <label>
              Código de verificación
              <input
                type="password"
                autoComplete="off"
                required={form.tipo === 'rtsp' && !editando}
                placeholder={editando ? 'Dejar vacío para mantener' : form.tipo === 'nube' ? 'Solo si usa cifrado' : 'Código de la pegatina'}
                value={form.code}
                onChange={cambiar('code')}
              />
            </label>
            <label>
              Número de serie EZVIZ
              <input
                required={form.tipo === 'nube'}
                placeholder={form.tipo === 'nube' ? 'Obligatorio (pegatina)' : 'Opcional (para girar/sirena/ajustes)'}
                value={form.serie}
                onChange={cambiar('serie')}
              />
            </label>
            <div className="botones-form">
              <button type="submit">{editando ? 'Guardar cambios' : 'Añadir cámara'}</button>
              {editando && <button type="button" onClick={cancelar}>Cancelar</button>}
            </div>
          </form>
        </fieldset>
      </div>
    </dialog>
  )
}

function pantallaCompleta() {
  if (document.fullscreenElement) document.exitFullscreen()
  else document.documentElement.requestFullscreen()
}

// El nombre del script cambia con cada versión: si la portada ya no lo pide, hay otra.
async function actualizarPagina() {
  const r = await fetch('/', { cache: 'no-store' })
  if (!r.ok || (await r.text()).includes(new URL(import.meta.url).pathname)) return
  if (!document.querySelector('dialog, aside')) location.reload() // no a mitad de un ajuste
}

function columnas(n) {
  if (n <= 1) return 1
  if (n <= 4) return 2
  if (n <= 9) return 3
  return 4
}

// En pantalla ancha, pone en grande la cámara en la que hay alguien y la quita cuando se va.
// Lo elegido a mano no se mueve hasta que pasan 5 minutos sin tocar nada.
function useFoco() {
  const [foco, setFoco] = useState({ id: null, sola: false })
  const s = useRef({ tocado: 0, avisos: {}, presentes: [], cerradas: [] }).current

  useEffect(() => {
    const ancha = matchMedia('(min-width: 40rem)')
    const tocar = () => {
      s.tocado = Date.now()
      setFoco((f) => (f.sola ? { ...f, sola: false } : f))
    }
    async function mirar() {
      if (document.hidden || !ancha.matches) return
      const r = await fetch('/api/personas').catch(() => null)
      if (!r?.ok) return
      const conAviso = Object.keys(s.avisos).filter((id) => Date.now() < s.avisos[id])
      s.presentes = [...conAviso, ...(await r.json())]
      s.cerradas = s.cerradas.filter((id) => s.presentes.includes(id))
      if (document.querySelector('dialog, aside')) return // no a mitad de un ajuste
      const id = s.presentes.find((p) => !s.cerradas.includes(p))
      setFoco((f) => {
        if (f.id && !f.sola && Date.now() - s.tocado < EN_GRANDE) return f
        if (!id) return f.sola ? { id: null, sola: false } : f
        return f.sola && f.id === id ? f : { id, sola: true }
      })
    }
    let t
    const vuelta = () => mirar().catch(() => {}).finally(() => { t = setTimeout(vuelta, 2000) })
    vuelta()
    addEventListener('pointerdown', tocar)
    addEventListener('keydown', tocar)
    return () => {
      clearTimeout(t)
      removeEventListener('pointerdown', tocar)
      removeEventListener('keydown', tocar)
    }
  }, [])

  return {
    foco,
    elegir(id) {
      if (!id) s.cerradas = s.presentes // si se cierra a mano, no vuelve hasta que esa persona se vaya
      setFoco({ id, sola: false })
    },
    alDetectar(id) { s.avisos[id] = Date.now() + MOVIMIENTO },
  }
}

function App() {
  const [camaras, setCamaras] = useState(null)
  const [error, setError] = useState(false)
  const { foco, elegir, alDetectar } = useFoco()
  const [gestion, setGestion] = useState(false)

  async function recargar() {
    const r = await fetch('/api/camaras')
    if (r.status === 401) return location.assign('/login/')
    if (!r.ok) throw new Error(r.status)
    setCamaras(await r.json())
    setError(false)
  }

  // La pantalla fija nadie la recarga: se entera sola de cámaras y versiones nuevas.
  useEffect(() => {
    let t
    async function cargar() {
      let espera = 30_000
      try {
        await recargar()
        await actualizarPagina()
      } catch {
        setError(true)
        espera = 5000
      }
      t = setTimeout(cargar, espera)
    }
    cargar()
    return () => clearTimeout(t)
  }, [])

  // Con las cámaras ya puestas, un corte no las quita: cada vídeo reconecta solo.
  if (camaras === null) return error ? <p role="alert">Sin conexión</p> : <p role="status">Cargando…</p>

  const cols = columnas(camaras.length)
  const grande = camaras.some((c) => c.id === foco.id) // puede que la hayan borrado
  const clase = grande ? 'mosaico foco' : `mosaico cols-${cols}`

  return (
    <>
      {camaras.length === 0 ? (
        <div className="vacio">
          <p>No hay ninguna cámara configurada todavía.</p>
          <button onClick={() => setGestion(true)}>Añadir primera cámara</button>
        </div>
      ) : (
        <div className={clase} style={{ '--cols': cols }}>
          {camaras.map((c) => (
            // Si le cambian la conexión, se monta de nuevo para reconectar.
            <Camara
              key={[c.id, c.tipo, c.ip, c.serie].join()}
              {...c}
              grande={c.id === foco.id}
              sola={foco.sola}
              elegir={elegir}
              alDetectar={alDetectar}
            />
          ))}
        </div>
      )}
      <div className="acciones">
        <button aria-label="Gestionar cámaras" title="Gestionar cámaras" onClick={() => setGestion(true)}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M12 5v14M5 12h14" />
          </svg>
        </button>
        {/* El iPhone no lo permite: allí no sale. */}
        {document.fullscreenEnabled && (
          <button aria-label="Pantalla completa" title="Pantalla completa" onClick={pantallaCompleta}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" />
            </svg>
          </button>
        )}
      </div>
      {gestion && <GestionCamaras camaras={camaras} recargar={recargar} cerrar={() => setGestion(false)} />}
    </>
  )
}

createRoot(document.getElementById('root')).render(<App />)
