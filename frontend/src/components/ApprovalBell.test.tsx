import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import { ApprovalBell, SecurityApprovalsButton } from './ApprovalBell';

const { isTauri } = vi.hoisted(() => ({ isTauri: vi.fn() }));
vi.mock('../lib/api', () => ({ isTauri }));
vi.mock('../lib/approval-bridge', () => ({ openApprovalWindow: vi.fn() }));

it('shows a separate security entry on Desktop even with no proactive approvals', () => {
  isTauri.mockReturnValue(true);
  const html = renderToStaticMarkup(<><SecurityApprovalsButton /><ApprovalBell /></>);
  expect(html).toContain('data-security-approvals-entry="true"');
  expect(html).toContain('Security approvals</button>');
  expect(html).toContain('aria-label="Proactive agent approvals"');
});

it('does not present an unavailable Desktop command in the browser', () => {
  isTauri.mockReturnValue(false);
  expect(renderToStaticMarkup(<SecurityApprovalsButton />)).toBe('');
});
