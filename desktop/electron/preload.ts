import { contextBridge, ipcRenderer } from 'electron'

contextBridge.exposeInMainWorld('echohive', {
  openMain: () => ipcRenderer.invoke('echohive:open-main'),
  toggleOrb: () => ipcRenderer.invoke('echohive:toggle-orb'),
  getBackendUrl: () => ipcRenderer.invoke('echohive:get-backend-url'),
})
