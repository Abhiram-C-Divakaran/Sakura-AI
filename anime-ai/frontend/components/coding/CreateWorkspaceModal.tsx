import React, { useState, useEffect } from 'react';
import { X, FolderGit2, GitBranch, Loader2, AlertCircle } from 'lucide-react';
import { authFetch } from '../../lib/auth';
import { API_BASE } from '../../lib/api';
import { Workspace } from '../../hooks/useWorkspace';

interface GitHubRepoOption {
  id: number;
  name: string;
  full_name: string;
  clone_url: string;
  default_branch: string;
  private: boolean;
}

interface CreateWorkspaceModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCreateWorkspace: (name: string, repositoryUrl?: string, branch?: string) => Promise<Workspace | null>;
  apiBase?: string;
}

export const CreateWorkspaceModal: React.FC<CreateWorkspaceModalProps> = ({
  isOpen,
  onClose,
  onCreateWorkspace,
  apiBase = API_BASE
}) => {
  const [name, setName] = useState('');
  const [repositoryUrl, setRepositoryUrl] = useState('');
  const [branch, setBranch] = useState('main');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [githubRepos, setGithubRepos] = useState<GitHubRepoOption[]>([]);
  const [loadingRepos, setLoadingRepos] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setError(null);
    let cancelled = false;
    const loadConnectedRepos = async () => {
      setLoadingRepos(true);
      try {
        const res = await authFetch(`${apiBase}/api/v1/integrations/github/repos`);
        if (res.ok && !cancelled) {
          const data = await res.json();
          if (Array.isArray(data?.repositories)) {
            setGithubRepos(data.repositories);
          }
        }
      } catch {
        // GitHub connector is optional; ignore if not connected
      } finally {
        if (!cancelled) setLoadingRepos(false);
      }
    };
    loadConnectedRepos();
    return () => {
      cancelled = true;
    };
  }, [isOpen, apiBase]);

  if (!isOpen) return null;

  const handleSelectRepo = (fullName: string) => {
    const repo = githubRepos.find(r => r.full_name === fullName);
    if (!repo) return;
    setRepositoryUrl(repo.clone_url);
    setBranch(repo.default_branch || 'main');
    if (!name.trim()) {
      setName(repo.name);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError('Workspace name is required.');
      return;
    }
    if (repositoryUrl.trim() && !repositoryUrl.trim().startsWith('https://')) {
      setError('Repository URL must use HTTPS (for example, https://github.com/org/repo.git).');
      return;
    }
    setSubmitting(true);
    try {
      const created = await onCreateWorkspace(
        name.trim(),
        repositoryUrl.trim() || undefined,
        branch.trim() || 'main'
      );
      if (!created) {
        throw new Error('Failed to create coding workspace. Verify the repository URL and permissions.');
      }
      setName('');
      setRepositoryUrl('');
      setBranch('main');
      onClose();
    } catch (err: any) {
      setError(err.message || 'Failed to create coding workspace.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-workspace-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-in fade-in duration-150"
    >
      <div className="bg-[#161616] border border-white/10 rounded-2xl w-full max-w-md shadow-2xl overflow-hidden text-white">
        <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between bg-[#111111]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[#ff7597]/15 border border-[#ff7597]/30 flex items-center justify-center text-[#ff7597]">
              <FolderGit2 className="w-4 h-4" />
            </div>
            <div>
              <h3 id="create-workspace-title" className="text-sm font-semibold text-white">
                New Sakura Code Workspace
              </h3>
              <p className="text-[11px] text-neutral-400">
                Initialize an isolated Git workspace or clone an HTTPS repository
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-neutral-400 hover:text-white hover:bg-white/10 transition-colors"
            aria-label="Close new workspace modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-300 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {githubRepos.length > 0 && (
            <div>
              <label className="block text-xs text-neutral-300 mb-1.5">
                Quick-fill from Connected GitHub ({githubRepos.length})
              </label>
              <select
                defaultValue=""
                onChange={e => handleSelectRepo(e.target.value)}
                className="w-full bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2 text-xs text-neutral-200 focus:outline-none focus:border-[#ff7597]"
              >
                <option value="">Select a GitHub repository (optional)...</option>
                {githubRepos.map(repo => (
                  <option key={repo.id} value={repo.full_name}>
                    {repo.full_name} {repo.private ? '(private)' : '(public)'}
                  </option>
                ))}
              </select>
            </div>
          )}
          {loadingRepos && githubRepos.length === 0 && (
            <div className="text-[11px] text-neutral-500 flex items-center gap-1.5">
              <Loader2 className="w-3 h-3 animate-spin" />
              <span>Checking connected GitHub repositories...</span>
            </div>
          )}

          <div>
            <label className="block text-xs text-neutral-300 mb-1.5">
              Workspace Name <span className="text-rose-400">*</span>
            </label>
            <input
              type="text"
              value={name}
              onChange={e => setName(e.target.value)}
              placeholder="e.g., api-service or scratchpad"
              autoFocus
              className="w-full bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-[#ff7597]"
            />
          </div>

          <div>
            <label className="block text-xs text-neutral-300 mb-1.5">
              HTTPS Repository URL <span className="text-neutral-500">(leave blank for empty Git repo)</span>
            </label>
            <input
              type="url"
              value={repositoryUrl}
              onChange={e => setRepositoryUrl(e.target.value)}
              placeholder="https://github.com/owner/repository.git"
              className="w-full bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2 text-xs text-white font-mono focus:outline-none focus:border-[#ff7597]"
            />
          </div>

          <div>
            <label className="block text-xs text-neutral-300 mb-1.5">Target Branch</label>
            <div className="flex items-center gap-2 bg-[#0e0e0e] border border-white/15 rounded-xl px-3 py-2">
              <GitBranch className="w-3.5 h-3.5 text-[#ff7597]" />
              <input
                type="text"
                value={branch}
                onChange={e => setBranch(e.target.value)}
                placeholder="main"
                className="w-full bg-transparent text-xs text-white font-mono focus:outline-none"
              />
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-white/10">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-xl text-xs text-neutral-300 hover:text-white hover:bg-white/5 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-xl bg-[#ff7597] hover:bg-[#ff5c85] text-black font-semibold text-xs transition-colors flex items-center gap-1.5 disabled:opacity-50"
            >
              {submitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>{submitting ? 'Creating...' : 'Create Workspace'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
