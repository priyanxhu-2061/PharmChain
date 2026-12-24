// The HTTP routes. The order matters: token first, then operation name, then the body.
import type { KeyObject } from 'node:crypto';
import express, { type ErrorRequestHandler, type RequestHandler } from 'express';
import { ApiError } from './errors';
import type { Ledger } from './fabric';
import { createLabels } from './labels';
import { buildArgs, invalidInput, OPERATIONS } from './operations';
import type { VerifyToken } from './token';

interface Options {
    mspId: string;
    verifyToken: VerifyToken;
    ledger: Ledger;
    // Missing where no labels are signed.
    labelKey?: KeyObject;
    log: (line: string) => void;
}

const unknownOperation = () => new ApiError(404, 'UNKNOWN_OPERATION', 'there is no such operation');

export function createApp({ mspId, verifyToken, ledger, labelKey, log }: Options) {
    const labels = createLabels(mspId, labelKey, ledger);
    const app = express();
    app.disable('x-powered-by');

    // One line per request, except a health check that succeeded: Docker asks every few seconds,
    // which would bury the other lines. A line holds no token, no body, no address text from the caller and no
    // error message. A failure of the ledger adds where it happened (fabric.ts), any other
    // failure of ours its class name.
    app.use((req, res, next) => {
        const start = Date.now();
        res.on('close', () => {
            if (res.locals.operation === 'health' && res.writableFinished && res.statusCode < 400) {
                return;
            }
            // If the caller left first, the status was never sent, so do not log it.
            const status = res.writableFinished ? res.statusCode : 'aborted';
            const note = res.locals.logNote ? ` ${res.locals.logNote}` : '';
            log(`${req.method} ${res.locals.operation ?? '-'} ${status} ${Date.now() - start}ms${note}`);
        });
        next();
    });

    app.get('/health', (_req, res) => {
        res.locals.operation = 'health';
        res.json({ mspId });
    });

    const authenticate: RequestHandler = async (req, res, next) => {
        const [scheme, token] = (req.headers.authorization ?? '').split(' ');
        const { role } = await verifyToken(scheme === 'Bearer' && token ? token : '');
        res.locals.role = role;
        next();
    };

    // The name goes in the log, and is given before the token check, so that a refused call
    // is logged with it too.
    const operationName: RequestHandler<{ name: string }> = (req, res, next) => {
        if (Object.hasOwn(OPERATIONS, req.params.name)) {
            res.locals.operation = req.params.name;
        }
        next();
    };
    const named = (name: string): RequestHandler => (_req, res, next) => {
        res.locals.operation = name;
        next();
    };

    const manufacturerOnly: RequestHandler = (_req, res, next) => {
        if (res.locals.role !== 'MANUFACTURER') {
            throw new ApiError(403, 'ROLE_NOT_ALLOWED', 'only a manufacturer signs labels');
        }
        next();
    };

    // hasOwn, so that names every object inherits, such as "constructor", are not operations.
    const findOperation: RequestHandler<{ name: string }> = (req, res, next) => {
        if (!Object.hasOwn(OPERATIONS, req.params.name)) {
            throw unknownOperation();
        }
        next();
    };

    // The body is read only after the caller has been checked.
    const json = express.json({ limit: '100kb' });
    app.post('/operations/:name', operationName, authenticate, findOperation, json, async (req, res) => {
        const { name } = req.params;
        const operation = OPERATIONS[name];
        const args = buildArgs(operation, req.body);
        res.json(await ledger.run(name, operation, args));
    });

    app.get('/labels/key', named('labels/key'), authenticate, manufacturerOnly, (_req, res) => {
        res.json({ publicKey: labels.publicKey() });
    });
    app.post('/labels/sign', named('labels/sign'), authenticate, manufacturerOnly, json, async (req, res) => {
        res.json({ signed: await labels.sign(req.body) });
    });

    app.use(() => {
        throw unknownOperation();
    });

    const onError: ErrorRequestHandler = (error, _req, res, _next) => {
        // Express and its body parser mark a bad request with a 4xx status.
        const known = error instanceof ApiError ? error
            : error?.status >= 400 && error.status < 500 ? invalidInput('the request could not be read')
                : new ApiError(500, 'INTERNAL', 'something went wrong');
        const { status, code, message, txId } = known;
        res.locals.logNote = known.logNote ?? (status >= 500 ? error?.constructor?.name : undefined);
        res.status(status).json({ code, message, txId });
    };
    app.use(onError);
    return app;
}
