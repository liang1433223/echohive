import {
  app,
  BrowserWindow,
  globalShortcut,
  ipcMain,
  Menu,
  nativeImage,
  screen,
  Tray,
} from 'electron'
import { ChildProcess, spawn } from 'child_process'
import * as path from 'path'
import * as fs from 'fs'
import * as http from 'http'

const BACKEND_PORT = 18765
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`
const isDev = Boolean(process.env.VITE_DEV_SERVER_URL)

let mainWindow: BrowserWindow | null = null
let orbWindow: BrowserWindow | null = null
let tray: Tray | null = null
let backendProc: ChildProcess | null = null
let isQuitting = false

function getAppRoot(): string {
  return path.resolve(__dirname, '..', '..')
}

function createTrayIcon() {
  // Cyan/blue glowing dot SVG encoded as data URL
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">
    <defs>
      <radialGradient id="g" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="#7dd3fc"/>
        <stop offset="65%" stop-color="#0284c7"/>
        <stop offset="100%" stop-color="#0f172a"/>
      </radialGradient>
    </defs>
    <circle cx="16" cy="16" r="14" fill="url(#g)" stroke="#38bdf8" stroke-width="2"/>
    <circle cx="16" cy="16" r="5" fill="#e0f2fe"/>
  </svg>`
  const img = nativeImage.createFromDataURL(
    `data:image/svg+xml;base64,${Buffer.from(svg).toString('base64')}`
  )
  return process.platform === 'darwin' ? img.resize({ width: 18, height: 18 }) : img
}

function checkBackendHealth(): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(`${BACKEND_URL}/api/health`, (res) => {
      resolve(res.statusCode === 200)
    })
    req.on('error', () => resolve(false))
    req.setTimeout(800, () => {
      req.destroy()
      resolve(false)
    })
  })
}

async function ensureBackendRunning(): Promise<void> {
  if (await checkBackendHealth()) return

  const dataDir = path.join(app.getPath('userData'), 'data')
  const env = { ...process.env, ECHOHIVE_DATA_DIR: dataDir }

  if (app.isPackaged) {
    const binName = process.platform === 'win32' ? 'echohive-backend.exe' : 'echohive-backend'
    const backendExe = path.join(process.resourcesPath, 'backend', binName)
    backendProc = spawn(backendExe, ['--host', '127.0.0.1', '--port', String(BACKEND_PORT)], {
      cwd: path.dirname(backendExe),
      stdio: 'pipe',
      windowsHide: true,
      env,
    })
  } else {
    const root = getAppRoot()
    const backendDir = path.join(root, 'backend')
    const venvPy =
      process.platform === 'win32'
        ? path.join(backendDir, '.venv', 'Scripts', 'python.exe')
        : path.join(backendDir, '.venv', 'bin', 'python')
    const pythonExe = fs.existsSync(venvPy)
      ? venvPy
      : process.platform === 'win32'
      ? 'python'
      : 'python3'

    backendProc = spawn(
      pythonExe,
      ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(BACKEND_PORT)],
      {
        cwd: backendDir,
        stdio: 'pipe',
        windowsHide: true,
        env,
      }
    )
  }

  backendProc.stdout?.on('data', (d) => process.stdout.write(`[backend] ${d}`))
  backendProc.stderr?.on('data', (d) => process.stderr.write(`[backend] ${d}`))

  for (let i = 0; i < 40; i++) {
    if (await checkBackendHealth()) break
    await new Promise((r) => setTimeout(r, 300))
  }
}

function triggerBackendWake(): void {
  const req = http.request(`${BACKEND_URL}/api/voice/wake`, { method: 'POST' })
  req.on('error', () => {})
  req.end()
}

function loadRoute(win: BrowserWindow, hash: string) {
  if (isDev && process.env.VITE_DEV_SERVER_URL) {
    win.loadURL(`${process.env.VITE_DEV_SERVER_URL}${hash}`)
  } else {
    const indexHtml = path.join(__dirname, '..', 'dist', 'index.html')
    win.loadFile(indexHtml, { hash: hash.replace(/^#/, '') })
  }
}

function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1240,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    title: '灵犀智唤 EchoHive',
    backgroundColor: '#0b0e14',
    show: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  })

  mainWindow.setMenuBarVisibility(false)
  loadRoute(mainWindow, '#main')

  mainWindow.on('close', (e) => {
    if (!isQuitting) {
      e.preventDefault()
      mainWindow?.hide()
    }
  })
}

function createOrbWindow() {
  const { width, height } = screen.getPrimaryDisplay().workAreaSize
  orbWindow = new BrowserWindow({
    width: 156,
    height: 156,
    x: width - 180,
    y: height - 190,
    frame: false,
    transparent: true,
    resizable: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    hasShadow: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  })

  if (process.platform === 'darwin') {
    orbWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true })
  }

  loadRoute(orbWindow, '#orb')
}

function createTray() {
  tray = new Tray(createTrayIcon())
  tray.setToolTip('灵犀智唤 EchoHive — 离线语音唤醒与多智能体协作')
  const menu = Menu.buildFromTemplate([
    {
      label: '打开主控台',
      click: () => {
        mainWindow?.show()
        mainWindow?.focus()
      },
    },
    {
      label: '显示/隐藏悬浮唤醒球',
      click: () => {
        if (orbWindow?.isVisible()) orbWindow.hide()
        else orbWindow?.show()
      },
    },
    {
      label: '立即语音唤醒 (Ctrl+Shift+Space)',
      click: () => triggerBackendWake(),
    },
    { type: 'separator' },
    {
      label: '退出灵犀智唤',
      click: () => {
        isQuitting = true
        app.quit()
      },
    },
  ])
  tray.setContextMenu(menu)
  tray.on('double-click', () => {
    mainWindow?.show()
    mainWindow?.focus()
  })
}

app.whenReady().then(async () => {
  await ensureBackendRunning()
  createMainWindow()
  createOrbWindow()
  createTray()

  globalShortcut.register('CommandOrControl+Shift+Space', () => {
    triggerBackendWake()
    orbWindow?.show()
  })

  ipcMain.handle('echohive:open-main', () => {
    mainWindow?.show()
    mainWindow?.focus()
  })

  ipcMain.handle('echohive:toggle-orb', () => {
    if (orbWindow?.isVisible()) orbWindow.hide()
    else orbWindow?.show()
    return orbWindow?.isVisible() ?? false
  })

  ipcMain.handle('echohive:get-backend-url', () => BACKEND_URL)
})

app.on('activate', () => {
  if (mainWindow) {
    mainWindow.show()
    mainWindow.focus()
  }
})

app.on('before-quit', () => {
  isQuitting = true
})

app.on('will-quit', () => {
  globalShortcut.unregisterAll()
  if (backendProc && !backendProc.killed) {
    backendProc.kill()
  }
})
