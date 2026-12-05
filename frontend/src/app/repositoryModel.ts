export type RepositoryConnection = {
  id: string;
  provider: string;
  project_id: string;
  repository: string;
  repository_id: string;
  state: string;
  poll_enabled: boolean;
  last_success_at: string | null;
};

export type GitHubAccountStatus = { linked: boolean; authorized: boolean; login: string | null; installUrl: string | null; connectionError?: string | null };
export type GitHubAccountRepository = { id: number; fullName: string; url: string };

export type Repository = {
  key: string;
  name: string;
  connections: RepositoryConnection[];
  lastSuccessAt: string | null;
};

export function groupRepositories(connections: RepositoryConnection[]): Repository[] {
  const groups = new Map<string, Repository>();
  for (const connection of connections) {
    const key = `${connection.provider}:${connection.repository_id}`;
    const group = groups.get(key) || { key, name: connection.repository, connections: [], lastSuccessAt: null };
    group.connections.push(connection);
    if (connection.last_success_at && (!group.lastSuccessAt || connection.last_success_at > group.lastSuccessAt)) {
      group.lastSuccessAt = connection.last_success_at;
    }
    groups.set(key, group);
  }
  return [...groups.values()].sort((a, b) => a.name.localeCompare(b.name) || a.key.localeCompare(b.key));
}
