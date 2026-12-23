// Helpers shared by all contract classes: state access, authorisation, validation and time.
// Everything here must give the same result on every peer.
import type { Context } from 'fabric-contract-api';
import stringify from 'json-stringify-deterministic';
import { type Batch, MAX_GROUP, type Organisation, type Role } from './model';

export type Kind = 'ORG' | 'BATCH' | 'UNIT' | 'SHIP' | 'RECALL';

// A thrown error rejects the whole transaction, so nothing is written.
export function fail(code: string, detail: string): never {
    throw new Error(`${code}: ${detail}`);
}

export async function find<T>(ctx: Context, kind: Kind, id: string): Promise<T | undefined> {
    const bytes = await ctx.stub.getState(ctx.stub.createCompositeKey(kind, [id]));
    // A missing key reads as empty.
    return bytes.length ? JSON.parse(Buffer.from(bytes).toString()) as T : undefined;
}

export async function load<T>(ctx: Context, kind: Kind, id: string): Promise<T> {
    return await find<T>(ctx, kind, id) ?? fail('NOT_FOUND', `no ${kind} with ID ${id}`);
}

export async function save<T>(ctx: Context, kind: Kind, id: string, value: T): Promise<void> {
    // Sorted keys: every endorsing peer must write identical bytes.
    await ctx.stub.putState(ctx.stub.createCompositeKey(kind, [id]), Buffer.from(stringify(value)));
}

// A recall that is only REQUESTED does not stop anything.
export async function loadUnrecalledBatch(ctx: Context, batchId: string): Promise<Batch> {
    const batch = await load<Batch>(ctx, 'BATCH', batchId);
    if (batch.recallStatus === 'RECALLED') {
        fail('RECALLED', `batch ${batchId} is recalled`);
    }
    return batch;
}

// The caller comes from the certificate, never from a parameter.
export async function requireCaller(ctx: Context, ...roles: Role[]): Promise<Organisation> {
    const mspId = ctx.clientIdentity.getMSPID();
    const org = await find<Organisation>(ctx, 'ORG', mspId);
    if (!org || !roles.includes(org.role)) {
        fail('UNAUTHORISED', `${mspId} may not call this function`);
    }
    if (org.status !== 'APPROVED') {
        fail('ORG_NOT_APPROVED', `${mspId} is ${org.status}`);
    }
    return org;
}

export function checkId(value: string, name: string): void {
    if (!/^[A-Za-z0-9-]{8,64}$/.test(value)) {
        fail('INVALID_INPUT', `${name} must be 8 to 64 letters, digits or hyphens`);
    }
}

export function checkMspId(value: string, name: string): void {
    if (!/^[A-Za-z0-9]{1,64}$/.test(value)) {
        fail('INVALID_INPUT', `${name} must be 1 to 64 letters or digits`);
    }
}

export function checkHash(value: string, name: string): void {
    if (!/^[0-9a-f]{64}$/.test(value)) {
        fail('INVALID_INPUT', `${name} must be 64 lowercase hex characters`);
    }
}

export function checkDate(value: string, name: string): void {
    const date = new Date(`${value}T00:00:00Z`);
    // JavaScript rolls 30 February over into March, so compare the date back with the input.
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== value) {
        fail('INVALID_INPUT', `${name} must be a real date written YYYY-MM-DD`);
    }
}

// Lists travel as JSON strings. Callers still have to check each entry.
export function parseList(json: string, name: string): unknown[] {
    let list: unknown;
    try {
        list = JSON.parse(json);
    } catch {
        // Left undefined, so the check below rejects it.
    }
    if (!Array.isArray(list) || list.length === 0) {
        fail('INVALID_INPUT', `${name} must be a non-empty JSON array`);
    }
    if (list.length > MAX_GROUP) {
        fail('GROUP_TOO_LARGE', `${name} may hold at most ${MAX_GROUP} entries`);
    }
    return list;
}

// A read cannot see this transaction's own writes, so repeats in a list are checked here.
export function checkNoRepeats(ids: string[], name: string): void {
    if (new Set(ids).size !== ids.length) {
        fail('INVALID_INPUT', `${name} repeats a unitId`);
    }
}

// The client's claimed time is the same on every peer; a peer's own clock is not.
export function claimedDate(ctx: Context): string {
    const millis = ctx.stub.getTxTimestamp().seconds.toNumber() * 1000;
    return new Date(millis).toISOString().slice(0, 10);
}

export function emit(ctx: Context, name: string, payload: object): void {
    ctx.stub.setEvent(name, Buffer.from(stringify(payload)));
}
