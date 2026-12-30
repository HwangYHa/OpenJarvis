import { useCallback, useEffect, useRef, useState } from 'react';
import { CheckCircle, ShieldAlert, XCircle } from 'lucide-react';
import {
  approvalSessionIssue,
  cancelSecureApproval,
  decideSecureApproval,
  listSecureApprovals,
  listMcpDiscoveryServers,
  listApprovedMcpTools,
  requestMcpDiscovery,
  requestMcpToolCall,
  type McpDiscoveryServer,
  type McpApprovedTool,
  reconnectSecureApprovals,
  type ApprovalSessionIssue,
  type SecureApproval,
} from '../lib/approval-bridge';

function expiry(seconds: number) {
  return seconds <= 0 ? 'Expired' : `${Math.ceil(seconds / 60)} min remaining`;
}

/** Rendered only in Tauri's `approval` window. */
export function SecureApprovalPanel() {
  const [items, setItems] = useState<SecureApproval[] | null>(null);
  const [mcpServers, setMcpServers] = useState<McpDiscoveryServer[]>([]);
  const [mcpTools, setMcpTools] = useState<Record<string, McpApprovedTool[]>>({});
  const [mcpError, setMcpError] = useState('');
  const [mcpArguments, setMcpArguments] = useState<Record<string, string>>({});
  const [listError, setListError] = useState('');
  const [sessionIssue, setSessionIssue] = useState<ApprovalSessionIssue | null>(null);
  const [reconnecting, setReconnecting] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const refreshVersion = useRef(0);
  const refreshing = useRef(false);
  const connected = items !== null;

  const refresh = useCallback(async (afterDecision = false) => {
    if (refreshing.current && !afterDecision) return;
    refreshing.current = true;
    const version = ++refreshVersion.current;
    try {
      const pending = await listSecureApprovals();
      if (version !== refreshVersion.current) return;
      setItems(pending);
      setListError('');
      setSessionIssue(null);
    } catch (reason) {
      if (version !== refreshVersion.current) return;
      setItems(null);
      const issue = approvalSessionIssue(reason);
      setSessionIssue(issue);
      setListError(issue ? '' : `Cannot load security approvals: ${String(reason)}`);
    } finally {
      if (version === refreshVersion.current) refreshing.current = false;
    }
  }, []);

  useEffect(() => {
    void refresh();
    // A request can be registered while this dedicated window is already
    // open. Refresh immediately when it regains focus/visibility and use a
    // bounded poll as a fallback; approval IPC intentionally has no browser
    // push channel or session secret exposed to React.
    const refreshOnFocus = () => void refresh();
    const refreshOnVisibility = () => {
      if (document.visibilityState === 'visible') void refresh();
    };
    const timer = window.setInterval(() => void refresh(), 2000);
    window.addEventListener('focus', refreshOnFocus);
    document.addEventListener('visibilitychange', refreshOnVisibility);
    return () => {
      ++refreshVersion.current;
      refreshing.current = false;
      window.clearInterval(timer);
      window.removeEventListener('focus', refreshOnFocus);
      document.removeEventListener('visibilitychange', refreshOnVisibility);
    };
  }, [refresh]);

  const reloadMcp = useCallback(async (active: () => boolean = () => true) => {
    const servers = await listMcpDiscoveryServers();
    const entries = await Promise.all(servers.map(async server =>
      [server.name, await listApprovedMcpTools(server.name)] as const
    ));
    if (!active()) return;
    setMcpServers(servers);
    setMcpTools(Object.fromEntries(entries));
    setMcpError('');
  }, []);

  useEffect(() => {
    if (!connected) {
      setMcpServers([]);
      setMcpTools({});
      return;
    }
    let active = true;
    const update = () => void reloadMcp(() => active).catch(reason => {
      if (active) setMcpError(`Cannot load MCP tool metadata: ${String(reason)}`);
    });
    update();
    const timer = window.setInterval(update, 30000);
    return () => { active = false; window.clearInterval(timer); };
  }, [connected, reloadMcp]);

  const discover = async (serverName: string) => {
    setError('');
    setBusy(`mcp:${serverName}`);
    try {
      await requestMcpDiscovery(serverName);
      setStatus(`Discovery approval requested for ${serverName}. Review the pending action below.`);
      await refresh(true);
    } catch (reason) {
      if (approvalSessionIssue(reason)) await refresh(true);
      else setError(String(reason));
    } finally {
      setBusy(null);
    }
  };

  const requestCall = async (serverName: string, toolName: string) => {
    const key = `${serverName}/${toolName}`;
    setError('');
    setBusy(key);
    try {
      const parsed: unknown = JSON.parse(mcpArguments[key] ?? '{}');
      if (parsed === null || Array.isArray(parsed) || typeof parsed !== 'object') {
        throw new Error('MCP arguments must be a JSON object');
      }
      await requestMcpToolCall(serverName, toolName, parsed as Record<string, unknown>);
      setStatus(`Call approval requested for ${key}. Review the exact arguments below.`);
      await refresh(true);
    } catch (reason) {
      if (approvalSessionIssue(reason)) await refresh(true);
      else setError(String(reason));
    } finally {
      setBusy(null);
    }
  };

  const reconnect = async () => {
    setReconnecting(true);
    setError('');
    try {
      await reconnectSecureApprovals();
      await refresh(true);
    } catch (reason) {
      ++refreshVersion.current;
      refreshing.current = false;
      setItems(null);
      const issue = approvalSessionIssue(reason);
      setSessionIssue(issue);
      setListError(issue ? '' : `Cannot reconnect security approvals: ${String(reason)}`);
    } finally {
      setReconnecting(false);
    }
  };

  const decide = async (id: string, approved: boolean) => {
    setError('');
    setBusy(id);
    try {
      const result = await decideSecureApproval(id, approved);
      setStatus(
        result.status === 'completed'
          ? `Approved action completed${result.tool ? `: ${result.tool}` : ''}.`
          : `Approval ${result.status}.`,
      );
      await refresh(true);
      if (approved && result.status === 'completed' && result.tool === 'mcp_discover') {
        await reloadMcp().catch(reason =>
          setMcpError(`Cannot load MCP tool metadata: ${String(reason)}`)
        );
      }
    } catch (reason) {
      if (approvalSessionIssue(reason)) await refresh(true);
      else setError(String(reason));
    } finally {
      setBusy(null);
    }
  };

  const cancel = async (id: string) => {
    setError('');
    setBusy(id);
    try {
      const result = await cancelSecureApproval(id);
      setStatus(`Approval ${result.status}.`);
      await refresh(true);
    } catch (reason) {
      if (approvalSessionIssue(reason)) await refresh(true);
      else setError(String(reason));
    } finally {
      setBusy(null);
    }
  };

  return (
    <main className="min-h-screen p-5" style={{ background: 'var(--color-bg-primary)', color: 'var(--color-text)' }}>
      <header className="mb-5 flex items-center gap-2">
        <ShieldAlert style={{ color: connected ? 'var(--color-success)' : 'var(--color-error)' }} />
        <div>
          <h1 className="font-semibold">Security approvals</h1>
          {connected && <p className="text-xs opacity-70">Trusted desktop session connected</p>}
          {!connected && !sessionIssue && !listError && <p className="text-xs opacity-70">Loading security approvals…</p>}
        </div>
      </header>
      {sessionIssue && (
        <div className="mb-4 rounded border p-3 text-sm" style={{ borderColor: 'var(--color-border)' }}>
          <p role="alert">{{
            expired: 'Your trusted approval session has expired. Reconnect to review pending requests.',
            rejected: 'Your trusted approval session was rejected. Reconnect to review pending requests.',
            disconnected: 'The trusted approval channel has closed. Reopen OpenJarvis to connect again.',
          }[sessionIssue]}</p>
          {sessionIssue !== 'disconnected' && (
            <button
              type="button"
              data-approval-session-reconnect={sessionIssue}
              disabled={reconnecting || busy !== null}
              onClick={() => void reconnect()}
              className="mt-3 rounded border px-3 py-2"
            >
              {reconnecting ? 'Reconnecting…' : 'Reconnect approval session'}
            </button>
          )}
        </div>
      )}
      {listError && <p role="alert" className="mb-3 text-sm">{listError}</p>}
      {error && <p className="mb-3 rounded p-2 text-sm" style={{ background: 'color-mix(in srgb, var(--color-error) 15%, transparent)' }}>{error}</p>}
      {status && <p className="mb-3 rounded p-2 text-sm" style={{ background: 'color-mix(in srgb, var(--color-success) 15%, transparent)' }}>{status}</p>}
      {connected && (
        <section aria-label="MCP discovery" className="mb-5 rounded-lg border p-4" style={{ borderColor: 'var(--color-border)' }}>
          <h2 className="font-semibold">MCP server discovery</h2>
          <p className="mt-1 text-xs opacity-70">Choose a configured server to request a one-time tools list. Review the target in the pending approval before confirming.</p>
          <button type="button" onClick={() => void reloadMcp().catch(reason =>
            setMcpError(`Cannot load MCP tool metadata: ${String(reason)}`)
          )} className="mt-2 rounded border px-3 py-1 text-xs">Refresh tool list</button>
          {mcpError && <p role="alert" className="mt-2 text-sm">{mcpError}</p>}
          {mcpServers.map(server => (
            <div key={server.name} className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm">
              <div><strong>{server.name}</strong><p className="break-all text-xs opacity-70">{server.target}</p></div>
              <button type="button" disabled={busy !== null} onClick={() => void discover(server.name)} className="rounded border px-3 py-2">Request discovery approval</button>
              {mcpTools[server.name]?.map(tool => (
                <div key={tool.name} className="w-full rounded border p-2 text-xs" style={{ borderColor: 'var(--color-border)' }}>
                  <strong>{tool.name}</strong>
                  <span className="ml-2 opacity-70">Inputs: {tool.fields.length
                    ? tool.fields.map(field => `${field.name} (${field.type}${field.required ? ', required' : ''})`).join(', ')
                    : 'none listed'}</span>
                  <label className="mt-2 block" htmlFor={`mcp-args-${server.name}-${tool.name}`}>JSON arguments for review</label>
                  <textarea
                    id={`mcp-args-${server.name}-${tool.name}`}
                    className="mt-1 w-full rounded border p-2 font-mono text-xs"
                    style={{ background: 'var(--color-bg-primary)', color: 'var(--color-text)' }}
                    rows={3}
                    value={mcpArguments[`${server.name}/${tool.name}`] ?? '{}'}
                    onChange={event => setMcpArguments(previous => ({
                      ...previous, [`${server.name}/${tool.name}`]: event.target.value,
                    }))}
                  />
                  <button type="button" disabled={busy !== null}
                    onClick={() => void requestCall(server.name, tool.name)}
                    className="mt-2 rounded border px-3 py-2">Review and request one-time call</button>
                </div>
              ))}
            </div>
          ))}
        </section>
      )}
      {items?.length === 0 && <p role="status" className="text-sm opacity-70">No pending security approvals.</p>}
      {items?.map(item => (
        <section key={item.id} aria-labelledby={'approval-action-' + item.id} className="mb-3 rounded-lg border p-4" style={{ borderColor: 'var(--color-border)' }}>
          <div className="mb-2 flex justify-between gap-2"><strong id={'approval-action-' + item.id}>{item.action}</strong><span className="text-xs opacity-70">{expiry(item.expires_in_seconds)}</span></div>
          <p className="text-sm">{item.reason || 'This request does not explain its purpose and cannot be approved safely.'}</p>
          <dl className="mt-3 text-xs opacity-80"><dt>Target</dt><dd className="mb-2 break-all">{item.target || 'Not specified'}</dd><dt>Approval ID</dt><dd className="mb-2 break-all">{item.id}</dd><dt>Bound request</dt><dd className="break-all">{item.arguments_hash}</dd></dl>
          <div className="mt-4 flex gap-2">
            <button disabled={busy === item.id} onClick={() => void decide(item.id, true)} className="rounded px-3 py-2 text-sm" style={{ background: 'var(--color-success)', color: '#fff' }}><CheckCircle size={14} className="mr-1 inline" />Approve</button>
            <button disabled={busy === item.id} onClick={() => void decide(item.id, false)} className="rounded px-3 py-2 text-sm" style={{ background: 'var(--color-error)', color: '#fff' }}><XCircle size={14} className="mr-1 inline" />Deny</button>
            <button disabled={busy === item.id} onClick={() => void cancel(item.id)} className="rounded border px-3 py-2 text-sm">Cancel</button>
          </div>
        </section>
      ))}
    </main>
  );
}
