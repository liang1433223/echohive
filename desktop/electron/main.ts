import {
  app,
  BrowserWindow,
  globalShortcut,
  ipcMain,
  Menu,
  nativeImage,
  screen,
  systemPreferences,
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

interface DesktopPrefs {
  autoLaunch: boolean
  startMinimized: boolean
}

function getPrefsPath(): string {
  return path.join(app.getPath('userData'), 'desktop-prefs.json')
}

function loadDesktopPrefs(): DesktopPrefs {
  try {
    const p = getPrefsPath()
    if (fs.existsSync(p)) {
      const raw = JSON.parse(fs.readFileSync(p, 'utf-8'))
      return {
        autoLaunch: Boolean(raw.autoLaunch),
        startMinimized: Boolean(raw.startMinimized),
      }
    }
  } catch {
    // ignore corrupt prefs
  }
  return { autoLaunch: false, startMinimized: false }
}

function saveDesktopPrefs(prefs: DesktopPrefs): void {
  try {
    const p = getPrefsPath()
    fs.mkdirSync(path.dirname(p), { recursive: true })
    fs.writeFileSync(p, JSON.stringify(prefs, null, 2), 'utf-8')
  } catch {
    // ignore write error
  }
}

function applyStartupSettings(prefs: DesktopPrefs): void {
  try {
    app.setLoginItemSettings({
      openAtLogin: prefs.autoLaunch,
      openAsHidden: prefs.startMinimized,
      args: prefs.startMinimized ? ['--hidden'] : [],
    })
  } catch {
    // Some dev environments restrict login item settings
  }
}

let desktopPrefs: DesktopPrefs = { autoLaunch: false, startMinimized: false }

function getAppRoot(): string {
  return path.resolve(__dirname, '..', '..')
}

function loadAppIcon(): Electron.NativeImage {
  const candidates = [
    path.join(__dirname, '..', 'assets', 'icon.png'),
    path.join(process.resourcesPath || '', 'assets', 'icon.png'),
  ]
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      const img = nativeImage.createFromPath(p)
      if (!img.isEmpty()) {
        return img
      }
    }
  }
  return nativeImage.createEmpty()
}

