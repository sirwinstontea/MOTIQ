const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('motiqDesktop', {
  getConfig: () => ipcRenderer.invoke('motiq:get-config'),
  getStatus: () => ipcRenderer.invoke('motiq:get-status'),
  restartServices: () => ipcRenderer.invoke('motiq:restart-services'),
  setBackend: (backend) => ipcRenderer.invoke('motiq:set-backend', backend),
  saveFirstRun: (payload) => ipcRenderer.invoke('motiq:save-first-run', payload),
  setApiKey: (value) => ipcRenderer.invoke('motiq:set-api-key', value),
  pickRobotFile: () => ipcRenderer.invoke('motiq:pick-robot-file'),
  openExternal: (url) => ipcRenderer.invoke('motiq:open-external', url),
  exportDiagnostics: () => ipcRenderer.invoke('motiq:export-diagnostics'),
  trainingPackStatus: () => ipcRenderer.invoke('motiq:training-pack-status'),
  ensureTrainingPack: () => ipcRenderer.invoke('motiq:ensure-training-pack'),
  onStatus: (fn) => {
    const handler = (_e, text) => fn(text);
    ipcRenderer.on('motiq:status', handler);
    return () => ipcRenderer.removeListener('motiq:status', handler);
  },
});
