import React, { useState, useEffect, useCallback } from 'react';
import {
  X, User, BarChart3, Brain, ShieldAlert, Download, Trash2,
  Loader2, CheckCircle2, AlertCircle, RefreshCw
} from 'lucide-react';
import { authFetch } from '../lib/auth';
import { API_BASE } from '../lib/api';

interface AccountSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  onLogout: () => void;
  apiBase?: string;
}

type SettingsTab = 'profile' | 'quotas' | 'memories' | 'data';

interface ProfileData {
  id: string;
  username: string;
  email: string | null;
  created_at: string | null;
}

interface QuotaBucket {
  used: number;
  limit: number;
  remaining: number;
}

interface QuotaSummary {
  usage_date?: string;
  quotas?: Record<string, QuotaBucket>;
}

interface MemoryItem {
  id: string;
  content: string;
  memory_type: string;
  confidence: number;
}

interface ExportItem {
  id: string;
  status: string;
  created_at: string | null;
  completed_at?: string | null;
  expires_at?: string | null;
  size_bytes?: number | null;
  error?: string | null;
}

const QUOTA_LABELS: Record<string, string> = {
  chat: 'Chat Requests',
  coding: 'Sakura Code Jobs',
  image: 'Image Generations',
  file_upload: 'Library Uploads',
  export: 'Data Exports'
};

