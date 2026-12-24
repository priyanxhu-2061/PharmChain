// Settings come from the environment. A missing one stops the gateway at start.
export function loadConfig(env: Record<string, string | undefined>) {
    const need = (name: string): string => {
        const value = env[name];
        if (!value) {
            throw new Error(`the environment setting ${name} is missing`);
        }
        return value;
    };

    const port = Number(env.PORT || 3000);
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
        throw new Error('PORT must be a port number');
    }

    return {
        mspId: need('MSP_ID'),
        peerEndpoint: need('PEER_ENDPOINT'),
        // Only needed when the peer's address is not the name in its TLS certificate.
        peerHostAlias: env.PEER_HOST_ALIAS || undefined,
        tlsRootPath: need('TLS_ROOT_PATH'),
        certPath: need('CERT_PATH'),
        keyPath: need('KEY_PATH'),
        tokenPublicKeyPath: need('TOKEN_PUBLIC_KEY_PATH'),
        // Only the manufacturer's gateway signs labels, so this may be left out.
        labelKeyPath: env.LABEL_KEY_PATH || undefined,
        port,
    };
}

export type Config = ReturnType<typeof loadConfig>;
