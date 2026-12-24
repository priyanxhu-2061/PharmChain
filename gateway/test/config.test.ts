import { strictEqual, throws } from 'node:assert';
import { test } from 'node:test';
import { loadConfig } from '../src/config';

const env = {
    MSP_ID: 'ManufacturerMSP', PEER_ENDPOINT: 'localhost:8051', TLS_ROOT_PATH: '/a', CERT_PATH: '/b',
    KEY_PATH: '/c', TOKEN_PUBLIC_KEY_PATH: '/d',
};

test('listens on port 3000 unless told otherwise, and needs no host alias', () => {
    strictEqual(loadConfig(env).port, 3000);
    strictEqual(loadConfig(env).peerHostAlias, undefined);
    strictEqual(loadConfig({ ...env, PORT: '4000' }).port, 4000);
});

test('names the setting that is missing or wrong', () => {
    for (const name of Object.keys(env)) {
        throws(() => loadConfig({ ...env, [name]: '' }), new RegExp(name));
    }
    throws(() => loadConfig({ ...env, PORT: 'eighty' }), /PORT/);
});

test('has a label key only when told where it is', () => {
    strictEqual(loadConfig(env).labelKeyPath, undefined);
    strictEqual(loadConfig({ ...env, LABEL_KEY_PATH: '' }).labelKeyPath, undefined);
    strictEqual(loadConfig({ ...env, LABEL_KEY_PATH: '/e' }).labelKeyPath, '/e');
});
