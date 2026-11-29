export interface User {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  is_admin: boolean;
  created_at: string;
}

export interface Token {
  access_token: string;
  token_type: string;
  user: User;
}

export interface AuthConfig {
  registration_enabled: boolean;
}

export interface BuildInfo {
  version: string;
  git_commit: string;
  build_time: string;
  environment: string;
  public_url: string;
  api_docs_url: string;
  openapi_url: string;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  key?: string;
}

export interface PublicConfig {
  tmdb_enabled: boolean;
  notion_api_enabled: boolean;
  max_import_kb: number;
  max_guest_link_hours: number;
}

export interface Service {
  key: string;
  label: string;
}

export type Role = "leader" | "member" | "guest";
export type EntryKind = "movie" | "tv";
export type EntryStatus = "deck" | "watched" | "abandoned";
export type SessionState = "lobby" | "countdown" | "playing" | "finished" | "cancelled";

export interface Member {
  id: string;
  display_name: string;
  role: Role;
  has_account: boolean;
  email: string | null;
  expires_at: string | null;
}

export interface PartySummary {
  id: string;
  name: string;
  services: string[];
  member_count: number;
  deck_count: number;
  watched_count: number;
  my_role: Role;
}

export interface Party {
  id: string;
  name: string;
  services: string[];
  allow_series_ratings: boolean;
  countdown_seconds: number;
  plex_url: string | null;
  plex_configured: boolean;
  me: Member;
  members: Member[];
  created_at: string;
}

export interface Rating {
  member_id: string;
  score: number;
}

export interface Entry {
  id: string;
  kind: EntryKind;
  title: string;
  year: number | null;
  season: number | null;
  status: EntryStatus;
  service: string | null;
  tags: string[];
  runtime_minutes: number | null;
  release_date: string | null;
  watched_on: string | null;
  notes: string;
  poster_url: string | null;
  tmdb_id: number | null;
  plex_key: string | null;
  added_by_id: string | null;
  created_at: string;
  ratings: Rating[];
  average: number | null;
  my_score: number | null;
  votes: number;
  voted: boolean;
}

export interface EntryInput {
  kind: EntryKind;
  title: string;
  year?: number | null;
  season?: number | null;
  service?: string | null;
  tags?: string[];
  status?: EntryStatus;
  notes?: string;
  poster_url?: string | null;
  tmdb_id?: number | null;
  plex_key?: string | null;
  runtime_minutes?: number | null;
}

export interface Candidate {
  source: "plex" | "tmdb";
  kind: EntryKind;
  title: string;
  year: number | null;
  overview: string;
  poster_url: string | null;
  service: string | null;
  tmdb_id: number | null;
  plex_key: string | null;
  runtime_minutes: number | null;
}

export interface RandomResult {
  mode: "deck" | "discover";
  entry: Entry | null;
  candidate: Candidate | null;
  pool_size: number;
}

export interface Invite {
  id: string;
  role: Role;
  label: string;
  prefix: string;
  expires_at: string;
  max_uses: number | null;
  uses: number;
  revoked: boolean;
  created_at: string;
  token?: string;
  url?: string;
}

export interface InvitePreview {
  party_name: string;
  role: Role;
  valid: boolean;
  reason: string | null;
  expires_at: string;
}

export interface GuestSession {
  access_token: string;
  party_id: string;
  member: Member;
  expires_at: string;
}

export interface Participant {
  member_id: string;
  display_name: string;
  ready: boolean;
  active: boolean;
}

export interface SyncSession {
  id: string;
  state: SessionState;
  entry: Entry | null;
  countdown_seconds: number;
  play_at: string | null;
  server_now: string;
  participants: Participant[];
  created_at: string;
}

export interface ImportRater {
  column: string;
  name: string;
  member_id: string | null;
}

export interface ImportSummary {
  dry_run: boolean;
  rows: number;
  created: number;
  updated: number;
  skipped: number;
  by_status: Record<string, number>;
  raters: ImportRater[];
  placeholders_created: string[];
  warnings: string[];
}

export interface PlexStatus {
  ok: boolean;
  server_name: string | null;
  libraries: string[];
  error: string | null;
}

export interface VoteResult {
  votes: number;
  voted: boolean;
}
