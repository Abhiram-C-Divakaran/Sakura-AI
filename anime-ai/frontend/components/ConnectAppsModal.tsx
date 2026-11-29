import React, { useState, useEffect, useCallback } from 'react';
import { authFetch } from '../lib/auth';
import { API_BASE } from '../lib/api';

export interface AppConnector {
  id: string;
  name: string;
  category: string;
  description: string;
  setupHint: string;
  iconSvg: JSX.Element;
  connected: boolean;
  state?: 'NOT_CONFIGURED' | 'DISCONNECTED' | 'AUTHORIZING' | 'CONNECTED' | 'ERROR';
  account_name?: string | null;
  capabilities?: string[];
  is_implemented?: boolean;
}

const DEFAULT_CONNECTORS: AppConnector[] = [
  {
    id: 'github',
    name: 'GitHub',
    category: 'Development',
    description: 'Sync repositories, clone private repos, and push branches from Sakura Code.',
    setupHint: 'Create a Personal Access Token (classic repo scope or fine-grained Contents read/write).',
    connected: false,
    state: 'NOT_CONFIGURED',
    is_implemented: true,
    iconSvg: (
      <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.5-5.36-.5-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.403 5.403 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4" />
        <path d="M9 18c-4.51 2-5-2-7-2" />
      </svg>
    )
  },
  {
    id: 'google_drive',
    name: 'Google Drive',
    category: 'Productivity',
    description: 'Search and inspect Google Docs, Sheets, Slides, and Drive files.',
    setupHint: 'Provide a Google OAuth 2.0 access token with drive.readonly scope (plus optional refresh token).',
    connected: false,
    state: 'NOT_CONFIGURED',
    is_implemented: true,
    iconSvg: (
      <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M12 2v20" />
        <path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" />
      </svg>
    )
  },
  {
    id: 'notion',
    name: 'Notion',
    category: 'Knowledge',
    description: 'Search workspace pages and databases shared with your Notion integration.',
    setupHint: 'Create an Internal Integration at notion.so/my-integrations and paste the secret token.',
    connected: false,
    state: 'NOT_CONFIGURED',
    is_implemented: true,
    iconSvg: (
      <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M4 4v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2Z" />
        <path d="M9 9h6" />
        <path d="M9 13h6" />
        <path d="M9 17h4" />
      </svg>
    )
  },
  {
    id: 'slack',
    name: 'Slack',
    category: 'Communication',
    description: 'Verify Slack workspace identity and browse accessible channels.',
    setupHint: 'Provide a Slack Bot (xoxb-) or User OAuth token with channels:read scope.',
    connected: false,
    state: 'NOT_CONFIGURED',
    is_implemented: true,
    iconSvg: (
      <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <rect width="3" height="8" x="13" y="2" rx="1.5" />
        <path d="M19 8.5V10h1.5A1.5 1.5 0 1 0 19 8.5" />
        <rect width="3" height="8" x="8" y="14" rx="1.5" />
        <path d="M5 15.5V14H3.5A1.5 1.5 0 1 0 5 15.5" />
      </svg>
    )
  },
  {
    id: 'postgres',
    name: 'PostgreSQL',
    category: 'Database',
    description: 'Inspect external database schemas and run read-only analytical SELECT queries.',
    setupHint: 'Connect a public external PostgreSQL host (enforces read-only transactions and 5s statement timeout).',
    connected: false,
    state: 'NOT_CONFIGURED',
    is_implemented: true,
    iconSvg: (
      <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <ellipse cx="12" cy="5" rx="9" ry="3" />
        <path d="M3 5v14a9 3 0 0 0 18 0V5" />
        <path d="M3 12a9 3 0 0 0 18 0" />
      </svg>
    )
  },
  {
    id: 'jira',
    name: 'Jira',
    category: 'Project Tracking',
    description: 'Search Jira Cloud issues, statuses, and sprint backlogs via REST API v3.',
    setupHint: 'Enter your HTTPS Atlassian site URL, Atlassian account email, and API token.',
    connected: false,
    state: 'NOT_CONFIGURED',
    is_implemented: true,
    iconSvg: (
      <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M12 2v20" />
        <path d="m19 9-7 7-7-7" />
      </svg>
    )
  }
];

interface ConnectAppsModalProps {
  isOpen: boolean;
  onClose: () => void;
  apiBase?: string;
}

