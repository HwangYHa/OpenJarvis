import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { expect, it, vi } from 'vitest';

const program = readFileSync(
  new URL('../../src-tauri/src/retire_desktop_service_worker.js', import.meta.url),
  'utf8',
);
const base = 'http://tauri.localhost/';
const previousWorker = { scriptURL: base + 'sw.js' };

async function runMigration(worker = previousWorker, { scope = base, reloaded = false } = {}) {
  const unregister = vi.fn().mockResolvedValue(true);
  const reload = vi.fn();
  const storage = { getItem: () => reloaded ? '1' : null, setItem: vi.fn() };
  await runInNewContext(program, {
    URL,
    location: { href: base, reload },
    navigator: {
      serviceWorker: {
        controller: worker,
        getRegistration: async () => ({ scope, active: worker, unregister }),
      },
    },
    sessionStorage: storage,
  });
  return { unregister, reload, storage };
}

it('retires the legacy bundled worker and reloads the controlled window once', async () => {
  const result = await runMigration();
  expect(result.unregister).toHaveBeenCalledOnce();
  expect(result.reload).toHaveBeenCalledOnce();
  expect(result.storage.setItem).toHaveBeenCalledOnce();
});

it('preserves workers with another script or registration scope', async () => {
  const differentScript = await runMigration({ scriptURL: base + 'another-worker.js' });
  const differentScope = await runMigration(previousWorker, { scope: base + 'other/' });
  expect(differentScript.unregister).not.toHaveBeenCalled();
  expect(differentScope.unregister).not.toHaveBeenCalled();
});

it('does not reload again when this WebView already reloaded', async () => {
  const result = await runMigration(previousWorker, { reloaded: true });
  expect(result.unregister).toHaveBeenCalledOnce();
  expect(result.reload).not.toHaveBeenCalled();
});
