import { beforeEach, expect, it, vi } from 'vitest';
import {
  approvalSessionIssue, isSecurityApprovalWindow, listSecureApprovals, openApprovalWindow,
  reconnectSecureApprovals, listMcpDiscoveryServers, listApprovedMcpTools,
  requestMcpDiscovery,
} from './approval-bridge';

const { invoke, getCurrentWebviewWindow } = vi.hoisted(() => ({
  invoke: vi.fn(),
  getCurrentWebviewWindow: vi.fn(),
}));
vi.mock('@tauri-apps/api/core', () => ({ invoke }));
vi.mock('@tauri-apps/api/webviewWindow', () => ({ getCurrentWebviewWindow }));

beforeEach(() => {
  invoke.mockReset();
  getCurrentWebviewWindow.mockReset();
});

it('routes the approval panel by the native webview label', () => {
  getCurrentWebviewWindow.mockReturnValue({ label: 'main' });
  expect(isSecurityApprovalWindow()).toBe(false);
  getCurrentWebviewWindow.mockReturnValue({ label: 'approval' });
  expect(isSecurityApprovalWindow()).toBe(true);
});

it('coalesces concurrent window opens and can retry an IPC failure', async () => {
  invoke.mockRejectedValueOnce('Could not create window').mockResolvedValueOnce(undefined);
  const opening = openApprovalWindow();
  expect(openApprovalWindow()).toBe(opening);
  await expect(opening).rejects.toBe('Could not create window');
  await expect(openApprovalWindow()).resolves.toBeUndefined();
  expect(invoke.mock.calls).toEqual([['open_approval_window'], ['open_approval_window']]);
});

it('distinguishes a loaded empty list from an invalid list response', async () => {
  invoke.mockResolvedValueOnce({ actions: [] }).mockResolvedValueOnce({});
  await expect(listSecureApprovals()).resolves.toEqual([]);
  await expect(listSecureApprovals()).rejects.toThrow('Invalid approval list');
});

it('distinguishes server session expiry from generic HTTP failures', () => {
  expect(approvalSessionIssue('approval_session_expired')).toBe('expired');
  expect(approvalSessionIssue(new Error('approval_session_invalid'))).toBe('rejected');
  expect(approvalSessionIssue('approval_reconnect_unavailable')).toBe('disconnected');
  expect(approvalSessionIssue('approval backend returned HTTP 403')).toBeNull();
});

it('asks native IPC to reconnect without passing credentials or a decision', async () => {
  invoke.mockResolvedValueOnce(undefined);
  await reconnectSecureApprovals();
  expect(invoke.mock.calls).toEqual([['approval_reconnect']]);
});

it('lists eligible MCP targets and sends only the server name to native IPC', async () => {
  invoke.mockResolvedValueOnce({ servers: [{ name: 'remote', target: 'https://mcp.example/mcp' }] })
    .mockResolvedValueOnce({ status: 'pending_approval' });
  await expect(listMcpDiscoveryServers()).resolves.toEqual([
    { name: 'remote', target: 'https://mcp.example/mcp' },
  ]);
  await requestMcpDiscovery('remote');
  expect(invoke.mock.calls).toEqual([
    ['approval_mcp_servers'],
    ['approval_mcp_discover', { serverName: 'remote' }],
  ]);
});

it('rejects malformed MCP server names before invoking native IPC', async () => {
  await expect(requestMcpDiscovery('../other')).rejects.toThrow('Invalid MCP server name');
  expect(invoke).not.toHaveBeenCalled();
});

it('reads approved MCP tool fields through native IPC without a browser token', async () => {
  invoke.mockResolvedValueOnce({ tools: [{
    name: 'read_notes',
    fields: [{ name: 'path', type: 'string', required: true }],
  }] });
  await expect(listApprovedMcpTools('remote')).resolves.toEqual([{
    name: 'read_notes',
    fields: [{ name: 'path', type: 'string', required: true }],
  }]);
  expect(invoke.mock.calls).toEqual([
    ['approval_mcp_tools', { serverName: 'remote' }],
  ]);
});

it('rejects malformed tool metadata and server names before use', async () => {
  await expect(listApprovedMcpTools('../other')).rejects.toThrow('Invalid MCP server name');
  expect(invoke).not.toHaveBeenCalled();
  invoke.mockResolvedValueOnce({ tools: [{ name: 'bad', fields: 'not fields' }] });
  await expect(listApprovedMcpTools('remote')).rejects.toThrow('Invalid MCP tool list');
});