export const ConnectAppsModal: React.FC<ConnectAppsModalProps> = ({
  isOpen,
  onClose,
  apiBase = API_BASE
}) => {
  const [connectors, setConnectors] = useState<AppConnector[]>(DEFAULT_CONNECTORS);
  const [loading, setLoading] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [actionInProgress, setActionInProgress] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [noticeMessage, setNoticeMessage] = useState<string | null>(null);

  const fetchStatuses = useCallback(async () => {
    try {
      setLoading(true);
      const res = await authFetch(`${apiBase}/api/v1/integrations`);
      if (res.ok) {
        const data = await res.json();
        const statusMap = new Map<string, any>();
        data.forEach((item: any) => statusMap.set(item.id, item));

        setConnectors(prev =>
          prev.map(c => {
            const item = statusMap.get(c.id);
            if (!item) return c;
            return {
              ...c,
              connected: Boolean(item.connected),
              state: item.state,
              account_name: item.account_name,
              capabilities: item.capabilities || [],
              is_implemented: item.is_implemented !== undefined ? Boolean(item.is_implemented) : c.is_implemented
            };
          })
        );
      }
    } catch (err) {
      console.error('Failed to fetch connector statuses:', err);
    } finally {
      setLoading(false);
    }
  }, [apiBase]);

  useEffect(() => {
    if (!isOpen) return;
    setErrorMessage(null);
    setNoticeMessage(null);
    setExpandedId(null);
    setFormValues({});
    fetchStatuses();
  }, [isOpen, fetchStatuses]);

  if (!isOpen) return null;

  const openConfigForm = (c: AppConnector) => {
    setErrorMessage(null);
    setNoticeMessage(null);
    if (expandedId === c.id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(c.id);
    setFormValues({
      port: '5432',
      sslmode: 'require'
    });
  };

  const setField = (key: string, val: string) => {
    setFormValues(prev => ({ ...prev, [key]: val }));
  };

  const handleConnectSubmit = async (e: React.FormEvent, c: AppConnector) => {
    e.preventDefault();
    setActionInProgress(c.id);
    setErrorMessage(null);
    setNoticeMessage(null);

    const payload: Record<string, any> = {};
    if (c.id === 'github' || c.id === 'notion') {
      payload.access_token = (formValues.access_token || '').trim();
    } else if (c.id === 'google_drive' || c.id === 'slack') {
      payload.access_token = (formValues.access_token || '').trim();
      if ((formValues.refresh_token || '').trim()) {
        payload.refresh_token = formValues.refresh_token.trim();
      }
    } else if (c.id === 'jira') {
      payload.site_url = (formValues.site_url || '').trim();
      payload.email = (formValues.email || '').trim();
      payload.api_token = (formValues.api_token || '').trim();
    } else if (c.id === 'postgres') {
      if ((formValues.connection_uri || '').trim()) {
        payload.connection_uri = formValues.connection_uri.trim();
      } else {
        payload.host = (formValues.host || '').trim();
        payload.port = Number(formValues.port || '5432');
        payload.database = (formValues.database || '').trim();
        payload.username = (formValues.username || '').trim();
        payload.password = formValues.password || '';
        payload.sslmode = formValues.sslmode || 'require';
      }
    }

    try {
      const res = await authFetch(`${apiBase}/api/v1/integrations/${c.id}/connect`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: 'Failed to authenticate integration.' }));
        throw new Error(errData.detail || 'Connection failed.');
      }

      const updated = await res.json();
      setConnectors(prev =>
        prev.map(item =>
          item.id === c.id
            ? {
                ...item,
                connected: Boolean(updated.connected),
                state: updated.state,
                account_name: updated.account_name
              }
            : item
        )
      );
      setFormValues({});
      setExpandedId(null);
      setNoticeMessage(`${c.name} verified and encrypted successfully.`);
    } catch (err: any) {
      setErrorMessage(err.message || 'Connection failed.');
    } finally {
      setActionInProgress(null);
    }
  };

  const handleDisconnect = async (c: AppConnector) => {
    setActionInProgress(c.id);
    setErrorMessage(null);
    setNoticeMessage(null);
    try {
      const res = await authFetch(`${apiBase}/api/v1/integrations/${c.id}/disconnect`, {
        method: 'POST'
      });
      if (!res.ok) {
        throw new Error(`Failed to disconnect ${c.name}.`);
      }
      const updated = await res.json();
      setConnectors(prev =>
        prev.map(item =>
          item.id === c.id
            ? {
                ...item,
                connected: false,
                state: updated.state,
                account_name: null
              }
            : item
        )
      );
      setNoticeMessage(`${c.name} disconnected and stored credentials wiped.`);
    } catch (err: any) {
      setErrorMessage(err.message || 'Disconnect failed.');
    } finally {
      setActionInProgress(null);
    }
  };

  const handleRevalidate = async (c: AppConnector) => {
    setActionInProgress(c.id);
    setErrorMessage(null);
    setNoticeMessage(null);
    try {
      const res = await authFetch(`${apiBase}/api/v1/integrations/${c.id}/revalidate`, {
        method: 'POST'
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: 'Verification failed.' }));
        await fetchStatuses();
        throw new Error(errData.detail || 'Verification failed.');
      }
      const updated = await res.json();
      setConnectors(prev =>
        prev.map(item =>
          item.id === c.id
            ? {
                ...item,
                connected: Boolean(updated.connected),
                state: updated.state,
                account_name: updated.account_name
              }
            : item
        )
      );
      setNoticeMessage(`${c.name} connection verified (${updated.account_name || 'OK'}).`);
    } catch (err: any) {
      setErrorMessage(err.message || 'Verification failed.');
    } finally {
      setActionInProgress(null);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="connect-apps-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-in fade-in duration-150"
    >
      <div className="bg-[#1C1C1C] border border-[#333333] rounded-2xl w-full max-w-2xl shadow-2xl overflow-hidden flex flex-col max-h-[88vh]">
        {/* Header */}
        <div className="p-4 border-b border-[#2C2C2C] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[#2A2A2A] flex items-center justify-center text-[#35D0BA]">
              <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <rect width="7" height="7" x="3" y="3" rx="1.5" />
                <rect width="7" height="7" x="14" y="3" rx="1.5" />
                <rect width="7" height="7" x="14" y="14" rx="1.5" />
                <rect width="7" height="7" x="3" y="14" rx="1.5" />
              </svg>
            </div>
            <div>
              <h3 id="connect-apps-title" className="text-[15px] font-semibold text-white">
                Connect External Apps &amp; Services
              </h3>
              <p className="text-[11.5px] text-[#888888]">
                Credentials are live-verified against upstream providers and encrypted at rest
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 text-[#888888] hover:text-white hover:bg-[#2A2A2A] rounded-lg transition-colors cursor-pointer"
            aria-label="Close connect apps modal"
          >
            ✕
          </button>
        </div>

        {errorMessage && (
          <div className="mx-4 mt-3 p-3 bg-rose-500/10 border border-rose-500/20 rounded-xl text-rose-300 text-[12px]">
            ⚠ {errorMessage}
          </div>
        )}

        {noticeMessage && (
          <div className="mx-4 mt-3 p-3 bg-emerald-500/10 border border-emerald-500/20 rounded-xl text-emerald-300 text-[12px]">
            ✓ {noticeMessage}
          </div>
        )}

        {/* Connectors List */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
          {loading && (
            <div className="text-center text-xs text-neutral-400 py-4">Loading connector statuses...</div>
          )}
          {connectors.map(c => {
            const isExpanded = expandedId === c.id;
            const busy = actionInProgress === c.id;
            return (
              <div
                key={c.id}
                className="bg-[#222222] border border-[#2E2E2E] rounded-xl overflow-hidden transition-colors"
              >
                <div className="flex items-center justify-between p-3.5 gap-3">
                  <div className="flex items-center gap-3.5 min-w-0 flex-1">
                    <div className="w-10 h-10 rounded-xl bg-[#181818] border border-[#333333] flex items-center justify-center flex-shrink-0 text-white">
                      {c.iconSvg}
                    </div>
                    <div className="flex flex-col min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-[13.5px] font-medium text-white">{c.name}</span>
                        <span className="text-[10px] font-mono text-[#777777] bg-[#161616] px-1.5 py-0.5 rounded border border-[#2A2A2A]">
                          {c.category}
                        </span>
                        {c.connected && c.account_name && (
                          <span className="text-[10.5px] font-mono text-[#35D0BA] bg-[#1C2C26] px-1.5 py-0.5 rounded border border-[#35D0BA]/20 truncate max-w-[200px]">
                            {c.account_name}
                          </span>
                        )}
                        {!c.connected && c.state === 'ERROR' && (
                          <span className="text-[10px] font-mono text-rose-300 bg-rose-950/40 px-1.5 py-0.5 rounded border border-rose-500/30">
                            TOKEN REVOKED / ERROR
                          </span>
                        )}
                      </div>
                      <span className="text-[11.5px] text-[#999999] truncate mt-0.5">
                        {c.description}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {c.connected ? (
                      <>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleRevalidate(c)}
                          className="px-2.5 py-1.5 text-[11.5px] font-medium rounded-lg bg-[#1C2C26] text-[#35D0BA] border border-[#35D0BA]/30 hover:bg-[#223930] transition-colors cursor-pointer disabled:opacity-50"
                        >
                          {busy ? 'Checking...' : 'Verify'}
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleDisconnect(c)}
                          className="px-2.5 py-1.5 text-[11.5px] font-medium rounded-lg bg-[#2A1E20] text-rose-300 border border-rose-500/25 hover:bg-[#362226] transition-colors cursor-pointer disabled:opacity-50"
                        >
                          Disconnect
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => openConfigForm(c)}
                        className="px-3 py-1.5 text-[12px] font-medium rounded-lg bg-[#2A2A2A] text-white border border-[#3A3A3A] hover:bg-[#343434] transition-colors cursor-pointer"
                      >
                        {isExpanded ? 'Close' : c.state === 'ERROR' ? 'Reconnect' : 'Configure'}
                      </button>
                    )}
                  </div>
                </div>

                {isExpanded && !c.connected && (
                  <form
                    onSubmit={e => handleConnectSubmit(e, c)}
                    className="px-4 pb-4 pt-3 border-t border-[#2E2E2E] bg-[#191919] space-y-3"
                  >
                    <p className="text-[11.5px] text-[#A0A0A0]">{c.setupHint}</p>

                    {(c.id === 'github' || c.id === 'notion') && (
                      <input
                        type="password"
                        required
                        value={formValues.access_token || ''}
                        onChange={e => setField('access_token', e.target.value)}
                        placeholder={c.id === 'github' ? 'ghp_... or github_pat_...' : 'ntn_... or secret_...'}
                        className="w-full bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                      />
                    )}

                    {(c.id === 'google_drive' || c.id === 'slack') && (
                      <div className="space-y-2">
                        <input
                          type="password"
                          required={!formValues.refresh_token}
                          value={formValues.access_token || ''}
                          onChange={e => setField('access_token', e.target.value)}
                          placeholder={c.id === 'slack' ? 'Slack OAuth Token (xoxb-... or xoxp-...)' : 'Google OAuth Access Token (ya29...)'}
                          className="w-full bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                        <input
                          type="password"
                          value={formValues.refresh_token || ''}
                          onChange={e => setField('refresh_token', e.target.value)}
                          placeholder="Optional OAuth Refresh Token (for automatic renewal)"
                          className="w-full bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                      </div>
                    )}

                    {c.id === 'jira' && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                        <input
                          type="url"
                          required
                          value={formValues.site_url || ''}
                          onChange={e => setField('site_url', e.target.value)}
                          placeholder="https://your-org.atlassian.net"
                          className="sm:col-span-2 bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                        <input
                          type="email"
                          required
                          value={formValues.email || ''}
                          onChange={e => setField('email', e.target.value)}
                          placeholder="you@company.com"
                          className="bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:border-[#35D0BA]"
                        />
                        <input
                          type="password"
                          required
                          value={formValues.api_token || ''}
                          onChange={e => setField('api_token', e.target.value)}
                          placeholder="Atlassian API Token"
                          className="bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                      </div>
                    )}

                    {c.id === 'postgres' && (
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                        <input
                          type="text"
                          required
                          value={formValues.host || ''}
                          onChange={e => setField('host', e.target.value)}
                          placeholder="db.example.com"
                          className="sm:col-span-2 bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                        <input
                          type="number"
                          required
                          value={formValues.port || '5432'}
                          onChange={e => setField('port', e.target.value)}
                          placeholder="5432"
                          className="bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                        <input
                          type="text"
                          required
                          value={formValues.database || ''}
                          onChange={e => setField('database', e.target.value)}
                          placeholder="Database name"
                          className="bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                        <input
                          type="text"
                          required
                          value={formValues.username || ''}
                          onChange={e => setField('username', e.target.value)}
                          placeholder="Read-only username"
                          className="bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                        <input
                          type="password"
                          required
                          value={formValues.password || ''}
                          onChange={e => setField('password', e.target.value)}
                          placeholder="Password"
                          className="bg-[#111111] border border-[#333333] rounded-lg px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#35D0BA]"
                        />
                      </div>
                    )}

                    <div className="flex justify-end gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => setExpandedId(null)}
                        className="px-3 py-1.5 rounded-lg text-xs text-[#AAAAAA] hover:text-white"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={busy}
                        className="px-3.5 py-1.5 rounded-lg bg-[#35D0BA] hover:bg-[#2bb8a4] text-black font-semibold text-xs transition-colors disabled:opacity-50"
                      >
                        {busy ? 'Validating...' : `Verify & Connect ${c.name}`}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            );
          })}
        </div>

        {/* Footer */}
        <div className="p-3.5 border-t border-[#2C2C2C] bg-[#191919] flex items-center justify-between">
          <span className="text-[11px] text-[#666666]">
            Secrets are encrypted with Fernet AES-128-CBC + HMAC and isolated per user.
          </span>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-[#2A2A2A] hover:bg-[#333333] text-white text-[12.5px] font-medium transition-colors cursor-pointer"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
};
