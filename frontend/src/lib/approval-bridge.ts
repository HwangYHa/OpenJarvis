/** Trusted desktop approval bridge.
 *
 * The main window can open the dedicated approval window. Only that window
 * can list or decide requests through Rust IPC. Credentials stay in Rust.
 */
import { invoke } from '@tauri-apps/api/core';
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';

export type SecureApproval = {
  id: string;
  action: string;
  reason: string;
  target: string;
  arguments_hash: string;
  expires_in_seconds: number;
};

export type ApprovalDecisionResult = {
  status: 'approved' | 'completed' | 'failed' | 'denied' | 'cancelled';
  id: string;
  tool?: string;
};

export function isSecurityApprovalWindow(): boolean {
  return getCurrentWebviewWindow().label === 'approval';
}

let openingApprovalWindow: Promise<void> | undefined;

export function openApprovalWindow(): Promise<void> {
  openingApprovalWindow ??= invoke<void>('open_approval_window').finally(() => {
    openingApprovalWindow = undefined;
  });
  return openingApprovalWindow;
}

export async function listSecureApprovals(): Promise<SecureApproval[]> {
  const result = await invoke<{ actions: SecureApproval[] }>('approval_list');
  if (!Array.isArray(result?.actions)) {
    throw new Error('Invalid approval list returned by the Desktop backend');
  }
  return result.actions;
}

export type ApprovalSessionIssue = 'expired' | 'rejected' | 'disconnected';

export function approvalSessionIssue(reason: unknown): ApprovalSessionIssue | null {
  const code = reason instanceof Error ? reason.message : reason;
  switch (code) {
    case 'approval_session_expired': return 'expired';
    case 'approval_session_invalid': return 'rejected';
    case 'approval_reconnect_unavailable': return 'disconnected';
    default: return null;
  }
}

export function reconnectSecureApprovals(): Promise<void> {
  return invoke<void>('approval_reconnect');
}

export async function decideSecureApproval(
  id: string,
  approved: boolean,
): Promise<ApprovalDecisionResult> {
  return invoke('approval_decide', { requestId: id, approved });
}

export async function cancelSecureApproval(id: string): Promise<ApprovalDecisionResult> {
  return invoke('approval_cancel', { requestId: id });
}

export type McpDiscoveryServer = { name: string; target: string };

export async function listMcpDiscoveryServers(): Promise<McpDiscoveryServer[]> {
  const result = await invoke<{ servers: McpDiscoveryServer[] }>('approval_mcp_servers');
  if (!Array.isArray(result?.servers) || !result.servers.every(
    server => typeof server?.name === 'string' && typeof server?.target === 'string',
  )) {
    throw new Error('Invalid MCP server list returned by the Desktop backend');
  }
  return result.servers;
}

export async function requestMcpDiscovery(serverName: string): Promise<void> {
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(serverName)) {
    throw new Error('Invalid MCP server name');
  }
  await invoke('approval_mcp_discover', { serverName });
}

export type McpToolField = { name: string; type: string; required: boolean };
export type McpApprovedTool = { name: string; fields: McpToolField[] };

export async function listApprovedMcpTools(serverName: string): Promise<McpApprovedTool[]> {
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(serverName)) {
    throw new Error('Invalid MCP server name');
  }
  const result = await invoke<{ tools: McpApprovedTool[] }>(
    'approval_mcp_tools', { serverName },
  );
  if (!Array.isArray(result?.tools) || !result.tools.every(
    tool => typeof tool?.name === 'string' && Array.isArray(tool.fields) &&
      tool.fields.every(field => typeof field?.name === 'string' &&
        typeof field?.type === 'string' && typeof field?.required === 'boolean'),
  )) {
    throw new Error('Invalid MCP tool list returned by the Desktop backend');
  }
  return result.tools;
}

export async function requestMcpToolCall(
  serverName: string, toolName: string, argumentsValue: Record<string, unknown>,
): Promise<void> {
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(serverName) ||
      !/^[A-Za-z0-9_.-]{1,128}$/.test(toolName)) {
    throw new Error('Invalid MCP call target');
  }
  await invoke('approval_mcp_call', {
    serverName, toolName, arguments: argumentsValue,
  });
}
