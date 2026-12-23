// An error that is safe to send to the caller: the code and message hold no internal detail.
export class ApiError extends Error {
    constructor(readonly status: number, readonly code: string, message: string, readonly txId?: string) {
        super(message);
    }
}