function createTrayIcon() {
  const img = loadAppIcon()
  if (img.isEmpty()) return img
  return process.platform === 'darwin'
    ? img.resize({ width: 18, height: 18 })
    : img.resize({ width: 32, height: 32 })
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
  const env = { ...process.env, ECHOHIVE_DATA_DIR: dataDir, ECHOHIVE_VERSION: app.getVersion() }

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

function triggerBackendDismiss(): void {
  const req = http.request(`${BACKEND_URL}/api/voice/dismiss`, { method: 'POST' })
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

function createMainWindow(startHidden = false) {
  const appIcon = loadAppIcon()
  mainWindow = new BrowserWindow({
    width: 1240,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    title: '灵犀智唤 EchoHive',
    icon: appIcon.isEmpty() ? undefined : appIcon,
    backgroundColor: '#0b0e14',
    skipTaskbar: false,
    show: !startHidden,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  })

  mainWindow.setMenuBarVisibility(false)
  loadRoute(mainWindow, '#main')

  // Clicking close minimizes to taskbar instead of hiding completely,
  // so the user always sees EchoHive running in both the taskbar and system tray.
  mainWindow.on('close', (e) => {
    if (!isQuitting) {
      e.preventDefault()
      mainWindow?.minimize()
    }
  })
}

function createOrbWindow() {
  const { width, height } = screen.getPrimaryDisplay().workAreaSize
  orbWindow = new BrowserWindow({
    width: 344,
    height: 236,
    x: Math.max(0, width - 360),
    y: Math.max(0, height - 252),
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

  // Click-through on transparent canvas; renderer toggles false on hover over orb/bubbles
  orbWindow.setIgnoreMouseEvents(true, { forward: true })

  if (process.platform === 'darwin') {
    orbWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true })
  }

  loadRoute(orbWindow, '#orb')
}

function rebuildTrayMenu() {
  if (!tray) return
  const showMain = () => {
    if (!mainWindow) return
    if (mainWindow.isMinimized()) mainWindow.restore()
    mainWindow.show()
    mainWindow.focus()
  }
  const menu = Menu.buildFromTemplate([
    {
      label: '打开主控台',
      click: showMain,
    },
    {
      label: '隐藏主窗口到托盘',
      click: () => {
        mainWindow?.hide()
      },
    },
    {
      label: '显示/隐藏悬浮唤醒球',
      click: () => {
        if (orbWindow?.isVisible()) orbWindow.hide()
        else orbWindow?.show()
      },
    },
    { type: 'separator' },
    {
      label: '立即语音唤醒 (Ctrl+Shift+Space)',
      click: () => triggerBackendWake(),
    },
    {
      label: '退下休眠（回到待机）',
      click: () => triggerBackendDismiss(),
    },
    { type: 'separator' },
    {
      label: '开机自动启动',
      type: 'checkbox',
      checked: desktopPrefs.autoLaunch,
      click: (item) => {
        desktopPrefs = { ...desktopPrefs, autoLaunch: item.checked }
        saveDesktopPrefs(desktopPrefs)
        applyStartupSettings(desktopPrefs)
        rebuildTrayMenu()
      },
    },
    {
      label: '启动时静默驻留托盘',
      type: 'checkbox',
      checked: desktopPrefs.startMinimized,
      click: (item) => {
        desktopPrefs = { ...desktopPrefs, startMinimized: item.checked }
        saveDesktopPrefs(desktopPrefs)
        applyStartupSettings(desktopPrefs)
        rebuildTrayMenu()
      },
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
}

function createTray() {
  tray = new Tray(createTrayIcon())
  tray.setToolTip('灵犀智唤 EchoHive — 正在后台运行（单击打开主控台）')
  const showMain = () => {
    if (!mainWindow) return
    if (mainWindow.isMinimized()) mainWindow.restore()
    mainWindow.show()
    mainWindow.focus()
  }
  rebuildTrayMenu()
  tray.on('click', showMain)
  tray.on('double-click', showMain)
}

app.whenReady().then(async () => {
  desktopPrefs = loadDesktopPrefs()
  const startHidden = process.argv.includes('--hidden') || desktopPrefs.startMinimized

  if (process.platform === 'darwin') {
    try {
      await systemPreferences.askForMediaAccess('microphone')
    } catch {
      // ignore if denied or unsupported
    }
  }
  await ensureBackendRunning()
  createMainWindow(startHidden)
  createOrbWindow()
  createTray()

  globalShortcut.register('CommandOrControl+Shift+Space', () => {
    triggerBackendWake()
    orbWindow?.show()
  })

  ipcMain.handle('echohive:open-main', () => {
    if (mainWindow?.isMinimized()) mainWindow.restore()
    mainWindow?.show()
    mainWindow?.focus()
  })

  ipcMain.handle('echohive:toggle-orb', () => {
    if (orbWindow?.isVisible()) orbWindow.hide()
    else orbWindow?.show()
    return orbWindow?.isVisible() ?? false
  })

  ipcMain.handle('echohive:get-backend-url', () => BACKEND_URL)

  ipcMain.on('echohive:orb-mouse-ignore', (_event, ignore: boolean) => {
    if (orbWindow && !orbWindow.isDestroyed()) {
      orbWindow.setIgnoreMouseEvents(Boolean(ignore), { forward: true })
    }
  })

  ipcMain.handle('echohive:get-startup-settings', () => ({
    ...desktopPrefs,
    isPackaged: app.isPackaged,
  }))

  ipcMain.handle('echohive:set-startup-settings', (_event, patch: Partial<DesktopPrefs>) => {
    desktopPrefs = {
      autoLaunch: patch.autoLaunch !== undefined ? Boolean(patch.autoLaunch) : desktopPrefs.autoLaunch,
      startMinimized:
        patch.startMinimized !== undefined ? Boolean(patch.startMinimized) : desktopPrefs.startMinimized,
    }
    saveDesktopPrefs(desktopPrefs)
    applyStartupSettings(desktopPrefs)
    rebuildTrayMenu()
    return { ...desktopPrefs, isPackaged: app.isPackaged }
  })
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
