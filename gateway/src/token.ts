// Checks that a gateway token was signed by the API and belongs to this organisation. It is not
// the user's session token: that one has another audience, and the API refuses this one.
import { importSPKI, jwtVerify, type JWTPayload } from 'jose';
import { ApiError } from './errors';

export interface Claims extends JWTPayload {
    org: string;
    role: string;
}

export type VerifyToken = (token: string) => Promise<Claims>;

export async function createVerifier(publicKeyPem: string, mspId: string): Promise<VerifyToken> {
    const key = await importSPKI(publicKeyPem, 'ES256');

    return async function verifyToken(token) {
        let payload: JWTPayload;
        try {
            // Naming the algorithm stops "none", and HMAC signed with our public key.
            ({ payload } = await jwtVerify(token, key, {
                algorithms: ['ES256'],
                issuer: 'medishield-api',
                audience: 'medishield-gateway',
                // Every claim the API puts in: a token without "exp" would be accepted for ever.
                requiredClaims: ['iss', 'aud', 'sub', 'org', 'role', 'iat', 'exp', 'jti'],
                // Caps the lifetime here too, whatever expiry the token claims.
                maxTokenAge: '2m',
            }));
        } catch {
            throw new ApiError(401, 'INVALID_TOKEN', 'the token is missing, invalid or expired');
        }
        // The organisation is this gateway's own setting, never a request field.
        if (payload.org !== mspId) {
            throw new ApiError(403, 'WRONG_ORGANISATION', 'the token belongs to another organisation');
        }
        return payload as Claims;
    };
}
