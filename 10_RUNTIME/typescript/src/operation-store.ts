/** Inactive host-only operation journal. Never import conversation state as authority.
 * Filesystem access must be confined independently; this is not an OS sandbox.
 */
import { createHash } from "node:crypto";
import { closeSync, constants, fsyncSync, lstatSync, openSync, realpathSync, statSync } from "node:fs";
import { isAbsolute, join, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";

// These are actual before_tool_call context fields, not model arguments.
// That hook has no messageId: do not invent one or infer human origin.
export type OperationSource = {
  agentId: string; sessionKey: string; sessionId: string; runId: string; toolCallId: string;
};
export type OperationRequest = {
  actionIdentifier: string; targetPath: string; preparationIdentifier: string;
  stateFingerprint: string; baselineSha256: string; replacementSha256: string;
};
export type StoredOperation = {
  id: string; source: OperationSource; request: OperationRequest;
  phase: "prepared" | "dispatching" | "completed" | "unknown";
  receipt: unknown; authority_effect: "none";
};
type Config = { stateDir: string; workspaceRoot: string };
const hash = (text: string) => createHash("sha256").update(text).digest("hex");
const digest = (v: unknown): v is string => typeof v === "string" && /^[a-f0-9]{64}$/.test(v);
const text = (v: unknown): v is string => typeof v === "string" && v.length > 0
  && Buffer.byteLength(v, "utf8") <= 2048 && !/[\x00-\x1f\x7f]/.test(v);
function exact(v: unknown, keys: string[]): asserts v is Record<string, unknown> {
  if (!v || typeof v !== "object" || Array.isArray(v) ||
      ![Object.prototype, null].includes(Object.getPrototypeOf(v)) ||
      Object.keys(v).sort().join() !== [...keys].sort().join()) throw Error("operation_shape_invalid");
}
const sourceKeys = ["agentId", "sessionKey", "sessionId", "runId", "toolCallId"];
const requestKeys = ["actionIdentifier", "targetPath", "preparationIdentifier", "stateFingerprint", "baselineSha256", "replacementSha256"];
function sourceBody(source: OperationSource): string {
  exact(source, sourceKeys);
  if (!Object.values(source).every(text)) throw Error("operation_source_missing");
  return JSON.stringify(Object.fromEntries([...sourceKeys].sort().map(k => [k, source[k as keyof OperationSource]])));
}
function requestBody(request: OperationRequest): string {
  exact(request, requestKeys);
  if (!Object.values(request).every(text) || !isAbsolute(request.targetPath) || resolve(request.targetPath) !== request.targetPath ||
      ![request.stateFingerprint, request.baselineSha256, request.replacementSha256].every(digest)) {
    throw Error("operation_request_invalid");
  }
  return JSON.stringify(Object.fromEntries([...requestKeys].sort().map(k => [k, request[k as keyof OperationRequest]])));
}
function locations(config: Config) {
  const { stateDir, workspaceRoot } = config;
  if (![stateDir, workspaceRoot].every(p => typeof p === "string" && isAbsolute(p) && realpathSync(p) === p)) {
    throw Error("operation_directory_noncanonical");
  }
  const dir = statSync(stateDir);
  if (!dir.isDirectory() || dir.uid !== process.getuid?.() || (dir.mode & 0o077) !== 0 || !statSync(workspaceRoot).isDirectory()) {
    throw Error("operation_private_directory_required");
  }
  return { file: join(stateDir, "operations.sqlite3"), workspace: workspaceRoot };
}

export function initializeOperationStore(config: Config): void {
  const { file, workspace } = locations(config);
  const fd = openSync(file, constants.O_CREAT | constants.O_EXCL | constants.O_WRONLY | constants.O_NOFOLLOW, 0o600);
  closeSync(fd);
  const db = new DatabaseSync(file);
  try {
    db.exec("PRAGMA synchronous=FULL; BEGIN IMMEDIATE; CREATE TABLE metadata (workspace TEXT NOT NULL, version INTEGER NOT NULL);" +
      "CREATE TABLE operations (id TEXT PRIMARY KEY, source TEXT NOT NULL UNIQUE, body TEXT NOT NULL, phase TEXT NOT NULL, receipt TEXT);");
    db.prepare("INSERT INTO metadata VALUES (?,1)").run(workspace);
    db.exec("COMMIT");
  } finally { db.close(); } // Preserve incomplete initialization; never recreate silently.
  const dir = openSync(config.stateDir, constants.O_RDONLY | constants.O_DIRECTORY | constants.O_NOFOLLOW);
  try { fsyncSync(dir); } finally { closeSync(dir); }
}

export class OperationStore {
  private config: Config;
  constructor(config: Config) { this.config = { ...config }; }
  private transaction<T>(write: boolean, fn: (db: DatabaseSync) => T): T {
    const { file, workspace } = locations(this.config);
    const info = lstatSync(file);
    if (!info.isFile() || info.nlink !== 1 || info.uid !== process.getuid?.() || (info.mode & 0o077) !== 0) {
      throw Error("operation_private_database_required");
    }
    const db = new DatabaseSync(file, { readOnly: !write });
    try {
      db.exec("PRAGMA busy_timeout=500; PRAGMA synchronous=FULL; " + (write ? "BEGIN IMMEDIATE" : "BEGIN"));
      const meta = db.prepare("SELECT workspace,version FROM metadata").all();
      if (meta.length !== 1 || meta[0].workspace !== workspace || meta[0].version !== 1) throw Error("operation_workspace_mismatch");
      const value = fn(db); db.exec("COMMIT"); return value;
    } finally { db.close(); }
  }
  private get(db: DatabaseSync, id: string, session: Pick<OperationSource, "agentId" | "sessionKey" | "sessionId">): StoredOperation {
    if (!digest(id)) throw Error("operation_id_invalid");
    exact(session, ["agentId", "sessionKey", "sessionId"]);
    const row = db.prepare("SELECT source,body,phase,receipt FROM operations WHERE id=?").get(id);
    if (!row) throw Error("operation_not_found");
    const source = JSON.parse(String(row.source)) as OperationSource;
    const request = JSON.parse(String(row.body)) as OperationRequest;
    if (sourceBody(source) !== row.source || requestBody(request) !== row.body ||
        hash(this.config.workspaceRoot + "\n" + row.source + "\n" + row.body) !== id ||
        !["prepared", "dispatching", "completed", "unknown"].includes(String(row.phase))) throw Error("operation_record_invalid");
    if (source.agentId !== session.agentId || source.sessionKey !== session.sessionKey || source.sessionId !== session.sessionId) {
      throw Error("operation_session_mismatch");
    }
    return { id, source, request, phase: row.phase as StoredOperation["phase"],
      receipt: row.receipt === null ? null : JSON.parse(String(row.receipt)), authority_effect: "none" };
  }
  prepare(source: OperationSource, request: OperationRequest): StoredOperation {
    const encodedSource = sourceBody(source), body = requestBody(request);
    const id = hash(this.config.workspaceRoot + "\n" + encodedSource + "\n" + body);
    const session = { agentId: source.agentId, sessionKey: source.sessionKey, sessionId: source.sessionId };
    return this.transaction(true, db => {
      const row = db.prepare("SELECT id,source,body FROM operations WHERE source=?").get(encodedSource);
      if (row && (row.id !== id || row.source !== encodedSource || row.body !== body)) throw Error("operation_request_conflict");
      if (!row) {
        if (realpathSync(request.targetPath) !== request.targetPath) throw Error("operation_target_noncanonical");
        // A new host call/ID cannot evade an unresolved effect on the same target.
        for (const pending of db.prepare("SELECT body FROM operations WHERE phase != 'completed'").all()) {
          const prior = JSON.parse(String(pending.body)) as OperationRequest;
          requestBody(prior);
          if (prior.targetPath === request.targetPath) throw Error("operation_target_requires_reconciliation");
        }
        db.prepare("INSERT INTO operations VALUES (?,?,?,'prepared',NULL)").run(id, encodedSource, body);
      }
      return this.get(db, id, session);
    });
  }
  read(id: string, session: Pick<OperationSource, "agentId" | "sessionKey" | "sessionId">): StoredOperation {
    return this.transaction(false, db => this.get(db, id, session));
  }
  claim(id: string, session: Pick<OperationSource, "agentId" | "sessionKey" | "sessionId">): StoredOperation {
    return this.transaction(true, db => {
      const record = this.get(db, id, session);
      if (record.phase !== "prepared") throw Error("operation_requires_reconciliation");
      db.prepare("UPDATE operations SET phase='dispatching' WHERE id=?").run(id);
      return { ...record, phase: "dispatching" };
    });
  }
  finish(id: string, session: Pick<OperationSource, "agentId" | "sessionKey" | "sessionId">, receipt: unknown): void {
    const body = JSON.stringify(receipt);
    if (!body || Buffer.byteLength(body, "utf8") > 64 * 1024) throw Error("operation_receipt_invalid");
    this.transaction(true, db => {
      const record = this.get(db, id, session);
      if (record.phase !== "dispatching") throw Error("operation_requires_reconciliation");
      db.prepare("UPDATE operations SET phase='completed',receipt=? WHERE id=?").run(body, id);
    });
  }
  markUnknown(id: string, session: Pick<OperationSource, "agentId" | "sessionKey" | "sessionId">): void {
    this.transaction(true, db => {
      const record = this.get(db, id, session);
      if (record.phase === "dispatching") db.prepare("UPDATE operations SET phase='unknown' WHERE id=?").run(id);
    });
  }
}
