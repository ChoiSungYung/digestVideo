import { defineConfig } from 'vite'
import type { Plugin } from 'vite'
import path from 'path'
import fs from 'fs'
import { spawn } from 'child_process'

function apiPlugin(): Plugin {
  // 간단한 프로그레스 상태 공유
  let lastProgress: { running: boolean; pct: number; note: string; logs: string } = {
    running: false,
    pct: 0,
    note: '',
    logs: '',
  }
  return {
    name: 'digestmovie-api',
    configureServer(server) {
      // 진행률 폴링 엔드포인트
      server.middlewares.use('/api/progress', (_req, res) => {
        res.setHeader('Content-Type', 'application/json')
        res.end(JSON.stringify({ running: lastProgress.running, pct: lastProgress.pct, note: lastProgress.note }))
      })
      server.middlewares.use('/api/render', async (req, res) => {
        if (req.method !== 'POST') {
          res.statusCode = 405
          res.end('Method Not Allowed')
          return
        }
        try {
          const chunks: Buffer[] = []
          await new Promise<void>((resolve, reject) => {
            req.on('data', (c) => chunks.push(Buffer.from(c)))
            req.on('end', () => resolve())
            req.on('error', reject)
          })
          const bodyStr = Buffer.concat(chunks).toString('utf-8')
          const payload = JSON.parse(bodyStr || '{}') as {
            data: any,
            options: {
              outPath?: string,
              templateId?: string,
              encoder?: string,
              preset?: string,
              bitrate?: string,
              threads?: number,
              concat?: string,
              xfade?: number | null,
              ffmpegXfade?: boolean,
              noAudio?: boolean,
            }
          }

          // __dirname은 ESM에서 없으므로, dev 서버의 CWD(ui) 기준 상위로 프로젝트 루트를 계산
          const projectRoot = path.resolve(process.cwd(), '..')
          const jsonPath = path.join(projectRoot, 'out.filled.gui.tmp.json')
          const templateOverridePath = path.join(projectRoot, 'ui', 'template.override.json')
          const outPath = path.join(projectRoot, payload?.options?.outPath || 'output.mp4')
          const templateId = payload?.options?.templateId || payload?.data?.template_id || 'company_v1'

          // '/assets/...' 를 실제 파일 경로(ui/public/assets/...)로 매핑
          function mapAsset(p?: string) {
            if (!p || typeof p !== 'string') return p
            if (p.startsWith('/assets/')) return path.join(projectRoot, 'ui', 'public', p.replace(/^\//, ''))
            if (p.startsWith('assets/')) return path.join(projectRoot, 'ui', 'public', p)
            return p
          }
          const dataFixed = JSON.parse(JSON.stringify(payload.data || {}))
          if (dataFixed && Array.isArray(dataFixed.slides)) {
            for (const s of dataFixed.slides) {
              if (s && typeof s.bg === 'string') s.bg = mapAsset(s.bg)
              if (s && s.bind && typeof s.bind === 'object') {
                for (const k of Object.keys(s.bind)) {
                  if (typeof s.bind[k] === 'string') s.bind[k] = mapAsset(s.bind[k])
                }
              }
            }
          }
          fs.writeFileSync(jsonPath, JSON.stringify(dataFixed, null, 2), 'utf-8')

          const venvPy = path.join(projectRoot, '.venv', 'Scripts', 'python.exe')
          const pythonExe = fs.existsSync(venvPy) ? venvPy : 'python'

          const args: string[] = [
            '-m', 'src.render',
            '--json', jsonPath,
            '--out', outPath,
            '--template', templateId,
          ]
          if (payload?.options?.encoder) args.push('--encoder', String(payload.options.encoder))
          if (payload?.options?.preset) args.push('--preset', String(payload.options.preset))
          if (payload?.options?.bitrate) args.push('--bitrate', String(payload.options.bitrate))
          if (typeof payload?.options?.threads === 'number') args.push('--threads', String(payload.options.threads))
          if (payload?.options?.concat) args.push('--concat', String(payload.options.concat))
          if (typeof payload?.options?.xfade === 'number') args.push('--xfade', String(payload.options.xfade))
          if (payload?.options?.ffmpegXfade) args.push('--ffmpeg-xfade')
          if (payload?.options?.noAudio) args.push('--no-audio')
          // 텍스트 엔진: PIL 기반 (한글 안정, 잘림/색 보정)
          args.push('--text-engine', 'pil')

          // 템플릿 오버라이드 파일이 있으면 전달
          try {
            if (payload?.options && (payload as any).templateOverride) {
              fs.writeFileSync(templateOverridePath, JSON.stringify((payload as any).templateOverride, null, 2), 'utf-8')
            }
          } catch {}
          if (fs.existsSync(templateOverridePath)) {
            args.push('--template-json', templateOverridePath)
          }

          const child = spawn(pythonExe, args, { cwd: projectRoot })
          lastProgress = { running: true, pct: 0, note: 'start', logs: '' }
          const onChunk = (buf: Buffer) => {
            const s = buf.toString()
            lastProgress.logs = (lastProgress.logs + s).slice(-8000)
            // tqdm-like: " 23%|" 형태 파싱
            const matches = [...s.matchAll(/(\d{1,3})%/g)]
            if (matches.length) {
              const p = Math.max(0, Math.min(100, parseInt(matches[matches.length - 1][1], 10)))
              if (p >= lastProgress.pct) lastProgress.pct = p
            }
            lastProgress.note = s.split(/\r?\n/).pop() || ''
          }
          child.stdout.on('data', onChunk)
          child.stderr.on('data', onChunk)
          child.on('close', (code) => {
            lastProgress.running = false
            if (code === 0) lastProgress.pct = 100
            res.setHeader('Content-Type', 'application/json')
            res.end(JSON.stringify({ ok: code === 0, code, logs: lastProgress.logs, outPath }))
          })
        } catch (err: any) {
          res.statusCode = 500
          res.setHeader('Content-Type', 'application/json')
          res.end(JSON.stringify({ ok: false, error: String(err?.message || err) }))
        }
      })
    },
  }
}

export default defineConfig({
  plugins: [apiPlugin()],
})


