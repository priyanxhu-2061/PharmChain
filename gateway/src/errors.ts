// An error that is safe to send to the caller: the code and message hold no internal detail.
// "logNote" is for our own log only.
export class ApiError extends Error {
    constructor(readonly status: number, readonly code: string, message: string,
        readonly txId?: string, readonly logNote?: string) {
        super(message);
    }
}
