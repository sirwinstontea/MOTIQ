const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('motiqDesktop', {
  getConfig: () => ipcRenderer.invoke('motiq:get-config'),
  getStatus: () => ipcRenderer.invoke('motiq:get-status'),
  saveFirstRun: (payload) => ipcRenderer.invoke('motiq:save-first-run', payload),
  pickRobotFile: () => ipcRenderer.invoke('motiq:pick-robot-file'),
  openExternal: (url) => ipcRenderer.invoke('motiq:open-external', url),
  exportDiagnostics: () => ipcRenderer.invoke('motiq:export-diagnostics'),
  onStatus: (fn) => {
    const handler = (_e, text) => fn(text);
    ipcRenderer.on('motiq:status', handler);
    return () => ipcRenderer.removeListener('motiq:status', handler);
  },
});
