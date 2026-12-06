// Blocking same-origin script: apply the saved palette before the first paint.
(() => {
  let preference = 'system'
  try { preference = localStorage.getItem('oj:theme') || preference } catch { /* Storage is optional. */ }
  const dark = preference === 'dark' || (preference !== 'light' &&
    matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  document.documentElement.classList.toggle('dark', dark)
})()
