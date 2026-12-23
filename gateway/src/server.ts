// The HTTP routes. The order matters: token first, then operation name, then the body.
import express, { type ErrorRequestHandler, type RequestHandler } from 'express';
import { ApiError } from './errors';
import type { Ledger } from './fabric';
import { buildArgs, invalidInput, OPERATIONS } from './operations';
import type { VerifyToken } from './token';

interface Options {
    mspId: string;
    verifyToken: VerifyToken;
    ledger: Ledger;
    log: (line: string) => void;
}

const unknownOperation = () => new ApiError(404, 'UNKNOWN_OPERATION', 'there is no such operation');

export function createApp({ mspId, verifyToken, ledger, log }: Options) {
    const app = express();
    app.disable('x-powered-by');

    // One line per request. It holds no token, no body and no address text from the caller.
    app.use((req, res, next) => {
        const start = Date.now();
        res.on('close', () => {
            log(`${req.method} ${res.locals.operation ?? '-'} ${res.statusCode} ${Date.now() - start}ms`);
        });
        next();
    });

    app.get('/health', (_req, res) => {
        res.locals.operation = 'health';
        res.json({ mspId });
    });

    const authenticate: RequestHandler<{ name: string }> = async (req, res, next) => {
        // Named before the token check, so that refused calls are logged with their operation.
        if (Object.hasOwn(OPERATIONS, req.params.name)) {
            res.locals.operation = req.params.name;
        }
        const [scheme, token] = (req.headers.authorization ?? '').split(' ');
        await verifyToken(scheme === 'Bearer' && token ? token : '');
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
    app.post('/operations/:name', authenticate, findOperation, express.json({ limit: '100kb' }), async (req, res) => {
        const { name } = req.params;
        const operation = OPERATIONS[name];
        const args = buildArgs(operation, req.body);
        res.json(await ledger.run(name, operation, args));
    });

    app.use(() => {
        throw unknownOperation();
    });

    const onError: ErrorRequestHandler = (error, _req, res, _next) => {
        // Express and its body parser mark a bad request with a 4xx status.
        const known = error instanceof ApiError ? error
            : error.status >= 400 && error.status < 500 ? invalidInput('the request could not be read')
                : new ApiError(500, 'INTERNAL', 'something went wrong');
        const { status, code, message, txId } = known;
        res.status(status).json({ code, message, txId });
    };
    app.use(onError);
    return app;
}
