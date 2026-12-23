// An in-memory stand-in for one Fabric channel, so contracts can be tested without a network.
import type { Context } from 'fabric-contract-api';
import Long from 'long';

interface Version {
    txId: string;
    value: Uint8Array;
    // History timestamps have plain-number seconds in fabric-shim, unlike getTxTimestamp().
    timestamp: { seconds: number; nanos: number };
    isDelete: boolean;
}

export class FakeLedger {
    state = new Map<string, Uint8Array>();
    events: { name: string; payload: Buffer }[] = [];
    now = new Date('2027-01-15T10:00:00Z');
    private history = new Map<string, Version[]>();
    private txCount = 0;

    // Runs one transaction as a member of the given organisation.
    async run<T>(mspId: string, action: (ctx: Context) => Promise<T>): Promise<T> {
        const writes = new Map<string, Uint8Array>();
        let event: { name: string; payload: Buffer } | undefined;
        const txId = `tx${++this.txCount}`;
        const millis = this.now.getTime();
        const seconds = Math.floor(millis / 1000);
        const nanos = (millis % 1000) * 1_000_000;

        const stub = {
            createCompositeKey: (type: string, parts: string[]) => `\u0000${[type, ...parts].join('\u0000')}\u0000`,
            // As in Fabric, reads see only committed data, not this transaction's writes.
            getState: async (key: string) => this.state.get(key) ?? new Uint8Array(),
            putState: async (key: string, value: Uint8Array) => { writes.set(key, value); },
            // As in Fabric, only the last event of a transaction is kept.
            setEvent: (name: string, payload: Buffer) => { event = { name, payload }; },
            getTxID: () => txId,
            getTxTimestamp: () => ({ seconds: Long.fromNumber(seconds), nanos }),
            getHistoryForKey: (key: string) => {
                const versions = [...(this.history.get(key) ?? [])];
                // The same shape as HistoryQueryIterator in fabric-shim's lib/iterators.js.
                const iterator = {
                    next: async () => versions.length
                        ? { done: false, value: versions.shift()! }
                        : { done: true, value: undefined },
                    close: async () => {},
                    [Symbol.asyncIterator]() { return this; },
                };
                // The real method returns a promise that also works with `for await`.
                return Object.assign(Promise.resolve(iterator), { [Symbol.asyncIterator]: () => iterator });
            },
        };
        const ctx = { stub, clientIdentity: { getMSPID: () => mspId } } as unknown as Context;

        // If the action throws, nothing below runs, so nothing is committed.
        const result = await action(ctx);

        for (const [key, value] of writes) {
            this.state.set(key, value);
            const version = { txId, value, timestamp: { seconds, nanos }, isDelete: false };
            // Newest first, like the real ledger.
            this.history.set(key, [version, ...(this.history.get(key) ?? [])]);
        }
        if (event) {
            this.events.push(event);
        }
        // Keep transaction times distinct, so that a test can tell them apart. History is in
        // commit order, not time order: a client may claim any time.
        this.now = new Date(this.now.getTime() + 1);
        return result;
    }
}