export const AccountSettingsModal: React.FC<AccountSettingsModalProps> = ({
  isOpen,
  onClose,
  onLogout,
  apiBase = API_BASE
}) => {
  const [activeTab, setActiveTab] = useState<SettingsTab>('profile');

  // Profile state
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [emailInput, setEmailInput] = useState('');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');
  const [profileLoading, setProfileLoading] = useState(false);
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  // Quotas state
  const [quotaSummary, setQuotaSummary] = useState<QuotaSummary | null>(null);
  const [quotasLoading, setQuotasLoading] = useState(false);

  // Memories state
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [memoriesLoading, setMemoriesLoading] = useState(false);
  const [deletingMemoryId, setDeletingMemoryId] = useState<string | null>(null);

  // Data exports & account deletion state
  const [exportsList, setExportsList] = useState<ExportItem[]>([]);
  const [exportsLoading, setExportsLoading] = useState(false);
  const [requestingExport, setRequestingExport] = useState(false);
  const [dataError, setDataError] = useState<string | null>(null);
  const [dataNotice, setDataNotice] = useState<string | null>(null);
  const [deletePassword, setDeletePassword] = useState('');
  const [deleteConfirmText, setDeleteConfirmText] = useState('');
  const [deletingAccount, setDeletingAccount] = useState(false);

  const loadProfile = useCallback(async () => {
    setProfileLoading(true);
    setProfileError(null);
    try {
      const res = await authFetch(`${apiBase}/api/v1/auth/me`);
      if (res.ok) {
        const data: ProfileData = await res.json();
        setProfile(data);
        setEmailInput(data.email || '');
      }
    } catch {
      setProfileError('Unable to load account profile.');
    } finally {
      setProfileLoading(false);
    }
  }, [apiBase]);

  const loadQuotas = useCallback(async () => {
    setQuotasLoading(true);
    try {
      const res = await authFetch(`${apiBase}/api/v1/auth/me/quotas`);
      if (res.ok) {
        const data = await res.json();
        setQuotaSummary(data);
      }
    } catch {
      // Ignore transient error
    } finally {
      setQuotasLoading(false);
    }
  }, [apiBase]);

  const loadMemories = useCallback(async () => {
    setMemoriesLoading(true);
    try {
      const res = await authFetch(`${apiBase}/api/v1/memory`);
      if (res.ok) {
        const data = await res.json();
        setMemories(Array.isArray(data) ? data : []);
      }
    } catch {
      // Ignore transient error
    } finally {
      setMemoriesLoading(false);
    }
  }, [apiBase]);

  const loadExports = useCallback(async () => {
    setExportsLoading(true);
    try {
      const res = await authFetch(`${apiBase}/api/v1/auth/me/exports`);
      if (res.ok) {
        const data = await res.json();
        setExportsList(Array.isArray(data) ? data : []);
      }
    } catch {
      // Ignore transient error
    } finally {
      setExportsLoading(false);
    }
  }, [apiBase]);

  useEffect(() => {
    if (!isOpen) return;
    setProfileSuccess(null);
    setProfileError(null);
    setDataError(null);
    setDataNotice(null);
    if (activeTab === 'profile') loadProfile();
    if (activeTab === 'quotas') loadQuotas();
    if (activeTab === 'memories') loadMemories();
    if (activeTab === 'data') loadExports();
  }, [isOpen, activeTab, loadProfile, loadQuotas, loadMemories, loadExports]);

  if (!isOpen) return null;

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setProfileSuccess(null);
    setProfileError(null);

    const emailChanged = (emailInput.trim().toLowerCase() !== (profile?.email || '').trim().toLowerCase());
    const passwordChanged = Boolean(newPassword);

    if (!emailChanged && !passwordChanged) {
      setProfileError('No changes to save.');
      return;
    }

    if (!currentPassword) {
      setProfileError('Enter your current password to confirm account changes.');
      return;
    }

    if (passwordChanged && newPassword !== confirmNewPassword) {
      setProfileError('New password and confirmation do not match.');
      return;
    }

    setProfileSaving(true);
    try {
      const payload: Record<string, any> = {
        current_password: currentPassword
      };
      if (emailChanged) payload.email = emailInput.trim();
      if (passwordChanged) payload.new_password = newPassword;

      const res = await authFetch(`${apiBase}/api/v1/auth/me`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Failed to update profile.' }));
        throw new Error(err.detail || 'Failed to update profile.');
      }

      const updated: ProfileData = await res.json();
      setProfile(updated);
      setEmailInput(updated.email || '');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmNewPassword('');
      setProfileSuccess('Account settings updated successfully.');
    } catch (err: any) {
      setProfileError(err.message || 'Failed to update profile.');
    } finally {
      setProfileSaving(false);
    }
  };

  const handleDeleteMemory = async (id: string) => {
    setDeletingMemoryId(id);
    try {
      const res = await authFetch(`${apiBase}/api/v1/memory/${id}`, { method: 'DELETE' });
      if (res.ok) {
        setMemories(prev => prev.filter(m => m.id !== id));
      }
    } finally {
      setDeletingMemoryId(null);
    }
  };

  const handleRequestExport = async () => {
    setRequestingExport(true);
    setDataError(null);
    setDataNotice(null);
    try {
      const res = await authFetch(`${apiBase}/api/v1/auth/me/export`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Failed to queue data export.' }));
        throw new Error(err.detail || 'Failed to queue data export.');
      }
      setDataNotice('Account data export queued. Refresh status once the background worker completes.');
      await loadExports();
    } catch (err: any) {
      setDataError(err.message || 'Failed to queue data export.');
    } finally {
      setRequestingExport(false);
    }
  };

  const handleDownloadExport = async (exportId: string) => {
    setDataError(null);
    try {
      const res = await authFetch(`${apiBase}/api/v1/auth/me/export/${exportId}/download`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Export download failed.' }));
        throw new Error(err.detail || 'Export download failed.');
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `sakura-account-export-${exportId.slice(0, 8)}.zip`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err: any) {
      setDataError(err.message || 'Export download failed.');
    }
  };

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setDataError(null);
    if (deleteConfirmText.trim() !== 'DELETE') {
      setDataError('Type DELETE in uppercase to confirm permanent account removal.');
      return;
    }
    if (!deletePassword) {
      setDataError('Enter your current password to confirm account deletion.');
      return;
    }
    setDeletingAccount(true);
    try {
      const res = await authFetch(`${apiBase}/api/v1/auth/me`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          password: deletePassword,
          confirm: 'DELETE'
        })
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Account deletion failed.' }));
        throw new Error(err.detail || 'Account deletion failed.');
      }
      onClose();
      onLogout();
    } catch (err: any) {
      setDataError(err.message || 'Account deletion failed.');
    } finally {
      setDeletingAccount(false);
    }
  };

  const quotaEntries = Object.entries(quotaSummary?.quotas || {});

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="account-settings-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-in fade-in duration-150"
    >
      <div className="bg-[#161616] border border-white/10 rounded-2xl w-full max-w-2xl shadow-2xl overflow-hidden flex flex-col max-h-[88vh] text-white">
        {/* Header */}
        <div className="px-6 py-4 border-b border-white/10 flex items-center justify-between bg-[#111111]">
          <div>
            <h2 id="account-settings-title" className="text-base font-semibold text-white">
              Account Settings
            </h2>
            <p className="text-xs text-neutral-400">
              Manage profile security, daily quotas, assistant memories, and data privacy
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-neutral-400 hover:text-white hover:bg-white/10 transition-colors"
            aria-label="Close account settings"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Navigation Tabs */}
        <div className="flex border-b border-white/10 bg-[#121212] px-4 pt-2 gap-1 overflow-x-auto">
          {[
            { id: 'profile', label: 'Profile & Security', icon: User },
            { id: 'quotas', label: 'Daily Quotas', icon: BarChart3 },
            { id: 'memories', label: 'Memories', icon: Brain },
            { id: 'data', label: 'Data & Account', icon: ShieldAlert }
          ].map(tab => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id as SettingsTab)}
                className={`flex items-center gap-2 px-3.5 py-2.5 text-xs font-medium border-b-2 transition-colors whitespace-nowrap ${
                  active
                    ? 'border-[#ff7597] text-[#ff7597]'
                    : 'border-transparent text-neutral-400 hover:text-neutral-200'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {activeTab === 'profile' && (
            profileLoading ? (
              <div className="flex items-center justify-center py-12 text-neutral-400 text-xs gap-2">
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Loading profile...</span>
              </div>
            ) : (
              <form onSubmit={handleSaveProfile} className="space-y-4">
                {profileSuccess && (
                  <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 text-xs flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    <span>{profileSuccess}</span>
                  </div>
                )}
                {profileError && (
                  <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-300 text-xs flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0" />
                    <span>{profileError}</span>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs text-neutral-400 mb-1.5">Username</label>
                    <input
                      type="text"
                      value={profile?.username || ''}
                      disabled
                      className="w-full bg-[#0e0e0e] border border-white/10 rounded-xl px-3 py-2 text-xs text-neutral-400 font-mono cursor-not-allowed"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-neutral-400 mb-1.5">Email Address</label>
                    <input
                      type="email"
                      value={emailInput}
                      onChange={e => setEmailInput(e.target.value)}
                      placeholder="you@example.com"
                      className="w-full bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-[#ff7597]"
                    />
                  </div>
                </div>

                <div className="pt-2 border-t border-white/10 space-y-3">
                  <p className="text-xs font-medium text-neutral-300">Change Password (optional)</p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-[11px] text-neutral-400 mb-1">New Password</label>
                      <input
                        type="password"
                        value={newPassword}
                        onChange={e => setNewPassword(e.target.value)}
                        placeholder="Min 8 chars, letter + digit"
                        className="w-full bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-[#ff7597]"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-neutral-400 mb-1">Confirm New Password</label>
                      <input
                        type="password"
                        value={confirmNewPassword}
                        onChange={e => setConfirmNewPassword(e.target.value)}
                        placeholder="Repeat new password"
                        className="w-full bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-[#ff7597]"
                      />
                    </div>
                  </div>
                </div>

                <div className="pt-2 border-t border-white/10">
                  <label className="block text-xs text-neutral-300 mb-1.5">
                    Current Password <span className="text-rose-400">*</span>
                  </label>
                  <input
                    type="password"
                    value={currentPassword}
                    onChange={e => setCurrentPassword(e.target.value)}
                    placeholder="Required to save email or password changes"
                    className="w-full bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-[#ff7597]"
                  />
                </div>

                <div className="flex justify-end pt-2">
                  <button
                    type="submit"
                    disabled={profileSaving}
                    className="px-4 py-2 rounded-xl bg-[#ff7597] hover:bg-[#ff5c85] text-black font-semibold text-xs transition-colors disabled:opacity-50"
                  >
                    {profileSaving ? 'Saving...' : 'Save Changes'}
                  </button>
                </div>
              </form>
            )
          )}

          {activeTab === 'quotas' && (
            quotasLoading ? (
              <div className="flex items-center justify-center py-12 text-neutral-400 text-xs gap-2">
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Loading usage quotas...</span>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between text-xs text-neutral-400">
                  <span>UTC Usage Window: <strong className="text-neutral-200 font-mono">{quotaSummary?.usage_date || 'Today'}</strong></span>
                  <button
                    type="button"
                    onClick={loadQuotas}
                    className="flex items-center gap-1 text-neutral-400 hover:text-white transition-colors"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    <span>Refresh</span>
                  </button>
                </div>

                {quotaEntries.length === 0 ? (
                  <p className="text-xs text-neutral-400 py-6 text-center">No quota telemetry recorded yet today.</p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {quotaEntries.map(([key, bucket]) => {
                      const pct = bucket.limit > 0 ? Math.min(100, Math.round((bucket.used / bucket.limit) * 100)) : 0;
                      return (
                        <div key={key} className="p-3.5 rounded-xl bg-[#101010] border border-white/10 space-y-2">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-medium text-neutral-200">{QUOTA_LABELS[key] || key}</span>
                            <span className="font-mono text-neutral-400">{bucket.used} / {bucket.limit}</span>
                          </div>
                          <div className="h-1.5 rounded-full bg-white/10 overflow-hidden">
                            <div
                              className={`h-full rounded-full ${pct >= 90 ? 'bg-rose-400' : 'bg-[#ff7597]'}`}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <div className="text-[11px] text-neutral-500">
                            {bucket.remaining} remaining today
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )
          )}

          {activeTab === 'memories' && (
            memoriesLoading ? (
              <div className="flex items-center justify-center py-12 text-neutral-400 text-xs gap-2">
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Loading memories...</span>
              </div>
            ) : memories.length === 0 ? (
              <div className="py-10 text-center space-y-1">
                <p className="text-xs text-neutral-300 font-medium">No stored memories yet</p>
                <p className="text-[11px] text-neutral-500">
                  Sakura extracts helpful context and preferences across conversations automatically.
                </p>
              </div>
            ) : (
              <div className="space-y-2.5">
                {memories.map(m => (
                  <div
                    key={m.id}
                    className="p-3 rounded-xl bg-[#101010] border border-white/10 flex items-start justify-between gap-3"
                  >
                    <div className="space-y-1 min-w-0">
                      <span className="inline-block text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-white/5 text-[#ff7597]">
                        {m.memory_type || 'fact'}
                      </span>
                      <p className="text-xs text-neutral-200 leading-relaxed break-words">{m.content}</p>
                    </div>
                    <button
                      type="button"
                      disabled={deletingMemoryId === m.id}
                      onClick={() => handleDeleteMemory(m.id)}
                      className="p-1.5 rounded-lg text-neutral-500 hover:text-rose-400 hover:bg-rose-500/10 transition-colors shrink-0"
                      title="Delete memory"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )
          )}

          {activeTab === 'data' && (
            <div className="space-y-6">
              {dataNotice && (
                <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 text-xs flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                  <span>{dataNotice}</span>
                </div>
              )}
              {dataError && (
                <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-300 text-xs flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0" />
                  <span>{dataError}</span>
                </div>
              )}

              {/* Data Export Section */}
              <div className="p-4 rounded-xl bg-[#101010] border border-white/10 space-y-3">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h3 className="text-xs font-semibold text-white">Portable Account Data Export</h3>
                    <p className="text-[11px] text-neutral-400 mt-0.5">
                      Generate a downloadable archive of your conversations, memories, and metadata.
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={loadExports}
                      className="p-1.5 rounded-lg border border-white/10 text-neutral-400 hover:text-white"
                      title="Refresh export jobs"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${exportsLoading ? 'animate-spin' : ''}`} />
                    </button>
                    <button
                      type="button"
                      disabled={requestingExport}
                      onClick={handleRequestExport}
                      className="px-3 py-1.5 rounded-lg bg-white text-black hover:bg-neutral-200 font-medium text-xs transition-colors disabled:opacity-50"
                    >
                      {requestingExport ? 'Queueing...' : 'Request Export'}
                    </button>
                  </div>
                </div>

                {exportsList.length > 0 && (
                  <div className="pt-2 border-t border-white/5 space-y-2">
                    {exportsList.slice(0, 5).map(exp => (
                      <div key={exp.id} className="flex items-center justify-between text-xs py-1.5 px-2.5 rounded-lg bg-white/[0.02]">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="font-mono text-[11px] text-neutral-300">{exp.id.slice(0, 8)}</span>
                          <span className={`text-[10px] font-mono px-1.5 py-0.5 rounded ${
                            exp.status === 'COMPLETED'
                              ? 'bg-emerald-500/15 text-emerald-300'
                              : exp.status === 'FAILED' || exp.status === 'EXPIRED'
                              ? 'bg-rose-500/15 text-rose-300'
                              : 'bg-amber-500/15 text-amber-300'
                          }`}>
                            {exp.status}
                          </span>
                        </div>
                        {exp.status === 'COMPLETED' && (
                          <button
                            type="button"
                            onClick={() => handleDownloadExport(exp.id)}
                            className="flex items-center gap-1 text-[#ff7597] hover:underline font-medium"
                          >
                            <Download className="w-3.5 h-3.5" />
                            <span>Download</span>
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Danger Zone: Self-Service Account Deletion */}
              <form onSubmit={handleDeleteAccount} className="p-4 rounded-xl bg-rose-950/20 border border-rose-500/30 space-y-3">
                <div>
                  <h3 className="text-xs font-semibold text-rose-300">Delete Account Permanently</h3>
                  <p className="text-[11px] text-neutral-400 mt-0.5">
                    Cancels active tasks, purges repository workspaces and stored files, and permanently removes your account.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="password"
                    value={deletePassword}
                    onChange={e => setDeletePassword(e.target.value)}
                    placeholder="Current password"
                    className="bg-[#0e0e0e] border border-rose-500/30 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-rose-400"
                  />
                  <input
                    type="text"
                    value={deleteConfirmText}
                    onChange={e => setDeleteConfirmText(e.target.value)}
                    placeholder="Type DELETE to confirm"
                    className="bg-[#0e0e0e] border border-rose-500/30 rounded-xl px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-rose-400"
                  />
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={deletingAccount}
                    className="px-3.5 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-semibold text-xs transition-colors disabled:opacity-50"
                  >
                    {deletingAccount ? 'Deleting Account...' : 'Permanently Delete Account'}
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

