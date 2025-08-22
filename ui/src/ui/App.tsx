import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Stage, Layer, Image as KImage, Group, Label, Tag, Text as KText, Rect, Transformer } from 'react-konva'
import WebFont from 'webfontloader'

type TemplateFonts = {
  body: { size: number; align: 'left' | 'center' | 'right'; font?: string }
}
type TemplateLayout = {
  body: { bottom_margin?: number; line_spacing?: number; wrap_width?: number }
}
type Template = {
  canvas: { width: number; height: number }
  fonts: TemplateFonts
  layout: TemplateLayout
  text_bg?: { enabled?: boolean; pad?: { x: number; y: number } }
}

type Slide = {
  bg?: string
  text?: { body?: string }
  text_override?: { body?: { x?: number; y?: number; w?: number } }
}

type Data = {
  template_id: string
  project: { width: number; height: number }
  slides: Slide[]
}

function normalizeSrc(src?: string) {
  if (!src) return undefined
  if (/^https?:\/\//i.test(src)) return src
  if (src.startsWith('/')) return src
  // 개발 편의: JSON에 'assets/...'면 ui/public/assets/에 두고 '/assets/...'로 해석
  if (src.startsWith('assets/')) return '/' + src
  return src
}

function useImage(src?: string) {
  const [img, setImg] = useState<HTMLImageElement | null>(null)
  useEffect(() => {
    const s = normalizeSrc(src)
    if (!s) return setImg(null)
    const i = new Image()
    i.onload = () => setImg(i)
    i.onerror = () => setImg(null)
    i.crossOrigin = 'anonymous'
    i.src = s
  }, [src])
  return img
}

function wrapLines(ctx: CanvasRenderingContext2D, text: string, maxWidth: number) {
  // \n 을 강제 줄바꿈으로 존중
  const paragraphs = text.split(/\r?\n/)
  const out: string[] = []
  for (const para of paragraphs) {
    if (para.trim() === '') { out.push(''); continue }
    const words = para.split(/\s+/)
    let line = ''
    for (const w of words) {
      const t = line ? line + ' ' + w : w
      if (ctx.measureText(t).width <= maxWidth) line = t
      else { if (line) out.push(line); line = w }
    }
    if (line) out.push(line)
  }
  return out
}

type Mode = 'none' | 'moveText' | 'resizeText' | 'moveBG'

export default function App() {
  const [jsonText, setJsonText] = useState<string>('')
  const [data, setData] = useState<Data | null>(null)
  const [slideIdx, setSlideIdx] = useState(0)
  const stageRef = useRef<any>(null)
  const [scale, setScale] = useState(0.6)
  const [mode, setMode] = useState<Mode>('none')
  const textRef = useRef<any>(null)

  const slide = data?.slides[slideIdx]
  const bgImg = useImage(slide?.bg)
  const [fontReady, setFontReady] = useState(false)
  const [tpl, setTpl] = useState<any>(() => (window as any).TEMPLATES?.company_v1)
  const [isRendering, setIsRendering] = useState(false)
  const [renderNote, setRenderNote] = useState<string>('')
  const [lastLogs, setLastLogs] = useState<string>('')
  const [showLogs, setShowLogs] = useState<boolean>(false)
  const progressTimer = useRef<any>(null)
  const [progressPct, setProgressPct] = useState<number>(0)

  useEffect(() => {
    WebFont.load({
      custom: { families: ['Noto Sans KR'] },
      active: () => setFontReady(true),
      inactive: () => setFontReady(true),
    })
  }, [])

  // 측정을 위한 캔버스 컨텍스트
  const measureCtx = useMemo(() => {
    const c = document.createElement('canvas')
    return c.getContext('2d')!
  }, [])

  const onLoad = () => {
    try {
      const obj = JSON.parse(jsonText)
      setData(obj)
      setSlideIdx(0)
    } catch (e) {
      alert('Invalid JSON')
    }
  }

  async function onRender() {
    try {
      if (!data) return alert('먼저 JSON을 Apply 하세요')
      setIsRendering(true)
      setRenderNote('Rendering...')
      const res = await fetch('/api/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          data,
          options: {
            outPath: 'output_gui.mp4',
            templateId: data.template_id,
            encoder: 'h264_nvenc',
            preset: 'p4',
            bitrate: '8M',
            threads: 8,
            concat: 'chain',
            xfade: 0.0,
            ffmpegXfade: false,
            noAudio: false,
          },
        }),
      })
      const text = await res.text()
      let j: any = null
      try { j = JSON.parse(text) } catch { /* 서버에서 비JSON 로그가 올 경우 대비 */ }
      if (!j) {
        console.error(text)
        alert('Render 실패: 서버 응답이 비정상입니다')
        setIsRendering(false)
        setLastLogs(text || '')
        setShowLogs(true)
        return
      }
      if (!j.ok) {
        console.error(j)
        alert('Render 실패:\n' + (j.error || j.logs || 'unknown'))
        setIsRendering(false)
        setLastLogs(String(j.logs || j.error || ''))
        setShowLogs(true)
      } else {
        alert('Render 완료: ' + j.outPath)
        setIsRendering(false)
        setLastLogs(String(j.logs || ''))
      }
    } catch (err) {
      console.error(err)
      alert('Render 호출 에러: ' + (err as any)?.message)
      setIsRendering(false)
    }
  }

  // Konva 이벤트 핸들러
  const onTextDragEnd = (e: any, t: Template) => {
    if (!data) return
    const pos = e.target.position()
    setData(prev => {
      if (!prev) return prev
      const next = { ...prev }
      const slide = { ...next.slides[slideIdx] }
      const to = { ...(slide.text_override?.body || {}) }
      to.x = Math.round(pos.x)
      to.y = Math.round(pos.y)
      slide.text_override = { ...(slide.text_override || {}), body: to }
      next.slides = [
        ...next.slides.slice(0, slideIdx),
        slide,
        ...next.slides.slice(slideIdx + 1),
      ]
      setJsonText(JSON.stringify(next, null, 2))
      return next
    })
  }

  const onTextTransformEnd = () => {
    if (!data || !textRef.current) return
    const node = textRef.current
    const newWidth = Math.max(100, node.width() * node.scaleX())
    node.scaleX(1)
    setData(prev => {
      if (!prev) return prev
      const next = { ...prev }
      const slide = { ...next.slides[slideIdx] }
      const to = { ...(slide.text_override?.body || {}) }
      to.w = Math.round(newWidth)
      slide.text_override = { ...(slide.text_override || {}), body: to }
      next.slides = [
        ...next.slides.slice(0, slideIdx),
        slide,
        ...next.slides.slice(slideIdx + 1),
      ]
      setJsonText(JSON.stringify(next, null, 2))
      return next
    })
  }

  const onBgDragEnd = (e: any) => {
    if (!data) return
    const node = e.target
    const off = { x: Math.round(node.x()), y: Math.round(node.y()) }
    setData(prev => {
      if (!prev) return prev
      const next = { ...prev }
      const slide = { ...next.slides[slideIdx] } as any
      slide.bg_offset = off
      ;(next.slides as any) = [
        ...next.slides.slice(0, slideIdx),
        slide,
        ...next.slides.slice(slideIdx + 1),
      ]
      setJsonText(JSON.stringify(next, null, 2))
      return next
    })
  }

  return (
    <div style={{ display: 'flex', height: '100vh' }}>
      <style>{`
        @keyframes pb { from { transform: translateX(-50%);} to { transform: translateX(0%);} }
        .progress-bar-stripe { background-size: 40px 6px; }
      `}</style>
      <div style={{ width: 380, padding: 12, boxSizing: 'border-box', overflow: 'auto' }}>
        <h3>Load JSON</h3>
        <textarea style={{ width: '100%', height: 160 }} value={jsonText} onChange={e => setJsonText(e.target.value)} />
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          <button onClick={onLoad}>Apply</button>
          <button onClick={() => setScale(s => Math.max(0.1, s - 0.1))}>-</button>
          <button onClick={() => setScale(s => s + 0.1)}>+</button>
          <button onClick={async () => {
            // 폴링 시작
            if (!progressTimer.current) {
              progressTimer.current = setInterval(async () => {
                try {
                  const r = await fetch('/api/progress')
                  const j = await r.json()
                  if (j?.running) setProgressPct(j.pct || 0)
                  else setProgressPct(j?.pct || 0)
                  if (!j?.running && progressTimer.current) { clearInterval(progressTimer.current); progressTimer.current = null }
                } catch {}
              }, 500)
            }
            await onRender()
          }} disabled={isRendering}>Render</button>
        </div>
        {/* Template editor */}
        <div style={{ marginTop: 12, borderTop: '1px solid #333', paddingTop: 8 }}>
          <h4>Template (Preview + Render)</h4>
          <div style={{ display: 'grid', gridTemplateColumns: '110px 1fr', gap: 6 }}>
            <label>Body Size</label>
            <input type="number" value={tpl?.fonts?.body?.size ?? 42} onChange={e => {
              const v = Math.max(10, parseInt(e.target.value || '42', 10))
              setTpl((prev: any) => ({
                ...prev,
                fonts: { ...prev.fonts, body: { ...prev.fonts.body, size: v } },
              }))
            }} />
            <label>Body Align</label>
            <select value={tpl?.fonts?.body?.align ?? 'center'} onChange={e => {
              const v = e.target.value as any
              setTpl((prev: any) => ({ ...prev, fonts: { ...prev.fonts, body: { ...prev.fonts.body, align: v } } }))
            }}>
              <option value="left">left</option>
              <option value="center">center</option>
              <option value="right">right</option>
            </select>
            <label>Body Color</label>
            <input type="text" value={tpl?.fonts?.body?.color ?? 'white'} onChange={e => {
              const v = e.target.value
              setTpl((prev: any) => ({ ...prev, fonts: { ...prev.fonts, body: { ...prev.fonts.body, color: v } } }))
            }} />
            <label>TextBG Enabled</label>
            <input type="checkbox" checked={!!tpl?.text_bg?.enabled} onChange={e => {
              const v = e.target.checked
              setTpl((prev: any) => ({ ...prev, text_bg: { ...prev.text_bg, enabled: v } }))
            }} />
            <label>TextBG Color</label>
            <input type="text" value={tpl?.text_bg?.color ?? 'black'} onChange={e => {
              const v = e.target.value
              setTpl((prev: any) => ({ ...prev, text_bg: { ...prev.text_bg, color: v } }))
            }} />
            <label>TextBG Opacity</label>
            <input type="number" step={0.05} min={0} max={1} value={tpl?.text_bg?.opacity ?? 0.55} onChange={e => {
              const v = Math.max(0, Math.min(1, parseFloat(e.target.value || '0.55')))
              setTpl((prev: any) => ({ ...prev, text_bg: { ...prev.text_bg, opacity: v } }))
            }} />
            <label>Pad X</label>
            <input type="number" value={tpl?.text_bg?.pad?.x ?? 28} onChange={e => {
              const v = parseInt(e.target.value || '28', 10)
              setTpl((prev: any) => ({ ...prev, text_bg: { ...prev.text_bg, pad: { ...prev.text_bg?.pad, x: v } } }))
            }} />
            <label>Pad Y</label>
            <input type="number" value={tpl?.text_bg?.pad?.y ?? 16} onChange={e => {
              const v = parseInt(e.target.value || '16', 10)
              setTpl((prev: any) => ({ ...prev, text_bg: { ...prev.text_bg, pad: { ...prev.text_bg?.pad, y: v } } }))
            }} />
          </div>
          <div style={{ marginTop: 6, display: 'flex', gap: 8 }}>
            <button onClick={() => {
              // 미리보기 템플릿 교체
              ;(window as any).TEMPLATES = { ...(window as any).TEMPLATES, [data?.template_id || 'company_v1']: tpl }
              alert('미리보기 템플릿 적용 완료')
            }}>Apply to Preview</button>
            <button disabled={isRendering} onClick={async () => {
              // 서버로 템플릿 오버라이드 포함 렌더 요청
              if (!data) return alert('먼저 JSON을 Apply 하세요')
              setIsRendering(true)
              setRenderNote('Rendering with template...')
              const payload = {
                data,
                options: {
                  outPath: 'output_gui.mp4',
                  templateId: data.template_id,
                  encoder: 'h264_nvenc', preset: 'p4', bitrate: '8M', threads: 8,
                  concat: 'compose', xfade: 0.0, ffmpegXfade: false, noAudio: false,
                },
                templateOverride: tpl,
              }
              const res = await fetch('/api/render', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
              const txt = await res.text()
              let j: any = null
              try { j = JSON.parse(txt) } catch {}
              if (!j?.ok) {
                console.error(txt);
                alert('Render 실패: ' + (j?.error || '응답 오류'))
                setLastLogs(String(j?.logs || j?.error || txt || ''))
                setShowLogs(true)
              } else {
                alert('Render 완료: ' + j.outPath)
                setLastLogs(String(j?.logs || ''))
              }
              setIsRendering(false)
            }}>Render with Template</button>
          </div>
        </div>
        {data && (
          <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
            <button onClick={() => setMode(mode === 'moveText' ? 'none' : 'moveText')} style={{ background: mode === 'moveText' ? '#444' : undefined }}>Move Text</button>
            <button onClick={() => setMode(mode === 'resizeText' ? 'none' : 'resizeText')} style={{ background: mode === 'resizeText' ? '#444' : undefined }}>Resize Text</button>
            <button onClick={() => setMode(mode === 'moveBG' ? 'none' : 'moveBG')} style={{ background: mode === 'moveBG' ? '#444' : undefined }}>Move BG</button>
            <span style={{ fontSize: 12, color: '#888', alignSelf: 'center' }}>현재 모드: {mode}</span>
          </div>
        )}
        {data && (
          <div style={{ marginTop: 12 }}>
            <div>Slides: {data.slides.length}</div>
            <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
              <button disabled={slideIdx === 0} onClick={() => setSlideIdx(i => Math.max(0, i - 1))}>Prev</button>
              <button disabled={slideIdx >= data.slides.length - 1} onClick={() => setSlideIdx(i => Math.min(data.slides.length - 1, i + 1))}>Next</button>
            </div>
            {/* Body text editor */}
            <div style={{ marginTop: 10 }}>
              <div style={{ fontSize: 12, color: '#aaa' }}>Body Text</div>
              <textarea
                style={{ width: '100%', height: 120 }}
                value={(data.slides[slideIdx].text?.body) ?? ''}
                onChange={(e) => {
                  const val = e.target.value
                  setData(prev => {
                    if (!prev) return prev
                    const next = { ...prev }
                    const slide = { ...next.slides[slideIdx] }
                    const text = { ...(slide.text || {}) }
                    text.body = val
                    slide.text = text
                    next.slides = [
                      ...next.slides.slice(0, slideIdx),
                      slide,
                      ...next.slides.slice(slideIdx + 1),
                    ]
                    setJsonText(JSON.stringify(next, null, 2))
                    return next
                  })
                }}
                placeholder={"여기에 본문 텍스트를 입력하세요. 줄바꿈은 Enter로 입력됩니다."}
              />
            </div>
            {/* Duration editor */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10 }}>
              <span style={{ width: 80 }}>Duration</span>
              <button onClick={() => {
                setData(prev => {
                  if (!prev) return prev
                  const next = { ...prev }
                  const slide = { ...next.slides[slideIdx] }
                  const cur = typeof (slide as any).duration === 'number' ? (slide as any).duration : 5
                  ;(slide as any).duration = Math.max(0.1, +(cur - 0.5).toFixed(1))
                  next.slides = [
                    ...next.slides.slice(0, slideIdx),
                    slide,
                    ...next.slides.slice(slideIdx + 1),
                  ]
                  setJsonText(JSON.stringify(next, null, 2))
                  return next
                })
              }}>-0.5</button>
              <input
                type="number"
                step={0.1}
                min={0.1}
                value={(() => {
                  const v = (data.slides[slideIdx] as any)?.duration
                  return typeof v === 'number' ? v : 5
                })()}
                onChange={e => {
                  const val = parseFloat(e.target.value)
                  if (Number.isNaN(val)) return
                  setData(prev => {
                    if (!prev) return prev
                    const next = { ...prev }
                    const slide = { ...next.slides[slideIdx] }
                    ;(slide as any).duration = Math.max(0.1, +val.toFixed(1))
                    next.slides = [
                      ...next.slides.slice(0, slideIdx),
                      slide,
                      ...next.slides.slice(slideIdx + 1),
                    ]
                    setJsonText(JSON.stringify(next, null, 2))
                    return next
                  })
                }}
                style={{ width: 90 }}
              />
              <button onClick={() => {
                setData(prev => {
                  if (!prev) return prev
                  const next = { ...prev }
                  const slide = { ...next.slides[slideIdx] }
                  const cur = typeof (slide as any).duration === 'number' ? (slide as any).duration : 5
                  ;(slide as any).duration = Math.max(0.1, +(cur + 0.5).toFixed(1))
                  next.slides = [
                    ...next.slides.slice(0, slideIdx),
                    slide,
                    ...next.slides.slice(slideIdx + 1),
                  ]
                  setJsonText(JSON.stringify(next, null, 2))
                  return next
                })
              }}>+0.5</button>
              <span style={{ fontSize: 12, color: '#888' }}>sec</span>
            </div>
            <div style={{ marginTop: 8 }}>
              <div style={{ fontSize: 12, color: '#aaa' }}>Live JSON</div>
              <textarea style={{ width: '100%', height: 220 }} value={JSON.stringify(data, null, 2)} readOnly />
            </div>
          </div>
        )}
      </div>
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#111' }}>
        {isRendering && (
          <div style={{ position: 'fixed', left: 12, bottom: 12, right: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
            <div style={{ height: 6, background: '#333', flex: 1, borderRadius: 4, overflow: 'hidden' }}>
              <div className="progress-bar-stripe" style={{ width: `${Math.max(2, progressPct)}%`, height: '100%', background: 'linear-gradient(90deg,#4ade80,#22d3ee)' }} />
            </div>
            <span style={{ color: '#aaa', fontSize: 12 }}>{renderNote} {progressPct}%</span>
          </div>
        )}
        {data && (
          (() => {
            const t: Template = (window as any).TEMPLATES?.[data.template_id] ?? {
              canvas: data.project,
              fonts: { body: { size: 42, align: 'center' } },
              layout: { body: { bottom_margin: 80, line_spacing: 8, wrap_width: 36 } },
            }
            const cw = t.canvas.width
            const ch = t.canvas.height
            const to = slide?.text_override?.body || {}
            const wrapW = Math.round(to.w ?? cw * 0.8)
            // measure lines for bottom alignment
            const body = slide?.text?.body ?? ''
            measureCtx.font = `${t.fonts.body.size}px Noto Sans KR, sans-serif`
            const tmpCanvasCtx = measureCtx
            const tmp: any = {
              measureText: (s: string) => tmpCanvasCtx.measureText(s),
            }
            const lines = wrapLines(tmp as any, body, wrapW)
            const lineH = Math.round(t.fonts.body.size * 1.25)
            const spacing = Math.round(t.layout.body.line_spacing ?? 8)
            const textH = lines.length * lineH + Math.max(0, lines.length - 1) * spacing
            let tx = Math.round((cw - wrapW) / 2)
            let ty = Math.round(ch - (t.layout.body.bottom_margin ?? 80) - textH)
            if (to.x !== undefined) tx = to.x
            if (to.y !== undefined) ty = to.y
            const tdef = (window as any).TEMPLATES?.[data.template_id] || {}
            const pad = tdef?.text_bg?.pad || { x: 28, y: 16 }
            const opacity = tdef?.text_bg?.opacity ?? 0.55
            // CSS 색상 문자열 또는 rgb 튜플 모두 허용
            const bgColor = tdef?.text_bg?.color ?? 'rgba(0,0,0,1)'
            const textColor = tdef?.fonts?.body?.color ?? '#ffffff'

            // bg image sizing
            let bgNode: any = null
            if (bgImg) {
              const iw = bgImg.width, ih = bgImg.height
              const s = Math.max(cw / iw, ch / ih)
              const dw = Math.round(iw * s), dh = Math.round(ih * s)
              const off = (slide as any)?.bg_offset || { x: 0, y: 0 }
              const dx = Math.round((cw - dw) / 2 + (off.x || 0))
              const dy = Math.round((ch - dh) / 2 + (off.y || 0))
              bgNode = (
                <Group draggable={mode === 'moveBG'} x={dx} y={dy} onDragEnd={onBgDragEnd}>
                  <KImage image={bgImg} x={0} y={0} width={dw} height={dh} />
                </Group>
              )
            }

            return (
              <Stage ref={stageRef} width={Math.round(cw * scale)} height={Math.round(ch * scale)}>
                <Layer scaleX={scale} scaleY={scale}>
                  {bgNode}
                  <Label
                    x={tx}
                    y={ty}
                    draggable={mode === 'moveText'}
                    onDragEnd={(e) => onTextDragEnd(e, t)}
                  >
                    <Tag fill={bgColor} opacity={opacity} cornerRadius={4} />
                    <KText
                      ref={textRef}
                      text={body}
                      width={wrapW}
                      align={t.fonts.body.align}
                      lineHeight={1.0 + (spacing / Math.max(1, t.fonts.body.size))}
                      fontSize={t.fonts.body.size}
                      fontFamily={'Noto Sans KR, sans-serif'}
                      fill={textColor}
                    />
                  </Label>
                  {mode === 'resizeText' && textRef.current && (
                    <Transformer
                      nodes={[textRef.current]}
                      rotateEnabled={false}
                      enabledAnchors={['middle-right']}
                      boundBoxFunc={(oldBox, newBox) => ({ ...oldBox, width: Math.max(100, newBox.width) })}
                      onTransformEnd={onTextTransformEnd}
                    />
                  )}
                </Layer>
              </Stage>
            )
          })()
        )}
      </div>
      {/* Logs Panel */}
      {lastLogs && (
        <div style={{ position: 'fixed', right: 12, top: 12, width: 520, maxWidth: 'calc(100vw - 24px)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
            <strong style={{ color: '#ddd' }}>Logs</strong>
            <div style={{ display: 'flex', gap: 6 }}>
              <button onClick={() => { navigator.clipboard.writeText(lastLogs) }}>Copy</button>
              <button onClick={() => setShowLogs(s => !s)}>{showLogs ? 'Hide' : 'Show'}</button>
              <button onClick={() => { setLastLogs(''); setShowLogs(false) }}>Clear</button>
            </div>
          </div>
          {showLogs && (
            <textarea readOnly value={lastLogs} style={{ width: '100%', height: 220, background: '#0b0b0b', color: '#cbd5e1', border: '1px solid #333', padding: 8, fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', fontSize: 12 }} />
          )}
        </div>
      )}
    </div>
  )
}


