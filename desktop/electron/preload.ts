import { contextBridge, ipcRenderer } from 'electron'

export interface StartupSettings {
  autoLaunch: boolean
  startMinimized: boolean
  isPackaged?: boolean
}

contextBridge.exposeInMainWorld('echohive', {
  openMain: () => ipcRenderer.invoke('echohive:open-main'),
  toggleOrb: () => ipcRenderer.invoke('echohive:toggle-orb'),
  getBackendUrl: () => ipcRenderer.invoke('echohive:get-backend-url'),
  setOrbMouseIgnore: (ignore: boolean) => ipcRenderer.send('echohive:orb-mouse-ignore', ignore),
  getStartupSettings: (): Promise<StartupSettings> => ipcRenderer.invoke('echohive:get-startup-settings'),
  setStartupSettings: (patch: Partial<StartupSettings>): Promise<StartupSettings> =>
    ipcRenderer.invoke('echohive:set-startup-settings', patch),
})
