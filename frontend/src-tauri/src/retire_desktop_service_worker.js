(async () => {
  const workers = navigator.serviceWorker;
  if (!workers) return;

  const root = new URL('/', location.href);
  const expectedScript = new URL('sw.js', root);
  const isLegacyWorker = (worker) => worker?.scriptURL === expectedScript.href;
  const registration = await workers.getRegistration(root.href);
  if (registration?.scope !== root.href) return;
  const registered = [registration.active, registration.waiting, registration.installing].filter(Boolean);
  if (!registered.length || !registered.every(isLegacyWorker)) return;

  const controlsPage = isLegacyWorker(workers.controller);
  if (!await registration.unregister() || !controlsPage) return;

  // A reload leaves the old controller. Limit the migration to one reload
  // per WebView session and preserve the user's local storage and caches.
  const reloadKey = 'openjarvis-desktop-worker-migrated';
  if (sessionStorage.getItem(reloadKey)) return;
  sessionStorage.setItem(reloadKey, '1');
  location.reload();
})().catch(() => {
  console.warn('OpenJarvis could not retire the legacy Desktop service worker');
});
